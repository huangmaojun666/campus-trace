"""供两端展示的运行配置，不探测依赖健康，不返回地址、密钥或证书位置。"""
import os
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import User, current_user

router = APIRouter(tags=["运行配置"])


class RuntimeInfo(BaseModel):
    ledger: Literal["local", "fisco"]
    generation: Literal["extract", "configured", "incomplete"]
    model: str | None
    retrieval: Literal["keyword", "hybrid"]
    embedding_model: str | None


@router.get("/runtime", response_model=RuntimeInfo)
def runtime_info(user: User = Depends(current_user)):
    raw_key = os.getenv("LLM_API_KEY", "")
    key = bool(raw_key)
    model = os.getenv("LLM_MODEL", "").strip()
    complete = bool(raw_key.strip() and os.getenv("LLM_BASE_URL", "").strip() and model)
    hybrid = bool(os.getenv("EMBEDDING_BASE_URL", "").strip())
    return RuntimeInfo(
        ledger=os.getenv("LEDGER_MODE", "local"),
        generation="configured" if key and complete else "incomplete" if key else "extract",
        model=model if key and model else None,
        retrieval="hybrid" if hybrid else "keyword",
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5") if hybrid else None,
    )
