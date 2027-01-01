"""Architect scan of real local checkouts (Genesis Phase II Division II).

Phase 1 Architect read a hand-written registry JSON and never touched a
repo on disk. Phase II scans the actual checkouts: git branch/head/dirty
state (read-only git queries), file inventory by kind, and evidence for
each readiness check. Evidence is reported as evidence: a ``tests/``
directory proves tests exist, not that they pass; ``builds_offline``
stays False from a scan alone because a scan does not build anything.
Nothing is written into the scanned checkouts, and GitHub/the network
are never touched.
"""
from __future__ import annotations

import subprocess
from collections import Counter
from pathlib import Path
from typing import Optional

from .registry import Repo

SKIP_DIRS = {".git", "__pycache__", "build", "build-pc", "node_modules",
             ".venv", "venv", "target", "out", ".idea", ".vs"}
SOURCE_EXTS = {".py", ".cpp", ".hpp", ".h", ".c", ".cc", ".rs", ".go",
               ".js", ".ts", ".cs", ".sh", ".ps1", ".cmake"}
BUILD_FILES = ("CMakeLists.txt", "pyproject.toml", "setup.py", "Cargo.toml",
               "go.mod", "package.json", "Makefile", "meson.build")
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")


def _git(path: Path, *args: str) -> Optional[str]:
    try:
        proc = subprocess.run(["git", "-C", str(path), *args],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def scan_checkout(path: Path, name: Optional[str] = None,
                  depends_on: Optional[list[str]] = None) -> dict:
    """Scan one checkout. Returns {repo: Repo, evidence: {...}}.

    Raises FileNotFoundError for a missing path; a non-git directory is
    a valid scan target (evidence records git: None)."""
    path = Path(path)
    if not path.is_dir():
        raise FileNotFoundError(f"checkout not found: {path}")
    name = name or path.name

    counts: Counter = Counter()
    total_files = 0
    total_bytes = 0
    for entry in path.rglob("*"):
        if any(part in SKIP_DIRS for part in entry.parts):
            continue
        if not entry.is_file():
            continue
        total_files += 1
        try:
            total_bytes += entry.stat().st_size
        except OSError:
            pass
        counts[entry.suffix.lower() or "(none)"] += 1
    source_files = sum(n for ext, n in counts.items() if ext in SOURCE_EXTS)

    has_tests = any((path / d).is_dir() for d in ("tests", "test")) or \
        any(path.glob("test_*.py")) or any(path.glob("*_test.go"))
    has_docs = (path / "README.md").exists() or (path / "docs").is_dir()
    ci_dir = path / ".github" / "workflows"
    has_ci = ci_dir.is_dir() and any(ci_dir.iterdir())
    has_license = any((path / n).exists() for n in LICENSE_NAMES)
    build_files = [n for n in BUILD_FILES if (path / n).exists()]
    build_files += [p.name for p in path.glob("*.sln")]

    git = None
    if (path / ".git").exists():
        dirty = _git(path, "status", "--porcelain")
        git = {"branch": _git(path, "rev-parse", "--abbrev-ref", "HEAD"),
               "head": _git(path, "rev-parse", "--short", "HEAD"),
               "dirty_files": len(dirty.splitlines()) if dirty else 0}

    readiness = {"tests": bool(has_tests), "docs": bool(has_docs),
                 "ci": bool(has_ci), "license": bool(has_license),
                 # A scan does not build; claiming offline buildability
                 # from file presence alone would be invented evidence.
                 "builds_offline": False}
    if git and git["dirty_files"]:
        classification = "real-checkout-dirty"
    elif git:
        classification = "real-checkout-clean"
    elif source_files:
        classification = "real-checkout-no-git"
    else:
        classification = "empty-or-data-only"

    notes_bits = [f"scanned {path}",
                  f"{total_files} files, {source_files} source",
                  "build system: " + (", ".join(build_files) or "none found"),
                  "builds_offline not claimed by scan (no build run)"]
    if git:
        notes_bits.append(f"git {git['branch']}@{git['head']} "
                          f"dirty={git['dirty_files']}")
    else:
        notes_bits.append("no .git")
    repo = Repo(name=name, path=str(path), classification=classification,
                depends_on=list(depends_on or []), readiness=readiness,
                notes="; ".join(notes_bits))
    evidence = {"name": name, "path": str(path), "git": git,
                "files": total_files, "bytes": total_bytes,
                "source_files": source_files,
                "extensions": dict(counts.most_common(12)),
                "build_files": build_files, "readiness": readiness,
                "classification": classification}
    return {"repo": repo, "evidence": evidence}


def scan_checkouts(specs: list[tuple[Path, Optional[str]]],
                   dependencies: Optional[dict[str, list[str]]] = None
                   ) -> tuple[list[Repo], list[dict]]:
    """Scan several checkouts. ``specs`` is [(path, name-or-None)];
    ``dependencies`` maps repo name -> dependency names (only kept when
    the dependency is also in the scanned set)."""
    dependencies = dependencies or {}
    scanned = [scan_checkout(path, name) for path, name in specs]
    names = {s["repo"].name for s in scanned}
    repos, evidence = [], []
    for s in scanned:
        repo = s["repo"]
        repo.depends_on = [d for d in dependencies.get(repo.name, [])
                           if d in names and d != repo.name]
        repos.append(repo)
        evidence.append(s["evidence"])
    return repos, evidence


def registry_document(repos: list[Repo], evidence: list[dict]) -> dict:
    """Registry JSON document loadable by Registry.load, with the scan
    evidence kept alongside (Registry ignores the extra key)."""
    return {
        "schema": "architect-registry/v1",
        "generated_by": "architect scan (local checkouts, read-only)",
        "repos": [{"name": r.name, "path": r.path,
                   "classification": r.classification,
                   "depends_on": r.depends_on, "readiness": r.readiness,
                   "notes": r.notes} for r in repos],
        "evidence": evidence,
    }
