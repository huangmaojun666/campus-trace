"""在 WSL 的 ~/fisco 下离线预备双机构 TLS 材料。不会安装证书或操作运行中的链。"""

from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile


AGENCIES = ("AcademicAffairs", "StudentAffairs")


def openssl(*args):
    result = subprocess.run(["openssl", *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def public_key(cert):
    return openssl("x509", "-in", cert, "-pubkey", "-noout")


def read_nodes(home):
    nodes = []
    for i in range(4):
        conf = home / "nodes" / "127.0.0.1" / f"node{i}" / "conf"
        node_id = (conf / "node.nodeid").read_text().strip().lower()
        if not re.fullmatch("[0-9a-f]{128}", node_id):
            raise ValueError(f"node{i} 的共识 ID 格式不符")
        cert = conf / "ssl.crt"
        # Air 非国密脚本将 RSA 模数的十六进制字符串写入 ssl.nodeid。
        tls_id = (conf / "ssl.nodeid").read_text().strip().lower()
        modulus = openssl("x509", "-in", cert, "-noout", "-modulus").partition("=")[2]
        if not re.fullmatch("[0-9a-f]{512}", tls_id) or modulus.lower() != tls_id:
            raise ValueError(f"node{i} 的 ssl.nodeid 与现有通信证书不符")
        nodes.append((node_id, public_key(cert)))
    if any(len(set(column)) != 4 for column in zip(*nodes)):
        raise ValueError("存在重复的共识 ID 或 TLS 公钥")
    return nodes


def new_key(path):
    openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", path)
    path.chmod(0o600)


def make_ca(ca, agency):
    ca.mkdir(parents=True)
    new_key(ca / "ca.key")
    openssl("req", "-new", "-x509", "-sha256", "-days", "730", "-key", ca / "ca.key",
            "-subj", f"/O={agency}/CN={agency}-CA", "-out", ca / "ca.crt",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")


def issue(ca, name, key, cert, extensions):
    # 仅使用已有节点证书的公钥，原节点 ssl.key、ssl.nodeid 和 node.pem 均不读写。
    pub = cert.with_suffix(".pub")
    pub.write_text(key + "\n", encoding="ascii")
    openssl("x509", "-new", "-force_pubkey", pub, "-sha256", "-days", "365",
            "-subj", f"/O={ca.parent.name}/OU=agency/CN={name}",
            "-CA", ca / "ca.crt", "-CAkey", ca / "ca.key", "-CAcreateserial",
            "-extfile", extensions, "-out", cert)
    if public_key(cert) != key:
        raise ValueError(f"{name} 公钥不匹配")
    openssl("verify", "-trusted", ca / "ca.crt", "-purpose", "sslclient", cert)


def prepare(home):
    nodes = read_nodes(home)
    stage = Path(tempfile.mkdtemp(prefix="agencies-", dir=home))
    print(f"预备目录 {stage}")
    ext = stage / "leaf.cnf"
    ext.write_text("basicConstraints=critical,CA:FALSE\n"
                   "keyUsage=critical,digitalSignature,keyEncipherment\n", encoding="ascii")
    for agency in AGENCIES:
        ca = stage / agency / "ca"
        make_ca(ca, agency)
        sdk = stage / agency / "sdk"
        sdk.mkdir()
        shutil.copyfile(ca / "ca.crt", sdk / "ca.crt")
        new_key(sdk / "sdk.key")
        pub = openssl("pkey", "-in", sdk / "sdk.key", "-pubout")
        issue(ca, f"{agency}-SDK", pub, sdk / "sdk.crt", ext)

    for i, (node_id, pub) in enumerate(nodes):
        agency = AGENCIES[i // 2]
        ca = stage / agency / "ca"
        peer_ca = stage / AGENCIES[1 - i // 2] / "ca" / "ca.crt"
        conf = stage / agency / f"node{i}" / "conf"
        trust = conf / "multiCaPath"
        trust.mkdir(parents=True)
        shutil.copyfile(ca / "ca.crt", conf / "ca.crt")
        subject_hash = openssl("x509", "-in", peer_ca, "-subject_hash", "-noout")
        shutil.copyfile(peer_ca, trust / f"{subject_hash}.0")
        issue(ca, f"node{i}", pub, conf / "ssl.crt", ext)
        openssl("verify", "-trusted", conf / "ca.crt", "-purpose", "sslserver", conf / "ssl.crt")
        print(f"node{i}  {agency:16}  {node_id[:12]}  TLS 公钥一致")

    # 验证每个节点对其余三个节点的信任。这里只做 OpenSSL 验证，不代表 FISCO 已经握手。
    certs = sorted(stage.glob("*/node*/conf/ssl.crt"))
    if len(certs) != 4:
        raise ValueError("未生成四份节点证书")
    for local in certs:
        for peer in certs:
            if peer != local:
                openssl("verify", "-no-CAstore", "-CAfile", local.parent / "ca.crt",
                        "-CApath", local.parent / "multiCaPath", peer)
    print("离线验证通过：2 个机构 CA、2 份 SDK 证书、4 份节点证书、12 个方向的信任检查。")
    print("未切换运行中的证书。预备目录包含私钥，请勿上传或提交。")
    return stage


if __name__ == "__main__":
    os.umask(0o077)
    try:
        prepare(Path.home() / "fisco")
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"预备失败，未修改原链：{exc}") from exc
