import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from architect import Registry, RegistryError, Repo

ALL = {"tests": True, "docs": True, "ci": True, "license": True,
       "builds_offline": True}


def repo(name, deps=(), **readiness):
    r = dict(ALL); r.update(readiness)
    return Repo(name=name, depends_on=list(deps), readiness=r)


class TestRegistry(unittest.TestCase):
    def test_topo_order_deps_first(self):
        reg = Registry([repo("app", ["lib", "util"]), repo("lib", ["util"]),
                        repo("util")])
        order = reg.topo_order()
        self.assertLess(order.index("util"), order.index("lib"))
        self.assertLess(order.index("lib"), order.index("app"))
        self.assertEqual(reg.transitive_deps("app"), ["lib", "util"])
        self.assertEqual(reg.dependents("util"), ["app", "lib"])

    def test_cycle_named(self):
        with self.assertRaises(RegistryError) as cm:
            Registry([repo("a", ["b"]), repo("b", ["a"])])
        self.assertIn("a -> b -> a", str(cm.exception))

    def test_unknown_self_and_duplicate(self):
        with self.assertRaises(RegistryError):
            Registry([repo("a", ["ghost"])])
        with self.assertRaises(RegistryError):
            Registry([repo("a", ["a"])])
        with self.assertRaises(RegistryError):
            Registry([repo("a"), repo("a")])
        with self.assertRaises(RegistryError):
            Registry([Repo(name="a", readiness={"vibes": True})])

    def test_readiness_inherits_blockers(self):
        reg = Registry([repo("app", ["lib"]), repo("lib", ci=False)])
        result = reg.readiness()
        self.assertFalse(result["lib"]["ready"])
        self.assertFalse(result["app"]["ready"])       # inherited
        self.assertTrue(any("dependency 'lib'" in b
                            for b in result["app"]["blockers"]))
        self.assertEqual(result["app"]["score"], 1.0)  # own checks all pass
        self.assertFalse(reg.all_ready())
        self.assertTrue(Registry([repo("x")]).all_ready())

    def test_div2_sample_registry(self):
        reg = Registry.load(ROOT / "registry.div2.json")
        self.assertEqual(set(reg.repos),
                         {"catalyst", "atlas", "zero", "architect"})
        order = reg.topo_order()
        self.assertEqual(order[-1], "architect")
        result = reg.readiness()
        self.assertTrue(result["atlas"]["ready"])
        self.assertFalse(result["architect"]["ready"])  # ci/license blockers


class TestCli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "architect", "--registry",
             str(ROOT / "registry.div2.json"), *args],
            cwd=ROOT, capture_output=True, text=True)

    def test_list_graph_order_json(self):
        out = self.run_cli("--json", "list")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(json.loads(out.stdout)), 4)
        out = self.run_cli("order")
        self.assertEqual(out.stdout.strip().splitlines()[-1], "architect")
        out = self.run_cli("graph")
        self.assertIn("architect -> catalyst, atlas, zero", out.stdout)

    def test_readiness_exit_codes(self):
        out = self.run_cli("readiness")
        self.assertEqual(out.returncode, 2)             # blockers present
        self.assertIn("BLOCKED", out.stdout)
        out = self.run_cli("readiness", "atlas")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("READY", out.stdout)
        out = self.run_cli("readiness", "nope")
        self.assertEqual(out.returncode, 1)

    def test_bad_registry_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text('{"repos": [{"name": "a", "depends_on": ["b"]}]}')
            out = subprocess.run(
                [sys.executable, "-m", "architect", "--registry", str(p),
                 "list"], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("unknown repo 'b'", out.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
