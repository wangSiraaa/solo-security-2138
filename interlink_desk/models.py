"""联机服务共用的枚举、纸面数据结构与“当前运行实例指纹”。

数据仍落在整改台同一个 JSON 台账里，新增集合只追加、不改写历史；
老数据文件缺少这些集合时用 INTERLINK_DEFAULT_DATA 补齐。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from remediation_desk.models import StrEnum


# ---------------------------------------------------------------------------
# 枚举
# ---------------------------------------------------------------------------


class Taxonomy(StrEnum):
    """练习块分类法的代际：旧分类 V1 与新分类 V2 互不可比。"""

    LEGACY_V1 = "LEGACY_V1"
    CURRENT_V2 = "CURRENT_V2"


class FrameFormat(StrEnum):
    V1_FRAME = "V1_FRAME"
    V2_FRAME = "V2_FRAME"


class Direction(StrEnum):
    SEND = "SEND"
    RECEIVE = "RECEIVE"


class Basis(StrEnum):
    """凭据范围的两条证据路径。"""

    JOINT_RUN = "JOINT_RUN"  # 旧桥：一对实际一起试过的终端
    STANDALONE_SPEC = "STANDALONE_SPEC"  # 可比对的单机公开说明


class CredentialStatus(StrEnum):
    GRANTED = "GRANTED"  # 至少有一条可安全交付的类别范围
    PENDING = "PENDING"  # 没有可发范围，只有等待项（如旧桥要重占试验时段）
    DENIED = "DENIED"  # 证据明确不可比（如旧分类发给只认新分类的接收端）


class GateRejectReason(StrEnum):
    UNKNOWN_PAIR = "UNKNOWN_PAIR"  # 登记处没有这对机器的凭据
    GENERATION_MISMATCH = "GENERATION_MISMATCH"  # 机号对，但当前实例不是凭据绑定的那一代
    OUT_OF_SCOPE = "OUT_OF_SCOPE"  # 类别不在凭据可发范围
    NOT_APPROVED = "NOT_APPROVED"  # 本场演示未批准该类别
    RELAY_OCCUPIED = "RELAY_OCCUPIED"  # 当班中继正被占用
    NOT_CONNECTED = "NOT_CONNECTED"  # 机器未真正接入
    NO_CROSS_STATION_PERMISSION = "NO_CROSS_STATION_PERMISSION"  # 场务撤了跨台许可


class RequestState(StrEnum):
    FULFILLED = "FULFILLED"
    UNFULFILLED = "UNFULFILLED"


# ---------------------------------------------------------------------------
# 台账扩展
# ---------------------------------------------------------------------------


INTERLINK_DEFAULT_DATA: dict[str, Any] = {
    "interop_rules": [],          # 纸面互操作规则（分类映射 + 帧/通道条件）
    "standalone_descriptions": [],  # 单机公开说明（版本、能发/收类别、必要条件）
    "joint_run_evidence": [],     # 实际合跑证据（旧桥）
    "joint_slot_bookings": [],    # 合跑试验时段占用
    "credentials": [],            # 联机登记处签发的凭据
    "relay_schedule": [],         # 当班中继占用
    "demo_approvals": [],         # 演示批准（演示单 + 类别 + 中继位置）
    "cross_station_permissions": [],  # 场务对具体练习块的跨台许可
    "deliveries": [],             # 实达回联
    "unfulfilled_requests": [],   # 未兑现请求
    "inboxes": [],                # 各接收台真正收到的内容
    "connections": [],            # 机器接入状态
}


def ensure_interlink_collections(data: dict[str, Any]) -> dict[str, Any]:
    for key, value in INTERLINK_DEFAULT_DATA.items():
        data.setdefault(key, json.loads(json.dumps(value)))
    return data


# ---------------------------------------------------------------------------
# 纸面部件：能力、互操作规则、练习块
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Capability:
    """一台机器在一个方向上对某个数据类别的能力与必要条件。"""

    direction: str
    category: str
    taxonomy: str
    frame_formats: list[str]
    required_channel: str | None = None  # 例如 SECURED_RELAY；None 表示任意中继
    preconditions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "direction": self.direction,
            "category": self.category,
            "taxonomy": self.taxonomy,
            "frame_formats": list(self.frame_formats),
            "required_channel": self.required_channel,
            "preconditions": list(self.preconditions),
        }

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "Capability":
        return cls(
            direction=row["direction"],
            category=row["category"],
            taxonomy=row["taxonomy"],
            frame_formats=list(row["frame_formats"]),
            required_channel=row.get("required_channel"),
            preconditions=list(row.get("preconditions", [])),
        )


@dataclass(frozen=True)
class InteropMapping:
    """纸面互操作规则的一行：发送类别如何翻译成接收类别。"""

    sender_taxonomy: str
    sender_category: str
    receiver_taxonomy: str
    receiver_category: str
    accepted_frame_formats: list[str]
    required_channel: str | None = None
    required_preconditions: list[str] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sender_taxonomy": self.sender_taxonomy,
            "sender_category": self.sender_category,
            "receiver_taxonomy": self.receiver_taxonomy,
            "receiver_category": self.receiver_category,
            "accepted_frame_formats": list(self.accepted_frame_formats),
            "required_channel": self.required_channel,
            "required_preconditions": list(self.required_preconditions),
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "InteropMapping":
        return cls(
            sender_taxonomy=row["sender_taxonomy"],
            sender_category=row["sender_category"],
            receiver_taxonomy=row["receiver_taxonomy"],
            receiver_category=row["receiver_category"],
            accepted_frame_formats=list(row["accepted_frame_formats"]),
            required_channel=row.get("required_channel"),
            required_preconditions=list(row.get("required_preconditions", [])),
            note=row.get("note", ""),
        )


@dataclass(frozen=True)
class ExerciseBlock:
    """一份合成练习块；block_no 可以是陌生编号，门岗不得凭编号取巧。"""

    block_no: str
    category: str
    taxonomy: str
    frame_format: str
    payload: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "block_no": self.block_no,
            "category": self.category,
            "taxonomy": self.taxonomy,
            "frame_format": self.frame_format,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "ExerciseBlock":
        return cls(
            block_no=row["block_no"],
            category=row["category"],
            taxonomy=row["taxonomy"],
            frame_format=row["frame_format"],
            payload=row.get("payload", ""),
        )


# ---------------------------------------------------------------------------
# 当前运行实例指纹
# ---------------------------------------------------------------------------


def latest_inventory(data: dict[str, Any], machine_no: str) -> dict[str, Any] | None:
    rows = [r for r in data["inventory_reports"] if r["machine_no"] == machine_no]
    return max(rows, key=lambda r: r["seq"]) if rows else None


def _running_generation(report: dict[str, Any]) -> list[dict[str, Any]]:
    """从一份实机清点抽出“当前这一代”：每个部件的库存号、安装版本、在跑进程。"""
    generation: list[dict[str, Any]] = []
    for comp in sorted(report.get("components", []), key=lambda c: c.get("uid", "")):
        generation.append(
            {
                "uid": comp.get("uid"),
                "part_no": comp.get("part_no"),  # 库存号也要进指纹，但光有它不够
                "installed_version": comp.get("installed_version"),
                "function_enabled": comp.get("function_enabled"),
                "running": sorted(
                    (
                        (p.get("pid"), p.get("running_version"), p.get("state", "RUNNING"))
                        for p in comp.get("processes", [])
                        if p.get("state", "RUNNING") == "RUNNING"
                    ),
                    key=lambda t: t[0],
                ),
            }
        )
    return generation


def instance_fingerprint(data: dict[str, Any], machine_no: str) -> str | None:
    """对当前实机清点做指纹；换了部件版本或在跑进程一代，指纹立即变化。

    指纹只刻画“这一代是什么”（部件库存号/安装版本/功能开关/在跑进程），
    不含清点报告编号：同一代的还原清点必须产生同一指纹，凭据才能自动恢复有效。
    """
    report = latest_inventory(data, machine_no)
    if report is None:
        return None
    body = {
        "machine_no": machine_no,
        "generation": _running_generation(report),
    }
    encoded = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return "FP-" + hashlib.sha256(encoded).hexdigest()[:16]
