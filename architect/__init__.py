"""Architect multi-repo registry / graph / readiness (Division II).

Phase II adds scan.py: build the registry from real local checkouts
(read-only) instead of hand-written JSON alone.
"""
from .registry import CHECKS, Registry, RegistryError, Repo
from .scan import registry_document, scan_checkout, scan_checkouts

__all__ = ["CHECKS", "Registry", "RegistryError", "Repo",
           "registry_document", "scan_checkout", "scan_checkouts"]
__version__ = "0.2.0-div2-phase2"
