"""Architect: multi-repo registry, dependency graph, readiness.

Registry is plain JSON so it can be reviewed in a diff. Readiness is
computed, not asserted: a repo is ready only if its own checks pass *and*
everything it (transitively) depends on is ready. Cycles and dangling
dependencies are errors with the offending path named, never silently
ignored. This tool reads a registry file only; it does not touch GitHub,
the network, or any repo on disk.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

CHECKS = ("tests", "docs", "ci", "license", "builds_offline")


@dataclass
class Repo:
    name: str
    path: str = ""
    classification: str = "unclassified"
    depends_on: list[str] = field(default_factory=list)
    readiness: dict[str, bool] = field(default_factory=dict)
    notes: str = ""

    def own_blockers(self) -> list[str]:
        return [f"{self.name}: check '{c}' not passing"
                for c in CHECKS if not self.readiness.get(c, False)]


class RegistryError(Exception):
    pass


class Registry:
    def __init__(self, repos: list[Repo]):
        self.repos: dict[str, Repo] = {}
        for r in repos:
            if r.name in self.repos:
                raise RegistryError(f"duplicate repo name: {r.name}")
            self.repos[r.name] = r
        self._validate()

    def _validate(self) -> None:
        for r in self.repos.values():
            for dep in r.depends_on:
                if dep == r.name:
                    raise RegistryError(f"{r.name} depends on itself")
                if dep not in self.repos:
                    raise RegistryError(
                        f"{r.name} depends on unknown repo '{dep}'")
            unknown = set(r.readiness) - set(CHECKS)
            if unknown:
                raise RegistryError(
                    f"{r.name}: unknown readiness checks {sorted(unknown)} "
                    f"(known: {list(CHECKS)})")
        cycle = self.find_cycle()
        if cycle:
            raise RegistryError("dependency cycle: " + " -> ".join(cycle))

    @classmethod
    def load(cls, path: Path) -> "Registry":
        data = json.loads(Path(path).read_text())
        entries = data["repos"] if isinstance(data, dict) else data
        return cls([Repo(**e) for e in entries])

    # -- graph -----------------------------------------------------------
    def find_cycle(self) -> Optional[list[str]]:
        WHITE, GREY, BLACK = 0, 1, 2
        color = {n: WHITE for n in self.repos}
        stack: list[str] = []

        def visit(n: str) -> Optional[list[str]]:
            color[n] = GREY
            stack.append(n)
            for dep in self.repos[n].depends_on:
                if dep not in self.repos:
                    continue
                if color[dep] == GREY:
                    return stack[stack.index(dep):] + [dep]
                if color[dep] == WHITE:
                    found = visit(dep)
                    if found:
                        return found
            stack.pop()
            color[n] = BLACK
            return None

        for n in sorted(self.repos):
            if color[n] == WHITE:
                found = visit(n)
                if found:
                    return found
        return None

    def topo_order(self) -> list[str]:
        """Dependencies before dependents; alphabetical tie-break."""
        order: list[str] = []
        done: set[str] = set()

        def visit(n: str) -> None:
            if n in done:
                return
            for dep in sorted(self.repos[n].depends_on):
                visit(dep)
            done.add(n)
            order.append(n)

        for n in sorted(self.repos):
            visit(n)
        return order

    def transitive_deps(self, name: str) -> list[str]:
        seen: list[str] = []

        def visit(n: str) -> None:
            for dep in sorted(self.repos[n].depends_on):
                if dep not in seen:
                    seen.append(dep)
                    visit(dep)

        visit(name)
        return seen

    def dependents(self, name: str) -> list[str]:
        return sorted(n for n in self.repos
                      if name in self.transitive_deps(n))

    # -- readiness ---------------------------------------------------------
    def readiness(self, name: Optional[str] = None) -> dict[str, dict]:
        """Per-repo {ready, score, blockers} including inherited blockers."""
        out: dict[str, dict] = {}
        for n in self.topo_order():
            repo = self.repos[n]
            blockers = list(repo.own_blockers())
            for dep in repo.depends_on:
                if not out[dep]["ready"]:
                    blockers.append(f"{n}: dependency '{dep}' is not ready")
            passed = sum(1 for c in CHECKS if repo.readiness.get(c, False))
            out[n] = {"ready": not blockers,
                      "score": passed / len(CHECKS),
                      "classification": repo.classification,
                      "blockers": blockers}
        if name is not None:
            if name not in out:
                raise RegistryError(f"unknown repo: {name}")
            return {name: out[name]}
        return out

    def all_ready(self) -> bool:
        return all(v["ready"] for v in self.readiness().values())
