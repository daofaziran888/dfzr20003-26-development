"""传习工时核定领域服务：师傅工时认定凭证的登记、签发与签到撤回。

凭证按“一次实际授课（一份签到）一张凭证”管理；真正的工时抵扣、复审流转
在 app.services.hour_ledger 中完成，本服务只负责凭证自身的状态流转，
其中“撤回签到”必须委托台账逻辑，保证只冲减该签到对应的有效授课证据。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services import hour_ledger


class TeachingHourService(BaseModuleService):
    MODULE = "teaching_hour"
    ENTITY = "工时凭证"
    OPERATION_TERM = "签发凭证"
    LIST_FIELDS = [
        "凭证编号", "师傅姓名", "签到编号", "授课日期", "课程名称",
        "实际工时", "有效工时", "签到状态", "评估周期", "签发日期",
        "负责人", "备注说明",
    ]
    REQUIRED_FIELDS = ["师傅姓名", "签到编号", "授课日期", "实际工时"]
    STATUS_ORDER = ["待核定", "已签发", "已撤回"]
    ACTION_RULES = {"签发凭证": "已签发", "提交核定": "待核定", "撤回签到": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回签到"]

    def run_action(self, entry_id: int, action: str):
        # 撤回误签到不能只改状态：要同步冲减它在各项复审里的工时抵扣。
        if action == "撤回签到":
            result = hour_ledger.withdraw_signin(entry_id)
            entry = self.get_entry(entry_id)
            if not result["ok"]:
                return None, result["message"]
            return entry, result["message"]
        return super().run_action(entry_id, action)
