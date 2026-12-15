"""前后端共享的响应结构，供 FastAPI 生成 OpenAPI。"""
from typing import Literal
from pydantic import BaseModel, Field


class Version(BaseModel):
    id: str = Field(description="同一文档的所有版本共用此标识，即审核路径中的 key")
    v: int = Field(ge=1, description="版本号")


class Record(Version):
    title: str
    org: str
    author: str
    created: str = Field(description="UTC 创建时间 YYYY-MM-DD HH:MM:SS")
    status: Literal["pending", "active", "rejected", "expired", "revoked"]
    reviewer: str | None
    file_hash: str = Field(description="登记的文件 SHA-256")
    merkle: str = Field(description="登记的分块 Merkle 根")
    meta_hash: str = Field(description="登记的标题、部门与发布人摘要")
    actual_hash: str = Field(description="当前文件 SHA-256")
    actual_root: str = Field(description="当前分块 Merkle 根")
    valid: bool = Field(description="三项摘要均一致；可检索还需要 status 为 active")


class Document(Record):
    preview: str


class DocumentList(BaseModel):
    ledger: str
    items: list[Document]


class Source(Record):
    chunk: int = Field(ge=1, description="原文内片段序号，从 1 开始")
    text: str
    score: float = Field(description="检索相关度，非可信概率")


class Answer(BaseModel):
    mode: Literal["拒答", "离线原文摘录", "模型生成"]
    answer: str
    sources: list[Source] = Field(max_length=3)


class ApiError(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorDetail(ApiError):
    detail: str


def errors(messages):
    return {code: {"model": ErrorDetail, "description": desc}
            for code, desc in messages.items()}
