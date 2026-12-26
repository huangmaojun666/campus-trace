"""E01–E04 实验管理接口。运行在进程内隔离数据集，不读写业务库文档。"""
import os
import json
from datetime import datetime, timezone
from threading import RLock, Thread
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_serializer, field_validator

from experiments.core import (
    ChainUnavailable,
    DatasetNotFound,
    InvalidConfig,
    run_trial,
    trial_total,
)

from . import model_settings, experiment_store as store

from .auth import Input, Page, audit, pagination, require_role
from .database import connection

router = APIRouter(prefix="/experiments", tags=["实验"])
admin = Depends(require_role("admin"))

Group = Literal["plain", "central", "chain"]
Scene = Literal["normal", "file", "chunk", "version", "pending", "unknown", "file_trust", "chunk_trust"]
Job = Literal["queued", "running", "succeeded", "failed"]

_RUNS: dict[str, dict[str, Any]] = {}
_LOCK = RLock()


class Trial(Input):
    name: str = Field(default="", max_length=80)
    dataset_id: str = Field(min_length=1, max_length=120, examples=["campus-v1"])
    scenes: list[Scene] = Field(min_length=1)
    groups: list[Group] = Field(min_length=1)
    repeats: int = Field(ge=1, le=10, examples=[3])
    top_k: int = Field(ge=1, le=10, examples=[3])
    seed: int = Field(examples=[42])
    warmup: int = Field(default=0, ge=0, le=10, examples=[3])
    timeout_ms: int = Field(default=0, ge=0, le=600000, examples=[30000])

    @field_validator("scenes", "groups")
    @classmethod
    def unique_items(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("列表项不能重复")
        return value


class Run(BaseModel):
    id: str
    status: Job
    model: str
    source: str
    finished_at: datetime | None = None
    config: Trial
    completed: int = Field(ge=0)
    total: int = Field(ge=0)
    created_at: datetime
    error: str | None = None

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class ExperimentSource(BaseModel):
    doc_id: str
    v: int
    chunk: int
    title: str
    org_name: str
    text: str
    score: float
    verified: bool
    ledger: Literal["fisco", "local"]
    tx_hash: str | None = None


class Metric(BaseModel):
    group: Group
    scene: Scene
    evaluated: int
    invalid_citations: int
    citation_count: int
    correct: int
    refused: int
    errors: int = 0
    timeouts: int = 0
    mean_ms: float | None = None
    p95_ms: float | None = None


class Paired(BaseModel):
    scene: Scene
    base_group: Group
    treatment_group: Group
    pairs: int
    mean_diff_ms: float


class Sample(BaseModel):
    case_id: str
    group: Group
    scene: Scene
    repeat: int
    answer: str
    expected: str
    citations: list[ExperimentSource]
    question: str
    original: str
    changed: str
    context: str
    correct: bool
    error: str
    verify_ms: float
    checks: list[dict]
    checked_bad: int
    detected_bad: int
    invalid_citations: int
    elapsed_ms: int
    refused: bool


class Result(BaseModel):
    run: Run
    metrics: list[Metric]
    samples: list[Sample]
    paired: list[Paired] = Field(default_factory=list)


def _restore():
    for record in store.restore():
        try:
            run = Run(**record["run"]).model_dump(mode="json")
        except ValueError:
            continue
        record["run"] = run
        _RUNS[run["id"]] = record


_restore()


def _settings(request):
    personal = model_settings.current(request.state.digest)
    if personal:
        return personal, "管理员配置"
    try:
        if not os.getenv("LLM_API_KEY", "").strip():
            raise ValueError
        return model_settings.ModelSettings(base_url=os.getenv("LLM_BASE_URL", ""),
            model=os.getenv("LLM_MODEL", ""), api_key=os.getenv("LLM_API_KEY")), "服务器默认"
    except ValueError:
        raise HTTPException(422, "请先在顶部模型设置中保存有效的对话模型配置。")


def _execute(run_id, settings):
    with _LOCK:
        record = _RUNS[run_id]
        run = record["run"]
        run["status"] = "running"

    def progress(completed, total):
        with _LOCK:
            run.update(completed=completed, total=total)
            if completed % 10 == 0:
                store.save(run)

    try:
        store.save(run)
        result = run_trial(run["config"], progress=progress, settings=settings)
        finished = dict(run, status="succeeded", completed=result["completed"],
                        finished_at=datetime.now(timezone.utc).isoformat())
        store.save(finished, result)
        with _LOCK:
            record.update(run=finished, metrics=result["metrics"], paired=result["paired"])
    except Exception as exc:
        message = "实验链不可用，请检查节点与独立实验合约。" if isinstance(exc, ChainUnavailable) else (
            "写入实验目录失败，请检查权限和磁盘空间。" if isinstance(exc, OSError) else
            f"实验执行失败（{type(exc).__name__}）")
        with _LOCK:
            run.update(status="failed", error=message, finished_at=datetime.now(timezone.utc).isoformat())
            try:
                store.save(run)
            except OSError:
                run["error"] += " 状态写入失败。"


@router.post("/preflight")
def preflight(body: Trial, request: Request, actor=admin):
    """Validate the dataset and check chain readiness without submitting a transaction."""
    try:
        total = trial_total(body.model_dump())
    except (DatasetNotFound, InvalidConfig) as exc:
        raise HTTPException(400, str(exc))
    if "chain" in body.groups:
        from experiments.chain_ledger import ChainExperimentLedger
        try:
            ChainExperimentLedger()
        except ChainUnavailable:
            raise HTTPException(503, "C 组未就绪，请检查实验合约、独立账号授权及节点连接。")
    settings, source = _settings(request)
    return {"total": total, "model": settings.model, "source": source}


@router.post("", response_model=Run, response_model_exclude_none=True, status_code=202,
             summary="E01 在隔离数据集提交对照实验")
def create_trial(body: Trial, request: Request, actor=admin) -> Run:
    try:
        total = trial_total(body.model_dump())
    except DatasetNotFound as exc:
        raise HTTPException(404, str(exc))
    except InvalidConfig as exc:
        raise HTTPException(400, str(exc))

    settings, source = _settings(request)
    created_at = datetime.now(timezone.utc)
    run_id = created_at.strftime("e%Y%m%d_%H%M%S_") + uuid4().hex[:10]
    run = {
        "id": run_id,
        "status": "queued",
        "config": body.model_dump(),
        "completed": 0,
        "total": total,
        "created_at": created_at.isoformat(), "model": settings.model, "source": source,
    }
    with _LOCK:
        if any(item["run"]["status"] in ("queued", "running") for item in _RUNS.values()):
            raise HTTPException(409, "已有实验正在运行，请稍后再试。")
        with connection() as db:
            audit(db, request, actor.id, "experiment.start", run_id)
        try:
            store.save(run)
        except OSError:
            raise HTTPException(503, "实验目录不可写，请检查 experiments/runs")
        _RUNS[run_id] = {
            "run": dict(run),
            "metrics": [],
        }
    response = Run(**run)
    Thread(target=_execute, args=(run_id, settings), daemon=True).start()
    return response


@router.get("", response_model=Page[Run], response_model_exclude_none=True,
            summary="E02 分页列出实验记录")
def list_trials(status: Job | None = None, paging=Depends(pagination), actor=admin) -> Page[Run]:
    page, size = paging
    with _LOCK:
        runs = [
            dict(record["run"])
            for record in _RUNS.values()
            if status is None or record["run"]["status"] == status
        ]
    runs.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    total = len(runs)
    items = runs[(page - 1) * size: page * size]
    return {"items": [Run(**item) for item in items], "page": page, "size": size, "total": total}


@router.get("/{run_id}/export", summary="E04 导出逐题逐轮 CSV",
            responses={200: {"content": {"text/csv": {}}}, 404: {}, 409: {}})
def export_trial(run_id: str, actor=admin) -> Response:
    with _LOCK:
        record = _RUNS.get(run_id)
        if record is None:
            raise HTTPException(404, "实验记录不存在")
        if record["run"]["status"] != "succeeded":
            raise HTTPException(409, "实验尚未成功完成，无法导出")
    try:
        content = (store.ROOT / run_id / "results.csv").read_bytes()
    except OSError:
        raise HTTPException(404, "逐题数据文件缺失")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="experiment-{run_id}.csv"'},
    )


@router.get("/{run_id}", response_model=Result, response_model_exclude_none=True,
            summary="E03 查询实验进度、分组指标与逐题输出")
def get_trial(run_id: str, actor=admin) -> Result:
    with _LOCK:
        record = _RUNS.get(run_id)
        if record is None:
            raise HTTPException(404, "实验记录不存在")
        samples = []
        if record["run"]["status"] == "succeeded":
            try:
                samples = json.loads((store.ROOT / run_id / "samples.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise HTTPException(409, "逐题记录无法读取")
        return {
            "run": Run(**record["run"]),
            "metrics": [Metric(**item) for item in record["metrics"]],
            "samples": [Sample(**item) for item in samples],
            "paired": [Paired(**item) for item in record.get("paired", [])],
        }
