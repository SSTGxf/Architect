"""Architect CLI.

Usage:
  python -m architect --registry registry.json list [--json]
  python -m architect --registry registry.json graph [--json]
  python -m architect --registry registry.json order [--json]
  python -m architect --registry registry.json readiness [REPO] [--json]
  python -m architect scan [--out registry.json] [--depends NAME:DEP,DEP]
      [NAME=]PATH ...

Exit codes: 0 ok / all ready, 2 readiness blockers present, 1 error.
Scan is read-only over real local checkouts; it never touches GitHub.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .registry import Registry, RegistryError
from .scan import registry_document, scan_checkouts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="architect")
    p.add_argument("--registry", required=False, default=None,
                   help="path to registry JSON (not needed for scan)")
    p.add_argument("--json", action="store_true", dest="as_json")
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", dest="as_json_sub")
    sub.add_parser("list", parents=[common])
    sub.add_parser("graph", parents=[common])
    sub.add_parser("order", parents=[common])
    r = sub.add_parser("readiness", parents=[common])
    r.add_argument("repo", nargs="?", default=None)
    sc = sub.add_parser("scan", parents=[common])
    sc.add_argument("checkouts", nargs="+",
                    help="[NAME=]PATH for each real local checkout")
    sc.add_argument("--out", default=None,
                    help="write registry JSON here")
    sc.add_argument("--depends", action="append", default=[],
                    help="NAME:DEP,DEP dependency edges within the scan")
    args = p.parse_args(argv)
    args.as_json = args.as_json or getattr(args, "as_json_sub", False)

    if args.cmd == "scan":
        specs = []
        for item in args.checkouts:
            name, sep, path = item.partition("=")
            specs.append((Path(path), name) if sep else (Path(item), None))
        dependencies = {}
        for spec in args.depends:
            name, _, deps = spec.partition(":")
            dependencies[name] = [d for d in deps.split(",") if d]
        try:
            repos, evidence = scan_checkouts(specs, dependencies)
            Registry(repos)  # validate graph before writing anything
        except (OSError, RegistryError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        document = registry_document(repos, evidence)
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(document, indent=2, sort_keys=True)
                           + "\n", encoding="utf-8")
        lines = []
        for ev in evidence:
            git = ev["git"]
            git_text = (f"git {git['branch']}@{git['head']} "
                        f"dirty={git['dirty_files']}" if git else "no-git")
            lines.append(f"{ev['name']:<20} {ev['classification']:<24} "
                         f"{ev['files']:>6} files {git_text}  {ev['path']}")
        if args.out:
            lines.append(f"registry written: {args.out}")
        print(json.dumps(document, indent=2, sort_keys=True)
              if args.as_json else "\n".join(lines))
        return 0

    if not args.registry:
        print("error: --registry is required for this command",
              file=sys.stderr)
        return 1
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
