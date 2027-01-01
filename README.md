# Architect

<p align="center">
  <img src="https://img.shields.io/badge/STATUS-Planned-17b8a6?style=for-the-badge" alt="STATUS Planned" />
  <img src="https://img.shields.io/badge/PROJECT-Architect-64748b?style=for-the-badge" alt="PROJECT Architect" />
</p>

# Architect (Division II)

Multi-repo registry, dependency graph, and readiness CLI. Reads a registry
JSON only; never touches GitHub, the network, or repos on disk.

```sh
python3 -m architect --registry registry.div2.json list
python3 -m architect --registry registry.div2.json graph
python3 -m architect --registry registry.div2.json order
python3 -m architect --registry registry.div2.json readiness [--json] [REPO]
```

Exit codes: 0 ok/all ready, 2 readiness blockers, 1 error. A repo is ready
only if its own checks (`tests`, `docs`, `ci`, `license`, `builds_offline`)
pass and every dependency is ready. Cycles are reported with their path.

Tests: `python3 -m unittest discover -s tests`

## Phase II: scan real local checkouts

```sh
python3 -m architect scan atlas=D:\SSTGxf\atlas lazarus=D:\SSTGxf\project-lazarus \
    --depends architect:catalyst,atlas,zero --out registry.scanned.json
python3 -m architect --registry registry.scanned.json readiness
```

Scan is read-only: git branch/head/dirty state, file inventory, and
evidence for each readiness check. A scan does not build, so
`builds_offline` is never claimed from scan evidence alone.
