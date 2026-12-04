"""场务台：凭据之外，管批准、中继、接入与跨台许可，并凭凭据实送练习块。

送达顺序经过七道门岗，任何一道不过都不投递，只追加一条未兑现请求；
通过则真的把块写进接收台收件箱，并写出实达回联（送达凭据）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import (
    ExerciseBlock,
    GateRejectReason,
    RequestState,
    ensure_interlink_collections,
    instance_fingerprint,
)
from .registry import InterlinkRegistry


@dataclass
class DemoSheet:
    """一张演示单：本拍批准演示哪些类别、走哪个独立传输位置。"""

    demo_id: str
    shift: str
    pair: tuple[str, str]
    approved_categories: list[str]
    relay_position: str


class OperationsDesk:
    def __init__(self, data: dict[str, Any]):
        ensure_interlink_collections(data)
        self.data = data
        self.registry = InterlinkRegistry(data)

    # ---------- 演示批准 ----------

    def approve_demo(self, sheet: DemoSheet) -> dict[str, Any]:
        row = {
            "demo_id": sheet.demo_id,
            "shift": sheet.shift,
            "pair": list(sheet.pair),
            "approved_categories": list(sheet.approved_categories),
            "relay_position": sheet.relay_position,
        }
        self.data["demo_approvals"].append(row)
        return row

    def approval_for(self, demo_id: str) -> dict[str, Any] | None:
        rows = [d for d in self.data["demo_approvals"] if d["demo_id"] == demo_id]
        return rows[-1] if rows else None

    # ---------- 中继 ----------

    def occupy_relay(
        self, shift: str, position: str, *, holder: str, release_after_delivery: bool = True
    ) -> dict[str, Any]:
        row = {
            "shift": shift,
            "position": position,
            "holder": holder,
            "status": "OCCUPIED",
            "release_after_delivery": release_after_delivery,
        }
        self.data["relay_schedule"].append(row)
        return row

    def release_relay(self, shift: str, position: str) -> None:
        for row in reversed(self.data["relay_schedule"]):
            if row["shift"] == shift and row["position"] == position:
                row["status"] = "RELEASED"
                return

    def relay_busy(self, shift: str, position: str) -> bool:
        return any(
            r["shift"] == shift
            and r["position"] == position
            and r["status"] == "OCCUPIED"
            and r["holder"] != "__SELF__"
            for r in self.data["relay_schedule"]
        )

    # ---------- 接入 ----------

    def set_connected(self, machine_no: str, connected: bool) -> dict[str, Any]:
        row = next((c for c in self.data["connections"] if c["machine_no"] == machine_no), None)
        if row is None:
            row = {"machine_no": machine_no, "connected": connected}
            self.data["connections"].append(row)
        else:
            row["connected"] = connected
        return row

    def is_connected(self, machine_no: str) -> bool:
        row = next((c for c in self.data["connections"] if c["machine_no"] == machine_no), None)
        return bool(row and row["connected"])

    # ---------- 跨台许可（可单独撤回） ----------

    def grant_cross_station_permission(self, block_no: str, demo_id: str) -> dict[str, Any]:
        row = {
            "block_no": block_no,
            "demo_id": demo_id,
            "status": "GRANTED",
        }
        self.data["cross_station_permissions"].append(row)
        return row

    def withdraw_cross_station_permission(self, block_no: str) -> dict[str, Any]:
        rows = [p for p in self.data["cross_station_permissions"] if p["block_no"] == block_no]
        if not rows:
            raise KeyError(f"跨台许可不存在：{block_no}")
        rows[-1]["status"] = "WITHDRAWN"
        return rows[-1]

    def cross_station_permission_active(self, block_no: str) -> bool:
        rows = [p for p in self.data["cross_station_permissions"] if p["block_no"] == block_no]
        return bool(rows and rows[-1]["status"] == "GRANTED")

    # ---------- 收件箱 ----------

    def inbox(self, machine_no: str) -> list[dict[str, Any]]:
        row = next((b for b in self.data["inboxes"] if b["machine_no"] == machine_no), None)
        if row is None:
            row = {"machine_no": machine_no, "received": []}
            self.data["inboxes"].append(row)
        return row["received"]

    # ---------- 送达门岗 ----------

    def _reject(
        self,
        reason: str,
        *,
        demo_id: str,
        pair: list[str],
        block: dict[str, Any],
        detail: str,
    ) -> dict[str, Any]:
        row = {
            "state": RequestState.UNFULFILLED.value,
            "demo_id": demo_id,
            "pair": pair,
            "block_no": block["block_no"],
            "category": block["category"],
            "taxonomy": block["taxonomy"],
            "reason": reason,
            "detail": detail,
        }
        self.data["unfulfilled_requests"].append(row)
        return row

    def deliver(
        self,
        pair: tuple[str, str],
        block: ExerciseBlock | dict[str, Any],
        *,
        demo_id: str,
        shift: str,
    ) -> dict[str, Any]:
        if isinstance(block, ExerciseBlock):
            block = block.to_dict()
        sender_no, receiver_no = pair
        pair_list = [sender_no, receiver_no]

        # 门 1：登记处须有这对机器的凭据（陌生组合先走正常入口登记）。
        credential = self.registry.credential_for(pair)
        if credential is None:
            return self._reject(
                GateRejectReason.UNKNOWN_PAIR.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail="联机登记处查不到这对机器的凭据",
            )

        # 门 2：凭据绑定的运行实例必须仍是当前实机这一代。
        live_fingerprints = {
            sender_no: instance_fingerprint(self.data, sender_no),
            receiver_no: instance_fingerprint(self.data, receiver_no),
        }
        validation = self.registry.validate_credential(credential, live_fingerprints)
        if not validation["valid"]:
            return self._reject(
                GateRejectReason.GENERATION_MISMATCH.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=(
                    "只对机号不够：当前运行实例与凭据绑定代际不符，失配机器="
                    + ",".join(validation["mismatched_machines"])
                ),
            )

        # 门 3：类别须落在凭据可发范围（含帧格式与通道条件）。
        scope = self.registry.scope_for(credential, block["category"])
        if scope is None or block["frame_format"] not in scope["frame_formats"]:
            return self._reject(
                GateRejectReason.OUT_OF_SCOPE.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail="该类别/帧格式不在联机凭据的可交付范围",
            )

        # 门 4：本拍演示须已批准该类别。
        approval = self.approval_for(demo_id)
        if approval is None or block["category"] not in approval["approved_categories"]:
            return self._reject(
                GateRejectReason.NOT_APPROVED.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=f"演示单 {demo_id} 未批准类别 {block['category']}",
            )

        # 门 5：当班中继位置未被别人占用；通道等级也要满足凭据要求。
        position = approval["relay_position"]
        if self.relay_busy(shift, position):
            return self._reject(
                GateRejectReason.RELAY_OCCUPIED.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=f"当班中继 {position} 正被占用",
            )
        if scope.get("required_channel") == "SECURED_RELAY" and not position.startswith("SEC"):
            return self._reject(
                GateRejectReason.RELAY_OCCUPIED.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=f"类别要求 SECURED_RELAY，{position} 不是安全中继",
            )

        # 门 6：两台机器都真正接入。
        if not self.is_connected(sender_no) or not self.is_connected(receiver_no):
            offline = [
                m for m in pair_list if not self.is_connected(m)
            ]
            return self._reject(
                GateRejectReason.NOT_CONNECTED.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=f"机器未真正接入：{','.join(offline)}",
            )

        # 门 7：场务对这份练习的跨台许可仍在。
        if not self.cross_station_permission_active(block["block_no"]):
            return self._reject(
                GateRejectReason.NO_CROSS_STATION_PERMISSION.value,
                demo_id=demo_id,
                pair=pair_list,
                block=block,
                detail=f"场务未授予或已撤回练习块 {block['block_no']} 的跨台许可",
            )

        # 全部通过：占用中继、实送、写出实达回联，再释放可释放的中继。
        self.occupy_relay(shift, position, holder="__SELF__")
        ack_token = f"ACK-{len(self.data['deliveries']) + 1:04d}"
        receipt = {
            "state": RequestState.FULFILLED.value,
            "ack_token": ack_token,
            "demo_id": demo_id,
            "shift": shift,
            "pair": pair_list,
            "block": block,
            "delivered_category": scope["receiver_category"],
            "receiver_machine": receiver_no,
            "relay_position": position,
            "credential_id": credential["id"],
            "scope_bases": scope["bases"],
            "receiver_fingerprint": live_fingerprints[receiver_no],
        }
        self.data["deliveries"].append(receipt)
        self.inbox(receiver_no).append(
            {
                "ack_token": ack_token,
                "block_no": block["block_no"],
                "category": scope["receiver_category"],
                "sender_taxonomy": block["taxonomy"],
                "frame_format": block["frame_format"],
                "payload": block.get("payload", ""),
            }
        )
        self.release_relay(shift, position)
        return receipt

    # ---------- 按演示单对账 ----------

    def demo_reconciliation(self, demo_id: str) -> dict[str, Any]:
        approval = self.approval_for(demo_id)
        pair = tuple(approval["pair"]) if approval else None
        receiver = pair[1] if pair else None
        return {
            "demo_id": demo_id,
            "approval": approval,
            "receiver": receiver,
            "received": list(self.inbox(receiver)) if receiver else [],
            "fulfilled": [d for d in self.data["deliveries"] if d["demo_id"] == demo_id],
            "unfulfilled": [
                u for u in self.data["unfulfilled_requests"] if u["demo_id"] == demo_id
            ],
        }
