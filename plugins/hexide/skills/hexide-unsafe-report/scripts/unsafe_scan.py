#!/usr/bin/env python3
"""Find every use of unsafe in a Rust repository, and the C interface each library module declares.

usage: unsafe_scan.py --repo <repo root> [--out <scan.json>]

Syntax-aware: the sites come from ast-grep's parse of the source, never from a text search. Reads
<repo>/.sc/hexide/unsafe/modules.toml (which modules may hold unsafe, and why) and
<repo>/.sc/hexide/unsafe/libraries/*.toml (one per external C library). Prints one JSON envelope
{success, data, error}; with --out the data is written there and the envelope names the file.
Exit 0 on success, 2 on any error. No model call.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

SCHEMA = "hexide-unsafe-scan/1"
SITE_RULES = """
id: block
language: rust
rule: {kind: unsafe_block}
---
id: function
language: rust
rule: {kind: function_item}
---
id: impl
language: rust
rule: {kind: impl_item}
---
id: trait
language: rust
rule: {kind: trait_item}
---
id: extern_block
language: rust
rule: {kind: foreign_mod_item}
---
id: module
language: rust
rule: {kind: mod_item}
---
id: inner_attribute
language: rust
rule: {kind: inner_attribute_item}
---
id: statement
language: rust
rule:
  any: [{kind: let_declaration}, {kind: expression_statement}]
  has: {kind: unsafe_block, stopBy: end}
---
id: call
language: rust
rule: {kind: call_expression, has: {kind: unsafe_block, stopBy: end}}
---
id: asm
language: rust
rule:
  any:
    - pattern: asm!($$$A)
    - pattern: std::arch::asm!($$$A)
    - pattern: core::arch::asm!($$$A)
    - pattern: global_asm!($$$A)
    - pattern: std::arch::global_asm!($$$A)
    - pattern: core::arch::global_asm!($$$A)
"""
ABI_RULES = """
id: extern_function
language: rust
rule: {kind: function_signature_item, inside: {kind: foreign_mod_item, stopBy: end}}
---
id: alias
language: rust
rule: {kind: type_item, has: {kind: function_type, stopBy: end}}
---
id: field
language: rust
rule: {kind: field_declaration}
---
id: initializer
language: rust
rule: {kind: field_initializer}
"""
PATTERNS = Path(__file__).resolve().parents[1] / "patterns.toml"
PLANS = ("keep", "reduce", "remove")
KIND_TITLES = {"block": "unsafe block", "function": "unsafe fn", "impl": "unsafe impl", "trait": "unsafe trait",
               "extern_block": "extern block", "asm": "inline assembly"}


class ScanError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run(command, cwd):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise ScanError("TOOL.FAILED", f"{command[0]} {command[1]}: {done.stderr.strip()[:400]}")
    return done.stdout


def matches(rules, repo, paths):
    if not paths:
        return []
    out = run(["ast-grep", "scan", "--inline-rules", rules, "--json=compact", *paths], repo)
    return json.loads(out or "[]")


def crates(repo):
    meta = json.loads(run(["cargo", "metadata", "--no-deps", "--format-version", "1"], repo))
    found = []
    for package in meta["packages"]:
        folder = Path(package["manifest_path"]).parent.resolve()
        found.append({"name": package["name"], "version": package["version"],
                      "path": folder.relative_to(repo).as_posix() if folder != repo else "."})
    return sorted(found, key=lambda c: c["name"])


def crate_of(path, all_crates):
    best = None
    for crate in all_crates:
        prefix = "" if crate["path"] == "." else crate["path"] + "/"
        if path.startswith(prefix) and (best is None or len(crate["path"]) > len(best["path"])):
            best = crate
    return best["name"] if best else None


def comment_above(lines, line):
    """The run of `//` lines that ends just above `line` (0-based), joined, with any attribute lines
    between them left out; '' when there is none."""
    found = []
    at = line - 1
    while at >= 0 and lines[at].strip().startswith(("//", "#[")):
        if lines[at].strip().startswith("//"):
            found.append(lines[at].strip().lstrip("/!").strip())
        at -= 1
    return " ".join(reversed(found))


NEAR = 8


def safety_near(lines, line, first):
    """A SAFETY comment that starts within NEAR lines above `line` without touching it, and not above
    line `first` (the start of the function around the site): its text and how many lines above it
    starts; ('', 0) when there is none."""
    for at in range(line - 1, max(line - 1 - NEAR, first - 1, -1), -1):
        text = lines[at].strip()
        if text.startswith("//") and "SAFETY" in text.upper():
            found = []
            while at < line and lines[at].strip().startswith("//"):
                found.append(lines[at].strip().lstrip("/!").strip())
                at += 1
            return " ".join(found), line - (at - len(found))
    return "", 0


def anchor(line, end, around, statements, calls, blocks, kind):
    """The line a SAFETY comment may also stand above: the start of the smallest statement that holds
    the site; without one, of the largest call in the same function that holds it. Inline assembly
    takes the unsafe block it is in. `line` when there is none."""
    def holding(ranges):
        return [(a, b) for a, b in ranges if a <= line and end <= b and a >= around and (a, b) != (line, end)]
    if kind == "asm":
        found = holding(blocks)
        return min(found, key=lambda r: r[1] - r[0])[0] if found else line
    found = holding(statements)
    if found:
        return min(found, key=lambda r: r[1] - r[0])[0]
    found = holding(calls)
    return max(found, key=lambda r: r[1] - r[0])[0] if found else line


def is_unsafe(rule, text):
    if rule in ("block", "extern_block", "asm"):
        return True
    keyword = {"function": "fn", "impl": "impl", "trait": "trait"}[rule]
    head = text.split("{", 1)[0].split("(", 1)[0].split()
    return keyword in head and "unsafe" in head[:head.index(keyword)]


def load_toml(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ScanError("DATA.INVALID", f"{path}: {e}") from e


def load_data(repo):
    base = repo / ".sc/hexide/unsafe"
    modules, libraries = [], []
    if (base / "modules.toml").is_file():
        doc = load_toml(base / "modules.toml")
        if doc.get("schema") != "hexide-unsafe-modules/1":
            raise ScanError("DATA.INVALID", "modules.toml: schema is not hexide-unsafe-modules/1")
        for m in doc.get("module", []):
            missing = [k for k in ("path", "purpose", "reason") if not m.get(k)]
            if missing or m["purpose"] not in ("interface", "memory-primitive", "test-support"):
                raise ScanError("DATA.INVALID", f"modules.toml: module {m.get('path', '?')}: missing {missing} or unknown purpose")
            if m.get("plan", "keep") not in PLANS or (m.get("plan", "keep") != "keep" and not m.get("plan_note")):
                raise ScanError("DATA.INVALID", f"modules.toml: module {m['path']}: plan is one of {PLANS}, and reduce or remove needs plan_note")
            if any(not a.get("pattern") or not a.get("reason") for a in m.get("accept", [])):
                raise ScanError("DATA.INVALID", f"modules.toml: module {m['path']}: each accept needs pattern and reason")
            modules.append(m)
    for path in sorted((base / "libraries").glob("*.toml")):
        doc = load_toml(path)
        missing = [k for k in ("id", "title", "spec_version", "modules") if not doc.get(k)]
        if doc.get("schema") != "hexide-unsafe-library/1" or missing:
            raise ScanError("DATA.INVALID", f"{path.name}: not hexide-unsafe-library/1, or missing {missing}")
        libraries.append(doc)
    return modules, libraries


def module_of(path, modules):
    best = None
    for m in modules:
        prefix = m["path"].rstrip("/")
        if (path == prefix or path.startswith(prefix + "/")) and (best is None or len(prefix) > len(best["path"])):
            best = m
    return best


def load_patterns():
    doc = load_toml(PATTERNS)
    if doc.get("schema") != "hexide-unsafe-patterns/1":
        raise ScanError("DATA.INVALID", "patterns.toml: schema is not hexide-unsafe-patterns/1")
    return doc["pattern"]


def pattern_rules(patterns):
    """One ast-grep rule per pattern, as JSON documents, which are YAML."""
    return "\n---\n".join(json.dumps({"id": p["id"], "language": "rust", "rule": {"any": [{"pattern": m} for m in p["match"]]}})
                          for p in patterns)


def add_patterns(repo, sites, modules):
    """Gives each site the patterns found inside it and not inside a smaller site."""
    patterns = {p["id"]: p for p in load_patterns()}
    by_module = {m["path"]: m for m in modules}
    for site in sites:
        site["patterns"] = []
    for m in matches(pattern_rules(patterns.values()), repo, ["."]):
        line = m["range"]["start"]["line"] + 1
        around = [s for s in sites if s["file"] == m["file"] and s["line"] <= line <= s["end_line"]]
        if not around:
            continue
        site = min(around, key=lambda s: s["end_line"] - s["line"])
        if any(p["id"] == m["ruleId"] for p in site["patterns"]):
            continue
        pattern = patterns[m["ruleId"]]
        accepted = next((a["reason"] for a in by_module.get(site["module"], {}).get("accept", []) if a["pattern"] == pattern["id"]), "")
        site["patterns"].append({"id": pattern["id"], "title": pattern["title"], "advice": pattern["advice"], "accepted": accepted})


def scan_sites(repo, all_crates, modules):
    raw = matches(SITE_RULES, repo, ["."])
    tests = [(m["file"], m["range"]["start"]["line"], m["range"]["end"]["line"]) for m in raw
             if m["ruleId"] == "module" and m["text"].split("{", 1)[0].split()[-1:] == ["tests"]]
    allows = {}
    for m in raw:
        if m["ruleId"] == "inner_attribute" and "unsafe_code" in m["text"] and "allow" in m["text"]:
            allows[m["file"]] = " ".join(m["text"].split())
    functions = [(m["file"], m["range"]["start"]["line"], m["range"]["end"]["line"]) for m in raw if m["ruleId"] == "function"]
    trait_impls = [(m["file"], m["range"]["start"]["line"], m["range"]["end"]["line"]) for m in raw
                   if m["ruleId"] == "impl" and "for" in m["text"].split("{", 1)[0].split()]
    def ranges(rule):
        found = {}
        for m in raw:
            if m["ruleId"] == rule:
                found.setdefault(m["file"], []).append((m["range"]["start"]["line"], m["range"]["end"]["line"]))
        return found

    statements, calls, blocks = ranges("statement"), ranges("call"), ranges("block")
    files, sites, outside = {}, [], set()
    for m in raw:
        rule, path, line = m["ruleId"], m["file"], m["range"]["start"]["line"]
        if rule in ("module", "inner_attribute", "statement", "call") or not is_unsafe(rule, m["text"]):
            continue
        if crate_of(path, all_crates) is None:
            outside.add(path)
            continue
        if path not in files:
            files[path] = (repo / path).read_text(encoding="utf-8").splitlines()
        around = max((a for f, a, b in functions if f == path and a < line <= b), default=line)
        comment = comment_above(files[path], line)
        if "SAFETY" not in comment.upper() and rule in ("block", "asm"):
            start = anchor(line, m["range"]["end"]["line"], around if around < line else 0, statements.get(path, []),
                           calls.get(path, []), blocks.get(path, []), rule)
            comment = comment_above(files[path], start)
        safety, distance = (comment, 0) if "SAFETY" in comment.upper() else safety_near(files[path], line, around)
        in_test = "/tests/" in "/" + path or any(f == path and a <= line <= b for f, a, b in tests)
        module = module_of(path, modules)
        sites.append({
            "id": f"U{len(sites) + 1}", "kind": rule, "kind_title": KIND_TITLES[rule],
            "crate": crate_of(path, all_crates), "file": path, "line": line + 1,
            "end_line": m["range"]["end"]["line"] + 1, "code": m["text"],
            "safety": safety, "safety_lines_above": distance,
            "in_test": in_test,
            "in_trait_impl": rule == "function" and any(f == path and a < line <= b for f, a, b in trait_impls),
            "module": module["path"] if module else None,
            "purpose": module["purpose"] if module else None,
            "library": module.get("library") if module else None,
            "module_reason": module["reason"] if module else None,
            "plan": module.get("plan", "keep") if module else "keep",
            "plan_note": module.get("plan_note", "") if module else "",
            "allow": allows.get(path),
        })
    sites.sort(key=lambda s: (s["crate"], s["file"], s["line"]))
    for number, site in enumerate(sites, 1):
        site["id"] = f"U{number}"
    add_patterns(repo, sites, modules)
    return sites, allows, sorted(outside)


def last_string(text):
    """The last string literal in `text`, without its quotes and a closing `\\0`; None when there is none."""
    end = text.rfind('"')
    start = text.rfind('"', 0, end) if end > 0 else -1
    return text[start + 1:end].removesuffix("\\0") if start >= 0 else None


def scan_abi(repo, library):
    """The functions the library's modules declare: extern blocks, and exports looked up by name."""
    raw = matches(ABI_RULES, repo, library["modules"])
    aliases, fields, functions = {}, {}, []
    for m in raw:
        text = " ".join(m["text"].split())
        if m["ruleId"] == "alias":
            name, _, signature = text.removeprefix("pub ").removeprefix("pub(crate) ").removeprefix("type ").partition("=")
            aliases[name.strip()] = signature.strip().rstrip(";").strip()
        elif m["ruleId"] == "field":
            name, _, kind = text.partition(":")
            fields[(m["file"], name.split()[-1])] = kind.strip()
    for m in raw:
        text = " ".join(m["text"].split())
        where = {"file": m["file"], "line": m["range"]["start"]["line"] + 1}
        if m["ruleId"] == "extern_function":
            name = text.split("(", 1)[0].split()[-1]
            functions.append({"name": name, "signature": text.rstrip(";"), "optional": False, "how": "extern block", **where})
        elif m["ruleId"] == "initializer":
            field, _, value = text.partition(":")
            symbol = last_string(value)
            if not symbol or "(" not in value or not symbol.isidentifier():
                continue
            kind = fields.get((m["file"], field.strip()), "")
            optional = kind.startswith("Option<")
            alias = kind.removeprefix("Option<").removesuffix(">") if optional else kind
            signature = alias if "fn(" in alias else aliases.get(alias, "")
            functions.append({"name": symbol, "signature": signature, "alias": alias,
                              "optional": optional, "how": "looked up by name", **where})
    prefixes = tuple(library.get("prefixes", []))
    return sorted((f for f in functions if not prefixes or f["name"].startswith(prefixes)), key=lambda f: f["name"])


def repo_name(repo):
    """The name of the main checkout's folder, so that a worktree reports its repository."""
    common = Path(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], repo).strip())
    return common.parent.name if common.name == ".git" else repo.name


def scan(repo):
    for tool in ("ast-grep", "cargo", "git"):
        if not shutil.which(tool):
            raise ScanError("DEPENDENCY.MISSING", f"{tool} is not on PATH; see references/installation-and-troubleshooting.md")
    all_crates = crates(repo)
    modules, libraries = load_data(repo)
    sites, allows, outside = scan_sites(repo, all_crates, modules)
    for library in libraries:
        library["functions"] = scan_abi(repo, library)
    return {
        "schema": SCHEMA,
        "repo": repo_name(repo),
        "revision": run(["git", "rev-parse", "HEAD"], repo).strip(),
        "version": all_crates[0]["version"] if all_crates else "0.0.0",
        "crates": all_crates,
        "modules": modules,
        "allows": [{"file": f, "attribute": a} for f, a in sorted(allows.items())],
        "sites": sites,
        "outside_workspace": outside,
        "libraries": libraries,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        data = scan(args.repo.resolve())
        if args.out:
            args.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            data = {"scan": str(args.out), "sites": len(data["sites"]), "libraries": len(data["libraries"])}
    except ScanError as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": e.code, "message": str(e)}}))
        return 2
    except (OSError, json.JSONDecodeError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": "SCRIPT.IO", "message": str(e)}}))
        return 2
    print(json.dumps({"success": True, "data": data, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
