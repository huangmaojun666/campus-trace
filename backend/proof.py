"""与 knowledge.root 共用的 SHA-256 Merkle 树。段号从 1 开始。"""
from hashlib import sha256
import re


def leaf(text: str) -> bytes:
    return sha256(b"\x00" + text.encode("utf-8")).digest()


def parent(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right).digest()


def _tree(chunks: list[str], index: int | None = None):
    if not chunks:
        raise ValueError("没有可验证的片段")
    nodes = [leaf(text) for text in chunks]
    path = []
    while len(nodes) > 1:
        if len(nodes) % 2:
            nodes.append(nodes[-1])
        if index is not None:
            path.append({"side": "left" if index % 2 else "right",
                         "hash": nodes[index ^ 1].hex()})
            index //= 2
        nodes = [parent(nodes[i], nodes[i+1]) for i in range(0, len(nodes), 2)]
    return nodes[0].hex(), path


def root(chunks: list[str]) -> str:
    return _tree(chunks)[0]


def generate_proof(chunks: list[str], chunk: int) -> list[dict[str, str]]:
    if not 1 <= chunk <= len(chunks):
        raise ValueError("片段序号超出范围")
    return _tree(chunks, chunk - 1)[1]


def verify_proof(text: str, path: list, expected_root: str, *, chunk: int, count: int) -> bool:
    """只使用单段正文、路径和外部登记根。段号与总数用于检查方向及奇数补位。"""
    if not 1 <= chunk <= count or not isinstance(path, list) or len(path) != (count-1).bit_length():
        return False
    node = leaf(text)
    index = chunk - 1
    for step in path:
        side = "left" if index % 2 else "right"
        if not isinstance(step, dict) or step.get("side") != side:
            return False
        value = step.get("hash")
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            return False
        sibling = bytes.fromhex(value)
        if (index ^ 1) >= count and sibling != node:
            return False
        node = parent(sibling, node) if index % 2 else parent(node, sibling)
        index //= 2
        count = (count + 1) // 2
    return node.hex() == expected_root
