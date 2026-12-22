"""E01–E04 实验管理接口。运行在进程内隔离数据集，不读写业务库文档。"""
from datetime import datetime, timezone
from threading import RLock, Thread
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from experiments.core import (
    ChainUnavailable,
    DatasetNotFound,
    InvalidConfig,
    run_trial,
    trial_total,
)
from experiments.scoring import format_csv

from .auth import Input, Page, audit, pagination, require_role
from .database import connection

router = APIRouter(prefix="/experiments", tags=["实验"])
admin = Depends(require_role("admin"))

Group = Literal["plain", "central", "chain"]
Scene = Literal["normal", "file", "chunk", "version", "pending", "unknown"]
Job = Literal["queued", "running", "succeeded", "failed"]

_RUNS: dict[str, dict[str, Any]] = {}
_LOCK = RLock()


class Trial(Input):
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
    elapsed_ms: int
    refused: bool


class Result(BaseModel):
    run: Run
    metrics: list[Metric]
    samples: list[Sample]
    paired: list[Paired] = Field(default_factory=list)


def _execute(run_id: str) -> None:
    with _LOCK:
        record = _RUNS.get(run_id)
        if record is None:
            return
        record["run"]["status"] = "running"
        config = dict(record["run"]["config"])

    def progress(completed: int, total: int) -> None:
        with _LOCK:
            current = _RUNS.get(run_id)
            if current is not None:
                current["run"]["completed"] = completed
                current["run"]["total"] = total

    try:
        result = run_trial(config, progress=progress)
    except ChainUnavailable as exc:
        with _LOCK:
            current = _RUNS.get(run_id)
            if current is not None:
                current["run"]["status"] = "failed"
                current["run"]["error"] = str(exc)
        return
    except Exception as exc:  # noqa: BLE001 - 失败写入 run.error 供前端轮询
        with _LOCK:
            current = _RUNS.get(run_id)
            if current is not None:
                current["run"]["status"] = "failed"
                current["run"]["error"] = f"实验执行失败：{type(exc).__name__}: {exc}"
        return

    with _LOCK:
        current = _RUNS.get(run_id)
        if current is not None:
            current["rows"] = result["rows"]
            current["metrics"] = result["metrics"]
            current["samples"] = result["samples"]
            current["paired"] = result.get("paired", [])
            current["run"]["completed"] = result["completed"]
            current["run"]["total"] = result["total"]
            current["run"]["status"] = "succeeded"


@router.post("", response_model=Run, response_model_exclude_none=True, status_code=202,
             summary="E01 在隔离数据集提交对照实验")
def create_trial(body: Trial, request: Request, actor=admin) -> Run:
    try:
        total = trial_total(body.model_dump())
    except DatasetNotFound as exc:
        raise HTTPException(404, str(exc))
    except InvalidConfig as exc:
        raise HTTPException(400, str(exc))

    run_id = "e" + uuid4().hex[:12]
    created_at = datetime.now(timezone.utc)
    run = {
        "id": run_id,
        "status": "queued",
        "config": body.model_dump(),
        "completed": 0,
        "total": total,
        "created_at": created_at,
    }
    with connection() as db:
        audit(db, request, actor.id, "experiment.start", run_id)
    with _LOCK:
        _RUNS[run_id] = {
            "run": dict(run),
            "rows": [],
            "metrics": [],
            "samples": [],
        }
    response = Run(**run)
    Thread(target=_execute, args=(run_id,), daemon=True).start()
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
        rows = list(record["rows"])
    content = format_csv(rows)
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
        return {
            "run": Run(**record["run"]),
            "metrics": [Metric(**item) for item in record["metrics"]],
            "samples": [Sample(**item) for item in record["samples"]],
            "paired": [Paired(**item) for item in record.get("paired", [])],
        }
