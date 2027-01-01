"""Phase II Architect scan tests over real (temp) local checkouts."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from architect import Registry, registry_document, scan_checkout, scan_checkouts
from architect.cli import main as cli_main


def make_checkout(root: Path, *, git=False, ci=True, license_=True):
    (root / "src").mkdir(parents=True)
    (root / "src" / "main.py").write_text("print('hi')\n")
    (root / "tests").mkdir()
    (root / "tests" / "test_main.py").write_text("def test_x(): pass\n")
    (root / "README.md").write_text("# demo\n")
    (root / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\n")
    if license_:
        (root / "LICENSE").write_text("MIT\n")
    if ci:
        workflows = root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "ci.yml").write_text("name: ci\n")
    (root / "build").mkdir()
    (root / "build" / "artifact.o").write_bytes(b"\x00" * 64)
    if git:
        subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(root), "config", "user.email",
                        "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(root), "config", "user.name",
                        "Test"], check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(root), "commit", "-qm", "init"],
                       check=True)


class ScanTest(unittest.TestCase):
    def test_scan_no_git_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "demo")
            make_checkout(root)
            result = scan_checkout(root)
            repo, ev = result["repo"], result["evidence"]
            self.assertEqual(repo.name, "demo")
            self.assertEqual(repo.classification, "real-checkout-no-git")
            self.assertIsNone(ev["git"])
            self.assertTrue(repo.readiness["tests"])
            self.assertTrue(repo.readiness["docs"])
            self.assertTrue(repo.readiness["ci"])
            self.assertTrue(repo.readiness["license"])
            # Scan alone never claims an offline build.
            self.assertFalse(repo.readiness["builds_offline"])
            self.assertIn("CMakeLists.txt", ev["build_files"])
            self.assertGreaterEqual(ev["source_files"], 2)
            # build/ artifacts are not inventoried as source.
            self.assertNotIn(".o", ev["extensions"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_scan_git_clean_then_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "demo")
            make_checkout(root, git=True)
            ev = scan_checkout(root)["evidence"]
            self.assertEqual(ev["classification"], "real-checkout-clean")
            self.assertEqual(ev["git"]["dirty_files"], 0)
            self.assertTrue(ev["git"]["head"])
            (root / "src" / "main.py").write_text("print('changed')\n")
            ev = scan_checkout(root)["evidence"]
            self.assertEqual(ev["classification"], "real-checkout-dirty")
            self.assertEqual(ev["git"]["dirty_files"], 1)

    def test_missing_checkout_raises(self):
        with self.assertRaises(FileNotFoundError):
            scan_checkout(Path("/nonexistent/checkout-xyz"))

    def test_scan_checkouts_dependencies_and_registry_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp, "a"), Path(tmp, "b")
            make_checkout(a)
            make_checkout(b, ci=False, license_=False)
            repos, evidence = scan_checkouts(
                [(a, None), (b, None)], {"b": ["a", "not-scanned"]})
            self.assertEqual(repos[1].depends_on, ["a"])
            document = registry_document(repos, evidence)
            registry_path = Path(tmp, "registry.json")
            registry_path.write_text(json.dumps(document))
            reg = Registry.load(registry_path)  # evidence key ignored
            self.assertEqual(reg.topo_order(), ["a", "b"])
            readiness = reg.readiness()
            self.assertFalse(readiness["b"]["ready"])
            self.assertTrue(any("ci" in x
                                for x in readiness["b"]["blockers"]))

    def test_cli_scan_writes_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "demo")
            make_checkout(root)
            out = Path(tmp, "scanned.json")
            code = cli_main(["scan", f"demo={root}", "--out", str(out)])
            self.assertEqual(code, 0)
            document = json.loads(out.read_text())
            self.assertEqual(document["repos"][0]["name"], "demo")
            self.assertEqual(document["evidence"][0]["classification"],
                             "real-checkout-no-git")
            # And the written registry feeds the Phase 1 commands.
            self.assertEqual(cli_main(["--registry", str(out), "list"]), 0)

    def test_cli_scan_missing_path_exit_1(self):
        self.assertEqual(cli_main(["scan", "/nonexistent/checkout-xyz"]), 1)


if __name__ == "__main__":
    unittest.main()
