import hashlib
import math
import re
from collections import Counter
from io import BytesIO
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring

LIMIT = 2 * 1024 * 1024
TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def docx_text(raw):
    """只读正文 XML，按文档顺序保留表格内的段落，不处理外链和嵌入附件。"""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(BytesIO(raw)) as archive:
        with archive.open("word/document.xml") as stream:
            xml = stream.read(4 * LIMIT + 1)
    if len(xml) > 4 * LIMIT:
        raise ValueError("正文过大")
    body = fromstring(xml).find(ns + "body")
    if body is None:
        raise ValueError("缺少正文")
    return "\n".join("".join(t.text or "" for t in p.iter(ns + "t"))
                     for p in body.iter(ns + "p")).encode()


def parse_file(raw: bytes, suffix: str) -> list[str]:
    """供 D02/D03 和离线导入共用。原件另存，不用转换后的正文计算文件摘要。"""
    suffix = suffix.lower()
    if suffix not in TYPES or len(raw) > LIMIT:
        raise ValueError("文件类型或大小不符合要求")
    chunks = parse(docx_text(raw) if suffix == ".docx" else raw, suffix == ".pdf")
    if any("\x00" in s for s in chunks):
        raise ValueError("二进制正文")
    return chunks


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse(raw, pdf=False):
    if pdf:
        from pypdf import PdfReader
        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(raw)).pages)
    else:
        text = raw.decode("utf-8-sig")
    chunks = [line[i:i+400] for s in text.splitlines()
              if (line := s.strip()) for i in range(0, len(line), 400)]
    if not chunks:
        raise ValueError("未提取到正文，请使用文本型文件")
    return chunks


def root(chunks):
    nodes = [bytes.fromhex(digest(b"\x00" + c.encode())) for c in chunks]
    while len(nodes) > 1:
        if len(nodes) % 2:
            nodes.append(nodes[-1])
        nodes = [bytes.fromhex(digest(b"\x01" + a + b))
                 for a, b in zip(nodes[::2], nodes[1::2])]
    return nodes[0].hex()


def vector(text):
    text = re.sub(r"[^\w]", "", text.lower())
    return Counter(zip(text, text[1:]))


def similarity(query, text):
    a, b = vector(query), vector(text)
    dot = sum(a[k] * b[k] for k in a.keys() & b.keys())
    return dot / math.sqrt(sum(x*x for x in a.values()) * sum(x*x for x in b.values()) or 1)
