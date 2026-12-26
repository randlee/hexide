#!/usr/bin/env python3
"""Read the functions a C header declares, with clang's own parse of it.

usage: abi_header.py --header <file> --library <id> --spec-version <v> [--clang-arg <arg> ...] [--out <file>]

The header is read where it is installed and is never copied; the facts hold its name and SHA-256,
no path. Only functions declared in the header itself are listed, not those of the files it
includes. Prints one JSON envelope {success, data, error}; with --out the facts are written there.
Exit 0 on success, 2 on error.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "hexide-unsafe-header/1"


class HeaderError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def functions(node, in_header, found):
    """Walks clang's tree. A node without a `file` in its location is in the file of the node before it."""
    location = node.get("loc", {})
    file = location.get("file") or location.get("expansionLoc", {}).get("file")
    if file is not None:
        in_header[0] = Path(file).name == in_header[1]
    if node.get("kind") == "FunctionDecl" and in_header[0]:
        parameters = [{"name": p.get("name", ""), "type": p["type"]["qualType"]}
                      for p in node.get("inner", []) if p.get("kind") == "ParmVarDecl"]
        found.append({"name": node["name"], "type": node["type"]["qualType"], "parameters": parameters,
                      "line": location.get("line") or location.get("expansionLoc", {}).get("line")})
        return
    for child in node.get("inner", []):
        functions(child, in_header, found)


def read(header, library, spec_version, clang_args):
    if not shutil.which("clang"):
        raise HeaderError("DEPENDENCY.MISSING", "clang is not on PATH; see references/installation-and-troubleshooting.md")
    done = subprocess.run(["clang", "-x", "c", "-fsyntax-only", "-Xclang", "-ast-dump=json", *clang_args, str(header)],
                          capture_output=True, text=True)
    if done.returncode:
        raise HeaderError("HEADER.NOT_PARSED", done.stderr.strip()[:600])
    found = []
    functions(json.loads(done.stdout), [False, header.name], found)
    by_name = {f["name"]: f for f in found}
    return {"schema": SCHEMA, "library": library, "spec_version": spec_version, "file": header.name,
            "sha256": hashlib.sha256(header.read_bytes()).hexdigest(),
            "functions": sorted(by_name.values(), key=lambda f: f["name"])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--header", type=Path, required=True)
    parser.add_argument("--library", required=True)
    parser.add_argument("--spec-version", required=True)
    parser.add_argument("--clang-arg", action="append", default=[])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        data = read(args.header, args.library, args.spec_version, args.clang_arg)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
            data = {"facts": args.out.name, "functions": len(data["functions"])}
    except HeaderError as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": e.code, "message": str(e)}}))
        return 2
    except (OSError, json.JSONDecodeError, KeyError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": "SCRIPT.IO", "message": str(e)}}))
        return 2
    print(json.dumps({"success": True, "data": data, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
