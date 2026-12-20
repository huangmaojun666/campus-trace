"""仅管理本项目 Docker 卷中的隔离四节点，不修改已有团队网络。"""
from pathlib import Path
import os
import signal
import shutil
import subprocess
import time
import tempfile

from chain.network.prepare_agencies import prepare, AGENCIES

STAGE = Path("/lab/tls")


def init(home, root):
    if STAGE.is_symlink():
        if not all((root / f"node{i}/config.ini").is_file() for i in range(4)):
            raise RuntimeError("已有节点配置不完整，拒绝覆盖")
        return
    (home / ".fisco").mkdir()
    shutil.copy("/opt/air/get_account.sh", home / ".fisco/get_account.sh")
    shutil.copy("/opt/air/tassl-1.1.1b-linux-x86_64", home / ".fisco/tassl-1.1.1b")
    subprocess.run(["bash", "/opt/air/build_chain.sh", "-l", "127.0.0.1:4",
                    "-p", "30300,20200", "-I", "chain0", "-g", "group0",
                    "-e", "/opt/air/fisco-bcos", "-v", "v3.17.0"], cwd=home, check=True)
    stage = prepare(home)
    for i in range(4):
        name = f"node{i}"
        target = root / name / "conf"
        new = stage / AGENCIES[i//2] / name / "conf"
        for cert in ("ca.crt", "ssl.crt"):
            shutil.copyfile(new / cert, target / cert)
        shutil.copytree(new / "multiCaPath", target / "multiCaPath", dirs_exist_ok=True)
    STAGE.symlink_to(stage, target_is_directory=True)


def run():
    os.umask(0o077)
    home = (STAGE.resolve(strict=True).parent if STAGE.is_symlink()
            else Path(tempfile.mkdtemp(prefix="air-", dir="/lab")))
    root = home / "nodes/127.0.0.1"
    os.environ["HOME"] = str(home)
    init(home, root)
    nodes = []
    signal.signal(signal.SIGTERM, lambda *_: exit(0))
    try:
        for i in range(4):
            folder = root / f"node{i}"
            with (folder / "output.log").open("ab") as log:
                nodes.append(subprocess.Popen(["/opt/air/fisco-bcos", "-c", "config.ini", "-g", "config.genesis"],
                                              cwd=folder, stdout=log, stderr=subprocess.STDOUT))
        while True:
            for i, proc in enumerate(nodes):
                if proc.poll() is not None:
                    raise RuntimeError(f"node{i} 已退出，请检查节点日志")
            time.sleep(2)
    finally:
        for proc in nodes:
            proc.terminate()
        for proc in nodes:
            proc.wait(timeout=12)


if __name__ == "__main__":
    run()
