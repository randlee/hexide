#!/usr/bin/env python3
"""Render a hexide-reviewer result as an XHTML report with sc-compose.

usage: hexide_report.py --review <review.json> --repo <repo root> [--out <dir>] [--subject <name>]

The review is the agent's fenced JSON (envelope or its `data`). The report goes to `reports_dir` from
<repo>/.sc/hexide/settings.yaml (default site/reports/hexide), or to --out. Each panel and the page are
rendered by `sc-compose render`; every output must be well-formed XML. Prints one JSON envelope
{success, data, error}; exit 0 when the report was written, 2 on any error. No model call.
"""
import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
DEFAULT_REPORTS_DIR = "site/reports/hexide"
KINDS = ("violation", "simplification", "extensibility", "question")
REPLY = "Reply e.g.: accept F1-F4, reject F5, change F6 to: <text>"


class ReportError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def reports_dir(repo: Path) -> Path:
    settings = repo / ".sc/hexide/settings.yaml"
    if not settings.is_file():
        return repo / DEFAULT_REPORTS_DIR
    try:
        import yaml
    except ImportError as e:
        raise ReportError("DEPENDENCY.PYYAML", f"{settings} exists but PyYAML is not installed") from e
    data = yaml.safe_load(settings.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ReportError("SETTINGS.INVALID", f"{settings} is not a mapping")
    return repo / data.get("reports_dir", DEFAULT_REPORTS_DIR)


def load_review(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    review = doc.get("data") if isinstance(doc, dict) and "success" in doc else doc
    if not isinstance(review, dict) or review.get("schema") not in ("hexide-review/1", "hexide-review/2"):
        raise ReportError("REVIEW.INVALID", "expected a hexide-review/1 or /2 result")
    for key in ("repo", "revision", "scope", "findings"):
        if key not in review:
            raise ReportError("REVIEW.INVALID", f"review has no {key}")
    for f in review["findings"]:
        missing = [k for k in ("id", "kind", "rule", "file", "line", "evidence", "why", "fix") if k not in f]
        if missing or f["kind"] not in KINDS:
            raise ReportError("REVIEW.INVALID", f"finding {f.get('id', '?')}: missing {missing} or unknown kind")
    return review


def render(template: str, variables: dict, out: Path) -> str:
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


def stamped_name(base: Path, subject: str, now: dt.datetime) -> str:
    stem = f"{now:%Y%m%d-%H%M%S}-review-{re.sub(r'[^A-Za-z0-9._-]+', '-', subject).strip('-') or 'scope'}"
    name, n = stem, 2
    while (base / f"{name}.html").exists() or (base / name).exists():
        name, n = f"{stem}-{n}", n + 1
    return name


def add_to_index(base: Path, name: str, title: str) -> None:
    index = base / "index.html"
    entry = f'<li><a href="{name}.html">{title}</a></li>'
    if not index.exists():
        index.write_text(f"<!DOCTYPE html>\n<html><body><h1>hexide reviews</h1>\n<ul>\n{entry}\n</ul>\n</body></html>\n",
                         encoding="utf-8")
        return
    text = index.read_text(encoding="utf-8")
    if "<ul>" not in text:
        raise ReportError("INDEX.INVALID", f"{index} has no <ul> list")
    index.write_text(text.replace("<ul>", f"<ul>\n{entry}", 1), encoding="utf-8")


def build(review_path: Path, repo: Path, out: Path | None, subject: str | None) -> dict:
    if not shutil.which("sc-compose"):
        raise ReportError("DEPENDENCY.SC_COMPOSE", "sc-compose is not on PATH; see references/installation-and-troubleshooting.md")
    review = load_review(review_path)
    base = out or reports_dir(repo)
    base.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    name = stamped_name(base, subject or (review["scope"][0] if review["scope"] else "scope"), now)
    folder = base / name
    (folder / "sources").mkdir(parents=True)
    shutil.copy2(review_path, folder / "sources" / "review.json")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        counts = [{"kind": k, "n": sum(1 for f in review["findings"] if f["kind"] == k)} for k in KINDS]
        panels = [{"anchor": "summary", "nav": "Summary",
                   "html": render("summary-panel.xhtml.j2", {"review": review, "counts": counts}, work / "summary.xhtml")}]
        for f in review["findings"]:
            html = render("finding-panel.xhtml.j2",
                          {"finding": f, "review": review, "finding_json": json.dumps(f, ensure_ascii=False)},
                          work / f"{f['id']}.xhtml")
            panels.append({"anchor": f["id"], "nav": f["id"], "html": html})
        title = f"Hexide review: {review['repo']} @ {review['revision'][:12]}"
        page = {"title": title, "generated": f"{now:%Y-%m-%d %H:%M} UTC", "reply": REPLY,
                "foot": f"Rendered by hexide_report.py with sc-compose. Sources: {name}/sources/review.json"}
        target = base / f"{name}.html"
        render("report-page.xhtml.j2", {"page": page, "panels": panels}, target)
    add_to_index(base, name, title)
    return {"report": str(target), "sources": str(folder / "sources"), "findings": len(review["findings"])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--subject")
    args = parser.parse_args(argv)
    try:
        data = build(args.review, args.repo, args.out, args.subject)
    except ReportError as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": e.code, "message": str(e)}}))
        return 2
    except (OSError, json.JSONDecodeError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": "SCRIPT.IO", "message": str(e)}}))
        return 2
    print(json.dumps({"success": True, "data": data, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
