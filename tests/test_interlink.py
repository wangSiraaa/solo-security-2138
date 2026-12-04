from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from remediation_desk.models import DEFAULT_DATA
from remediation_desk.rules import verify_closure

from interlink_desk.models import (
    Capability,
    Direction,
    ExerciseBlock,
    FrameFormat,
    GateRejectReason,
    Taxonomy,
    instance_fingerprint,
)
from interlink_desk.operations import DemoSheet, OperationsDesk
from interlink_desk.registry import InterlinkRegistry
from interlink_desk.seed import build_scenario, format_report, run_demo


class ScenarioCredentialTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "interlink.json"
        self.result = run_demo(self.path)
        self.data = self.result["data"]
        self.registry = InterlinkRegistry(self.data)
        self.ops = OperationsDesk(self.data)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_jia_legacy_bridge_granted_on_joint_run_only(self) -> None:
        crd = self.result["credentials"]["jia"]
        self.assertEqual("GRANTED", crd["status"])
        self.assertEqual(["OLD_CLASS"], [s["category"] for s in crd["scopes"]])
        self.assertEqual(["JOINT_RUN"], crd["scopes"][0]["bases"])

    def test_yi_spec_path_grants_blue_and_rejects_yellow(self) -> None:
        crd = self.result["credentials"]["yi"]
        self.assertEqual("GRANTED", crd["status"])
        self.assertEqual(["BLUE"], [s["category"] for s in crd["scopes"]])
        self.assertEqual(["STANDALONE_SPEC"], crd["scopes"][0]["bases"])
        self.assertEqual(["YELLOW"], [r["category"] for r in crd["rejected"]])

    def test_combo_credential_backed_by_both_bases(self) -> None:
        crd = self.result["credentials"]["combo"]
        self.assertEqual(
            ["JOINT_RUN", "STANDALONE_SPEC"], sorted(crd["scopes"][0]["bases"])
        )

    def test_legacy_sender_to_v2_only_receiver_is_denied_not_pending(self) -> None:
        crd = self.result["credentials"]["probe"]
        self.assertEqual("DENIED", crd["status"])
        self.assertEqual([], crd["scopes"])

    def test_joint_slot_remains_blocked_for_yi(self) -> None:
        self.assertFalse(self.registry.slot_available("SLOT-JOINT-TONIGHT"))

    def test_demo_sheets_reconciliation(self) -> None:
        for demo_id, receiver, expected_block in (
            ("DEMO-JIA", "LINK-JIA-B", "BLK-JIA-OLD-1"),
            ("DEMO-YI", "LINK-YI-RECV-BAK", "BLK-YI-BLUE-1"),
            ("DEMO-COMBO", "LINK-COMBO-R", "BLK-UNKNOWN-7741"),
        ):
            rec = self.ops.demo_reconciliation(demo_id)
            received_nos = [item["block_no"] for item in rec["received"]]
            self.assertEqual([expected_block], received_nos)

        yi = self.ops.demo_reconciliation("DEMO-YI")
        self.assertEqual(1, len(yi["unfulfilled"]))
        self.assertEqual("BLK-YI-YELLOW-1", yi["unfulfilled"][0]["block_no"])
        self.assertEqual(
            GateRejectReason.OUT_OF_SCOPE.value, yi["unfulfilled"][0]["reason"]
        )
        # 接收端真正收到的只有蓝，黄从未进收件箱。
        self.assertEqual(["BLUE"], [item["category"] for item in yi["received"]])

    def test_rollback_invalidates_credential_and_restore_revives_it(self) -> None:
        rollback = self.result["receipts"]["rollback_reject"]
        self.assertEqual("UNFULFILLED", rollback["state"])
        self.assertEqual(
            GateRejectReason.GENERATION_MISMATCH.value, rollback["reason"]
        )
        # 还原后同一张凭据重新有效，无需重签。
        check = self.registry.validate_credential(
            self.result["credentials"]["combo"],
            {
                "LINK-COMBO-S": instance_fingerprint(self.data, "LINK-COMBO-S"),
                "LINK-COMBO-R": instance_fingerprint(self.data, "LINK-COMBO-R"),
            },
        )
        self.assertTrue(check["valid"])

    def test_withdrawn_permission_blocks_even_with_valid_credential(self) -> None:
        withdrawn = self.result["receipts"]["withdrawn_reject"]
        self.assertEqual("UNFULFILLED", withdrawn["state"])
        self.assertEqual(
            GateRejectReason.NO_CROSS_STATION_PERMISSION.value, withdrawn["reason"]
        )

    def test_old_remediation_closures_still_queryable(self) -> None:
        yi = verify_closure(self.data, "CL-YI-FINAL")
        self.assertTrue(yi["record_valid"])
        self.assertTrue(yi["effective_under_current_bulletin"])
        bing = verify_closure(self.data, "CL-BING-BRIEF-FINAL")
        self.assertTrue(bing["record_valid"])  # 历史纸面记录保留

    def test_report_lists_every_outcome(self) -> None:
        text = format_report(self.result)
        for token in (
            "CRD-JIA",
            "CRD-YI",
            "BLK-JIA-OLD-1",
            "BLK-YI-BLUE-1",
            "BLK-YI-YELLOW-1",
            "BLK-UNKNOWN-7741",
            "GENERATION_MISMATCH",
            "NO_CROSS_STATION_PERMISSION",
        ):
            self.assertIn(token, text)


class GateOrderTests(unittest.TestCase):
    """用最小自制台账逐道验证场务门岗，而不只靠大场景。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        desk = build_scenario(Path(self.tmp.name) / "seed.json")
        self.data = desk.data
        self.registry = InterlinkRegistry(self.data)
        self.ops = OperationsDesk(self.data)
        self.crd = self.registry.register_pair(
            ("LINK-COMBO-S", "LINK-COMBO-R"), credential_id="CRD-GATE"
        )
        self.block = ExerciseBlock(
            "BLK-GATE-1",
            "BLUE",
            Taxonomy.CURRENT_V2.value,
            FrameFormat.V2_FRAME.value,
        )
        self.pair = ("LINK-COMBO-S", "LINK-COMBO-R")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _try(self) -> dict:
        return self.ops.deliver(
            self.pair, self.block, demo_id="DEMO-COMBO", shift="SHIFT-0-TONIGHT"
        )

    def test_unknown_pair_rejected(self) -> None:
        fresh = copy.deepcopy(DEFAULT_DATA)
        # 直接删凭据模拟未登记组合。
        self.data["credentials"] = [
            c for c in self.data["credentials"] if c["id"] != self.crd["id"]
        ]
        self.ops.grant_cross_station_permission(self.block.block_no, "DEMO-COMBO")
        self.assertEqual(GateRejectReason.UNKNOWN_PAIR.value, self._try()["reason"])

    def test_not_approved_rejected_before_relay(self) -> None:
        # 新演示单不批准 BLUE。
        self.ops.approve_demo(
            DemoSheet(
                "DEMO-GATE",
                "SHIFT-0-TONIGHT",
                self.pair,
                [],
                "SEC-POS-COMBO",
            )
        )
        self.ops.grant_cross_station_permission(self.block.block_no, "DEMO-GATE")
        result = self.ops.deliver(
            self.pair, self.block, demo_id="DEMO-GATE", shift="SHIFT-0-TONIGHT"
        )
        self.assertEqual(GateRejectReason.NOT_APPROVED.value, result["reason"])

    def test_relay_busy_rejected(self) -> None:
        self.ops.grant_cross_station_permission(self.block.block_no, "DEMO-COMBO")
        self.ops.occupy_relay(
            "SHIFT-0-TONIGHT", "SEC-POS-COMBO", holder="OTHER-TEAM"
        )
        self.assertEqual(GateRejectReason.RELAY_OCCUPIED.value, self._try()["reason"])

    def test_disconnected_rejected(self) -> None:
        self.ops.grant_cross_station_permission(self.block.block_no, "DEMO-COMBO")
        self.ops.set_connected("LINK-COMBO-R", False)
        self.assertEqual(GateRejectReason.NOT_CONNECTED.value, self._try()["reason"])

    def test_missing_permission_rejected(self) -> None:
        self.assertEqual(
            GateRejectReason.NO_CROSS_STATION_PERMISSION.value, self._try()["reason"]
        )

    def test_happy_path_writes_reachability_receipt_and_inbox(self) -> None:
        self.ops.grant_cross_station_permission(self.block.block_no, "DEMO-COMBO")
        receipt = self._try()
        self.assertEqual("FULFILLED", receipt["state"])
        self.assertTrue(receipt["ack_token"].startswith("ACK-"))
        inbox = self.ops.inbox("LINK-COMBO-R")
        self.assertEqual(self.block.block_no, inbox[-1]["block_no"])

    def test_same_part_number_but_new_process_generation_is_rejected(self) -> None:
        # 部件库存号 IL-SEND-200 不变，只换在跑进程一代，旧凭据即失效。
        self.registry.register_pair(
            ("LINK-YI-SEND", "LINK-YI-RECV-BAK"), credential_id="CRD-YI-GATE"
        )
        before = instance_fingerprint(self.data, "LINK-YI-SEND")
        from remediation_desk.desk import Desk

        desk = Desk(data=self.data)
        desk.submit_inventory(
            "LINK-YI-SEND",
            [
                {
                    "uid": "YI-send",
                    "part_no": "IL-SEND-200",
                    "installed_version": "2.1.0-fictional",
                    "function": "PRACTICE_TRANSFER",
                    "function_enabled": True,
                    "taxonomy": Taxonomy.CURRENT_V2.value,
                    "frame_formats": [FrameFormat.V2_FRAME.value],
                    "processes": [
                        {"pid": 8101, "running_version": "2.1.0-fictional", "state": "EXITED"},
                        {"pid": 8150, "running_version": "2.1.0-fictional", "state": "RUNNING"},
                    ],
                }
            ],
            report_id="INV-YI-SEND-NEWPID",
            captured_at="SHIFT-0-TONIGHT",
            reporter="gate-test",
        )
        self.assertNotEqual(before, instance_fingerprint(self.data, "LINK-YI-SEND"))
        block = ExerciseBlock(
            "BLK-YI-GATE",
            "BLUE",
            Taxonomy.CURRENT_V2.value,
            FrameFormat.V2_FRAME.value,
        )
        self.ops.grant_cross_station_permission(block.block_no, "DEMO-YI")
        result = self.ops.deliver(
            ("LINK-YI-SEND", "LINK-YI-RECV-BAK"),
            block,
            demo_id="DEMO-YI",
            shift="SHIFT-0-TONIGHT",
        )
        self.assertEqual(GateRejectReason.GENERATION_MISMATCH.value, result["reason"])

    def test_unregistered_pair_is_turned_away_at_first_gate(self) -> None:
        block = ExerciseBlock(
            "BLK-STRANGER",
            "BLUE",
            Taxonomy.CURRENT_V2.value,
            FrameFormat.V2_FRAME.value,
        )
        self.ops.grant_cross_station_permission(block.block_no, "DEMO-COMBO")
        result = self.ops.deliver(
            ("LINK-YI-SEND", "LINK-COMBO-R"),
            block,
            demo_id="DEMO-COMBO",
            shift="SHIFT-0-TONIGHT",
        )
        self.assertEqual(GateRejectReason.UNKNOWN_PAIR.value, result["reason"])


class RuleBookUnitTests(unittest.TestCase):
    def test_fingerprint_changes_when_process_generation_changes(self) -> None:
        desk = build_scenario(Path(tempfile.mkdtemp()) / "fp.json")
        before = instance_fingerprint(desk.data, "LINK-YI-SEND")
        desk.submit_inventory(
            "LINK-YI-SEND",
            [
                {
                    "uid": "YI-send",
                    "part_no": "IL-SEND-200",  # 库存号不变
                    "installed_version": "2.1.0-fictional",
                    "function": "PRACTICE_TRANSFER",
                    "function_enabled": True,
                    "taxonomy": Taxonomy.CURRENT_V2.value,
                    "frame_formats": [FrameFormat.V2_FRAME.value],
                    "processes": [
                        {"pid": 8101, "running_version": "2.1.0-fictional", "state": "EXITED"},
                        {"pid": 8103, "running_version": "2.1.0-fictional", "state": "RUNNING"},
                    ],
                }
            ],
            report_id="INV-YI-SEND-NEWGEN",
            captured_at="SHIFT-0-TONIGHT",
            reporter="interlink-count",
        )
        after = instance_fingerprint(desk.data, "LINK-YI-SEND")
        self.assertNotEqual(before, after)

    def test_stale_standalone_description_does_not_count(self) -> None:
        desk = build_scenario(Path(tempfile.mkdtemp()) / "stale.json")
        registry = InterlinkRegistry(desk.data)
        original_fp = instance_fingerprint(desk.data, "LINK-YI-SEND")
        # 换实例后，旧说明的指纹与当前实机不符。
        desk.submit_inventory(
            "LINK-YI-SEND",
            [
                {
                    "uid": "YI-send",
                    "part_no": "IL-SEND-200",
                    "installed_version": "2.1.0-fictional",
                    "function": "PRACTICE_TRANSFER",
                    "function_enabled": True,
                    "taxonomy": Taxonomy.CURRENT_V2.value,
                    "frame_formats": [FrameFormat.V2_FRAME.value],
                    "processes": [
                        {"pid": 8199, "running_version": "2.1.0-fictional", "state": "RUNNING"}
                    ],
                }
            ],
            report_id="INV-YI-SEND-STALE",
            captured_at="SHIFT-0-TONIGHT",
            reporter="interlink-count",
        )
        self.assertIsNone(registry.current_description("LINK-YI-SEND"))
        self.assertNotEqual(original_fp, instance_fingerprint(desk.data, "LINK-YI-SEND"))

    def test_frame_mismatch_blocks_even_when_category_name_matches(self) -> None:
        from interlink_desk.registry import RuleBook
        from interlink_desk.models import InteropMapping

        book = RuleBook(
            [
                InteropMapping(
                    Taxonomy.CURRENT_V2.value,
                    "BLUE",
                    Taxonomy.CURRENT_V2.value,
                    "BLUE",
                    [FrameFormat.V2_FRAME.value],
                )
            ]
        )
        sender = Capability(
            Direction.SEND.value,
            "BLUE",
            Taxonomy.CURRENT_V2.value,
            [FrameFormat.V1_FRAME.value],  # 发送部件仍按旧帧打标
        )
        receiver = Capability(
            Direction.RECEIVE.value,
            "BLUE",
            Taxonomy.CURRENT_V2.value,
            [FrameFormat.V2_FRAME.value],  # 接收端只认新帧
        )
        self.assertFalse(book.decide(sender, receiver)["compatible"])


if __name__ == "__main__":
    unittest.main()
