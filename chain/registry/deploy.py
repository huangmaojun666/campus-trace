"""只在隔离实验卷中创建签名账户和部署 Registry。"""
import json
import os
from hashlib import sha256
from pathlib import Path
import secrets

from backend.air import AirClient, Signer
from backend.fisco import FiscoLedger, ZERO

BUILD = Path("build/contracts_Registry_sol_Registry")
KEYS = Path("/lab/accounts")


def check_lab():
    expected = dict(M3_ISOLATED_LAB="1", PGHOST="db", PGDATABASE="m3_lab",
                    FISCO_RPC_HOST="127.0.0.1", FISCO_CERT_DIR="/lab/tls", FISCO_KEYS=str(KEYS),
                    FISCO_GROUP_ID="group0", FISCO_CHAIN_ID="chain0")
    if any(os.getenv(k) != v for k, v in expected.items()) or not Path("/lab/tls").is_symlink():
        raise RuntimeError("仅允许在 compose.registry.yaml 隔离环境运行")


def account(name):
    check_lab()
    KEYS.mkdir(mode=0o700, exist_ok=True)
    path = KEYS / (name + ".key")
    if not path.exists():
        with path.open("xb") as f:
            f.write(secrets.token_hex(32).encode())
    return Signer(path)


def deploy(label="registry"):
    check_lab()
    os.umask(0o077)
    path = Path("/lab") / (label + ".json")
    admin = account("admin")
    client = AirClient(ZERO, admin)
    code = BUILD.with_suffix(".bin").read_bytes()
    hashes = {ext: sha256(BUILD.with_suffix("." + ext).read_bytes()).hexdigest()
              for ext in ("abi", "bin")}
    if path.exists():
        data = json.loads(path.read_text())
        if data["sha256"] != hashes:
            raise RuntimeError("已有部署与当前编译产物不同，请使用独立实验卷")
    else:
        tx = client.submit("0x" + code.decode().strip(), deploy=True)
        data = dict(deployment=tx, sha256=hashes, roles={})
        path.write_text(json.dumps(data))
    receipt = client.confirmed(data["deployment"])
    if not receipt.success or receipt.contract == ZERO:
        raise RuntimeError("部署失败")
    contract = receipt.contract
    data.update(contract=contract, block=receipt.block_number, admin=admin.account)
    client = AirClient(contract, admin)
    if client.call("admin") != admin.account:
        raise RuntimeError("部署账户与管理员不符")
    for role, publish, review in [("publisher", True, False), ("reviewer", False, True)]:
        addr = account(label + "-" + role).account
        flags = (client.call("publishers", addr), client.call("reviewers", addr))
        if role not in data["roles"] or flags != (publish, review):
            r = FiscoLedger(client).set_roles(addr, publish, review)
            data["roles"][role] = dict(account=addr, tx=r.tx_hash, block=r.block_number)
            path.write_text(json.dumps(data))
        if data["roles"][role]["account"] != addr:
            raise RuntimeError("授权账户不符")
    return data


if __name__ == "__main__":
    print(json.dumps(deploy(), indent=2))
