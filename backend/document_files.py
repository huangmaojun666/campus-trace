"""上传原件校验及分段。所有格式最终复用 knowledge.parse 的段号规则。"""
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring
from fastapi import HTTPException, UploadFile

from .knowledge import parse

LIMIT = 2 * 1024 * 1024
TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def docx_text(raw):
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(BytesIO(raw)) as archive:
        # 只解压正文，不访问外链、宏或嵌入附件。
        with archive.open("word/document.xml") as stream:
            xml = stream.read(4 * LIMIT + 1)
    if len(xml) > 4 * LIMIT:
        raise ValueError("正文过大")
    body = fromstring(xml).find(ns + "body")
    if body is None:
        raise ValueError("缺少正文")
    return "\n".join("".join(t.text or "" for t in p.iter(ns + "t"))
                     for p in body.iter(ns + "p")).encode()


def read_upload(file: UploadFile):
    name = PurePosixPath((file.filename or "").replace("\\", "/")).name.strip()
    if not name or len(name) > 255 or any(ord(c) < 32 for c in name):
        raise HTTPException(422, "无效文件名")
    ext = PurePosixPath(name).suffix.lower()
    if ext not in TYPES:
        raise HTTPException(415, "仅支持 TXT、MD、文字型 PDF 或 DOCX")
    raw = file.file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise HTTPException(413, "文件不得超过 2 MiB")
    try:
        chunks = parse(docx_text(raw) if ext == ".docx" else raw, ext == ".pdf")
        if any("\x00" in s for s in chunks):
            raise ValueError("二进制正文")
    except Exception as exc:
        raise HTTPException(422, "无法解析文件或未提取到正文") from exc
    return name, TYPES[ext], raw, chunks
