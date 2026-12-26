#!/usr/bin/env python3
"""Tests of the hexide-unsafe-report skill: the scanner, the binary and header readers, the report.

Run: python3 plugins/hexide/tests/test_unsafe_report.py
"""
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/hexide-unsafe-report"
SCRIPTS = SKILL / "scripts"
SAMPLE = SKILL / "examples/sample"
EXPORTS = ["sample_close", "sample_open", "sample_read", "sample_version"]


def pe_with_exports(names):
    """The bytes of a small PE32+ file with one section, which exports `names` and has no version resource."""
    rva, raw = 0x1000, 0x200
    table = bytearray(40)
    pointers = len(table)
    strings = pointers + 4 * len(names)
    body = bytearray(strings)
    for index, name in enumerate(names):
        struct.pack_into("<I", body, pointers + 4 * index, rva + len(body))
        body += name.encode() + b"\0"
    struct.pack_into("<II", body, 24, len(names), 0)
    struct.pack_into("<I", body, 32, rva + pointers)
    header = bytearray(raw)
    header[:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, 0x80)
    header[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", header, 0x84, 0x8664, 1)
    struct.pack_into("<H", header, 0x80 + 20, 240)
    optional = 0x80 + 24
    struct.pack_into("<H", header, optional, 0x20B)
    struct.pack_into("<II", header, optional + 112, rva, len(body))
    section = optional + 240
    header[section:section + 8] = b".rdata\0\0"
    struct.pack_into("<IIII", header, section + 8, len(body), rva, len(body), raw)
    return bytes(header + body)


def run(script, *args):
    done = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    return done.returncode, json.loads(done.stdout)


class UnsafeReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for tool in ("sc-compose", "ast-grep", "cargo", "git"):
            if not shutil.which(tool):
                raise AssertionError(f"{tool} is not on PATH; see references/installation-and-troubleshooting.md")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.tmp.name) / "sample"
        shutil.copytree(SAMPLE, cls.repo)
        binary = Path(cls.tmp.name) / "sample.dll"
        binary.write_bytes(pe_with_exports(EXPORTS))
        code, out = run("abi_binary.py", "--binary", binary, "--library", "sample", "--spec-version", "2.1",
                        "--reported-version", "2.1.0.7", "--reported-by", "sample_version",
                        "--out-dir", cls.repo / ".sc/hexide/unsafe/binaries/sample/2.1")
        assert code == 0, out
        cls.facts = out["data"]["facts"]
        for command in (["init", "-q"], ["add", "."],
                        ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "sample"]):
            subprocess.run(["git", *command], cwd=cls.repo, check=True, capture_output=True)
        code, out = run("unsafe_report.py", "--repo", cls.repo)
        assert code == 0, out
        cls.run_dir = Path(out["data"]["report"]).parent
        cls.results = json.loads((cls.run_dir / "results.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def sites(self, file):
        return [s for s in self.results["scan"]["sites"] if s["file"] == file]

    def test_binary_facts_name_the_version_and_hash(self):
        facts = json.loads((self.repo / ".sc/hexide/unsafe/binaries/sample/2.1" / self.facts).read_text())
        self.assertEqual(facts["exports"], EXPORTS)
        self.assertEqual((facts["format"], facts["machine"]), ("PE32+", "x86_64"))
        self.assertEqual(self.facts, f"sample-2.1.0.7-{facts['sha256'][:8]}.json")
        self.assertNotIn(str(self.tmp.name), json.dumps(facts))

    def test_a_file_that_is_not_pe_is_refused(self):
        code, out = run("abi_binary.py", "--binary", SAMPLE / "Cargo.toml", "--library", "x", "--spec-version", "1")
        self.assertEqual((code, out["error"]["code"]), (2, "BINARY.UNSUPPORTED"))

    def test_every_kind_of_site_is_found(self):
        kinds = {(s["file"], s["kind"]) for s in self.results["scan"]["sites"]}
        for expected in (("src/ffi.rs", "extern_block"), ("src/ffi.rs", "block"), ("src/pool.rs", "impl"),
                         ("src/pool.rs", "block"), ("src/stray.rs", "block")):
            self.assertIn(expected, kinds)
        self.assertTrue(all(s["crate"] == "sample" for s in self.results["scan"]["sites"]))

    def test_unsafe_outside_a_declared_module_is_flagged(self):
        (site,) = self.sites("src/stray.rs")
        self.assertEqual(site["flags"], ["module not declared", "no SAFETY comment"])

    def test_a_block_without_a_safety_comment_is_flagged_and_test_code_is_not(self):
        flagged = [s for s in self.sites("src/ffi.rs") if s["flags"]]
        self.assertEqual([(s["flags"], "sample_reset" in s["code"]) for s in flagged], [(["no SAFETY comment"], True)])
        in_test = [s for s in self.sites("src/pool.rs") if s["in_test"]]
        self.assertEqual([s["flags"] for s in in_test], [[]])
        self.assertEqual(self.results["totals"]["flagged"], 2)

    def test_a_comment_above_the_statement_counts_and_one_further_up_is_a_note(self):
        by_code = {s["line"]: s for s in self.sites("src/ffi.rs") if "sample_read(self.0, 0" in s["code"]}
        first, second = (by_code[line] for line in sorted(by_code))
        self.assertEqual((first["flags"], first["notes"]), ([], []))
        self.assertEqual(second["flags"], [])
        self.assertEqual(second["notes"], ["SAFETY comment is 2 lines above, in the same function"])

    def test_the_interface_is_extracted_from_extern_blocks_and_lookups(self):
        (view,) = self.results["abi"]
        functions = {f["name"]: f for f in view["functions"]}
        self.assertEqual(sorted(functions), ["sample_close", "sample_flush", "sample_open", "sample_read", "sample_reset", "sample_sync"])
        self.assertEqual(functions["sample_sync"]["signature"], 'unsafe extern "C" fn(*mut c_void, u32) -> i32')
        self.assertEqual(functions["sample_flush"]["how"], "looked up by name")
        self.assertTrue(functions["sample_flush"]["optional"])
        self.assertIn("fn(*mut c_void) -> i32", functions["sample_flush"]["signature"])
        self.assertEqual(functions["sample_open"]["how"], "extern block")

    def test_declarations_are_compared_with_the_header(self):
        functions = {f["name"]: f for f in self.results["abi"][0]["functions"]}
        self.assertEqual(functions["sample_open"]["flags"], [])
        self.assertEqual(functions["sample_open"]["header"], "int32_t (const char *, void **)")
        self.assertEqual(functions["sample_reset"]["flags"], ["not in the header"])

    def test_declarations_are_compared_with_the_binary(self):
        (binary,) = self.results["abi"][0]["binaries"]
        self.assertEqual(binary["counts"], {"used": 3, "missing": 1, "absent": 2, "unused": 1})
        results = {r["name"]: r["result"] for r in binary["rows"]}
        self.assertEqual(results["sample_reset"], "declared but not exported")
        self.assertEqual(results["sample_flush"], "optional, absent")
        self.assertEqual(results["sample_version"], "exported, not used")

    def test_pages_are_named_by_library_interface_version_and_binary(self):
        (binary,) = self.results["abi"][0]["binaries"]
        pages = [self.run_dir / "report.html", self.run_dir / "abi/sample/2.1/interface.html",
                 self.run_dir / "abi/sample/2.1" / f"sample-2.1.0.7-{binary['sha256'][:8]}.html"]
        for page in pages:
            with self.subTest(page=page.name):
                root = ET.parse(page).getroot()
                self.assertEqual(root.tag, "html")
        text = pages[2].read_text()
        self.assertIn(binary["sha256"], text)
        self.assertIn("2.1.0.7", text)
        risks = ET.parse(pages[1]).getroot().findall(".//section")
        self.assertEqual([s.get("id") for s in risks], ["interface", "functions", "R1", "R2"])

    def test_the_family_index_lists_the_run(self):
        index = json.loads((self.run_dir.parent / "index.json").read_text())
        self.assertEqual([r["name"] for r in index["runs"]], [self.run_dir.name])
        self.assertEqual(index["runs"][0]["libraries"], ["sample 2.1"])
        self.assertTrue(self.run_dir.name.endswith(f"-v0.3.0-{self.results['revision'][:8]}"))

    def test_an_operation_with_a_safe_form_is_a_warning(self):
        (site,) = self.sites("src/stray.rs")
        self.assertEqual([w["text"] for w in site["warnings"]], ["unchecked access"])
        self.assertTrue(site["warnings"][0]["advice"])
        self.assertEqual(self.results["totals"]["warned"], 1)

    def test_a_plan_warns_on_every_site_of_its_module_and_an_accepted_pattern_does_not_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample"
            shutil.copytree(self.repo, repo, ignore=shutil.ignore_patterns("site"))
            modules = repo / ".sc/hexide/unsafe/modules.toml"
            modules.write_text(modules.read_text().replace(
                'purpose = "memory-primitive"', 'purpose = "memory-primitive"\nplan = "remove"\nplan_note = "Use a crate."')
                + '\n[[module]]\npath = "src/stray.rs"\npurpose = "memory-primitive"\nreason = "Measured."\n'
                  '[[module.accept]]\npattern = "unchecked-access"\nreason = "Measured: the check costs 3%."\n')
            code, out = run("unsafe_report.py", "--repo", repo, "--out", Path(tmp) / "out")
            self.assertEqual(code, 0, out)
            sites = json.loads(Path(out["data"]["results"]).read_text())["scan"]["sites"]
            modules.write_text(modules.read_text().replace('plan_note = "Use a crate."\n', ""))
            code, out = run("unsafe_scan.py", "--repo", repo)
        self.assertEqual((code, out["error"]["code"]), (2, "DATA.INVALID"))
        pool = [s for s in sites if s["file"] == "src/pool.rs"]
        self.assertTrue(all(s["warnings"] == [{"text": "to remove", "advice": "Use a crate."}] for s in pool), pool)
        (stray,) = [s for s in sites if s["file"] == "src/stray.rs"]
        self.assertEqual((stray["warnings"], stray["accepted"]),
                         ([], [{"text": "unchecked access", "reason": "Measured: the check costs 3%."}]))

    def test_a_data_file_with_an_unknown_purpose_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample"
            shutil.copytree(self.repo, repo, ignore=shutil.ignore_patterns("site"))
            modules = repo / ".sc/hexide/unsafe/modules.toml"
            modules.write_text(modules.read_text().replace('"memory-primitive"', '"speed"'))
            code, out = run("unsafe_scan.py", "--repo", repo)
        self.assertEqual((code, out["error"]["code"]), (2, "DATA.INVALID"))

    @unittest.skipUnless(shutil.which("clang"), "clang is not on PATH")
    def test_the_header_reader_lists_only_the_header_s_own_functions(self):
        code, out = run("abi_header.py", "--header", SAMPLE / "vendor/sample.h", "--library", "sample", "--spec-version", "2.1")
        self.assertEqual(code, 0, out)
        self.assertEqual([f["name"] for f in out["data"]["functions"]], EXPORTS)
        committed = json.loads((SAMPLE / ".sc/hexide/unsafe/headers/sample/2.1.json").read_text())
        self.assertEqual(out["data"], committed)


if __name__ == "__main__":
    unittest.main()
