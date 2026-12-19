"""WSL / FISCO BCOS Air 四节点测试链。仅切换 TLS 证书，保留共识身份及数据库。

python3 switch_agencies.py check|apply|status|rollback ~/fisco/agencies-XXXXXXXX
"""

import argparse
import base64
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time

from prepare_agencies import AGENCIES, openssl, public_key, read_nodes


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def replace_file(source, target):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(source.read_bytes())
    os.replace(tmp.name, target)


class Network:
    def __init__(self, home, stage):
        self.home = home.resolve()
        self.root = self.home / "nodes/127.0.0.1"
        self.stage = stage.resolve()
        require(self.stage.parent == self.home and self.stage.name.startswith("agencies-")
                and self.stage.is_dir(), "请指定 ~/fisco 下 prepare_agencies.py 生成的目录")
        self.backup = self.stage / "before-switch"
        self.nodes = [self.root / f"node{i}" for i in range(4)]
        self.orgs = [self.stage / AGENCIES[i // 2] for i in range(4)]

    def files(self):
        for node, org in zip(self.nodes, self.orgs):
            conf = node / "conf"
            new = org / node.name / "conf"
            for name in ("ca.crt", "ssl.crt"):
                yield conf / name, new / name, self.backup / node.name / name

    def trust_files(self):
        for node, org in zip(self.nodes, self.orgs):
            folder = Path("conf/multiCaPath")
            entries = list((org / node.name / folder).glob("*.0"))
            require(len(entries) == 1, f"{node.name} 预备的互信证书数量异常")
            yield node / folder / entries[0].name, entries[0]

    def preflight(self):
        require(not self.backup.exists(), "该目录已使用，请用 status 检查，或用 rollback 回滚")
        identities = read_nodes(self.home)
        for file in ("stop_all.sh", "start_all.sh"):
            require((self.root / file).is_file(), f"缺少 {file}")
        for live, new, _ in self.files():
            require(live.is_file() and not live.is_symlink() and new.is_file(), f"文件异常 {live}")
        roots = [org / "ca/ca.crt" for org in self.orgs]
        require(public_key(roots[0]) != public_key(roots[2]), "两机构 CA 公钥重复")
        for i, (live, extra) in enumerate(self.trust_files()):
            node, org = self.nodes[i], self.orgs[i]
            conf = org / node.name / "conf"
            require(not live.parent.is_symlink() and not list(live.parent.glob("*")),
                    f"{node.name} 已有多 CA 设置，停止以免覆盖")
            other = roots[(i + 2) % 4]
            expected = openssl("x509", "-in", other, "-subject_hash", "-noout") + ".0"
            require(extra.name == expected and extra.read_bytes() == other.read_bytes(),
                    f"{node.name} 互信证书不匹配")
            cert = conf / "ssl.crt"
            require(public_key(cert) == identities[i][1], f"{node.name} 节点公钥不匹配")
            require((conf / "ca.crt").read_bytes() == roots[i].read_bytes(), "节点 CA 不匹配")
            openssl("verify", "-trusted", roots[i], "-purpose", "sslserver", cert)
            sdk = org / "sdk"
            require((sdk / "ca.crt").read_bytes() == roots[i].read_bytes(), "SDK CA 不匹配")
            openssl("verify", "-trusted", roots[i], "-purpose", "sslclient", sdk / "sdk.crt")
            ssl_context(sdk)
            print(f"{node.name} {org.name}  共识 ID {identities[i][0][:12]}  证书检查通过")
        for name in ("apps", "contracts", "lib", "start.sh", "conf/config.toml",
                     "conf/log4j2.xml", "conf/clog.ini"):
            require((self.home / "console" / name).exists(), f"控制台缺少 {name}")

    def consoles(self):
        source = self.home / "console"
        for i in (0, 2):
            dest = self.stage / f"console-node{i}"
            dest.mkdir()
            conf = dest / "conf"
            conf.mkdir()
            shutil.copyfile(source / "start.sh", dest / "start.sh")
            for name in ("apps", "contracts", "lib"):
                (dest / name).symlink_to(source / name, target_is_directory=True)
            for name in ("log4j2.xml", "clog.ini"):
                shutil.copyfile(source / "conf" / name, conf / name)
            for name in ("ca.crt", "sdk.key", "sdk.crt"):
                (conf / name).symlink_to(self.orgs[i] / "sdk" / name)
            config, count = re.subn(r"(?m)^\s*peers\s*=.*$",
                                    f'peers=["127.0.0.1:{20200+i}"]',
                                    (source / "conf/config.toml").read_text())
            require(count == 1, "无法唯一定位控制台 peers 设置")
            (conf / "config.toml").write_text(config)

    def stop(self):
        print("正在停止四个节点…")
        subprocess.run(["bash", "stop_all.sh"], cwd=self.root, timeout=100, check=False)
        # 部分启动脚本会在子进程退出前返回。进程或端口仍存在时绝不改动证书。
        for _ in range(30):
            if not active_nodes(self.root) and not listening_ports():
                return
            time.sleep(1)
        raise RuntimeError("未确认四个节点都已停止，请检查进程和端口")

    def offsets(self):
        return {p.stat().st_ino: p.stat().st_size
                for node in self.nodes for p in (node / "log").glob("*") if p.is_file()}

    def start(self, *, new):
        offsets = self.offsets()
        subprocess.run(["bash", "start_all.sh"], cwd=self.root, timeout=100, check=True)
        self.health(new=new, offsets=offsets)

    def health(self, *, new, offsets):
        print("等待四节点新心跳，最长 90 秒…")
        deadline = time.monotonic() + 90
        previous = None
        while time.monotonic() < deadline:
            counts = [heartbeats(n, offsets) for n in self.nodes]
            ports = listening_ports()
            state = ([c[-1] if c else "-" for c in counts], len(ports))
            if previous != state:
                print(f"node0–3 连接数 {state[0]}，监听端口 {state[1]}/8")
                previous = state
            if len(ports) == 8 and all(c[-2:] == [3, 3] for c in counts):
                if new:
                    for i, org in enumerate(self.orgs):
                        expected = org / f"node{i}/conf/ssl.crt"
                        check_rpc(20200 + i, org / "sdk", expected)
                        print(f"node{i}  RPC {20200+i}  {org.name}  证书匹配，WebSocket 已握手")
                print("四节点均连续两次连接到另外三个节点。")
                return
            time.sleep(2)
        raise RuntimeError("未在时限内确认全互联，请检查节点日志")

    def restore(self):
        require((self.backup / "ready").is_file(), "找不到完整的切换前备份")
        for live, new, old in self.files():
            require(old.is_file() and not live.is_symlink()
                    and live.read_bytes() in (old.read_bytes(), new.read_bytes()),
                    f"{live} 状态异常，拒绝覆盖")
        trust = list(self.trust_files())
        for live, new in trust:
            require(not live.parent.is_symlink() and not live.is_symlink()
                    and (not live.exists() or live.read_bytes() == new.read_bytes()),
                    f"{live} 已被其他程序更改")
        self.stop()
        for live, _, old in self.files():
            replace_file(old, live)
        for live, _ in trust:
            live.unlink(missing_ok=True)
        print("已恢复原节点证书，正在启动原网络…")
        self.start(new=False)
        (self.backup / "restored").touch()

    def apply(self):
        self.preflight()
        require(len(listening_ports()) == 8, "请先确认原链 8 个端口均在监听")
        self.consoles()
        self.backup.mkdir()
        for live, _, old in self.files():
            old.parent.mkdir(exist_ok=True)
            shutil.copyfile(live, old)
        (self.backup / "ready").touch()
        print(f"原节点 TLS 公共证书备份 {self.backup}")
        self.stop()
        try:
            for live, new, _ in self.files():
                replace_file(new, live)
            for live, new in self.trust_files():
                live.parent.mkdir(exist_ok=True)
                replace_file(new, live)
            self.start(new=True)
        except (Exception, KeyboardInterrupt) as error:
            print(f"切换失败：{error}，尝试恢复原链…", file=sys.stderr)
            self.restore()
            raise RuntimeError("已回滚并确认原网络互联，双机构未启用") from error
        print("已切换。请使用预备目录中的 console-node0 和 console-node2 回读链上数据。")


def ssl_context(sdk):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False  # 下面直接比对实际节点证书的完整 DER 内容
    ctx.load_verify_locations(cafile=str(sdk / "ca.crt"))
    ctx.load_cert_chain(sdk / "sdk.crt", sdk / "sdk.key")
    return ctx


def check_rpc(port, sdk, expected):
    ctx = ssl_context(sdk)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        with ctx.wrap_socket(conn) as tls:
            require(tls.getpeercert(binary_form=True) == ssl.PEM_cert_to_DER_cert(expected.read_text()),
                    f"RPC {port} 返回的证书与预备证书不符")
            # 等到对端实际接受 SDK 证书并回应，避免仅凭 TLS 1.3 客户端握手返回就判成功。
            nonce = base64.b64encode(os.urandom(16)).decode("ascii")
            tls.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                         "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            with tls.makefile("rb") as stream:
                reply = stream.readline(512)
            require(reply.startswith(b"HTTP/1.1 101 "), f"RPC {port} 未接受 WebSocket 升级：{reply[:80]!r}")


def active_nodes(root):
    for exe in Path("/proc").glob("[0-9]*/exe"):
        try:
            if exe.samefile(root / "fisco-bcos"):
                return True
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return False


def listening_ports():
    ports = set()
    for table in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
        if table.exists():
            for row in table.read_text().splitlines()[1:]:
                fields = row.split()
                if fields[3] == "0A":
                    ports.add(int(fields[1].split(":")[1], 16))
    return ports & (set(range(20200, 20204)) | set(range(30300, 30304)))


def heartbeats(node, offsets):
    hits = []
    for path in (node / "log").glob("*"):
        if not path.is_file() or path.suffix in (".gz", ".zip"):
            continue
        state = path.stat()
        start = offsets.get(state.st_ino, 0)
        if state.st_size < start:
            start = 0
        if state.st_size > start:
            with path.open("rb") as stream:
                stream.seek(max(start, state.st_size - 512 * 1024))
                for line in stream:
                    match = re.search(rb"heartBeat,connected count=(\d+)", line, re.I)
                    if match:
                        hits.append((line.partition(b"|")[2].partition(b"|")[0], int(match[1])))
    return [n for _, n in sorted(hits)]


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "apply", "status", "rollback"))
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    net = Network(Path.home() / "fisco", args.stage)
    with (net.home / ".agency-switch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "check":
            net.preflight()
        elif args.command == "status":
            net.health(new=True, offsets=net.offsets())
        elif args.command == "apply":
            net.apply()
        else:
            net.restore()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"操作未完成：{exc}") from exc
