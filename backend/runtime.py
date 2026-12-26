"""供两端展示的运行配置，不探测依赖健康，不返回地址、密钥或证书位置。"""
import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import User, current_user, require_role
from . import model_settings, rag
from .model_settings import ModelSettings

router = APIRouter(tags=["运行配置"])


admin = Depends(require_role("admin"))


class RuntimeInfo(BaseModel):
    ledger: Literal["local", "fisco"]
    personal: bool = False
    generation: Literal["extract", "configured", "incomplete"]
    model: str | None
    retrieval: Literal["keyword", "hybrid", "bm25"]
    embedding_model: str | None


@router.get("/runtime", response_model=RuntimeInfo, response_model_exclude_unset=True)
def runtime_info(user: User = Depends(current_user)):
    info = server_info()
    shared = model_settings.current()
    if shared:
        return info.model_copy(update=dict(personal=True, generation="configured", model=shared.model,
                                           retrieval="bm25", embedding_model=None))
    return info


def server_info():
    from .retrieval import model_enabled
    raw_key = os.getenv("LLM_API_KEY", "")
    key = model_enabled()
    model = os.getenv("LLM_MODEL", "").strip()
    complete = bool(raw_key.strip() and os.getenv("LLM_BASE_URL", "").strip() and model)
    hybrid = bool(os.getenv("EMBEDDING_BASE_URL", "").strip())
    if key:
        hybrid = False
    return RuntimeInfo(
        ledger=os.getenv("LEDGER_MODE", "local"),
        generation="configured" if key and complete else "incomplete" if key else "extract",
        model=model if key and model else None,
        retrieval="bm25" if key else "hybrid" if hybrid else "keyword",
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5") if hybrid else None,
    )


@router.get("/model-settings")
def read_settings(user: User = admin):
    shared = model_settings.current()
    return dict(base_url=shared.base_url, model=shared.model) if shared else None


@router.put("/model-settings")
async def save_settings(data: ModelSettings, user: User = admin):
    model_settings.configure(data)
    return dict(base_url=data.base_url, model=data.model)


@router.delete("/model-settings")
def clear_settings(user: User = admin):
    model_settings.configure(None)
    return {"ok": True}


@router.post("/model-settings/test")
async def test_connection(data: ModelSettings | None = None, user: User = admin):
    settings = data or model_settings.current()
    if not settings:
        raise HTTPException(422, "请先填写模型设置。")
    try:
        await rag.complete([{"role": "user", "content": "Reply with OK."}], settings)
    except rag.ModelFailure as exc:
        detail = {"authentication": "鉴权失败，请检查 API Key。", "rate_limit": "服务限流或额度不足。",
                  "timeout": "连接超时，请稍后重试。", "format": "返回格式不兼容。"}
        raise HTTPException(502, detail.get(exc.reason, "调用失败，请检查服务地址和模型名称。")) from exc
    return {"ok": True}
