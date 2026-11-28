"""传习工时核定路由：凭证签发、复审办理、工时抵扣、签到撤回、归档查回。

这些动作涉及凭证与复审两类对象之间的排他性约束，不能走通用资源动作，
统一委托 app.services.hour_ledger 完成业务判断。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import hour_ledger

router = APIRouter(prefix="/api/hours", tags=["传习工时核定"])


class IssueVoucherPayload(BaseModel):
    artisan_id: int
    evaluation_id: int
    signin_no: str
    teaching_date: str
    actual_hours: float
    course_name: str = ""
    remark: str = ""


class OpenReviewPayload(BaseModel):
    artisan_id: int
    kind: str
    required_hours: float
    range_start: str
    range_end: str
    evaluation_id: int | None = None
    remark: str = ""


class ApplyVoucherPayload(BaseModel):
    review_id: int
    voucher_id: int


def _unwrap(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "操作失败"))
    return result


@router.post("/vouchers")
def issue_voucher(payload: IssueVoucherPayload) -> dict[str, Any]:
    """从传承评估周期为传承人档案签发师傅工时认定凭证。"""
    return _unwrap(hour_ledger.issue_voucher(
        artisan_id=payload.artisan_id,
        evaluation_id=payload.evaluation_id,
        signin_no=payload.signin_no,
        teaching_date=payload.teaching_date,
        actual_hours=payload.actual_hours,
        course_name=payload.course_name,
        remark=payload.remark,
    ))


@router.post("/reviews")
def open_review(payload: OpenReviewPayload) -> dict[str, Any]:
    """办理年度认定复审或冬训续聘复审。"""
    return _unwrap(hour_ledger.open_review(
        artisan_id=payload.artisan_id,
        kind=payload.kind,
        required_hours=payload.required_hours,
        range_start=payload.range_start,
        range_end=payload.range_end,
        evaluation_id=payload.evaluation_id,
        remark=payload.remark,
    ))


@router.post("/apply")
def apply_voucher(payload: ApplyVoucherPayload) -> dict[str, Any]:
    """把一段实际授课（凭证）抵扣到一项复审；重复使用会被拒绝。"""
    return _unwrap(hour_ledger.apply_voucher(payload.review_id, payload.voucher_id))


@router.post("/vouchers/{voucher_id}/withdraw")
def withdraw_signin(voucher_id: int) -> dict[str, Any]:
    """撤回错误签到，只冲减该签到对应的有效授课证据。"""
    return _unwrap(hour_ledger.withdraw_signin(voucher_id))


@router.post("/reviews/{review_id}/archive")
def archive_review(review_id: int) -> dict[str, Any]:
    """工时核足后归档，固化工时依据、评估得分与原签字。"""
    return _unwrap(hour_ledger.archive_review(review_id))


@router.post("/reviews/{review_id}/reopen")
def reopen_review(review_id: int) -> dict[str, Any]:
    """重新打开已归档的旧认定，保留归档快照用于核对。"""
    return _unwrap(hour_ledger.reopen_review(review_id))


@router.get("/artisan/{artisan_id}/ledger")
def artisan_ledger(artisan_id: int) -> dict[str, Any]:
    """传承人档案工时台账：哪次复审用了哪份签到、另一项还缺多少工时。"""
    return _unwrap(hour_ledger.artisan_hour_ledger(artisan_id))
