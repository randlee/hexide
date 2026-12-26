#!/usr/bin/env python3
"""Render the unsafe report of a repository with sc-compose.

usage: unsafe_report.py --repo <repo root> [--out <dir>]

Scans the repository (unsafe_scan.py), joins the facts kept under <repo>/.sc/hexide/unsafe/
(binaries/<library>/<interface version>/*.json from abi_binary.py, headers/<library>/<interface
version>.json from abi_header.py), compares them, and writes one run folder under `reports_dir`
(default site/reports/unsafe) or --out:

  <run>/report.html                                        the repository: unsafe per crate
  <run>/abi/<library>/<interface version>/interface.html   one external C library, one version
  <run>/abi/<library>/<interface version>/<binary>.html    one binary of it, by version and hash
  <run>/results.json                                        everything the pages were rendered from

Each panel is an XHTML fragment and each page an HTML file that holds its panels; both are rendered
by `sc-compose render` and must be well-formed. The family's
index.html and index.json are regenerated from every run's results.json. Prints one JSON envelope
{success, data, error}; exit 0 when the report was written, 2 on any error. No model call.
"""
import argparse
import datetime as dt
import html
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unsafe_scan  # noqa: E402

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
DEFAULT_REPORTS_DIR = "site/reports/unsafe"
SCHEMA = "hexide-unsafe-report/1"
NEEDS_SAFETY = ("block", "function", "impl", "trait")


class ReportError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def render(template, variables, out):
    var_file = out.with_name(out.name + ".vars.json")
    var_file.write_text(json.dumps(variables, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run(["sc-compose", "render", "--root", str(TEMPLATES), "--file", str(TEMPLATES / template),
                           "--var-file", str(var_file), "--output", str(out)], capture_output=True, text=True)
    var_file.unlink()
    if done.returncode:
        raise ReportError("RENDER.FAILED", f"sc-compose render {template}: {done.stdout}{done.stderr}")
    try:
        ET.parse(out)
    except ET.ParseError as e:
        raise ReportError("RENDER.NOT_WELL_FORMED", f"{out}: {e}") from e
    return out.read_text(encoding="utf-8")


def facts_files(folder, schema):
    found = []
    for path in sorted(folder.rglob("*.json")) if folder.is_dir() else []:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("schema") != schema:
            raise ReportError("DATA.INVALID", f"{path.name}: schema is not {schema}")
        found.append(doc)
    return found


def flag_sites(scan):
    for site in scan["sites"]:
        flags = []
        if not site["in_test"]:
            if site["module"] is None:
                flags.append("module not declared")
            # An unsafe fn of a trait impl takes its contract from the trait, so it needs no comment.
            if site["kind"] in NEEDS_SAFETY and not site["safety"] and not site["in_trait_impl"]:
                flags.append("no SAFETY comment")
        site["flags"] = flags
        warnings = [{"text": p["title"], "advice": p["advice"]} for p in site["patterns"] if not p["accepted"]]
        if site["plan"] != "keep":
            warnings.append({"text": f"to {site['plan']}", "advice": site["plan_note"]})
        site["warnings"] = warnings
        site["accepted"] = [{"text": p["title"], "reason": p["accepted"]} for p in site["patterns"] if p["accepted"]]
        site["notes"] = [f"SAFETY comment is {site['safety_lines_above']} lines above, in the same function"] if site["safety_lines_above"] else []


def parameter_count(signature):
    """The number of parameters in `fn(a, b) -> c`; None when the text has no parameter list."""
    start = signature.find("(")
    end = signature.rfind(")", 0, signature.find("->") if "->" in signature else len(signature))
    if start < 0 or end < start:
        return None
    return len([p for p in signature[start + 1:end].split(",") if p.strip()])


def compare(library, header, binaries):
    """Adds the header's type and the flags to each declared function, and a row set per binary."""
    by_header = {f["name"]: f for f in header["functions"]} if header else {}
    for function in library["functions"]:
        flags = []
        if not function["signature"]:
            flags.append("signature not found")
        if header:
            known = by_header.get(function["name"])
            function["header"] = known["type"] if known else ""
            if not known:
                flags.append("not in the header")
            elif function["signature"] and parameter_count(function["signature"]) != len(known["parameters"]):
                flags.append("parameter count differs")
        function["flags"] = flags
    declared = {f["name"]: f for f in library["functions"]}
    for binary in binaries:
        exported, rows = set(binary["exports"]), []
        counts = {"used": 0, "missing": 0, "absent": 0, "unused": 0}
        for name in sorted(set(declared) | exported):
            ours, theirs = name in declared, name in exported
            if ours and theirs:
                result, key = "used", "used"
            elif ours and declared[name]["optional"]:
                result, key = "optional, absent", "absent"
            elif ours:
                result, key = "declared but not exported", "missing"
            else:
                result, key = "exported, not used", "unused"
            counts[key] += 1
            rows.append({"name": name, "declared": "yes" if ours else "no", "exported": "yes" if theirs else "no",
                         "result": result, "flag": key == "missing"})
        binary["rows"], binary["counts"] = rows, counts
        binary["version"] = binary["file_version"] or binary.get("reported_version") or "unversioned"
        binary["page"] = f"{Path(binary['file']).stem}-{binary['version']}-{binary['sha256'][:8]}.html"
        binary["string_rows"] = [{"key": k, "value": v} for k, v in sorted(binary.get("strings", {}).items())]


def crate_rows(scan):
    rows = []
    for crate in scan["crates"]:
        sites = [s for s in scan["sites"] if s["crate"] == crate["name"]]
        if not sites:
            continue
        modules = [m for m in scan["modules"] if any(s["module"] == m["path"] for s in sites)]
        rows.append({**crate, "sites": len(sites), "test": sum(s["in_test"] for s in sites),
                     "production": sum(not s["in_test"] for s in sites),
                     "flagged": sum(bool(s["flags"]) for s in sites), "modules": modules,
                     "warned": sum(bool(s["warnings"]) for s in sites),
                     "purposes": ", ".join(sorted({s["purpose"] or "not declared" for s in sites if not s["in_test"]})) or "test only"})
    return rows


def write_page(target, page, panels):
    target.parent.mkdir(parents=True, exist_ok=True)
    render("unsafe-page.html.j2", {"page": page, "panels": panels}, target)


def build(repo, out):
    if not shutil.which("sc-compose"):
        raise ReportError("DEPENDENCY.SC_COMPOSE", "sc-compose is not on PATH; see references/installation-and-troubleshooting.md")
    scan = unsafe_scan.scan(repo)
    flag_sites(scan)
    data = repo / ".sc/hexide/unsafe"
    all_binaries = facts_files(data / "binaries", "hexide-unsafe-binary/1")
    all_headers = facts_files(data / "headers", "hexide-unsafe-header/1")
    now = dt.datetime.now(dt.timezone.utc)
    base = out or repo / DEFAULT_REPORTS_DIR
    name = f"{now:%Y%m%dT%H%M%SZ}-v{scan['version']}-{scan['revision'][:8]}"
    run = base / name
    if run.exists():
        raise ReportError("REPORT.EXISTS", f"{run} already exists")
    generated = f"{now:%Y-%m-%d %H:%M} UTC"
    foot = f"Rendered by unsafe_report.py with sc-compose from {name}/results.json. Nothing on this page is written by hand."
    subtitle = f"{scan['repo']} @ {scan['revision']} · version {scan['version']}"
    views, library_rows = [], []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for library in scan["libraries"]:
            binaries = [b for b in all_binaries if b["library"] == library["id"]]
            versions = sorted({library["spec_version"]} | {b["spec_version"] for b in binaries})
            risks = library.get("risk", [])
            for version in versions:
                mine = [b for b in binaries if b["spec_version"] == version]
                header = next((h for h in all_headers if h["library"] == library["id"] and h["spec_version"] == version), None)
                functions = json.loads(json.dumps(library["functions"]))
                view_library = {**library, "functions": functions}
                compare(view_library, header, mine)
                folder = Path("abi") / library["id"] / version
                view = {"spec_version": version, "declared_for": library["spec_version"], "functions": len(functions),
                        "optional": sum(f["optional"] for f in functions), "header": header,
                        "function_flags": sum(bool(f["flags"]) for f in functions),
                        "binaries": [{"file": b["file"], "version": b["version"], "sha256": b["sha256"], "href": b["page"],
                                      "exports": len(b["exports"]), "missing": b["counts"]["missing"]} for b in mine]}
                panels = [{"anchor": "interface", "nav": "Interface",
                           "html": render("abi-summary-panel.xhtml.j2", {"library": library, "view": view}, work / "a.xhtml")},
                          {"anchor": "functions", "nav": "Functions",
                           "html": render("abi-functions-panel.xhtml.j2", {"functions": functions, "view": view}, work / "f.xhtml")}]
                for risk in risks:
                    panels.append({"anchor": risk["id"], "nav": risk["id"],
                                   "html": render("risk-panel.xhtml.j2", {"risk": risk}, work / "r.xhtml")})
                back = [{"href": "../../../report.html", "text": "Repository report"}]
                write_page(run / folder / "interface.html",
                           {"title": f"{library['title']} {version}", "eyebrow": "unsafe report · external C library",
                            "generated": generated, "subtitle": subtitle, "foot": foot,
                            "links": back + [{"href": b["page"], "text": f"{b['file']} {b['version']}"} for b in mine]}, panels)
                for binary in mine:
                    seen = [r for r in risks if binary["file"] in r.get("seen_in", "")]
                    panels = [{"anchor": "binary", "nav": "Binary",
                               "html": render("binary-panel.xhtml.j2", {"binary": binary, "library": library}, work / "b.xhtml")},
                              {"anchor": "exports", "nav": "Declared against exported",
                               "html": render("binary-functions-panel.xhtml.j2", {"rows": binary["rows"], "counts": binary["counts"]}, work / "e.xhtml")}]
                    for risk in seen:
                        panels.append({"anchor": risk["id"], "nav": risk["id"],
                                       "html": render("risk-panel.xhtml.j2", {"risk": risk}, work / "r.xhtml")})
                    write_page(run / folder / binary["page"],
                               {"title": f"{binary['file']} {binary['version']}", "eyebrow": "unsafe report · binary",
                                "generated": generated, "subtitle": subtitle, "foot": foot,
                                "links": back + [{"href": "interface.html", "text": f"{library['title']} {version}"}]}, panels)
                views.append({"library": library["id"], "spec_version": version, "page": (folder / "interface.html").as_posix(),
                              "functions": functions, "header": header and {k: header[k] for k in ("file", "sha256")},
                              "binaries": mine})
                library_rows.append({"id": library["id"], "title": library["title"], "spec_version": version,
                                     "href": (folder / "interface.html").as_posix(), "functions": len(functions),
                                     "binaries": len(mine), "risks": len(risks), "approved": library.get("approved", ""),
                                     "open": sum(r.get("status") != "mitigated" for r in risks)})
        crates = crate_rows(scan)
        sites = scan["sites"]
        totals = {"sites": len(sites), "crates": len(crates), "all_crates": len(scan["crates"]),
                  "test": sum(s["in_test"] for s in sites), "production": sum(not s["in_test"] for s in sites),
                  "flagged": sum(bool(s["flags"]) for s in sites), "warned": sum(bool(s["warnings"]) for s in sites)}
        panels = [{"anchor": "summary", "nav": "Summary",
                   "html": render("summary-panel.xhtml.j2", {"scan": scan, "totals": totals, "crates": crates,
                                                              "libraries": library_rows}, work / "s.xhtml")}]
        for crate in crates:
            mine = [s for s in sites if s["crate"] == crate["name"]]
            panels.append({"anchor": f"crate-{crate['name']}", "nav": crate["name"],
                           "html": render("crate-panel.xhtml.j2", {"crate": crate, "sites": mine}, work / "c.xhtml")})
        write_page(run / "report.html",
                   {"title": f"Unsafe code: {scan['repo']}", "eyebrow": "unsafe report · repository", "generated": generated,
                    "subtitle": subtitle, "foot": foot,
                    "links": [{"href": l["href"], "text": f"{l['id']} {l['spec_version']}"} for l in library_rows]}, panels)
    results = {"schema": SCHEMA, "name": name, "generated": generated, "repo": scan["repo"], "revision": scan["revision"],
               "version": scan["version"], "totals": totals, "libraries": library_rows, "scan": scan, "abi": views}
    (run / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_index(base)
    return {"report": str(run / "report.html"), "results": str(run / "results.json"), "sites": totals["sites"],
            "flagged": totals["flagged"], "warned": totals["warned"], "abi_pages": [v["page"] for v in views]}


def write_index(base):
    runs = []
    for path in sorted(base.glob("*/results.json"), reverse=True):
        doc = json.loads(path.read_text(encoding="utf-8"))
        runs.append({"name": doc["name"], "generated": doc["generated"], "revision": doc["revision"], "version": doc["version"],
                     "sites": doc["totals"]["sites"], "flagged": doc["totals"]["flagged"], "warned": doc["totals"].get("warned", 0),
                     "libraries": [f"{l['id']} {l['spec_version']}" for l in doc["libraries"]]})
    (base / "index.json").write_text(json.dumps({"schema": "hexide-unsafe-index/1", "runs": runs}, indent=1) + "\n", encoding="utf-8")
    items = "\n".join(
        f'<li><a href="{html.escape(r["name"])}/report.html">{html.escape(r["generated"])} · v{html.escape(r["version"])} · '
        f'{html.escape(r["revision"][:8])}</a>: {r["sites"]} sites, {r["flagged"]} flagged, {r["warned"]} with warnings; '
        f'{html.escape(", ".join(r["libraries"]) or "no library")}</li>' for r in runs)
    (base / "index.html").write_text(f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>unsafe reports</title></head><body><h1>unsafe reports</h1>\n<ul>\n{items}\n</ul>\n</body></html>\n",
                                     encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        data = build(args.repo.resolve(), args.out)
    except (ReportError, unsafe_scan.ScanError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": e.code, "message": str(e)}}))
        return 2
    except (OSError, json.JSONDecodeError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": "SCRIPT.IO", "message": str(e)}}))
        return 2
    print(json.dumps({"success": True, "data": data, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
