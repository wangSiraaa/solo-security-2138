"""联机登记处 / 场务台命令行。"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from remediation_desk.desk import Desk
from remediation_desk.rules import verify_closure

from .operations import OperationsDesk
from .registry import InterlinkRegistry
from .seed import DEFAULT_PATH, build_scenario, format_report, run_demo


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _load(path: str) -> Desk:
    return Desk(path)


def cmd_seed(args: argparse.Namespace) -> int:
    build_scenario(args.data)
    print(f"seeded interlink scenario at {args.data}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    result = run_demo(args.data)
    print(format_report(result))
    return 0


def cmd_credentials(args: argparse.Namespace) -> int:
    desk = _load(args.data)
    registry = InterlinkRegistry(desk.data)
    rows = []
    for crd in desk.data["credentials"]:
        rows.append(
            {
                "id": crd["id"],
                "pair": crd["pair"],
                "status": crd["status"],
                "bound_fingerprints": crd["bound_fingerprints"],
                "scopes": [
                    {
                        "category": s["category"],
                        "bases": s["bases"],
                        "frame_formats": s["frame_formats"],
                        "required_channel": s["required_channel"],
                    }
                    for s in crd["scopes"]
                ],
                "pending": crd["pending"],
                "rejected": crd["rejected"],
            }
        )
    if args.json:
        _print_json(rows)
    else:
        for crd in rows:
            print(
                f"{crd['id']} {crd['pair'][0]} -> {crd['pair'][1]} "
                f"[{crd['status']}] 类别={[s['category'] for s in crd['scopes']]}"
            )
            for p in crd["pending"]:
                print(f"    等待 {p['category']}: {p['reason']}")
            for r in crd["rejected"]:
                print(f"    驳回 {r['category']}: {r['reason']}")
    return 0


def cmd_reconcile(args: argparse.Namespace) -> int:
    desk = _load(args.data)
    ops = OperationsDesk(desk.data)
    payload = ops.demo_reconciliation(args.demo_id)
    if args.json:
        _print_json(payload)
        return 0
    print(f"演示单 {args.demo_id} 接收端 {payload['receiver']}")
    for item in payload["received"]:
        print(f"  实收 {item['block_no']} 类别={item['category']} 回联={item['ack_token']}")
    for un in payload["unfulfilled"]:
        print(f"  未兑现 {un['block_no']} 类别={un['category']} 原因={un['reason']}")
    return 0


def cmd_verify_closure(args: argparse.Namespace) -> int:
    """旧整改结单仍走原入口回查，这里只做便捷转发。"""
    desk = _load(args.data)
    result = verify_closure(desk.data, args.closure_id)
    _print_json(result)
    return 0 if result["record_valid"] else 2


def cmd_inbox(args: argparse.Namespace) -> int:
    desk = _load(args.data)
    ops = OperationsDesk(desk.data)
    _print_json(ops.inbox(args.machine_no))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="interlink", description="联机登记处与场务台")
    parser.add_argument("--data", default=str(DEFAULT_PATH), help="JSON 台账文件")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("seed", help="生成联机场景基线（含离线整改台）")
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("run", help="跑完甲/乙/丙三段演示并对账")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("credentials", help="查看联机凭据与范围凭记")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_credentials)

    p = sub.add_parser("reconcile", help="按演示单查实收与未兑现请求")
    p.add_argument("demo_id")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_reconcile)

    p = sub.add_parser("inbox", help="查看某接收台真正收到的内容")
    p.add_argument("machine_no")
    p.set_defaults(func=cmd_inbox)

    p = sub.add_parser("verify-closure", help="经原入口回查旧整改结单")
    p.add_argument("closure_id")
    p.set_defaults(func=cmd_verify_closure)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (KeyError, ValueError) as exc:
        print(f"操作被拒：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
