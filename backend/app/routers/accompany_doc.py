"""随货溯源文件（盖章联）专用接口。

通用资源路由仍负责清单查询/登记/导出/撤回；本路由承载箱级业务动作：
签发、补印更正、装车签领、出库核销，以及旧联核验、初次签发快照和车队按车导出。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.accompany_doc import AccompanyDocService
from app.store import store

router = APIRouter(prefix="/api/accompany_doc", tags=["随货溯源文件"])


class BoxItem(BaseModel):
    箱号: str
    溯源码号: str
    检测报告编号: str
    备注: str | None = None


class IssuePayload(BaseModel):
    boxes: list[BoxItem]


class ReprintPayload(BaseModel):
    箱号: str
    新检测报告编号: str
    原因: str | None = None


class SignPayload(BaseModel):
    # 司机纸联重新提交的箱；车封/标签/报告用于与系统记录核对
    boxes: list[dict[str, Any]] = Field(default_factory=list)


def _service() -> AccompanyDocService:
    from app.services import service_for
    svc = service_for("accompany_doc")
    assert isinstance(svc, AccompanyDocService)
    return svc


def _entry_id_or_404(doc_no: str) -> int:
    entry = store.find_by_field("accompany_doc", "随车编号", doc_no)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"随车编号 {doc_no} 不存在")
    return int(entry["id"])


@router.post("/by-no/{doc_no}/issue", response_model=ActionResult)
def issue_by_no(doc_no: str, payload: IssuePayload) -> ActionResult:
    """签发盖章联：逐箱写入实际车封、装箱标签（溯源码）与采信检测报告。"""
    svc = _service()
    entry_id = _entry_id_or_404(doc_no)
    boxes = [item.model_dump() for item in payload.boxes]
    entry, message = svc.issue(entry_id, boxes)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/by-no/{doc_no}/reprint", response_model=ActionResult)
def reprint_by_no(doc_no: str, payload: ReprintPayload) -> ActionResult:
    """补印更正：更正指定箱采信的检测报告，旧版快照保留用于对照交接。"""
    svc = _service()
    entry_id = _entry_id_or_404(doc_no)
    entry, message = svc.reprint(entry_id, payload.箱号, payload.新检测报告编号, payload.原因 or "")
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/by-no/{doc_no}/sign", response_model=ActionResult)
def sign_by_no(doc_no: str, payload: SignPayload) -> ActionResult:
    """装车签领：司机持纸联清点，逐箱核对车封、标签与报告实际覆盖关系。"""
    svc = _service()
    entry_id = _entry_id_or_404(doc_no)
    entry, message = svc.sign_off(entry_id, payload.boxes)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/by-no/{doc_no}/write-off", response_model=ActionResult)
def write_off_by_no(doc_no: str) -> ActionResult:
    """出库发运核销：把验证过的箱、码及关联样品写入车封回执。"""
    svc = _service()
    entry_id = _entry_id_or_404(doc_no)
    entry, message = svc.write_off(entry_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/verify")
def verify_box(
    doc_no: str = Query(..., description="随车编号（盖章联）"),
    box_no: str = Query(..., description="待核验箱号"),
) -> dict[str, Any]:
    """旧联在手而新标已贴：判断原联能否核验本箱，还是需取盖章续联。"""
    return _service().verify_box(doc_no, box_no)


@router.get("/by-no/{doc_no}/snapshot")
def initial_snapshot(doc_no: str) -> dict[str, Any]:
    """以原随车编号取回初次签发时的样品与标签，并附完整版本历史。"""
    return _service().initial_snapshot(doc_no)


@router.get("/export-vehicle")
def export_vehicle_certificate(
    车封编号: str = Query(..., alias="seal", description="指定车辆的车封编号"),
) -> StreamingResponse:
    """车队按指定车辆导出随货证明：只导出进入本车封的箱。"""
    rows = store.rows("accompany_doc")
    entry = next((r for r in rows if str(r.get("车封编号")) == str(车封编号)
                  and r.get("status") != "已撤回"), None)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"车封 {车封编号} 没有有效盖章联")
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["随车编号", "车封编号", "指定车辆", "当前版本", "联状态",
                     "箱号", "溯源码号", "检测报告编号", "关联仓储批次", "箱状态"])
    for box in entry.get("装箱清单", []):
        writer.writerow([
            entry.get("随车编号"), box.get("车封编号"), entry.get("指定车辆"),
            entry.get("当前版本"), entry.get("status"), box.get("箱号"),
            box.get("溯源码号"), box.get("检测报告编号"),
            box.get("关联仓储批次"), box.get("箱状态"),
        ])
    filename = f"accompany_{车封编号}.csv"
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
