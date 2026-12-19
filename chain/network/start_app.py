"""从 Ubuntu 启动原项目的 Compose 服务，并用指定成功交易验收真实链查询。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.chain_client import AGENCIES, ChainError, hex_value, require

COMPOSE = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.chain.yaml"]


def hosts():
    if os.getenv("FISCO_RPC_HOST"):
        yield os.environ["FISCO_RPC_HOST"]
        return
    yield "host.docker.internal"
    # 部分 WSL NAT 配置需要从容器直接访问 Ubuntu 的 eth0。
    if shutil.which("ip"):
        result = subprocess.run(["ip", "-j", "-4", "addr", "show", "dev", "eth0"],
                                capture_output=True, text=True)
        if result.returncode == 0:
            for interface in json.loads(result.stdout):
                for address in interface.get("addr_info", []):
                    if address["scope"] == "global":
                        yield address["local"]


def launch(stage, contract, tx_hash, check_only, start_only=False):
    stage = stage.resolve()
    for i, (org, _) in enumerate(AGENCIES):
        for name in ("sdk/ca.crt", "sdk/sdk.crt", "sdk/sdk.key",
                     f"node{2*i}/conf/ssl.crt", f"node{2*i+1}/conf/ssl.crt"):
            require((stage / org / name).is_file(), f"缺少证书文件 {org}/{name}，请确认预备目录")
    require(shutil.which("docker"), "Ubuntu 中找不到 docker，请在 Docker Desktop 的 WSL Integration 中启用 Ubuntu")
    engine = subprocess.run(["docker", "info", "--format", "{{.OSType}}"],
                            capture_output=True, text=True)
    require(engine.returncode == 0 and engine.stdout.strip() == "linux",
            "Ubuntu 无法访问 Linux 容器引擎，请检查 Docker Desktop 是否启动并已启用 Ubuntu 集成")
    env = dict(os.environ, FISCO_CERT_DIR=str(stage), FISCO_CONTRACT=contract)

    def compose(*args, **kwargs):
        return subprocess.run([*COMPOSE, *args], env=env, cwd=ROOT, **kwargs)

    def run(*args):
        require(compose(*args).returncode == 0, f"命令失败：docker compose {' '.join(args)}")

    run("config", "--quiet")
    if not check_only:
        print("构建 Vue 和 FastAPI 镜像…", flush=True)
        run("build", "app")
        # 先从临时容器核对四个节点，失败时不重建现有应用容器。
        for host in hosts():
            env["FISCO_RPC_HOST"] = host
            print(f"检查容器到 {host} 的双向 TLS 和交易回执…", flush=True)
            result = compose("run", "--rm", "--no-deps", "-T", "app",
                             "python", "-m", "tests.live_chain", "--probe", tx_hash)
            if result.returncode == 0:
                break
        else:
            raise ChainError("容器未能验证四节点和指定交易。请检查上方错误、节点状态和证书挂载")
        run("up", "-d", "--wait", "--wait-timeout", "120")
    run("ps")
    run("exec", "-T", "app", "python", "-m", "unittest", "tests.test_chain_api", "-q")
    if not start_only:
        run("exec", "app", "python", "-m", "tests.live_chain", tx_hash, "--contract", contract)
    result = compose("port", "app", "8000", capture_output=True, text=True, check=True)
    port = int(result.stdout.strip().rsplit(":", 1)[1])
    if start_only:
        print("容器已启动，尚未验证管理员登录和实际 HTTP 查询。请在本机用原命令改为 --check-only 验证。")
    else:
        print("管理员登录及 B01–B04 接口验证通过。")
    print(f"使用 admin 登录 http://127.0.0.1:{port}/#/admin/chain")
    print(f"节点状态 http://127.0.0.1:{port}/#/admin/nodes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path, help="WSL 双机构证书预备目录")
    parser.add_argument("contract", help="合约地址")
    parser.add_argument("tx_hash", help="该合约的成功交易哈希")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="只验证运行中的服务，跳过构建和启动")
    mode.add_argument("--start-only", action="store_true", help="启动并检查节点及单元测试，跳过交互式登录")
    args = parser.parse_args()
    try:
        launch(args.stage, hex_value(args.contract, 20), hex_value(args.tx_hash, 32),
               args.check_only, args.start_only)
    except (ChainError, OSError, subprocess.CalledProcessError, ValueError) as exc:
        raise SystemExit(f"联调未完成：{exc}") from exc
