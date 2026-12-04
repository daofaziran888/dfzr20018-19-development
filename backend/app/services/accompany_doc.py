"""随货溯源文件（盖章联）领域服务。

盖章联随货签发，是车队装车签领和出库核销的凭据。每份盖章联对应一辆车（一个车封），
逐箱写明实际车封号、装箱溯源码（标签）和该箱采信的检测报告（样品）。

业务规则（对应装车交接场景）：
- 签发：引用已确认的发运单与仓储批次，逐箱绑定溯源码与检测报告，报告必须实际覆盖该箱。
- 分车：同批货分两车时各自签发盖章联，每份只覆盖进入本车的箱，箱号不得跨联重复装车。
- 补印（更正）：箱标签浸湿等情况下补印，可更正该箱采信的检测报告；原随车编号保留初次
  签发快照用于对照当时交接，改印后当前版本才是有效签领凭据。
- 签领：只承认报告实际覆盖的箱；司机持纸联重新提交时，已写入车封的箱同时校验原车封与
  实际出库记录。
- 核销：出库发运时核销盖章联，把随货溯源文件验证过的箱、码及关联样品写入车封回执。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 盖章联状态流转
ST_DRAFT = "草稿"          # 已建联未签发
ST_ISSUED = "已签发"       # 盖章联已随货签发（车队可导出随货证明）
ST_SIGNED = "已签领"       # 司机凭纸联清点签领
ST_WRITTEN_OFF = "已核销"  # 出库发运核销，车封回执已生成
ST_REVOKED = "已撤回"

# 箱条目状态
BOX_PENDING = "待装车"
BOX_LOADED = "已装车"
BOX_REJECTED = "不予核验"


class AccompanyDocService(BaseModuleService):
    MODULE = "accompany_doc"
    ENTITY = "随货溯源文件"
    OPERATION_TERM = "签发盖章联"
    LIST_FIELDS = [
        "随车编号", "联别", "关联发运单", "指定车辆", "车封编号",
        "签发日期", "当前版本", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["随车编号", "关联发运单", "指定车辆", "车封编号", "签发日期"]
    STATUS_ORDER = [ST_DRAFT, ST_ISSUED, ST_SIGNED, ST_WRITTEN_OFF, ST_REVOKED]
    # 通用动作仅保留撤回；签发/补印/签领/核销走专用动作接口以承载箱级校验
    ACTION_RULES = {"撤回记录": ST_REVOKED}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _boxes(entry: dict[str, Any]) -> list[dict[str, Any]]:
        return entry.get("装箱清单") or []

    def _find_shipment(self, shipment_no: str) -> dict[str, Any] | None:
        return store.find_by_field("shipment", "登记编号", shipment_no)

    def _find_trace(self, code: str) -> dict[str, Any] | None:
        return store.find_by_field("trace_code", "溯源码号", code)

    def _find_quality(self, report_no: str) -> dict[str, Any] | None:
        return store.find_by_field("quality_test", "登记编号", report_no)

    def _box_covered_by_report(self, trace_row: dict[str, Any], report_no: str) -> bool:
        """检测报告是否实际覆盖该箱。

        溯源码在生成时即绑定仓储批次与检测报告。报告实际覆盖的判定：
        - 报告已确认；且
        - 就是标签绑定的报告；或与标签绑定报告同属一个采收批次的复检报告
          （补印更正采信复检报告时，复检报告仍实际覆盖同一批货的箱）。
        """
        if not report_no:
            return False
        report = self._find_quality(report_no)
        if report is None or report.get("status") != "已确认":
            return False
        bound_no = trace_row.get("关联检测报告")
        if str(report.get("登记编号")) == str(bound_no):
            return True
        bound = self._find_quality(bound_no) if bound_no else None
        if bound and report.get("关联采收批次") and bound.get("关联采收批次"):
            return str(report.get("关联采收批次")) == str(bound.get("关联采收批次"))
        return False

    # ------------------------------------------------------------------ 登记
    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        shipment_no = values.get("关联发运单")
        shipment = self._find_shipment(shipment_no) if shipment_no else None
        if shipment_no:
            if shipment is None:
                errors.append(f"发运单 {shipment_no} 不存在")
            elif shipment.get("status") != "已确认":
                errors.append(
                    f"发运单 {shipment_no} 状态为 {shipment.get('status')}，需先确认发运")
        # 同一车封只允许一份有效（未撤回/未核销）盖章联
        seal = values.get("车封编号")
        if seal:
            for row in store.rows(self.MODULE):
                if (str(row.get("车封编号")) == str(seal)
                        and row.get("status") != ST_REVOKED
                        and row.get("随车编号") != values.get("随车编号")):
                    errors.append(f"车封 {seal} 已由盖章联 {row.get('随车编号')} 占用")
        # 随车编号唯一
        doc_no = values.get("随车编号")
        if doc_no and store.find_by_field(self.MODULE, "随车编号", doc_no):
            errors.append(f"随车编号 {doc_no} 已存在")
        return errors

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f) or "").strip()]
        if missing:
            return None, missing
        biz_errors = self._validate_entry(values)
        if biz_errors:
            return None, biz_errors
        # 与通用骨架保持一致：跨模块引用存在性 + 上游状态级联校验
        ref_errors = store.validate_cross_ref(self.MODULE, values)
        if ref_errors:
            return None, [f"跨模块引用校验失败: {'; '.join(ref_errors)}"]
        from app.chain import validate_cascade
        cascade_errors = validate_cascade(self.MODULE, values)
        if cascade_errors:
            return None, [f"上游依赖校验失败: {'; '.join(cascade_errors)}"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(r.get("id", 0)) for r in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        for field, target in store.get_cross_ref_targets(self.MODULE).items():
            if field not in entry and field in values:
                entry[field] = values.get(field)
        entry["关联仓储批次"] = values.get("关联仓储批次")
        entry["当前版本"] = values.get("当前版本") or "V1"
        entry["联别"] = values.get("联别") or "正联"
        entry["装箱清单"] = []
        entry["版本历史"] = []
        entry["车封回执"] = None
        entry["status"] = ST_DRAFT
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    # ------------------------------------------------------------------ 签发
    def issue(self, entry_id: int, boxes: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry["status"] != ST_DRAFT:
                return None, f"盖章联当前为{entry['status']}，仅草稿状态可签发"
            normalized, error = self._normalize_boxes(entry, boxes)
            if error:
                return None, error
            # 初次签发：固化快照，版本 V1
            entry["装箱清单"] = normalized
            entry["版本历史"] = [{
                "版本": entry.get("当前版本", "V1"),
                "类型": "初次签发",
                "日期": date.today().isoformat(),
                "快照": [dict(b) for b in normalized],
                "说明": "盖章联初次签发，固化车封、标签与样品",
            }]
            entry["status"] = ST_ISSUED
            entry["pending"] = True
            return entry, f"盖章联 {entry['随车编号']} 已签发，覆盖 {len(normalized)} 箱"

    def _normalize_boxes(
        self, entry: dict[str, Any], boxes: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], str | None]:
        if not boxes:
            return [], "装箱清单为空，无法签发：至少需要一箱"
        result: list[dict[str, Any]] = []
        seal = str(entry.get("车封编号"))
        for raw in boxes:
            box_no = str(raw.get("箱号") or "").strip()
            code = str(raw.get("溯源码号") or "").strip()
            report_no = str(raw.get("检测报告编号") or "").strip()
            if not box_no or not code or not report_no:
                return [], f"箱条目缺少箱号/溯源码号/检测报告编号：{raw}"
            if box_no in {b["箱号"] for b in result}:
                return [], f"本联箱号 {box_no} 重复"
            trace = self._find_trace(code)
            if trace is None:
                return [], f"箱 {box_no} 的溯源码 {code} 不存在"
            if trace.get("status") != "已确认":
                return [], f"箱 {box_no} 的溯源码 {code} 状态为 {trace.get('status')}，标签未生效"
            # 报告实际覆盖该箱
            if not self._box_covered_by_report(trace, report_no):
                return [], (
                    f"箱 {box_no} 采信的检测报告 {report_no} 未实际覆盖该箱"
                    f"（标签 {code} 归属报告 {trace.get('关联检测报告')}）")
            # 同批分两车：同一物理箱只能进入一个车封（溯源码为批次级，多箱可共用码号，
            # 故互斥以全局箱号为准，每份盖章联只覆盖进入本车的箱）
            for other in store.rows(self.MODULE):
                if other["id"] == entry["id"] or other.get("status") == ST_REVOKED:
                    continue
                for ob in self._boxes(other):
                    if str(ob.get("箱号")) == box_no and str(ob.get("车封编号")) != seal:
                        return [], (
                            f"箱 {box_no} 已装入车封 {ob.get('车封编号')}"
                            f"（盖章联 {other.get('随车编号')}），不得重复进入本车 {seal}")
            result.append({
                "箱号": box_no,
                "车封编号": seal,  # 逐箱写实际车封
                "溯源码号": code,
                "检测报告编号": report_no,
                "关联仓储批次": trace.get("关联仓储批次"),
                "箱状态": BOX_PENDING,
                "备注": raw.get("备注") or "",
            })
        return result, None

    # ------------------------------------------------------------------ 补印
    def reprint(
        self, entry_id: int, box_no: str, new_report_no: str, reason: str
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry["status"] not in (ST_ISSUED, ST_SIGNED):
                return None, f"盖章联当前为{entry['status']}，已签发/签领联才可补印"
            box = next((b for b in self._boxes(entry) if str(b.get("箱号")) == str(box_no)), None)
            if box is None:
                return None, f"本联不存在箱号 {box_no}"
            trace = self._find_trace(box["溯源码号"])
            if trace is None:
                return None, f"箱 {box_no} 标签 {box['溯源码号']} 已不存在"
            new_report_no = str(new_report_no or "").strip()
            if not self._box_covered_by_report(trace, new_report_no):
                return None, (
                    f"更正报告 {new_report_no} 未实际覆盖箱 {box_no}"
                    f"（标签归属报告 {trace.get('关联检测报告')}），不得借补印采信无关报告")
            old_report = box["检测报告编号"]
            if old_report == new_report_no:
                return None, f"箱 {box_no} 当前已采信 {new_report_no}，无需更正"
            # 旧联保留：把更正前快照写入版本历史，原随车编号仍可取回初次签发快照
            prev_version = entry.get("当前版本", "V1")
            new_version = self._bump_version(prev_version)
            entry["版本历史"].append({
                "版本": new_version,
                "类型": "补印更正",
                "日期": date.today().isoformat(),
                "箱号": box_no,
                "原检测报告编号": old_report,
                "新检测报告编号": new_report_no,
                "快照": [dict(b) for b in self._boxes(entry)],
                "说明": reason or f"箱 {box_no} 标签补印，更正采信检测报告",
            })
            box["检测报告编号"] = new_report_no
            box["补印说明"] = reason or "标签浸湿补印，更正检测报告"
            entry["当前版本"] = new_version
            # 补印后须重新签领才生效核销
            if entry["status"] == ST_SIGNED:
                entry["status"] = ST_ISSUED
            return entry, (
                f"箱 {box_no} 已补印：检测报告 {old_report} → {new_report_no}，"
                f"盖章联升级至 {new_version}，旧版快照保留可对照交接")

    @staticmethod
    def _bump_version(version: str) -> str:
        if version and version.startswith("V") and version[1:].isdigit():
            return f"V{int(version[1:]) + 1}"
        return "V2"

    # ------------------------------------------------------------------ 签领
    def sign_off(
        self, entry_id: int, presented_boxes: list[dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry["status"] != ST_ISSUED:
                return None, f"盖章联当前为{entry['status']}，仅已签发联可签领"
            seal = str(entry.get("车封编号"))
            current = {str(b["箱号"]): b for b in self._boxes(entry)}
            if not presented_boxes:
                return None, "司机纸联未提交任何箱，无法签领"

            accepted: list[str] = []
            rejected: list[dict[str, str]] = []
            for raw in presented_boxes:
                box_no = str(raw.get("箱号") or "").strip()
                paper_seal = str(raw.get("车封编号") or "").strip()
                paper_code = str(raw.get("溯源码号") or "").strip()
                paper_report = str(raw.get("检测报告编号") or "").strip()
                box = current.get(box_no)
                if box is None:
                    rejected.append({"箱号": box_no, "原因": "本车盖章联不包含该箱"})
                    continue
                # 已写入车封的箱：同时校验原车封与实际出库（标签/报告现状）
                if paper_seal and paper_seal != seal:
                    rejected.append({"箱号": box_no, "原因": f"纸联车封 {paper_seal} 与本车封 {seal} 不符"})
                    continue
                if paper_code and paper_code != str(box["溯源码号"]):
                    rejected.append({"箱号": box_no, "原因": "纸联标签与装箱标签（溯源码）不符"})
                    continue
                trace = self._find_trace(box["溯源码号"])
                if trace is None or trace.get("status") != "已确认":
                    rejected.append({"箱号": box_no, "原因": "装箱标签未生效或不存在"})
                    continue
                # 只承认报告实际覆盖的箱（补印后以当前版本采信报告为准）
                if paper_report and paper_report != str(box["检测报告编号"]):
                    rejected.append({
                        "箱号": box_no,
                        "原因": f"纸联报告 {paper_report} 不是当前版本（{box['检测报告编号']}），旧联仅可对照不可签领",
                    })
                    continue
                if not self._box_covered_by_report(trace, box["检测报告编号"]):
                    box["箱状态"] = BOX_REJECTED
                    rejected.append({"箱号": box_no, "原因": "检测报告未实际覆盖该箱，不予核验"})
                    continue
                box["箱状态"] = BOX_LOADED
                accepted.append(box_no)

            if not accepted:
                return None, "签领失败：没有任何箱通过核验，" + "；".join(
                    f"{r['箱号']}({r['原因']})" for r in rejected)
            entry["status"] = ST_SIGNED
            entry["pending"] = True
            entry["签领记录"] = {
                "日期": date.today().isoformat(),
                "车封编号": seal,
                "通过箱号": accepted,
                "拒收": rejected,
            }
            msg = f"车封 {seal} 签领 {len(accepted)} 箱"
            if rejected:
                msg += f"，拒收 {len(rejected)} 箱"
            return entry, msg

    # ------------------------------------------------------------------ 核销
    def write_off(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry["status"] != ST_SIGNED:
                return None, f"盖章联当前为{entry['status']}，需先签领才能出库核销"
            verified = [b for b in self._boxes(entry) if b.get("箱状态") == BOX_LOADED]
            if not verified:
                return None, "没有已签领通过的箱，无法生成车封回执"
            # 车封回执：写入验证过的箱、码及关联样品（检测报告）
            receipt = {
                "车封编号": entry["车封编号"],
                "随车编号": entry["随车编号"],
                "关联发运单": entry["关联发运单"],
                "核销日期": date.today().isoformat(),
                "当前版本": entry.get("当前版本"),
                "核销箱数": len(verified),
                "明细": [
                    {
                        "箱号": b["箱号"],
                        "车封编号": b["车封编号"],
                        "溯源码号": b["溯源码号"],
                        "检测报告编号": b["检测报告编号"],
                        "关联仓储批次": b.get("关联仓储批次"),
                    }
                    for b in verified
                ],
            }
            entry["车封回执"] = receipt
            entry["status"] = ST_WRITTEN_OFF
            entry["pending"] = False
            return entry, (
                f"盖章联 {entry['随车编号']} 已核销，车封 {entry['车封编号']} 回执"
                f"写入 {len(verified)} 箱的码与样品")

    # ------------------------------------------------------------------ 查询
    def verify_box(self, doc_no: str, box_no: str) -> dict[str, Any]:
        """旧联在手而新标已贴：判断原联是否还能核验本箱，还是需取盖章续联。"""
        entry = store.find_by_field(self.MODULE, "随车编号", doc_no)
        if entry is None:
            return {"ok": False, "message": f"随车编号 {doc_no} 不存在"}
        box = next((b for b in self._boxes(entry) if str(b.get("箱号")) == str(box_no)), None)
        if box is None:
            return {"ok": False, "随车编号": doc_no, "箱号": box_no,
                    "message": "该盖章联不含此箱，需到库位重新取盖章续联"}
        history = entry.get("版本历史") or []
        reprints = [h for h in history if h.get("类型") == "补印更正" and h.get("箱号") == str(box_no)]
        trace = self._find_trace(box["溯源码号"])
        report_ok = bool(trace) and self._box_covered_by_report(trace, box["检测报告编号"])
        current_version = entry.get("当前版本")
        if reprints:
            latest = reprints[-1]
            return {
                "ok": True,
                "随车编号": doc_no,
                "箱号": box_no,
                "可否凭原联核验": False,
                "结论": "本箱已补印更正，原联只能对照初次交接，需凭当前盖章续联签领",
                "当前版本": current_version,
                "原检测报告编号": latest.get("原检测报告编号"),
                "当前检测报告编号": box["检测报告编号"],
                "报告实际覆盖": report_ok,
                "联状态": entry["status"],
            }
        return {
            "ok": True,
            "随车编号": doc_no,
            "箱号": box_no,
            "可否凭原联核验": report_ok and entry["status"] != ST_REVOKED,
            "结论": "本箱未补印，原联仍可核验本箱" if report_ok
                    else "报告未实际覆盖本箱，需到库位重新取盖章续联",
            "当前版本": current_version,
            "当前检测报告编号": box["检测报告编号"],
            "报告实际覆盖": report_ok,
            "联状态": entry["status"],
        }

    def initial_snapshot(self, doc_no: str) -> dict[str, Any]:
        """以原随车编号取回盖章联初次签发时的样品与标签快照。"""
        entry = store.find_by_field(self.MODULE, "随车编号", doc_no)
        if entry is None:
            return {"ok": False, "message": f"随车编号 {doc_no} 不存在"}
        history = entry.get("版本历史") or []
        first = next((h for h in history if h.get("类型") == "初次签发"), None)
        return {
            "ok": True,
            "随车编号": doc_no,
            "当前版本": entry.get("当前版本"),
            "联状态": entry["status"],
            "初次签发": first,
            "版本历史": history,
            "当前装箱清单": self._boxes(entry),
        }
