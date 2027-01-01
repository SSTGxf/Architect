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
