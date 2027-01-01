"""Architect CLI.

Usage:
  python -m architect --registry registry.json list [--json]
  python -m architect --registry registry.json graph [--json]
  python -m architect --registry registry.json order [--json]
  python -m architect --registry registry.json readiness [REPO] [--json]

Exit codes: 0 ok / all ready, 2 readiness blockers present, 1 error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .registry import Registry, RegistryError


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="architect")
    p.add_argument("--registry", required=True, help="path to registry JSON")
    p.add_argument("--json", action="store_true", dest="as_json")
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", dest="as_json_sub")
    sub.add_parser("list", parents=[common])
    sub.add_parser("graph", parents=[common])
    sub.add_parser("order", parents=[common])
    r = sub.add_parser("readiness", parents=[common])
    r.add_argument("repo", nargs="?", default=None)
    args = p.parse_args(argv)
    args.as_json = args.as_json or getattr(args, "as_json_sub", False)

    try:
        reg = Registry.load(Path(args.registry))
    except (OSError, ValueError, RegistryError, KeyError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    def emit(obj, text: str) -> None:
        print(json.dumps(obj, indent=2, sort_keys=True) if args.as_json else text)

    if args.cmd == "list":
        rows = [{"name": r.name, "path": r.path,
                 "classification": r.classification,
                 "depends_on": r.depends_on}
                for r in (reg.repos[n] for n in sorted(reg.repos))]
        emit(rows, "\n".join(
            f"{r['name']:<16} {r['classification']:<28} {r['path']}"
            for r in rows))
        return 0

    if args.cmd == "graph":
        graph = {n: reg.repos[n].depends_on for n in sorted(reg.repos)}
        emit(graph, "\n".join(
            f"{n} -> {', '.join(deps) if deps else '(no dependencies)'}"
            for n, deps in graph.items()))
        return 0

    if args.cmd == "order":
        order = reg.topo_order()
        emit(order, "\n".join(order))
        return 0

    if args.cmd == "readiness":
        try:
            result = reg.readiness(args.repo)
        except RegistryError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        lines = []
        for name in reg.topo_order():
            if name not in result:
                continue
            v = result[name]
            lines.append(f"{name:<16} {'READY' if v['ready'] else 'BLOCKED'}"
                         f"  score={v['score']:.0%}  {v['classification']}")
            lines += [f"  - {b}" for b in v["blockers"]]
        emit(result, "\n".join(lines))
        return 0 if all(v["ready"] for v in result.values()) else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
