import hashlib
import math
import re
from collections import Counter
from io import BytesIO
from .proof import root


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


def vector(text):
    text = re.sub(r"[^\w]", "", text.lower())
    return Counter(zip(text, text[1:]))


def similarity(query, text):
    a, b = vector(query), vector(text)
    dot = sum(a[k] * b[k] for k in a.keys() & b.keys())
    return dot / math.sqrt(sum(x*x for x in a.values()) * sum(x*x for x in b.values()) or 1)
