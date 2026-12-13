"""The hexide plugin: agents render from shared fragments, and a review renders as a well-formed report.

Run: python3 -m unittest discover -s plugins/hexide/tests
Needs the sc-compose CLI on PATH. A missing CLI fails the tests; it never skips them. No model call, no network.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills/hexide-reviewing"
REPORT = SKILL / "scripts/hexide_report.py"
EXAMPLE = SKILL / "examples/review.json"
RENDER = PLUGIN.parents[1] / "scripts/render-hexide-agents.py"
XHTML = "{http://www.w3.org/1999/xhtml}"


def body(fragment: Path) -> str:
    """A fragment's text without its sc-compose frontmatter."""
    return fragment.read_text(encoding="utf-8").split("---\n", 2)[2].strip()


def registry() -> dict:
    """{agent: version}, read by the render script so the registry and the version are read in one place."""
    spec = importlib.util.spec_from_file_location("render_hexide_agents", RENDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {name: module.version() for name in module.agents()}


class Plugin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("sc-compose"):
            raise AssertionError("sc-compose is not on PATH; install it (references/installation-and-troubleshooting.md)")

    def run_report(self, review: Path, repo: Path):
        done = subprocess.run([sys.executable, str(REPORT), "--review", str(review), "--repo", str(repo)],
                              capture_output=True, text=True)
        return done.returncode, json.loads(done.stdout)

    def test_agents_render_from_fragments(self):
        fragments = sorted((PLUGIN / "fragments").glob("*.md"))
        for name, version in registry().items():
            with self.subTest(agent=name):
                done = subprocess.run(["sc-compose", "render", "--root", str(PLUGIN), "--file",
                                       str(PLUGIN / f"agents/{name}.md.j2"), "--var", f"version={version}"],
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
                text = done.stdout
                self.assertTrue(text.startswith(f"---\nname: {name}\nversion: {version}\n"), text[:80])
                for section in ("## Purpose", "## Inputs", "## Execution Steps", "## Output Format",
                                "## Error Handling", "## Constraints"):
                    self.assertIn(section, text)
                self.assertEqual(text.count(body(PLUGIN / "fragments/hexide-definition.md")), 1)
                for f in fragments:
                    self.assertLessEqual(text.count(body(f)), 1, f.name)
                self.assertLess(len(text.encode()), 8 * 1024, "agent prompt over 8 KB")

    def test_committed_agents_match_a_fresh_render(self):
        done = subprocess.run([sys.executable, str(RENDER), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_report_has_a_panel_per_finding_and_is_well_formed(self):
        review = json.loads(EXAMPLE.read_text(encoding="utf-8"))["data"]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_report(EXAMPLE, Path(tmp))
            self.assertEqual(code, 0, out)
            page = ET.parse(out["data"]["report"]).getroot()
            shown = [s.get("data-finding") for s in page.iter(f"{XHTML}section") if s.get("data-finding")]
            self.assertEqual(shown, [f["id"] for f in review["findings"]])
            self.assertTrue((Path(out["data"]["sources"]) / "review.json").is_file())
            index = (Path(tmp) / "site/reports/hexide/index.html").read_text(encoding="utf-8")
            self.assertIn(Path(out["data"]["report"]).name, index)

    def test_a_second_report_gets_a_new_name_and_both_are_indexed(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_report(EXAMPLE, Path(tmp))[1]["data"]["report"]
            second = self.run_report(EXAMPLE, Path(tmp))[1]["data"]["report"]
            self.assertNotEqual(first, second)
            index = (Path(tmp) / "site/reports/hexide/index.html").read_text(encoding="utf-8")
            self.assertEqual(index.count("<li>"), 2)
            self.assertLess(index.index(Path(second).name), index.index(Path(first).name), "newest first")

    def test_an_unknown_finding_kind_is_refused(self):
        doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        doc["data"]["findings"][0]["kind"] = "style"
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(doc), encoding="utf-8")
            code, out = self.run_report(bad, Path(tmp))
            self.assertEqual(code, 2)
            self.assertEqual(out["error"]["code"], "REVIEW.INVALID")


if __name__ == "__main__":
    unittest.main()
