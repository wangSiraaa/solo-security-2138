"""联机登记处：从两台实机实例 + 纸面互操作规则产生可交付类别凭据。

两条证据路径并存，缺一不可互相冒充：

* ``JOINT_RUN``（旧桥）：一对终端实际一起试过。保留拿不出单机说明的旧桥，
  但凭据只绑定当时那两个运行实例；换了实例就得重新占试验时段。
* ``STANDALONE_SPEC``（单机说明）：两份对应当前实机、格式与接收条件可比的
  公开说明。可证明的新组合立即接入；证据无法比较的旧桥在这条路径上等待。

单机说明只写各自版本、能发/收类别和必要条件，不替本次联机写好可发名单；
可发名单由登记处按规则簿现场求交集得到。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import (
    Basis,
    Capability,
    CredentialStatus,
    InteropMapping,
    Taxonomy,
    ensure_interlink_collections,
    instance_fingerprint,
)


# ---------------------------------------------------------------------------
# 纸面规则簿
# ---------------------------------------------------------------------------


@dataclass
class RuleBook:
    rules: list[InteropMapping] = field(default_factory=list)

    def add(self, mapping: InteropMapping) -> InteropMapping:
        self.rules.append(mapping)
        return mapping

    def find(
        self, sender_taxonomy: str, sender_category: str, receiver_taxonomy: str
    ) -> InteropMapping | None:
        return next(
            (
                r
                for r in self.rules
                if r.sender_taxonomy == sender_taxonomy
                and r.sender_category == sender_category
                and r.receiver_taxonomy == receiver_taxonomy
            ),
            None,
        )

    def decide(
        self, sender_cap: Capability, receiver_cap: Capability
    ) -> dict[str, Any]:
        """按纸面规则判断一个发送能力能否安全交给某个接收能力。"""
        mapping = self.find(
            sender_cap.taxonomy, sender_cap.category, receiver_cap.taxonomy
        )
        if mapping is None:
            # 规则簿没有这行：分类法/类别不可比，共同归档打不开。
            return {
                "compatible": False,
                "reason": (
                    f"规则簿无 {sender_cap.taxonomy}/{sender_cap.category} -> "
                    f"{receiver_cap.taxonomy} 的映射；分类代际不可比"
                ),
            }
        if mapping.receiver_category != receiver_cap.category:
            return {
                "compatible": False,
                "reason": f"接收类别 {receiver_cap.category} 与映射目标 {mapping.receiver_category} 不一致",
            }
        if not set(mapping.accepted_frame_formats) & set(receiver_cap.frame_formats):
            return {
                "compatible": False,
                "reason": "帧格式无交集（发送部件仍打旧帧，接收端只认新帧）",
            }
        if not set(mapping.accepted_frame_formats) & set(sender_cap.frame_formats):
            return {
                "compatible": False,
                "reason": "发送端产不出规则要求的帧格式",
            }
        missing_channel = None
        if mapping.required_channel:
            if receiver_cap.required_channel and receiver_cap.required_channel != mapping.required_channel:
                missing_channel = (
                    f"接收端要求 {receiver_cap.required_channel}，规则要求 {mapping.required_channel}"
                )
            elif sender_cap.required_channel and sender_cap.required_channel != mapping.required_channel:
                missing_channel = (
                    f"发送端要求 {sender_cap.required_channel}，规则要求 {mapping.required_channel}"
                )
        if missing_channel:
            return {"compatible": False, "reason": missing_channel}
        unmet = [
            p
            for p in mapping.required_preconditions
            if p not in sender_cap.preconditions or p not in receiver_cap.preconditions
        ]
        if unmet:
            return {"compatible": False, "reason": f"必要条件未满足：{','.join(unmet)}"}
        return {
            "compatible": True,
            "reason": "格式与接收条件可比并覆盖",
            "mapping": mapping,
        }


# ---------------------------------------------------------------------------
# 登记处
# ---------------------------------------------------------------------------


@dataclass
class ScopeItem:
    category: str
    sender_taxonomy: str
    receiver_category: str
    receiver_taxonomy: str
    frame_formats: list[str]
    required_channel: str | None
    bases: list[str]
    evidence_ids: list[str]


@dataclass
class PendingItem:
    category: str
    reason: str
    bases: list[str]
    evidence_ids: list[str]


@dataclass
class RejectedItem:
    category: str
    reason: str
    bases: list[str]
    evidence_ids: list[str]


class InterlinkRegistry:
    def __init__(self, data: dict[str, Any]):
        ensure_interlink_collections(data)
        self.data = data

    # ---------- 纸面规则 ----------

    def add_rule(self, mapping: InteropMapping) -> dict[str, Any]:
        row = mapping.to_dict()
        self.data["interop_rules"].append(row)
        return row

    def rule_book(self) -> RuleBook:
        return RuleBook([InteropMapping.from_dict(r) for r in self.data["interop_rules"]])

    # ---------- 单机公开说明 ----------

    def add_standalone_description(
        self,
        machine_no: str,
        component_version: str,
        capabilities: list[Capability],
        *,
        description_id: str | None = None,
        attested_fingerprint: str | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        """登记一份事先核对过的单机说明。

        attested_fingerprint 为 None 时用当前实机清点的指纹，说明该说明
        对应当前实机实例；换实例后旧说明会在比对时失配。
        """
        fingerprint = attested_fingerprint or instance_fingerprint(self.data, machine_no)
        row = {
            "id": description_id or f"DSC-{len(self.data['standalone_descriptions']) + 1:04d}",
            "machine_no": machine_no,
            "component_version": component_version,
            "attested_fingerprint": fingerprint,
            "capabilities": [c.to_dict() for c in capabilities],
            "note": note,
        }
        self.data["standalone_descriptions"].append(row)
        return row

    def current_description(self, machine_no: str) -> dict[str, Any] | None:
        """取对应当前实机实例的最新说明；指纹失配则视为没有可用说明。"""
        current_fp = instance_fingerprint(self.data, machine_no)
        rows = [
            d
            for d in self.data["standalone_descriptions"]
            if d["machine_no"] == machine_no and d["attested_fingerprint"] == current_fp
        ]
        return rows[-1] if rows else None

    # ---------- 实际合跑证据（旧桥） ----------

    def add_joint_run_evidence(
        self,
        pair: tuple[str, str],
        *,
        batch_id: str,
        exercised_categories: list[dict[str, Any]],
        evidence_id: str | None = None,
        at_shift: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        a, b = sorted(pair)
        fingerprints = {
            a: instance_fingerprint(self.data, a),
            b: instance_fingerprint(self.data, b),
        }
        row = {
            "id": evidence_id or f"JR-{len(self.data['joint_run_evidence']) + 1:04d}",
            "pair": [a, b],
            "batch_id": batch_id,
            "at_shift": at_shift or self.data.get("current_shift", ""),
            "fingerprints": fingerprints,
            # 旧桥只留下当时实际跑过的类别，没有可分开比对的单机说明。
            "exercised_categories": exercised_categories,
            "note": note,
        }
        self.data["joint_run_evidence"].append(row)
        return row

    def matching_joint_run(
        self, pair: tuple[str, str], live_fingerprints: dict[str, str]
    ) -> dict[str, Any] | None:
        a, b = sorted(pair)
        for ev in reversed(self.data["joint_run_evidence"]):
            if ev["pair"] != [a, b]:
                continue
            if all(ev["fingerprints"].get(m) == fp for m, fp in live_fingerprints.items()):
                return ev
        return None

    # ---------- 合跑试验时段 ----------

    def book_joint_slot(
        self, shift: str, slot_id: str, pair: tuple[str, str], *, holder: str
    ) -> dict[str, Any]:
        existing = next((s for s in self.data["joint_slot_bookings"] if s["slot_id"] == slot_id), None)
        if existing is not None:
            raise ValueError(f"合跑时段已被 {existing['holder']} 占用：{slot_id}")
        row = {
            "slot_id": slot_id,
            "shift": shift,
            "pair": sorted(pair),
            "holder": holder,
            "status": "OCCUPIED",
        }
        self.data["joint_slot_bookings"].append(row)
        return row

    def slot_available(self, slot_id: str) -> bool:
        return not any(
            s["slot_id"] == slot_id and s["status"] == "OCCUPIED"
            for s in self.data["joint_slot_bookings"]
        )

    # ---------- 凭据签发 ----------

    def _spec_path(
        self,
        pair: tuple[str, str],
        live_fingerprints: dict[str, str],
        rule_book: RuleBook,
    ) -> tuple[list[ScopeItem], list[PendingItem], list[RejectedItem], list[str]]:
        sender_no, receiver_no = pair
        notes: list[str] = []
        sender_dsc = self.current_description(sender_no)
        receiver_dsc = self.current_description(receiver_no)
        if sender_dsc is None:
            notes.append(f"{sender_no} 没有对应当前实例的可比单机说明")
        if receiver_dsc is None:
            notes.append(f"{receiver_no} 没有对应当前实例的可比单机说明")
        if sender_dsc is None or receiver_dsc is None:
            return [], [], [], notes

        send_caps = [
            Capability.from_dict(c)
            for c in sender_dsc["capabilities"]
            if c["direction"] == "SEND"
        ]
        recv_caps = [
            Capability.from_dict(c)
            for c in receiver_dsc["capabilities"]
            if c["direction"] == "RECEIVE"
        ]
        scopes: list[ScopeItem] = []
        rejected: list[RejectedItem] = []
        for send_cap in send_caps:
            candidates = [
                rc
                for rc in recv_caps
                if rc.taxonomy == send_cap.taxonomy or rc.category == send_cap.category
            ]
            decided = False
            for recv_cap in candidates:
                decision = rule_book.decide(send_cap, recv_cap)
                if decision["compatible"]:
                    mapping: InteropMapping = decision["mapping"]
                    frames = sorted(
                        set(mapping.accepted_frame_formats)
                        & set(send_cap.frame_formats)
                        & set(recv_cap.frame_formats)
                    )
                    scopes.append(
                        ScopeItem(
                            category=send_cap.category,
                            sender_taxonomy=send_cap.taxonomy,
                            receiver_category=mapping.receiver_category,
                            receiver_taxonomy=recv_cap.taxonomy,
                            frame_formats=frames,
                            required_channel=mapping.required_channel,
                            bases=[Basis.STANDALONE_SPEC.value],
                            evidence_ids=[sender_dsc["id"], receiver_dsc["id"]],
                        )
                    )
                    decided = True
                    break
            if not decided:
                rejected.append(
                    RejectedItem(
                        category=send_cap.category,
                        reason=(
                            f"{send_cap.taxonomy}/{send_cap.category} 与接收端说明不可比"
                            "（分类代际/帧格式/必要条件不覆盖）"
                        ),
                        bases=[Basis.STANDALONE_SPEC.value],
                        evidence_ids=[sender_dsc["id"], receiver_dsc["id"]],
                    )
                )
        notes.append(
            f"单机说明路径：{sender_dsc['id']} 与 {receiver_dsc['id']} 均对应当前实机实例"
        )
        return scopes, [], rejected, notes

    def _joint_run_path(
        self,
        pair: tuple[str, str],
        live_fingerprints: dict[str, str],
    ) -> tuple[list[ScopeItem], list[PendingItem], list[RejectedItem], list[str]]:
        evidence = self.matching_joint_run(pair, live_fingerprints)
        if evidence is None:
            # 同对机器存在但实例已换：旧桥不能照用，要重新占试验时段。
            a, b = sorted(pair)
            stale = next(
                (ev for ev in self.data["joint_run_evidence"] if ev["pair"] == [a, b]),
                None,
            )
            if stale is not None:
                reason = "旧桥绑定的运行实例已变化，须重新占用合跑试验时段"
            else:
                reason = "这对机器从未合跑，且无单机说明可证明该类别"
            return (
                [],
                [
                    PendingItem(
                        category="*",
                        reason=reason,
                        bases=[Basis.JOINT_RUN.value],
                        evidence_ids=[stale["id"]] if stale else [],
                    )
                ],
                [],
                [reason],
            )
        scopes = [
            ScopeItem(
                category=cat["category"],
                sender_taxonomy=cat["sender_taxonomy"],
                receiver_category=cat["receiver_category"],
                receiver_taxonomy=cat["receiver_taxonomy"],
                frame_formats=list(cat["frame_formats"]),
                required_channel=cat.get("required_channel"),
                bases=[Basis.JOINT_RUN.value],
                evidence_ids=[evidence["id"]],
            )
            for cat in evidence["exercised_categories"]
        ]
        return scopes, [], [], [f"旧桥路径：合跑证据 {evidence['id']} 的两个实例指纹均未变化"]

    def register_pair(
        self,
        pair: tuple[str, str],
        *,
        credential_id: str | None = None,
        shift: str | None = None,
    ) -> dict[str, Any]:
        """为一对实际运行实例登记并签发凭据（或给出等待/驳回结论）。"""
        sender_no, receiver_no = pair
        live_fingerprints = {
            sender_no: instance_fingerprint(self.data, sender_no),
            receiver_no: instance_fingerprint(self.data, receiver_no),
        }
        if any(fp is None for fp in live_fingerprints.values()):
            raise KeyError("机器缺少实机清点，无法计算运行实例指纹")

        rule_book = self.rule_book()
        spec_scopes, spec_pending, spec_rejected, spec_notes = self._spec_path(
            pair, live_fingerprints, rule_book
        )
        joint_scopes, joint_pending, joint_rejected, joint_notes = self._joint_run_path(
            pair, live_fingerprints
        )

        # 合并两条路径的类别范围；同一类别可由两条路径共同背书。
        merged: dict[str, ScopeItem] = {}
        for item in spec_scopes + joint_scopes:
            if item.category in merged:
                target = merged[item.category]
                target.bases = sorted(set(target.bases + item.bases))
                target.evidence_ids = sorted(set(target.evidence_ids + item.evidence_ids))
                target.frame_formats = sorted(set(target.frame_formats + item.frame_formats))
            else:
                merged[item.category] = ScopeItem(**item.__dict__)

        pending = self._merge_pending(spec_pending + joint_pending)
        rejected = self._merge_rejected(spec_rejected + joint_rejected)

        # 状态优先级：
        # 1. 任一路径求出可安全交付的类别 -> GRANTED；
        # 2. 有证据明确判定不可比（如旧分类对只认新分类的接收端）-> DENIED；
        # 3. 没有任何可比证据、只能等试验时段/新说明 -> PENDING；
        # 4. 连证据都没有 -> DENIED。
        if merged:
            status = CredentialStatus.GRANTED.value
        elif rejected:
            status = CredentialStatus.DENIED.value
        elif pending:
            status = CredentialStatus.PENDING.value
        else:
            status = CredentialStatus.DENIED.value

        cid = credential_id or f"CRD-{len(self.data['credentials']) + 1:04d}"
        credential = {
            "id": cid,
            "pair": [sender_no, receiver_no],
            "issued_at_shift": shift or self.data.get("current_shift", ""),
            "status": status,
            "bound_fingerprints": live_fingerprints,
            "scopes": [item.__dict__ for item in merged.values()],
            "pending": [item.__dict__ for item in pending],
            "rejected": [item.__dict__ for item in rejected],
            "path_notes": spec_notes + joint_notes,
        }
        self.data["credentials"].append(credential)
        return credential

    @staticmethod
    def _merge_pending(items: list[PendingItem]) -> list[PendingItem]:
        merged: dict[str, PendingItem] = {}
        for item in items:
            if item.category in merged:
                target = merged[item.category]
                target.bases = sorted(set(target.bases + item.bases))
                target.evidence_ids = sorted(set(target.evidence_ids + item.evidence_ids))
                target.reason = target.reason + "；" + item.reason
            else:
                merged[item.category] = PendingItem(**item.__dict__)
        return list(merged.values())

    @staticmethod
    def _merge_rejected(items: list[RejectedItem]) -> list[RejectedItem]:
        merged: dict[str, str] = {}
        bases: dict[str, set[str]] = {}
        evidence: dict[str, set[str]] = {}
        for item in items:
            merged.setdefault(item.category, item.reason)
            bases.setdefault(item.category, set()).update(item.bases)
            evidence.setdefault(item.category, set()).update(item.evidence_ids)
        return [
            RejectedItem(
                category=cat,
                reason=reason,
                bases=sorted(bases[cat]),
                evidence_ids=sorted(evidence[cat]),
            )
            for cat, reason in merged.items()
        ]

    # ---------- 凭据回查（场务门岗调用） ----------

    def credential_for(self, pair: tuple[str, str]) -> dict[str, Any] | None:
        a, b = pair
        rows = [c for c in self.data["credentials"] if c["pair"] == [a, b]]
        return rows[-1] if rows else None

    def validate_credential(
        self, credential: dict[str, Any], live_fingerprints: dict[str, str]
    ) -> dict[str, Any]:
        mismatches = [
            machine
            for machine, fp in live_fingerprints.items()
            if credential["bound_fingerprints"].get(machine) != fp
        ]
        return {
            "valid": not mismatches,
            "mismatched_machines": mismatches,
            "status": credential["status"],
        }

    def scope_for(self, credential: dict[str, Any], category: str) -> dict[str, Any] | None:
        return next((s for s in credential["scopes"] if s["category"] == category), None)
