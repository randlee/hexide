#!/usr/bin/env python3
"""Read the facts of one native library file: its exact version, its hash and what it exports.

usage: abi_binary.py --binary <file> --library <id> --spec-version <v>
                     [--reported-version <v> --reported-by <how>] [--out-dir <dir>]

Run it on the machine that has the file. It reads the file and writes facts only: the name, size,
SHA-256, format, machine, file and product version, and the exported names. A file with no version resource takes
--reported-version, the version the library reports about itself, with how it was read. It never
copies the file, and the facts hold no path. Supports PE (Windows .dll and .cti). Standard library only, so it
runs where nothing else is installed. Prints one JSON envelope {success, data, error}; with
--out-dir the facts go to <dir>/<name>-<file version>-<sha8>.json. Exit 0 on success, 2 on error.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

SCHEMA = "hexide-unsafe-binary/1"
MACHINES = {0x8664: "x86_64", 0x14C: "x86", 0xAA64: "aarch64"}
FIXED_INFO = b"\xbd\x04\xef\xfe"
STRINGS = ("CompanyName", "ProductName", "FileDescription", "FileVersion", "ProductVersion", "OriginalFilename")


class BinaryError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Pe:
    def __init__(self, data):
        self.data = data
        if data[:2] != b"MZ":
            raise BinaryError("BINARY.UNSUPPORTED", "not a PE file (no MZ header); only PE is supported")
        pe = self.u32(0x3C)
        if data[pe:pe + 4] != b"PE\0\0":
            raise BinaryError("BINARY.UNSUPPORTED", "not a PE file (no PE signature)")
        self.machine, sections = struct.unpack_from("<HH", data, pe + 4)
        optional_size = self.u16(pe + 20)
        optional = pe + 24
        magic = self.u16(optional)
        if magic not in (0x10B, 0x20B):
            raise BinaryError("BINARY.UNSUPPORTED", f"unknown optional header {magic:#x}")
        self.format = "PE32+" if magic == 0x20B else "PE32"
        directories = optional + (112 if magic == 0x20B else 96)
        self.export_rva = self.u32(directories)
        self.resource_rva = self.u32(directories + 16)
        table = optional + optional_size
        self.sections = [struct.unpack_from("<IIII", data, table + 40 * i + 8) for i in range(sections)]

    def u16(self, at):
        return struct.unpack_from("<H", self.data, at)[0]

    def u32(self, at):
        return struct.unpack_from("<I", self.data, at)[0]

    def offset(self, rva):
        for size, address, raw_size, raw in self.sections:
            if address <= rva < address + max(size, raw_size):
                return rva - address + raw
        raise BinaryError("BINARY.INVALID", f"address {rva:#x} is in no section")

    def text(self, at):
        return self.data[at:self.data.index(b"\0", at)].decode("ascii", "replace")

    def exports(self):
        if not self.export_rva:
            return []
        table = self.offset(self.export_rva)
        count, names = self.u32(table + 24), self.offset(self.u32(table + 32))
        return sorted(self.text(self.offset(self.u32(names + 4 * i))) for i in range(count))

    def version_resource(self):
        """The bytes of the first version resource, or None."""
        if not self.resource_rva:
            return None
        root = self.offset(self.resource_rva)

        def entries(directory):
            named, numbered = struct.unpack_from("<HH", self.data, directory + 12)
            return [struct.unpack_from("<II", self.data, directory + 16 + 8 * i) for i in range(named + numbered)]

        for kind, to in entries(root):
            if kind != 16 or not to & 0x80000000:
                continue
            at = to & 0x7FFFFFFF
            for _ in range(2):
                found = entries(root + at)
                if not found:
                    return None
                at = found[0][1] & 0x7FFFFFFF
            rva, size = struct.unpack_from("<II", self.data, root + at)
            start = self.offset(rva)
            return self.data[start:start + size]
        return None


def versions(resource):
    facts = {"file_version": None, "product_version": None, "strings": {}}
    if not resource:
        return facts
    at = resource.find(FIXED_INFO)
    if at >= 0:
        file_ms, file_ls, product_ms, product_ls = struct.unpack_from("<IIII", resource, at + 8)
        facts["file_version"] = f"{file_ms >> 16}.{file_ms & 0xFFFF}.{file_ls >> 16}.{file_ls & 0xFFFF}"
        facts["product_version"] = f"{product_ms >> 16}.{product_ms & 0xFFFF}.{product_ls >> 16}.{product_ls & 0xFFFF}"
    words = [w for w in resource.decode("utf-16-le", "replace").split("\0") if w]
    for key in STRINGS:
        if key in words and words.index(key) + 1 < len(words):
            facts["strings"][key] = words[words.index(key) + 1].strip()
    return facts


def read(path, library, spec_version, reported_version=None, reported_by=None):
    data = path.read_bytes()
    pe = Pe(data)
    facts = versions(pe.version_resource())
    return {
        "schema": SCHEMA, "library": library, "spec_version": spec_version,
        "file": path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        "format": pe.format, "machine": MACHINES.get(pe.machine, f"{pe.machine:#x}"),
        "file_version": facts["file_version"], "product_version": facts["product_version"],
        "reported_version": reported_version, "reported_by": reported_by,
        "strings": facts["strings"], "exports": pe.exports(),
    }


def facts_name(facts):
    version = facts["file_version"] or facts.get("reported_version") or "unversioned"
    return f"{Path(facts['file']).stem}-{version}-{facts['sha256'][:8]}.json"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--library", required=True)
    parser.add_argument("--spec-version", required=True)
    parser.add_argument("--reported-version")
    parser.add_argument("--reported-by")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if bool(args.reported_version) != bool(args.reported_by):
            raise BinaryError("ARGUMENT.INVALID", "--reported-version and --reported-by go together")
        data = read(args.binary, args.library, args.spec_version, args.reported_version, args.reported_by)
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            target = args.out_dir / facts_name(data)
            target.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
            data = {"facts": target.name, "file_version": data["file_version"], "exports": len(data["exports"])}
    except BinaryError as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": e.code, "message": str(e)}}))
        return 2
    except (OSError, struct.error, ValueError) as e:
        print(json.dumps({"success": False, "data": None, "error": {"code": "SCRIPT.IO", "message": str(e)}}))
        return 2
    print(json.dumps({"success": True, "data": data, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
