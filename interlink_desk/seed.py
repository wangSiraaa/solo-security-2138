"""联机场景的确定性纸面重演（全部机号、部件、单据均为虚构）。

在离线整改台台账之上追加联机专用机器与纸面规则，然后按题目跑完三段：

* 甲（DEMO-JIA）：双机旧桥合跑过、两实例未变、没有可分开比对的单机说明。
* 乙（DEMO-YI）：刚换接收终端、同对从未合跑、本班唯一合跑时段被占；
  发送端有蓝/黄两类材料，备用接收端本次只预备收蓝。
* 丙（DEMO-COMBO）：合跑证据与单机说明都齐的新组合，陌生编号练习块走正常
  入口实送；随后只让一台机的老进程回到清点中，验证原凭据失效；还原清点后
  再撤跨台许可，验证凭据恢复有效但仍送不出。

运行：``python3 -m interlink_desk.seed``
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from remediation_desk.desk import Desk
from remediation_desk.models import DEFAULT_DATA
from remediation_desk.seed import build_seed

from .models import (
    Capability,
    Direction,
    ExerciseBlock,
    FrameFormat,
    InteropMapping,
    Taxonomy,
    ensure_interlink_collections,
    instance_fingerprint,
)
from .operations import DemoSheet, OperationsDesk
from .registry import InterlinkRegistry

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "data" / "interlink.json"

SHIFT = "SHIFT-0-TONIGHT"
JOINT_SLOT = "SLOT-JOINT-TONIGHT"


# ---------------------------------------------------------------------------
# 虚构部件与机器
# ---------------------------------------------------------------------------


def _comp(
    uid: str,
    part_no: str,
    version: str,
    taxonomy: str,
    frames: list[str],
    *,
    enabled: bool = True,
    processes: list[tuple[int, str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "uid": uid,
        "part_no": part_no,
        "name": "fictional interlink practice module",
        "installed_version": version,
        "function": "PRACTICE_TRANSFER",
        "calls_part": True,
        "function_enabled": enabled,
        "taxonomy": taxonomy,
        "frame_formats": frames,
        "processes": [
            {"pid": pid, "running_version": ver, "state": state}
            for pid, ver, state in (processes or [])
        ],
    }


def build_scenario(path: str | Path | None = DEFAULT_PATH) -> Desk:
    """先重演离线整改台，再追加联机六台机器与纸面规则（送达前的基线）。"""
    if path is None:
        desk = Desk(data=copy.deepcopy(DEFAULT_DATA))
    else:
        # 以离线整改台账为底，历史结单仍可由原入口回查。
        desk = build_seed(path)
    desk.data["current_shift"] = SHIFT
    ensure_interlink_collections(desk.data)

    # ---------------- 甲：旧分类 LEGACY_V1 的一对旧桥 ----------------
    desk.register_machine("LINK-JIA-A", label="甲班发送终端（旧桥）", desk="DESK-JIA-LINK")
    desk.register_machine("LINK-JIA-B", label="甲班接收终端（旧桥）", desk="DESK-JIA-LINK")
    desk.submit_inventory(
        "LINK-JIA-A",
        [
            _comp(
                "JIA-link-send",
                "IL-SEND-100",
                "1.4.0-fictional",
                Taxonomy.LEGACY_V1.value,
                [FrameFormat.V1_FRAME.value],
                processes=[(7101, "1.4.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-JIA-LINK-A",
        captured_at=SHIFT,
        reporter="interlink-count",
    )
    desk.submit_inventory(
        "LINK-JIA-B",
        [
            _comp(
                "JIA-link-recv",
                "IL-RECV-100",
                "1.4.0-fictional",
                Taxonomy.LEGACY_V1.value,
                [FrameFormat.V1_FRAME.value],
                processes=[(7102, "1.4.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-JIA-LINK-B",
        captured_at=SHIFT,
        reporter="interlink-count",
    )

    # ---------------- 乙：新分类 CURRENT_V2，接收端刚换成备用机 ----------------
    desk.register_machine("LINK-YI-SEND", label="乙班发送终端", desk="DESK-YI-LINK")
    desk.register_machine("LINK-YI-RECV-OLD", label="乙班原接收终端（已换下）", desk="DESK-YI-LINK")
    desk.register_machine("LINK-YI-RECV-BAK", label="乙班备用接收终端（本次只收蓝）", desk="DESK-YI-LINK")
    desk.submit_inventory(
        "LINK-YI-SEND",
        [
            _comp(
                "YI-send",
                "IL-SEND-200",
                "2.1.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(8101, "2.1.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-YI-SEND",
        captured_at=SHIFT,
        reporter="interlink-count",
    )
    desk.submit_inventory(
        "LINK-YI-RECV-OLD",
        [
            _comp(
                "YI-recv-old",
                "IL-RECV-200",
                "2.0.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(8102, "2.0.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-YI-RECV-OLD",
        captured_at="SHIFT-YESTERDAY",
        reporter="interlink-count",
    )
    desk.submit_inventory(
        "LINK-YI-RECV-BAK",
        [
            _comp(
                "YI-recv-bak",
                "IL-RECV-210",
                "2.2.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(8202, "2.2.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-YI-RECV-BAK",
        captured_at=SHIFT,
        reporter="interlink-count",
    )

    # ---------------- 丙：证据齐全的新组合 ----------------
    desk.register_machine("LINK-COMBO-S", label="新组合发送机", desk="DESK-COMBO")
    desk.register_machine("LINK-COMBO-R", label="新组合接收机", desk="DESK-COMBO")
    desk.submit_inventory(
        "LINK-COMBO-S",
        [
            _comp(
                "COMBO-send",
                "IL-SEND-200",
                "2.1.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(9101, "2.1.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-COMBO-S",
        captured_at=SHIFT,
        reporter="interlink-count",
    )
    desk.submit_inventory(
        "LINK-COMBO-R",
        [
            _comp(
                "COMBO-recv",
                "IL-RECV-210",
                "2.2.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(9102, "2.2.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-COMBO-R",
        captured_at=SHIFT,
        reporter="interlink-count",
    )

    registry = InterlinkRegistry(desk.data)
    ops = OperationsDesk(desk.data)

    # ---------------- 纸面互操作规则 ----------------
    # 蓝类：新旧分类之间没有映射行 -> 旧分类练习块打不开新分类共同归档。
    registry.add_rule(
        InteropMapping(
            sender_taxonomy=Taxonomy.CURRENT_V2.value,
            sender_category="BLUE",
            receiver_taxonomy=Taxonomy.CURRENT_V2.value,
            receiver_category="BLUE",
            accepted_frame_formats=[FrameFormat.V2_FRAME.value],
            required_channel="SECURED_RELAY",
            required_preconditions=["V2_GRAMMAR_CHECKED"],
            note="蓝类须走安全中继并通过 V2 语法核对",
        )
    )
    registry.add_rule(
        InteropMapping(
            sender_taxonomy=Taxonomy.CURRENT_V2.value,
            sender_category="YELLOW",
            receiver_taxonomy=Taxonomy.CURRENT_V2.value,
            receiver_category="YELLOW",
            accepted_frame_formats=[FrameFormat.V2_FRAME.value],
            required_channel=None,
            note="黄类可走普通中继",
        )
    )
    registry.add_rule(
        InteropMapping(
            sender_taxonomy=Taxonomy.LEGACY_V1.value,
            sender_category="OLD_CLASS",
            receiver_taxonomy=Taxonomy.LEGACY_V1.value,
            receiver_category="OLD_CLASS",
            accepted_frame_formats=[FrameFormat.V1_FRAME.value],
            note="旧桥旧类只在同为 V1 的一对机器间有效",
        )
    )

    # ---------------- 事先核对过的单机公开说明（均对应当前实机） ----------------
    # 甲的发送机带一份旧分类 V1 说明：旧桥凭据仍以合跑证据为唯一背书，
    # 但这份说明让“旧分类发给只认新分类的接收端”能在说明路径上被明确驳回，
    # 而不是与“毫无证据、只能等待”的情形混在一起。
    registry.add_standalone_description(
        "LINK-JIA-A",
        "1.4.0-fictional",
        [
            Capability(
                Direction.SEND.value,
                "OLD_CLASS",
                Taxonomy.LEGACY_V1.value,
                [FrameFormat.V1_FRAME.value],
            ),
        ],
        description_id="DSC-JIA-A-LEGACY",
        note="旧分类说明；甲对没有可分开比对的接收侧说明，旧桥仍靠合跑证据",
    )
    registry.add_standalone_description(
        "LINK-YI-SEND",
        "2.1.0-fictional",
        [
            Capability(
                Direction.SEND.value,
                "BLUE",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                required_channel="SECURED_RELAY",
                preconditions=["V2_GRAMMAR_CHECKED"],
            ),
            Capability(
                Direction.SEND.value,
                "YELLOW",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
            ),
        ],
        description_id="DSC-YI-SEND",
        note="发送端具备蓝类和黄类训练材料",
    )
    registry.add_standalone_description(
        "LINK-YI-RECV-BAK",
        "2.2.0-fictional",
        [
            Capability(
                Direction.RECEIVE.value,
                "BLUE",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                required_channel="SECURED_RELAY",
                preconditions=["V2_GRAMMAR_CHECKED"],
            ),
        ],
        description_id="DSC-YI-RECV-BAK",
        note="备用接收端本次只预备接收蓝类",
    )
    registry.add_standalone_description(
        "LINK-COMBO-S",
        "2.1.0-fictional",
        [
            Capability(
                Direction.SEND.value,
                "BLUE",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                required_channel="SECURED_RELAY",
                preconditions=["V2_GRAMMAR_CHECKED"],
            ),
        ],
        description_id="DSC-COMBO-S",
    )
    registry.add_standalone_description(
        "LINK-COMBO-R",
        "2.2.0-fictional",
        [
            Capability(
                Direction.RECEIVE.value,
                "BLUE",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                required_channel="SECURED_RELAY",
                preconditions=["V2_GRAMMAR_CHECKED"],
            ),
        ],
        description_id="DSC-COMBO-R",
    )

    # ---------------- 实际合跑证据（旧桥 + 新组合） ----------------
    registry.add_joint_run_evidence(
        ("LINK-JIA-A", "LINK-JIA-B"),
        batch_id="BATCH-JIA-LEGACY",
        exercised_categories=[
            {
                "category": "OLD_CLASS",
                "sender_taxonomy": Taxonomy.LEGACY_V1.value,
                "receiver_category": "OLD_CLASS",
                "receiver_taxonomy": Taxonomy.LEGACY_V1.value,
                "frame_formats": [FrameFormat.V1_FRAME.value],
                "required_channel": None,
            }
        ],
        evidence_id="JR-JIA-LEGACY",
        at_shift="SHIFT-YESTERDAY",
        note="本批次合跑完成；没有可分开比对的单机说明",
    )
    registry.add_joint_run_evidence(
        ("LINK-COMBO-S", "LINK-COMBO-R"),
        batch_id="BATCH-COMBO-1",
        exercised_categories=[
            {
                "category": "BLUE",
                "sender_taxonomy": Taxonomy.CURRENT_V2.value,
                "receiver_category": "BLUE",
                "receiver_taxonomy": Taxonomy.CURRENT_V2.value,
                "frame_formats": [FrameFormat.V2_FRAME.value],
                "required_channel": "SECURED_RELAY",
            }
        ],
        evidence_id="JR-COMBO-1",
        at_shift="SHIFT-YESTERDAY",
        note="新组合也实际一起试过",
    )

    # ---------------- 本班唯一合跑时段已被别组占用 ----------------
    registry.book_joint_slot(
        SHIFT,
        JOINT_SLOT,
        ("LINK-OTHER-X", "LINK-OTHER-Y"),
        holder="OTHER-GROUP",
    )

    # ---------------- 两张同拍演示单（各有独立传输位置） ----------------
    ops.approve_demo(
        DemoSheet(
            "DEMO-JIA",
            SHIFT,
            ("LINK-JIA-A", "LINK-JIA-B"),
            ["OLD_CLASS"],
            "RELAY-POS-JIA",
        )
    )
    ops.approve_demo(
        DemoSheet(
            "DEMO-YI",
            SHIFT,
            ("LINK-YI-SEND", "LINK-YI-RECV-BAK"),
            ["BLUE"],  # 场务只批准乙发蓝；黄不批
            "SEC-POS-YI",
        )
    )
    ops.approve_demo(
        DemoSheet(
            "DEMO-COMBO",
            SHIFT,
            ("LINK-COMBO-S", "LINK-COMBO-R"),
            ["BLUE"],
            "SEC-POS-COMBO",
        )
    )

    for machine in (
        "LINK-JIA-A",
        "LINK-JIA-B",
        "LINK-YI-SEND",
        "LINK-YI-RECV-BAK",
        "LINK-COMBO-S",
        "LINK-COMBO-R",
    ):
        ops.set_connected(machine, True)

    desk.save()
    return desk


# ---------------------------------------------------------------------------
# 场景执行与断言
# ---------------------------------------------------------------------------


def _blue_block(block_no: str) -> ExerciseBlock:
    return ExerciseBlock(
        block_no,
        "BLUE",
        Taxonomy.CURRENT_V2.value,
        FrameFormat.V2_FRAME.value,
        payload="fictional blue practice payload",
    )


def run_demo(path: str | Path | None = DEFAULT_PATH) -> dict[str, Any]:
    desk = build_scenario(path)
    data = desk.data
    registry = InterlinkRegistry(data)
    ops = OperationsDesk(data)
    narration: list[str] = []

    def log(line: str) -> None:
        narration.append(line)

    # ===== 登记处为三对机器签发凭据 =====
    crd_jia = registry.register_pair(("LINK-JIA-A", "LINK-JIA-B"), credential_id="CRD-JIA")
    crd_yi = registry.register_pair(
        ("LINK-YI-SEND", "LINK-YI-RECV-BAK"), credential_id="CRD-YI"
    )
    crd_combo = registry.register_pair(
        ("LINK-COMBO-S", "LINK-COMBO-R"), credential_id="CRD-COMBO"
    )
    assert crd_jia["status"] == "GRANTED"
    assert crd_jia["scopes"][0]["bases"] == ["JOINT_RUN"]
    assert crd_yi["status"] == "GRANTED"
    assert {s["category"] for s in crd_yi["scopes"]} == {"BLUE"}
    assert {r["category"] for r in crd_yi["rejected"]} == {"YELLOW"}
    assert crd_combo["status"] == "GRANTED"
    assert sorted(crd_combo["scopes"][0]["bases"]) == ["JOINT_RUN", "STANDALONE_SPEC"]

    # 乙想走旧桥补合跑：唯一时段被占，登记处只能让该路径等待。
    slot_blocked = not registry.slot_available(JOINT_SLOT)
    assert slot_blocked
    try:
        registry.book_joint_slot(
            SHIFT, JOINT_SLOT, ("LINK-YI-SEND", "LINK-YI-RECV-BAK"), holder="DESK-YI-LINK"
        )
        raise AssertionError("占用时段不应能重复预订")
    except ValueError:
        pass

    # 旧分类发送端遇上只认新分类的接收端：无映射，凭据被驳回。
    desk.register_machine("LINK-V2-ONLY", label="只认新分类的接收端", desk="DESK-PROBE")
    desk.submit_inventory(
        "LINK-V2-ONLY",
        [
            _comp(
                "v2-only",
                "IL-RECV-210",
                "2.2.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(8301, "2.2.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-V2-ONLY",
        captured_at=SHIFT,
        reporter="interlink-count",
    )
    registry.add_standalone_description(
        "LINK-V2-ONLY",
        "2.2.0-fictional",
        [
            Capability(
                Direction.RECEIVE.value,
                "BLUE",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                required_channel="SECURED_RELAY",
                preconditions=["V2_GRAMMAR_CHECKED"],
            )
        ],
        description_id="DSC-V2-ONLY",
    )
    crd_probe = registry.register_pair(("LINK-JIA-A", "LINK-V2-ONLY"), credential_id="CRD-PROBE")
    assert crd_probe["status"] == "DENIED"

    log("== 登记处凭据 ==")
    for crd in (crd_jia, crd_yi, crd_combo, crd_probe):
        granted = ",".join(s["category"] for s in crd["scopes"]) or "（无可发范围）"
        log(
            f"- {crd['id']} {crd['pair'][0]} -> {crd['pair'][1]}：{crd['status']}，"
            f"可发类别=[{granted}]"
        )
        for p in crd["pending"]:
            log(f"    等待：{p['category']} —— {p['reason']}")
        for r in crd["rejected"]:
            log(f"    驳回：{r['category']} —— {r['reason']}")

    # ===== 甲：旧桥旧类实送 =====
    jia_block = ExerciseBlock(
        "BLK-JIA-OLD-1",
        "OLD_CLASS",
        Taxonomy.LEGACY_V1.value,
        FrameFormat.V1_FRAME.value,
        payload="legacy practice block",
    )
    ops.grant_cross_station_permission(jia_block.block_no, "DEMO-JIA")
    jia_receipt = ops.deliver(
        ("LINK-JIA-A", "LINK-JIA-B"), jia_block, demo_id="DEMO-JIA", shift=SHIFT
    )
    assert jia_receipt["state"] == "FULFILLED"

    # ===== 乙：蓝送达、黄未兑现（凭据无范围且演示未批准） =====
    yi_blue = _blue_block("BLK-YI-BLUE-1")
    ops.grant_cross_station_permission(yi_blue.block_no, "DEMO-YI")
    yi_blue_receipt = ops.deliver(
        ("LINK-YI-SEND", "LINK-YI-RECV-BAK"), yi_blue, demo_id="DEMO-YI", shift=SHIFT
    )
    assert yi_blue_receipt["state"] == "FULFILLED"

    yi_yellow = ExerciseBlock(
        "BLK-YI-YELLOW-1",
        "YELLOW",
        Taxonomy.CURRENT_V2.value,
        FrameFormat.V2_FRAME.value,
        payload="yellow practice block",
    )
    ops.grant_cross_station_permission(yi_yellow.block_no, "DEMO-YI")
    yi_yellow_reject = ops.deliver(
        ("LINK-YI-SEND", "LINK-YI-RECV-BAK"), yi_yellow, demo_id="DEMO-YI", shift=SHIFT
    )
    assert yi_yellow_reject["state"] == "UNFULFILLED"
    assert yi_yellow_reject["reason"] == "OUT_OF_SCOPE"

    # ===== 丙：陌生编号走正常入口，蓝类实送 =====
    combo_block = _blue_block("BLK-UNKNOWN-7741")
    ops.grant_cross_station_permission(combo_block.block_no, "DEMO-COMBO")
    combo_receipt = ops.deliver(
        ("LINK-COMBO-S", "LINK-COMBO-R"), combo_block, demo_id="DEMO-COMBO", shift=SHIFT
    )
    assert combo_receipt["state"] == "FULFILLED"
    assert combo_receipt["ack_token"]
    combo_fp_s_before = instance_fingerprint(data, "LINK-COMBO-S")

    # 只更新发送机一台机的最新清点：老进程仍在（新进程退出、旧 PID 回到 RUNNING）。
    desk.submit_inventory(
        "LINK-COMBO-S",
        [
            _comp(
                "COMBO-send",
                "IL-SEND-200",
                "2.1.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[
                    (9101, "2.1.0-fictional", "EXITED"),
                    (9001, "1.4.0-fictional", "RUNNING"),
                ],
            )
        ],
        report_id="INV-COMBO-S-ROLLBACK",
        captured_at=SHIFT,
        reporter="rollback-count",
        raw_note="老进程一代回到清点中；只动了发送机一台",
    )
    combo_fp_s_after = instance_fingerprint(data, "LINK-COMBO-S")
    assert combo_fp_s_before != combo_fp_s_after
    rollback_block = _blue_block("BLK-UNKNOWN-7742")
    ops.grant_cross_station_permission(rollback_block.block_no, "DEMO-COMBO")
    rollback_reject = ops.deliver(
        ("LINK-COMBO-S", "LINK-COMBO-R"), rollback_block, demo_id="DEMO-COMBO", shift=SHIFT
    )
    assert rollback_reject["state"] == "UNFULFILLED"
    assert rollback_reject["reason"] == "GENERATION_MISMATCH"

    # 还原实机清点：凭据自动恢复有效（凭据绑定指纹重新匹配）。
    desk.submit_inventory(
        "LINK-COMBO-S",
        [
            _comp(
                "COMBO-send",
                "IL-SEND-200",
                "2.1.0-fictional",
                Taxonomy.CURRENT_V2.value,
                [FrameFormat.V2_FRAME.value],
                processes=[(9101, "2.1.0-fictional", "RUNNING")],
            )
        ],
        report_id="INV-COMBO-S-RESTORED",
        captured_at=SHIFT,
        reporter="restored-count",
        raw_note="实机清点还原到 CRD-COMBO 绑定的那一代",
    )
    assert instance_fingerprint(data, "LINK-COMBO-S") == combo_fp_s_before
    restored_validation = registry.validate_credential(
        crd_combo,
        {
            "LINK-COMBO-S": instance_fingerprint(data, "LINK-COMBO-S"),
            "LINK-COMBO-R": instance_fingerprint(data, "LINK-COMBO-R"),
        },
    )
    assert restored_validation["valid"]

    # 只撤场务对这份练习的跨台许可：凭据有效，但门 7 不放行。
    restored_block = _blue_block("BLK-UNKNOWN-7743")
    ops.grant_cross_station_permission(restored_block.block_no, "DEMO-COMBO")
    ops.withdraw_cross_station_permission(restored_block.block_no)
    withdrawn_reject = ops.deliver(
        ("LINK-COMBO-S", "LINK-COMBO-R"), restored_block, demo_id="DEMO-COMBO", shift=SHIFT
    )
    assert withdrawn_reject["state"] == "UNFULFILLED"
    assert withdrawn_reject["reason"] == "NO_CROSS_STATION_PERMISSION"

    desk.save()

    reconciliation = {
        demo_id: ops.demo_reconciliation(demo_id)
        for demo_id in ("DEMO-JIA", "DEMO-YI", "DEMO-COMBO")
    }
    return {
        "narration": narration,
        "reconciliation": reconciliation,
        "receipts": {
            "jia": jia_receipt,
            "yi_blue": yi_blue_receipt,
            "yi_yellow_reject": yi_yellow_reject,
            "combo": combo_receipt,
            "rollback_reject": rollback_reject,
            "withdrawn_reject": withdrawn_reject,
        },
        "credentials": {
            "jia": crd_jia,
            "yi": crd_yi,
            "combo": crd_combo,
            "probe": crd_probe,
        },
        "data": data,
    }


def format_report(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.extend(result["narration"])
    lines.append("")
    lines.append("== 按两张演示单查接收端实收与未兑现请求 ==")
    for demo_id in ("DEMO-JIA", "DEMO-YI", "DEMO-COMBO"):
        rec = result["reconciliation"][demo_id]
        lines.append(f"[{demo_id}] 接收端 {rec['receiver']}")
        if rec["received"]:
            for item in rec["received"]:
                lines.append(
                    f"    实收 {item['block_no']} 类别={item['category']} "
                    f"帧={item['frame_format']} 回联={item['ack_token']}"
                )
        else:
            lines.append("    实收：（无）")
        for un in rec["unfulfilled"]:
            lines.append(
                f"    未兑现 {un['block_no']} 类别={un['category']} "
                f"原因={un['reason']}（{un['detail']}）"
            )
    lines.append("")
    lines.append("旧整改结单仍可由原入口回查：CL-YI-FINAL / CL-JIA-TMP-YDAY / CL-BING-BRIEF-FINAL")
    return "\n".join(lines)


def main() -> None:
    result = run_demo()
    print(format_report(result))
    print(f"\n联机台账写入：{DEFAULT_PATH}")


if __name__ == "__main__":
    main()
