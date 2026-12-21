"""上传原件校验及分段。所有格式最终复用 knowledge.parse 的段号规则。"""
from pathlib import PurePosixPath

from fastapi import HTTPException, UploadFile

from .knowledge import LIMIT, TYPES, parse_file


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
        chunks = parse_file(raw, ext)
    except Exception as exc:
        raise HTTPException(422, "无法解析文件或未提取到正文") from exc
    return name, TYPES[ext], raw, chunks
