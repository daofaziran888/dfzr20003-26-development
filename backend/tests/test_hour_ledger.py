"""传习工时核定业务测试。

覆盖题面完整口径：
- 从传承评估周期签发师傅工时认定凭证，挂到传承人档案；
- 同一段实际授课只能抵扣一项复审，周期交叠也不能重复使用；
- 年审补交无回执、冬训并行办理时，台账能看出哪份实际抵扣、另一份缺口；
- 撤回误签到只冲减该签到对应的有效证据；
- 已办完的上一年认定仍可查回工时依据、得分与原签字；
- 归档后重新打开旧认定再核对。
"""
from __future__ import annotations

import pytest

from app.services import hour_ledger
from app.store import store

ARTISAN_ID = 4          # 传承人「甲」
VOUCHER_JAN4 = 1        # 1月4日补课，2 小时
VOUCHER_2025 = 2        # 去年已归档凭证
REVIEW_ANNUAL = 1       # 今年年度认定复审
REVIEW_WINTER = 2       # 冬训续聘复审
REVIEW_LAST_YEAR = 3    # 去年年度认定（已归档）


@pytest.fixture(autouse=True)
def fresh_store():
    """每个用例回到种子初始状态，避免在办/归档状态互相污染。"""
    store.reset()
    yield


class TestVoucherIssuance:
    def test_issue_voucher_from_evaluation_cycle(self):
        result = hour_ledger.issue_voucher(
            artisan_id=ARTISAN_ID, evaluation_id=4, signin_no="SIGN-NEW-1",
            teaching_date="2026-03-01", actual_hours=2.5, course_name="新补课",
        )
        assert result["ok"] is True
        voucher = result["entry"]
        assert voucher["师傅姓名"] == "甲"
        assert voucher["评估周期"] == "2026年度"
        assert voucher["有效工时"] == 2.5
        assert voucher["status"] == "已签发"

    def test_duplicate_signin_cannot_issue_twice(self):
        first = hour_ledger.issue_voucher(
            ARTISAN_ID, 4, "SIGN-DUP", "2026-03-02", 1.0,
        )
        assert first["ok"] is True
        second = hour_ledger.issue_voucher(
            ARTISAN_ID, 4, "SIGN-DUP", "2026-03-02", 1.0,
        )
        assert second["ok"] is False
        assert "不能重复签发" in second["message"]

    def test_issue_requires_real_artisan_and_evaluation(self):
        assert hour_ledger.issue_voucher(999, 4, "S", "2026-03-02", 1.0)["ok"] is False
        assert hour_ledger.issue_voucher(ARTISAN_ID, 999, "S", "2026-03-02", 1.0)["ok"] is False


class TestExclusiveHourDeduction:
    def test_same_teaching_cannot_cover_two_reviews(self):
        # 同一段 1 月 4 日实际授课（2 小时）先抵扣年度认定复审。
        first = hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        assert first["ok"] is True
        assert first["entry"]["已抵扣工时"] == 2.0
        assert first["entry"]["缺口工时"] == 0.0

        # 再拿去抵扣冬训续聘复审必须被拒绝，档案不会多算一倍。
        second = hour_ledger.apply_voucher(REVIEW_WINTER, VOUCHER_JAN4)
        assert second["ok"] is False
        assert "已被" in second["message"] and "不能在本复审重复使用" in second["message"]
        assert "仍缺 2.0 小时" in second["message"]

        winter = store.find("teaching_hour_review", REVIEW_WINTER)
        assert winter["已抵扣工时"] == 0.0
        assert winter["缺口工时"] == 2.0
        assert winter["已用签到编号"] == []

    def test_order_swap_still_blocks_second_usage(self):
        # 先到冬训，再到年审，排他性同样成立。
        assert hour_ledger.apply_voucher(REVIEW_WINTER, VOUCHER_JAN4)["ok"] is True
        blocked = hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        assert blocked["ok"] is False
        annual = store.find("teaching_hour_review", REVIEW_ANNUAL)
        assert annual["缺口工时"] == 2.0

    def test_voucher_out_of_review_range_rejected(self):
        # 凭证3 授课日期 2026-02-15，在冬训范围（截至 03-31）内，但构造一个更早的范围验证拦截。
        narrow = hour_ledger.open_review(
            ARTISAN_ID, "冬训续聘复审", 1.5, "2026-03-01", "2026-03-31", evaluation_id=4,
        )
        result = hour_ledger.apply_voucher(narrow["entry"]["id"], 3)
        assert result["ok"] is False
        assert "不在本复审核定范围" in result["message"]

    def test_cannot_apply_same_voucher_twice_to_one_review(self):
        assert hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)["ok"] is True
        again = hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        assert again["ok"] is False


class TestLedgerVisibility:
    def test_ledger_shows_which_review_used_signin_and_other_gap(self):
        hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        ledger = hour_ledger.artisan_hour_ledger(ARTISAN_ID)
        assert ledger["ok"] is True

        jan4 = next(v for v in ledger["vouchers"] if v["签到编号"] == "SIGN-0104")
        assert jan4["用于复审"] == "年度认定复审"
        # 另一项（冬训）仍缺 2 小时。
        winter_gap = next(
            item for item in jan4["其他复审缺口"] if item["复审类型"] == "冬训续聘复审"
        )
        assert winter_gap["缺口工时"] == 2.0

        review_cards = {r["复审类型"]: r for r in ledger["reviews"]}
        assert review_cards["年度认定复审"]["采用签到"] == ["SIGN-0104"]
        assert review_cards["年度认定复审"]["确认回执"] == "尚无确认回执"
        assert review_cards["冬训续聘复审"]["缺口工时"] == 2.0


class TestSigninWithdrawal:
    def test_withdraw_only_reverses_its_own_evidence(self):
        # 年审采用 1 月 4 日凭证；再签发另一张凭证给冬训。
        hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        extra = hour_ledger.issue_voucher(
            ARTISAN_ID, 4, "SIGN-WINTER", "2026-02-10", 2.0,
        )
        hour_ledger.apply_voucher(REVIEW_WINTER, extra["entry"]["id"])

        result = hour_ledger.withdraw_signin(VOUCHER_JAN4)
        assert result["ok"] is True

        annual = store.find("teaching_hour_review", REVIEW_ANNUAL)
        assert annual["已抵扣工时"] == 0.0
        assert annual["缺口工时"] == 2.0
        assert annual["已用签到编号"] == []

        # 冬训用的是另一张签到，不受影响。
        winter = store.find("teaching_hour_review", REVIEW_WINTER)
        assert winter["已抵扣工时"] == 2.0
        assert winter["缺口工时"] == 0.0

        voucher = store.find("teaching_hour", VOUCHER_JAN4)
        assert voucher["status"] == "已撤回"
        assert voucher["有效工时"] == 0.0

    def test_withdrawn_voucher_cannot_be_reused(self):
        hour_ledger.withdraw_signin(VOUCHER_JAN4)
        result = hour_ledger.apply_voucher(REVIEW_WINTER, VOUCHER_JAN4)
        assert result["ok"] is False
        assert "签到已撤回" in result["message"]

    def test_withdraw_archived_review_keeps_snapshot_but_flags_reopen(self):
        # 凭证2 被去年已归档复审采用；撤回不应篡改归档快照。
        result = hour_ledger.withdraw_signin(VOUCHER_2025)
        assert result["ok"] is True
        last_year = store.find("teaching_hour_review", REVIEW_LAST_YEAR)
        assert last_year["status"] == "已归档"
        assert last_year["归档快照"]["采用签到"] == ["SIGN-2025-11"]
        assert last_year["归档快照"]["原签字"] == "甲-年度认定复审-2026-01-10"
        assert last_year["撤回待处理"][0]["签到编号"] == "SIGN-2025-11"
        assert "归档快照保留原依据" in result["message"]


class TestArchiveAndReopen:
    def test_archived_last_year_review_keeps_hours_score_signature(self):
        last_year = store.find("teaching_hour_review", REVIEW_LAST_YEAR)
        snapshot = last_year["归档快照"]
        assert snapshot["评分结果"] == "91分"
        assert snapshot["评估周期"] == "2025年度"
        assert snapshot["已抵扣工时"] == 3.0
        assert snapshot["采用签到"] == ["SIGN-2025-11"]
        assert snapshot["原签字"].startswith("甲-年度认定复审")

    def test_cannot_archive_when_hours_still_short(self):
        result = hour_ledger.archive_review(REVIEW_ANNUAL)
        assert result["ok"] is False
        assert "工时未核足" in result["message"]

    def test_archive_then_reopen_preserves_snapshot(self):
        hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        archived = hour_ledger.archive_review(REVIEW_ANNUAL)
        assert archived["ok"] is True
        assert archived["snapshot"]["采用签到"] == ["SIGN-0104"]
        assert archived["snapshot"]["评分结果"] == "88分"

        reopened = hour_ledger.reopen_review(REVIEW_ANNUAL)
        assert reopened["ok"] is True
        review = store.find("teaching_hour_review", REVIEW_ANNUAL)
        assert review["status"] == "待归档"   # 工时尚足，只是重新打开
        assert review["归档快照"]["原签字"]  # 历史依据仍在

    def test_reopen_after_withdrawal_recomputes_gap(self):
        hour_ledger.apply_voucher(REVIEW_ANNUAL, VOUCHER_JAN4)
        hour_ledger.archive_review(REVIEW_ANNUAL)
        # 归档后撤回误签到 → 快照保留、标记待处理；再重新打开核对。
        hour_ledger.withdraw_signin(VOUCHER_JAN4)
        reopened = hour_ledger.reopen_review(REVIEW_ANNUAL)
        review = reopened["entry"]
        assert review["缺口工时"] == 2.0
        assert review["status"] == "待补工时"
        assert review["归档快照"]["采用签到"] == ["SIGN-0104"]


class TestReviewLifecycle:
    def test_open_review_validates_kind_and_range(self):
        bad_kind = hour_ledger.open_review(
            ARTISAN_ID, "随机复审", 2.0, "2026-01-01", "2026-03-01",
        )
        assert bad_kind["ok"] is False
        bad_range = hour_ledger.open_review(
            ARTISAN_ID, "冬训续聘复审", 2.0, "2026-03-01", "2026-01-01",
        )
        assert bad_range["ok"] is False

    def test_archive_blocked_after_archived(self):
        assert hour_ledger.archive_review(REVIEW_LAST_YEAR)["ok"] is False


class TestGenericServiceIntegration:
    def test_generic_action_routes_withdrawal_to_ledger(self):
        from app.services import service_for
        service = service_for("teaching_hour")
        entry, message = service.run_action(VOUCHER_JAN4, "撤回签到")
        assert entry is not None
        assert entry["status"] == "已撤回"
        assert "SIGN-0104" in message
        # 通用动作仍可正常签发待核定凭证。
        entry2, _ = service.run_action(3, "签发凭证")
        assert entry2["status"] == "已签发"
