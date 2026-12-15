import hashlib
import math
import re
from collections import Counter
from io import BytesIO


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
