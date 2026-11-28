"""传习工时核定台账：凭证签发、认定复审工时抵扣、撤回冲减与归档查回。

业务口径
--------
1. 传承评估只给评估周期和评分结果；师傅真实授课工时由本台账按
   “师傅工时认定凭证”另行核定，凭证从传承评估周期签发，挂在传承人档案下。
2. 同一段实际授课（同一份签到）只能用于一项复审的工时抵扣；即使两个复审
   的核定范围交叠，也不能重复使用，重复抵扣会让档案多算一倍。
3. 学徒撤回错误签到时，只能冲减该签到对应凭证产生的有效授课证据，
   不影响其他凭证、其他复审。
4. 复审归档时固化当时的工时依据与得分，归档后仍可查回；归档后再发生的
   撤回只更新凭证和在办复审，不篡改已归档的历史快照，重新打开旧认定后
   再据实调整。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.store import store

VOUCHER_MODULE = "teaching_hour"
REVIEW_MODULE = "teaching_hour_review"

# 复审类型 → 复用的传承评估字段（用于归档快照里的得分）
_REVIEW_KINDS = ("年度认定复审", "冬训续聘复审")


# ── 基础读取与校验 ────────────────────────────────────────────────

def _to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _vouchers() -> list[dict[str, Any]]:
    return store.rows(VOUCHER_MODULE)


def _reviews() -> list[dict[str, Any]]:
    return store.rows(REVIEW_MODULE)


def _get_voucher(voucher_id: int) -> dict[str, Any] | None:
    return store.find(VOUCHER_MODULE, voucher_id)


def _get_review(review_id: int) -> dict[str, Any] | None:
    return store.find(REVIEW_MODULE, review_id)


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _effective_hours(voucher: dict[str, Any]) -> float:
    """凭证当前仍可用于抵扣的有效工时：撤回后归零，已被占用的部分不重复给。"""
    if voucher.get("status") == "已撤回" or voucher.get("签到状态") == "已撤回":
        return 0.0
    return float(voucher.get("有效工时", voucher.get("实际工时", 0)) or 0)


def _signin_in_use(signin_no: str, exclude_review_id: int | None = None) -> dict[str, Any] | None:
    """该签到是否已经被某一项复审占用（含已归档）。返回占用它的复审记录。"""
    for review in _reviews():
        if exclude_review_id is not None and int(review.get("id", 0)) == exclude_review_id:
            continue
        used = review.get("已用签到编号") or []
        if signin_no in used:
            return review
    return None


def _review_remaining(review: dict[str, Any]) -> float:
    required = float(review.get("应核工时", 0) or 0)
    credited = float(review.get("已抵扣工时", 0) or 0)
    return round(required - credited, 2)


def _review_is_archived(review: dict[str, Any]) -> bool:
    return review.get("status") == "已归档"


# ── 1. 从传承评估周期签发师傅工时认定凭证 ─────────────────────────

def issue_voucher(
    artisan_id: int,
    evaluation_id: int,
    signin_no: str,
    teaching_date: str,
    actual_hours: float,
    *,
    course_name: str = "",
    remark: str = "",
) -> dict[str, Any]:
    """从传承评估周期为传承人档案签发一张师傅工时认定凭证。"""
    artisan = store.find("artisan", artisan_id)
    if artisan is None:
        return {"ok": False, "message": f"传承人 {artisan_id} 不存在，无法签发工时凭证"}
    evaluation = store.find("evaluation", evaluation_id)
    if evaluation is None:
        return {"ok": False, "message": f"传承评估 {evaluation_id} 不存在，无法据此签发凭证"}
    if _to_date(teaching_date) is None:
        return {"ok": False, "message": "授课日期格式应为 YYYY-MM-DD"}
    try:
        hours = float(actual_hours)
    except (TypeError, ValueError):
        return {"ok": False, "message": "实际授课工时必须是数字"}
    if hours <= 0:
        return {"ok": False, "message": "实际授课工时必须大于 0"}
    if not str(signin_no or "").strip():
        return {"ok": False, "message": "签到编号不能为空"}

    signin_no = str(signin_no).strip()
    if any(v.get("签到编号") == signin_no for v in _vouchers()):
        return {"ok": False, "message": f"签到 {signin_no} 已核定过凭证，同一份签到不能重复签发"}

    rows = _vouchers()
    voucher = {
        "id": _next_id(rows),
        "status": "已签发",
        "pending": False,
        "abnormal": False,
        "凭证编号": f"VOUCH-{_next_id(rows):04d}",
        "传承人ID": artisan_id,
        "师傅姓名": artisan.get("姓名", ""),
        "评估周期ID": evaluation_id,
        "评估周期": evaluation.get("评估周期", ""),
        "签到编号": signin_no,
        "授课日期": teaching_date,
        "课程名称": course_name or "传习授课",
        "实际工时": hours,
        "有效工时": hours,
        "签到状态": "有效",
        "签发日期": str(date.today()),
        "负责人": evaluation.get("负责人", ""),
        "备注说明": remark,
        "用途": [],          # 记录被哪一项复审采用
        "抵扣明细": [],      # [{复审ID, 复审类型, 工时}]
    }
    rows.append(voucher)
    return {
        "ok": True,
        "message": (
            f"已从评估周期「{voucher['评估周期']}」为 {voucher['师傅姓名']} 签发凭证 "
            f"{voucher['凭证编号']}，核定有效授课 {hours} 小时（签到 {signin_no}）"
        ),
        "entry": voucher,
    }


# ── 2. 办理认定复审（年度 / 冬训续聘） ───────────────────────────

def open_review(
    artisan_id: int,
    kind: str,
    required_hours: float,
    range_start: str,
    range_end: str,
    *,
    evaluation_id: int | None = None,
    remark: str = "",
) -> dict[str, Any]:
    """传承人档案凭师傅工时认定凭证办理年度认定复审或冬训续聘复审。"""
    artisan = store.find("artisan", artisan_id)
    if artisan is None:
        return {"ok": False, "message": f"传承人 {artisan_id} 不存在，无法办理复审"}
    if kind not in _REVIEW_KINDS:
        return {"ok": False, "message": f"复审类型必须是：{'、'.join(_REVIEW_KINDS)}"}
    start, end = _to_date(range_start), _to_date(range_end)
    if start is None or end is None:
        return {"ok": False, "message": "核定范围起止日期格式应为 YYYY-MM-DD"}
    if start > end:
        return {"ok": False, "message": "核定范围起始日期不能晚于结束日期"}
    try:
        required = float(required_hours)
    except (TypeError, ValueError):
        return {"ok": False, "message": "应核工时必须是数字"}
    if required <= 0:
        return {"ok": False, "message": "应核工时必须大于 0"}

    rows = _reviews()
    review = {
        "id": _next_id(rows),
        "status": "待补工时",
        "pending": True,
        "abnormal": False,
        "复审类型": kind,
        "传承人ID": artisan_id,
        "师傅姓名": artisan.get("姓名", ""),
        "评估周期ID": evaluation_id,
        "应核工时": required,
        "已抵扣工时": 0.0,
        "缺口工时": required,
        "核定范围起": range_start,
        "核定范围止": range_end,
        "受理日期": str(date.today()),
        "确认回执": "尚无确认回执",
        "已用凭证ID": [],
        "已用签到编号": [],
        "抵扣明细": [],
        "归档快照": None,
        "备注说明": remark,
    }
    rows.append(review)
    return {
        "ok": True,
        "message": (
            f"{artisan.get('姓名')} 的{kind}已受理，应核 {required} 小时，"
            f"核定范围 {range_start} 至 {range_end}，当前缺口 {required} 小时"
        ),
        "entry": review,
    }


# ── 3. 凭证抵扣：同一段实际授课只能用于一项复审 ──────────────────

def apply_voucher(review_id: int, voucher_id: int) -> dict[str, Any]:
    """把一张工时凭证的实际授课抵扣到指定复审；被占用或范围不符会被拒绝。"""
    review = _get_review(review_id)
    if review is None:
        return {"ok": False, "message": f"复审 {review_id} 不存在或已归档删除"}
    if _review_is_archived(review):
        return {"ok": False, "message": "复审已归档，不能再抵扣；如需调整请先重新打开旧认定"}

    voucher = _get_voucher(voucher_id)
    if voucher is None:
        return {"ok": False, "message": f"工时凭证 {voucher_id} 不存在"}
    if voucher.get("传承人ID") != review.get("传承人ID"):
        return {"ok": False, "message": "凭证师傅与复审传承人不一致，不能跨人抵扣"}
    if voucher.get("status") == "已撤回" or voucher.get("签到状态") == "已撤回":
        return {"ok": False, "message": f"凭证 {voucher.get('凭证编号')} 的签到已撤回，不能作为有效授课证据"}
    if voucher_id in review.get("已用凭证ID", []):
        return {"ok": False, "message": "该凭证已用于本复审，不能重复抵扣"}

    # 排他性：同一份签到（同一段实际授课）只能用于一项复审。
    occupant = _signin_in_use(voucher["签到编号"], exclude_review_id=review_id)
    if occupant is not None:
        return {
            "ok": False,
            "message": (
                f"签到 {voucher['签到编号']} 的实际授课已被「{occupant['复审类型']}」"
                f"（复审 {occupant['id']}）抵扣，不能在本复审重复使用；"
                f"本复审仍缺 {_review_remaining(review)} 小时"
            ),
        }

    # 核定范围校验：同一堂补课可能同时落在两项复审范围内，但只能被一项采用。
    teaching = _to_date(voucher.get("授课日期"))
    start, end = _to_date(review["核定范围起"]), _to_date(review["核定范围止"])
    if teaching is None or not (start <= teaching <= end):
        return {
            "ok": False,
            "message": (
                f"授课日期 {voucher.get('授课日期')} 不在本复审核定范围"
                f"（{review['核定范围起']} 至 {review['核定范围止']}）内"
            ),
        }

    remaining = _review_remaining(review)
    if remaining <= 0:
        return {"ok": False, "message": "本复审工时已核足，无需再抵扣"}

    usable = _effective_hours(voucher)
    applied = min(usable, remaining)
    review["已抵扣工时"] = round(float(review["已抵扣工时"]) + applied, 2)
    review["缺口工时"] = _review_remaining(review)
    review.setdefault("已用凭证ID", []).append(voucher_id)
    review.setdefault("已用签到编号", []).append(voucher["签到编号"])
    review.setdefault("抵扣明细", []).append({
        "凭证ID": voucher_id,
        "凭证编号": voucher.get("凭证编号"),
        "签到编号": voucher["签到编号"],
        "授课日期": voucher.get("授课日期"),
        "抵扣工时": applied,
    })
    review["status"] = "待补工时" if review["缺口工时"] > 0 else "待归档"
    review["pending"] = True

    voucher.setdefault("用途", []).append({
        "复审ID": review_id,
        "复审类型": review["复审类型"],
        "工时": applied,
    })
    voucher.setdefault("抵扣明细", []).append({
        "复审ID": review_id,
        "复审类型": review["复审类型"],
        "工时": applied,
    })

    note = f"已实际抵扣 {applied} 小时"
    if applied < usable:
        note += f"（本复审只需 {remaining} 小时，凭证剩余 {round(usable - applied, 2)} 小时仍不可挪作其他复审）"
    if review["缺口工时"] > 0:
        note += f"，本复审还缺 {review['缺口工时']} 小时"
    else:
        note += "，本复审工时已核足，可办理归档"
    return {"ok": True, "message": note, "entry": review, "voucher": voucher}


# ── 4. 学徒撤回误签到：只冲减该签到对应的有效授课证据 ────────────

def withdraw_signin(voucher_id: int) -> dict[str, Any]:
    """撤回错误签到：凭证失效，并只冲减它在在办复审中的抵扣。

    已归档复审的历史快照保持不变（当年依据可查回），需重新打开旧认定后
    再据实调整，避免历史结论被静默改写。
    """
    voucher = _get_voucher(voucher_id)
    if voucher is None:
        return {"ok": False, "message": f"工时凭证 {voucher_id} 不存在"}
    if voucher.get("status") == "已撤回":
        return {"ok": False, "message": "该签到已撤回，不能重复撤回"}

    signin_no = voucher.get("签到编号")
    affected_active: list[str] = []
    locked_archived: list[str] = []

    for review in _reviews():
        if signin_no not in review.get("已用签到编号", []):
            continue
        detail = next(
            (d for d in review.get("抵扣明细", []) if d.get("签到编号") == signin_no),
            None,
        )
        credited = float(detail["抵扣工时"]) if detail else 0.0

        if _review_is_archived(review):
            # 归档快照不动，只登记待重新打开后处理。
            review.setdefault("撤回待处理", []).append({
                "凭证ID": voucher_id,
                "签到编号": signin_no,
                "原抵扣工时": credited,
            })
            locked_archived.append(f"{review['复审类型']}（{review['id']}，归档快照保留原依据）")
            continue

        review["已抵扣工时"] = round(float(review["已抵扣工时"]) - credited, 2)
        review["缺口工时"] = _review_remaining(review)
        review["已用凭证ID"] = [x for x in review.get("已用凭证ID", []) if x != voucher_id]
        review["已用签到编号"] = [x for x in review.get("已用签到编号", []) if x != signin_no]
        review["抵扣明细"] = [
            d for d in review.get("抵扣明细", []) if d.get("签到编号") != signin_no
        ]
        review["status"] = "待补工时"
        review["pending"] = True
        review["abnormal"] = True
        affected_active.append(f"{review['复审类型']}（{review['id']}）冲减 {credited} 小时，现缺 {review['缺口工时']} 小时")

    voucher["status"] = "已撤回"
    voucher["签到状态"] = "已撤回"
    voucher["有效工时"] = 0.0
    voucher["pending"] = False
    voucher["abnormal"] = True
    voucher["用途"] = []

    parts = [f"签到 {signin_no} 已撤回，凭证 {voucher.get('凭证编号')} 失效，仅冲减该签到对应的授课证据"]
    parts.extend(f"· {item}" for item in affected_active)
    parts.extend(f"· 已归档 {item}，请重新打开旧认定后核对调整" for item in locked_archived)
    if not affected_active and not locked_archived:
        parts.append("该凭证尚未被任何复审采用，无抵扣需冲减")
    return {"ok": True, "message": "；".join(parts), "entry": voucher}


# ── 5. 复审归档与重新打开（固化/查回工时依据与得分） ─────────────

def archive_review(review_id: int) -> dict[str, Any]:
    """工时核足后归档，固化当时采用的签到、工时依据与评估得分。"""
    review = _get_review(review_id)
    if review is None:
        return {"ok": False, "message": f"复审 {review_id} 不存在"}
    if _review_is_archived(review):
        return {"ok": False, "message": "复审已归档，不能重复归档"}
    if _review_remaining(review) > 0:
        return {"ok": False, "message": f"工时未核足，还缺 {review['缺口工时']} 小时，不能归档"}

    evaluation = None
    if review.get("评估周期ID"):
        evaluation = store.find("evaluation", int(review["评估周期ID"]))
    snapshot = {
        "归档日期": str(date.today()),
        "复审类型": review["复审类型"],
        "师傅姓名": review["师傅姓名"],
        "应核工时": review["应核工时"],
        "已抵扣工时": review["已抵扣工时"],
        "核定范围": [review["核定范围起"], review["核定范围止"]],
        "采用签到": list(review.get("已用签到编号", [])),
        "抵扣明细": [dict(d) for d in review.get("抵扣明细", [])],
        "评估周期": evaluation.get("评估周期") if evaluation else None,
        "评分结果": evaluation.get("评分结果") if evaluation else None,
        "原签字": f"{review['师傅姓名']}-{review['复审类型']}-{str(date.today())}",
    }
    review["归档快照"] = snapshot
    review["status"] = "已归档"
    review["pending"] = False
    review["abnormal"] = False
    return {
        "ok": True,
        "message": (
            f"{review['复审类型']}已归档，固化 {len(snapshot['采用签到'])} 份签到、"
            f"{snapshot['已抵扣工时']} 小时工时依据与评估得分，原签字 {snapshot['原签字']}"
        ),
        "entry": review,
        "snapshot": snapshot,
    }


def reopen_review(review_id: int) -> dict[str, Any]:
    """重新打开已归档的旧认定：保留原快照用于核对，回到在办状态。

    若归档期间有签到撤回被挂起（归档快照不能静默改写），重新打开时据实
    冲减这些已失效的抵扣，重新计算缺口，再回到待补工时状态。
    """
    review = _get_review(review_id)
    if review is None:
        return {"ok": False, "message": f"复审 {review_id} 不存在"}
    if not _review_is_archived(review):
        return {"ok": False, "message": "只有已归档的复审才能重新打开"}

    pending = review.get("撤回待处理", [])
    flushed = []
    for item in pending:
        signin_no = item.get("签到编号")
        credited = float(item.get("原抵扣工时", 0) or 0)
        review["已抵扣工时"] = round(float(review["已抵扣工时"]) - credited, 2)
        review["已用凭证ID"] = [
            x for x in review.get("已用凭证ID", []) if x != item.get("凭证ID")
        ]
        review["已用签到编号"] = [
            x for x in review.get("已用签到编号", []) if x != signin_no
        ]
        review["抵扣明细"] = [
            d for d in review.get("抵扣明细", []) if d.get("签到编号") != signin_no
        ]
        flushed.append(f"签到 {signin_no} 冲减 {credited} 小时")
    review["撤回待处理"] = []
    review["缺口工时"] = _review_remaining(review)
    review["status"] = "待补工时" if review["缺口工时"] > 0 else "待归档"
    review["pending"] = True
    review["abnormal"] = bool(flushed)

    message = (
        f"已重新打开{review['复审类型']}，归档时的工时依据与原签字仍保留在归档快照中，"
        f"当前缺口 {review['缺口工时']} 小时"
    )
    if flushed:
        message += "；并据实处理归档期间的撤回：" + "、".join(flushed)
    return {"ok": True, "message": message, "entry": review}


# ── 6. 传承人档案工时台账：核对哪次用了哪份签到、另一项缺多少 ─────

def artisan_hour_ledger(artisan_id: int) -> dict[str, Any]:
    """汇总传承人档案下的凭证与两项复审，回答“哪次采用了哪份签到、另一项缺多少”。"""
    artisan = store.find("artisan", artisan_id)
    if artisan is None:
        return {"ok": False, "message": f"传承人 {artisan_id} 不存在"}

    vouchers = [dict(v) for v in _vouchers() if v.get("传承人ID") == artisan_id]
    reviews = [dict(r) for r in _reviews() if r.get("传承人ID") == artisan_id]

    review_cards = []
    for review in reviews:
        review_cards.append({
            "复审ID": review["id"],
            "复审类型": review["复审类型"],
            "状态": review["status"],
            "应核工时": review.get("应核工时", 0),
            "已抵扣工时": review.get("已抵扣工时", 0),
            "缺口工时": review.get("缺口工时", 0),
            "核定范围": [review["核定范围起"], review["核定范围止"]],
            "采用签到": list(review.get("已用签到编号", [])),
            "确认回执": review.get("确认回执"),
            "归档快照": review.get("归档快照"),
            "撤回待处理": review.get("撤回待处理", []),
        })

    # 每份签到（凭证）当前被哪一项复审采用，以及另一项是否还缺工时。
    signin_cards = []
    for voucher in vouchers:
        used_by = next(
            (r for r in reviews if voucher.get("签到编号") in r.get("已用签到编号", [])),
            None,
        )
        other_shortfalls = [
            {
                "复审ID": r["id"],
                "复审类型": r["复审类型"],
                "缺口工时": r.get("缺口工时", 0),
            }
            for r in reviews
            if used_by is None or r["id"] != used_by["id"]
        ]
        signin_cards.append({
            "凭证ID": voucher["id"],
            "凭证编号": voucher.get("凭证编号"),
            "签到编号": voucher.get("签到编号"),
            "授课日期": voucher.get("授课日期"),
            "实际工时": voucher.get("实际工时", 0),
            "有效工时": _effective_hours(voucher),
            "签到状态": voucher.get("签到状态"),
            "用于复审": used_by["复审类型"] if used_by else None,
            "用于复审ID": used_by["id"] if used_by else None,
            "其他复审缺口": other_shortfalls,
        })

    return {
        "ok": True,
        "artisan": {"id": artisan_id, "姓名": artisan.get("姓名")},
        "vouchers": signin_cards,
        "reviews": review_cards,
    }
