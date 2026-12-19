"""在 WSL 验收已有测试链。默认仅检查，--run 会临时停止四个节点。"""
import argparse
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.chain_client import AGENCIES, ChainError, hex_value, require

HOME = Path.home() / "fisco"
NODES = HOME / "nodes/127.0.0.1"
IDS = {f"node{i}" for i in range(4)}
LABELS = ("正常", "单节点离线", "全部离线", "恢复")

# 沿用已启动的 app，无需重新构建镜像。密码和临时令牌只通过 stdin 传入。
WORKER = """
import hashlib, httpx, json, os, sys
from pathlib import Path
from backend.chain_client import AGENCIES
args = json.load(sys.stdin)
if args["action"] == "certs":
    base = Path(os.environ["FISCO_CERT_DIR"])
    print(json.dumps([hashlib.sha256((base / AGENCIES[i//2][0] / f"node{i}/conf/ssl.crt")
                                    .read_bytes()).hexdigest() for i in range(4)]))
    sys.exit()
with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", timeout=15, trust_env=False) as api:
    if args.get("token"):
        api.headers["Authorization"] = "Bearer " + args["token"]
    if args["action"] == "login":
        r = api.post("auth/login", json={"username":"admin", "password":args["password"]})
        print(json.dumps(r.json()["access_token"] if r.status_code == 200 else None))
    elif args["action"] == "logout":
        print(json.dumps(api.post("auth/logout").status_code))
    else:
        def read(path):
            r = api.get("chain/" + path)
            return r.status_code, r.headers.get("x-request-id"), r.json()
        out = {"B01":read("overview"), "B02":read("nodes?page=1&size=20"),
               "B04":read("transactions/" + args["tx"])}
        number = args.get("block")
        if number is None:
            number = out["B04"][2].get("block_number", 0)
        out["B03"] = read(f"blocks?number={number}")
        print(json.dumps(out))
"""


def docker(action, **kwargs):
    result = subprocess.run(
        ["docker", "compose", "-f", "compose.yaml", "exec", "-T", "app", "python", "-c", WORKER],
        cwd=ROOT, input=json.dumps(dict(action=action, **kwargs)), text=True,
        capture_output=True, timeout=75)
    require(result.returncode == 0, "无法在 app 中执行检查，请核对 Docker、容器健康状态和证书挂载")
    return json.loads(result.stdout)


def preflight():
    local = []
    for i in range(4):
        directory = NODES / f"node{i}"
        for name in ("start.sh", "stop.sh"):
            require((directory / name).is_file(), f"缺少 {directory / name}")
        local.append(hashlib.sha256((directory / "conf/ssl.crt").read_bytes()).hexdigest())
    require(len(set(local)) == 4 and docker("certs") == local, "容器与本机节点证书不一致，取消实验")
    require(running() == IDS, "本机未找到正确目录下的四个运行中节点，取消实验")
    print("预检通过，已核对本机四个进程、启停脚本和容器节点证书")


def running():
    found = set()
    for exe in Path("/proc").glob("[0-9]*/exe"):
        try:
            if exe.samefile(NODES / "fisco-bcos"):
                cwd = (exe.parent / "cwd").resolve(strict=True)
                if cwd.parent == NODES.resolve():
                    found.add(cwd.name)
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return found


def control(name, action):
    print(f"{name} {action}", flush=True)
    # 停止命令运行期间收到 Ctrl+C 时，先让它结束，避免恢复和停机同时操作一个节点。
    with subprocess.Popen(["bash", action + ".sh"], cwd=NODES / name, start_new_session=True) as process:
        try:
            try:
                status = process.wait(timeout=70)
            except KeyboardInterrupt:
                process.wait(timeout=70)
                raise
        except subprocess.TimeoutExpired:
            process.kill()
            raise
        require(status == 0, f"{name} {action} 退出码 {status}")


def check(row, replies, online, tx, original):
    # 报告只保留白名单字段，不写入请求头、登录响应或原始错误信息。
    row["http"] = {key: {"status": status, "request_id": rid, "code": body.get("code")}
                   for key, (status, rid, body) in sorted(replies.items())}
    for key, (status, rid, body) in replies.items():
        require(rid, f"{key} 缺少请求编号")
        if not online:
            require(status == 503 and body.get("code") == "CHAIN_UNAVAILABLE"
                    and body.get("request_id") == rid and set(body) == {"code", "message", "request_id"},
                    f"{key} 断链响应异常，HTTP {status}")
        else:
            require(status == 200, f"{key} 返回 HTTP {status}")
    if not online:
        return
    info, page, blocks, receipt = (replies[k][2] for k in ("B01", "B02", "B03", "B04"))
    row.update(height=info["height"], tx_count=info["tx_count"], online=info["nodes_online"])
    require(info["ledger"] == "fisco" and info["chain_id"] == "chain0" and info["group_id"] == "group0"
            and info["nodes_online"] == len(online), "链、群组或在线数量不符")
    require(page["total"] == len(page["items"]) == 4
            and {n["id"] for n in page["items"]} == IDS, "节点清单不全")
    row["nodes"] = {}
    for node in page["items"]:
        name = node["id"]
        row["nodes"][name] = {k: node[k] for k in ("org_name", "online", "height", "peers")}
        require(node["org_name"] == AGENCIES[int(name[-1]) // 2][1]
                and node["online"] == (name in online)
                and node["height"] == (info["height"] if name in online else -1)
                and set(node["peers"]) == (online - {name} if name in online else set()),
                f"{name} 的机构、在线状态、高度或对端不符")
    require(blocks["total"] == len(blocks["items"]) == 1, "未找到交易所属区块")
    block = blocks["items"][0]
    require(receipt["success"] is True and receipt["hash"] == tx and tx in block["tx_hashes"]
            and receipt["contract"] == info["contract"] and receipt["block_number"] == block["number"]
            and block["number"] <= info["height"], "区块、交易与合约不匹配")
    row.update(block=block["number"], block_hash=hex_value(block["hash"], 32),
               contract=hex_value(receipt["contract"], 20))
    if original:
        require(all(row[k] == original[k] for k in ("block", "block_hash", "contract"))
                and row["height"] >= original["height"] and row["tx_count"] >= original["tx_count"],
                "历史区块哈希、合约或账本进度异常")


def measure(rows, phase, online, fetch, tx, timeout=90):
    print(f"检查{phase}…", flush=True)
    row = {"phase": phase, "time": datetime.now(timezone.utc).isoformat(), "passed": False}
    rows.append(row)
    start = time.monotonic()
    while True:
        try:
            row["processes"] = sorted(running())
            require(set(row["processes"]) == online, "本机节点进程未达到预期状态")
            check(row, fetch(rows[0].get("block")), online, tx, rows[0] if len(rows) > 1 else None)
            row["passed"] = True
            print(f"{phase}通过，B01–B04 HTTP " + "/".join(str(v["status"]) for v in row["http"].values()))
            return
        except ChainError as exc:
            # 全部停机时不重试错误响应，防止短暂返回模拟成功被掩盖。
            if not online or time.monotonic() - start >= timeout:
                row["error"] = str(exc)
                raise
            time.sleep(2)


def drill(rows, fetch, tx, run):
    measure(rows, LABELS[0], IDS, fetch, tx, timeout=0)
    if not run:
        return
    stopped = []
    try:
        for name in ("node3", "node0", "node1", "node2"):
            stopped.append(name)
            control(name, "stop")
            if name == "node3":
                measure(rows, LABELS[1], IDS - {name}, fetch, tx)
        measure(rows, LABELS[2], set(), fetch, tx)
    finally:
        # 即使停止脚本报错或 Ctrl+C，也逐个尝试恢复已操作的节点。
        for name in stopped:
            try:
                control(name, "start")
            except (ChainError, OSError, subprocess.SubprocessError) as exc:
                print(f"{name} 启动命令异常（{type(exc).__name__}），继续恢复其余节点", file=sys.stderr)
        measure(rows, LABELS[3], IDS, fetch, tx)


def report(directory, rows, tx, run, completed):
    data = dict(transaction=tx, mode="drill" if run else "baseline", passed=completed, stages=rows)
    (directory / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    title = "故障实验" if run else "只读基线检查"
    lines = [f"# 双机构四节点 · {title}", "", "通过" if completed else "未完成或检查失败",
             "", f"交易 {tx}", "", "|阶段|运行进程数|高度|B01|B02|B03|B04|结果|",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for row in rows:
        codes = "|".join(str(row.get("http", {}).get(k, {}).get("status", "—"))
                         for k in ("B01", "B02", "B03", "B04"))
        lines.append(f"|{row['phase']}|{len(row.get('processes', []))}|{row.get('height', '—')}|"
                     f"{codes}|{'通过' if row['passed'] else '未通过'}|")
    for row in rows:
        lines.extend(["", f"## {row['phase']} · {row['time']}", ""])
        if "error" in row:
            lines.append(row["error"])
        if "block_hash" in row:
            lines.append(f"区块 #{row['block']} · {row['block_hash']}")
        lines.extend(["", *[f"- {key}  {v['code'] or v['status']}  请求编号 {v['request_id']}"
                            for key, v in row.get("http", {}).items()]])
    lines.extend(["", "仅检查查询可用性与历史交易一致性，未发送新交易或测试出块。"])
    (directory / "result.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"实验记录 {directory}")


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tx_hash", nargs="?", help="已经验证成功的交易哈希")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true", help="仅比对进程和容器证书，无需密码")
    mode.add_argument("--run", action="store_true", help="临时停机并尝试自动恢复")
    args = parser.parse_args()
    if args.preflight:
        preflight()
        return
    tx = hex_value(args.tx_hash, 32)
    require(sys.stdin.isatty(), "请在 Ubuntu 交互终端中执行")
    with (HOME / ".agency-switch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        preflight()
        directory = ROOT / "runtime/chain-drills" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        directory.mkdir(parents=True)
        if args.run:
            print("本次将先停 node3，再停其余三个节点。请保持终端和 Docker 运行。")
        token = docker("login", password=getpass("请输入 admin 密码（不回显）："))
        require(token, "管理员登录失败，未执行停机")
        rows, completed = [], False
        try:
            def fetch(block):
                return docker("query", token=token, tx=tx, block=block)
            drill(rows, fetch, tx, args.run)
            completed = True
        finally:
            try:
                require(docker("logout", token=token) == 200, "注销失败")
            except (ChainError, OSError, ValueError, subprocess.SubprocessError):
                print("未确认本次会话已注销", file=sys.stderr)
            report(directory, rows, tx, args.run, completed)


if __name__ == "__main__":
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except (ChainError, OSError, ValueError, KeyError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print(f"未完成（{type(exc).__name__}）{exc}", file=sys.stderr)
        print(f"若节点未恢复，执行 bash {NODES}/start_all.sh", file=sys.stderr)
        sys.exit(1)
