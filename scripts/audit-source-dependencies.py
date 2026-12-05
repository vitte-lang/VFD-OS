#!/usr/bin/env python3
"""Inventory declared build/dependency metadata at every direct Git submodule root.

This is a static inventory, not a package resolver: it records dependency names
declared by root-level build metadata and does not infer a complete transitive DAG.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import configparser
import csv
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "architecture/sources.lock.json"
OUTPUT = ROOT / "architecture/submodule-dependency-audit-v1.csv"
CSV_FIELDS = (
    "path",
    "build_scope",
    "locked_revision",
    "checkout_status",
    "worktree_status",
    "worktree_changes",
    "build_systems",
    "build_files",
    "declared_dependencies",
    "dependency_evidence",
    "matched_source_paths",
    "unmatched_dependency_names",
)

ROOT_BUILD_FILES = (
    "CMakeLists.txt",
    "CMakePresets.json",
    "meson.build",
    "configure.ac",
    "configure.in",
    "Makefile.am",
    "Makefile",
    "configure",
    "Cargo.toml",
    "go.mod",
    "package.json",
    "pyproject.toml",
    "setup.py",
    "BUILD",
    "BUILD.bazel",
    "MODULE.bazel",
    "WORKSPACE",
    "debian/control",
)

ALIASES = {
    "glib-2.0": "libraries/glib",
    "gobject-2.0": "libraries/glib",
    "gio-2.0": "libraries/glib",
    "gmodule-2.0": "libraries/glib",
    "libmount": "system/util-linux",
    "mount": "system/util-linux",
    "libblkid": "system/util-linux",
    "blkid": "system/util-linux",
    "libfdisk": "system/util-linux",
    "fdisk": "system/util-linux",
    "libsmartcols": "system/util-linux",
    "libuuid": "system/util-linux",
    "libssl": "security/openssl",
    "libcrypto": "security/openssl",
    "openssl": "security/openssl",
    "libxml-2.0": "third_party/libxml2",
    "libxml2": "third_party/libxml2",
    "sqlite3": "third_party/sqlite",
    "libsqlite3": "third_party/sqlite",
    "libcurl": "utilities/curl",
    "curl": "utilities/curl",
    "libarchive": "third_party/libarchive",
    "libffi": "third_party/libffi",
    "libzstd": "third_party/zstd",
    "liblzma": "third_party/xz",
    "libexpat": "third_party/expat",
    "expat": "third_party/expat",
    "libpcre2-8": "third_party/pcre2",
    "pcre2": "third_party/pcre2",
    "libsolv": "packaging/libsolv",
    "rpm": "packaging/rpm",
    "systemd": "system/systemd",
    "libpam": "system/pam",
    "pam": "system/pam",
    "libkmod": "system/kmod",
    "kmod": "system/kmod",
    "libgcrypt": "security/libgcrypt",
    "libgpg-error": "security/libgpg-error",
    "json-c": "libraries/json-c",
    "zlib": "third_party/zlib",
    "zstd": "third_party/zstd",
    "xz": "third_party/xz",
    "expat": "third_party/expat",
    "libcap-ng": "security/libcap-ng",
}


def git(*args: str, cwd: Path = ROOT) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )
    return result.stdout.strip()


def source_checkout_status(source_path: str, expected: str) -> str:
    path = ROOT / source_path
    if not path.is_dir():
        return "missing-directory"
    if not (path / ".git").exists():
        return "uninitialized"
    try:
        actual = git("rev-parse", "HEAD", cwd=path)
    except (subprocess.CalledProcessError, OSError):
        return "unreadable"
    return "match" if actual == expected else "head-mismatch"


def source_worktree_status(source_path: str) -> tuple[str, str]:
    path = ROOT / source_path
    if not path.is_dir() or not (path / ".git").exists():
        return "uninitialized", ""
    try:
        result = git("status", "--porcelain=v1", "--untracked-files=normal", cwd=path)
    except (subprocess.CalledProcessError, OSError):
        return "unreadable", ""
    changes = [line.rstrip() for line in result.splitlines() if line.strip()]
    if not changes:
        return "clean", ""
    tracked = sum(not line.startswith("??") for line in changes)
    untracked = len(changes) - tracked
    examples = " | ".join(changes[:40])
    if len(changes) > 40:
        examples += f" | … {len(changes) - 40} entrées supplémentaires"
    summary = f"tracked={tracked};untracked={untracked};examples={examples}"
    return "dirty", summary


def normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.casefold())


def collect_files(root: Path) -> list[Path]:
    files = [root / name for name in ROOT_BUILD_FILES if (root / name).is_file()]
    files.extend(path for path in root.glob("*.spec") if path.is_file())
    return sorted(set(files))


def dependency_names(files: Iterable[Path]) -> tuple[set[str], dict[str, set[str]]]:
    names: set[str] = set()
    evidence: dict[str, set[str]] = {}

    def add(name: str, source: Path) -> None:
        cleaned = name.strip().strip("[](){}'\"`;, ")
        if not cleaned or cleaned.casefold() in {"required", "optional", "auto", "true", "false"}:
            return
        if cleaned[0].isdigit():
            return
        if re.fullmatch(r"[A-Za-z0-9_.+@/-]+", cleaned):
            names.add(cleaned)
            evidence.setdefault(cleaned, set()).add(source.name)

    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        if path.name == "CMakeLists.txt":
            for match in re.finditer(r"\bfind_package\s*\(\s*([A-Za-z0-9_.+-]+)", text, re.I):
                add(match.group(1), path)
            for match in re.finditer(r"\bpkg_check_modules\s*\(\s*[A-Za-z0-9_]+\s+(?:REQUIRED\s+|QUIET\s+)*([^)]*)\)", text, re.I):
                for token in re.split(r"\s+", match.group(1).replace(",", " ")):
                    token = re.sub(r">=.*|<=.*|=.*|<.*|>.*", "", token)
                    add(token, path)

        if path.name == "meson.build":
            for match in re.finditer(r"\bdependency\s*\(\s*['\"]([^'\"]+)['\"]", text):
                add(match.group(1), path)

        if path.name in {"configure.ac", "configure.in"}:
            for match in re.finditer(r"\bPKG_CHECK_MODULES\s*\(\s*[^,]+,\s*\[?([^\])]+)", text, re.I):
                for token in re.split(r"\s+", match.group(1).replace(",", " ")):
                    token = re.sub(r">=.*|<=.*|=.*|<.*|>.*", "", token)
                    add(token, path)
            for match in re.finditer(r"\bAC_CHECK_LIB\s*\(\s*([^,\s)]+)", text, re.I):
                add(match.group(1), path)

        if path.name == "Cargo.toml":
            try:
                data = tomllib.loads(text)
                for section in ("dependencies", "build-dependencies", "dev-dependencies"):
                    for name in data.get(section, {}):
                        add(name, path)
            except tomllib.TOMLDecodeError:
                pass

        if path.name == "go.mod":
            in_require = False
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("require ("):
                    in_require = True
                    continue
                if in_require and stripped == ")":
                    in_require = False
                    continue
                if stripped.startswith("require "):
                    parts = stripped.split()
                    if len(parts) >= 2:
                        add(parts[1], path)
                elif in_require and stripped and not stripped.startswith("//"):
                    add(stripped.split()[0], path)

        if path.name == "package.json":
            try:
                data = json.loads(text)
                for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                    for name in data.get(section, {}):
                        add(name, path)
            except json.JSONDecodeError:
                pass

        if path.name == "pyproject.toml":
            try:
                data = tomllib.loads(text)
                project = data.get("project", {})
                for item in project.get("dependencies", []):
                    add(re.split(r"[\s<>=!~;\[]", item, maxsplit=1)[0], path)
                for item in data.get("build-system", {}).get("requires", []):
                    add(re.split(r"[\s<>=!~;\[]", item, maxsplit=1)[0], path)
            except tomllib.TOMLDecodeError:
                pass

        if path.name == "control":
            for line in text.splitlines():
                if line.startswith(("Build-Depends:", "Depends:")):
                    for item in line.split(":", 1)[1].split(","):
                        add(re.split(r"[ (|]", item.strip(), maxsplit=1)[0], path)

        if path.suffix == ".spec":
            for line in text.splitlines():
                if line.startswith(("BuildRequires:", "Requires:", "Requires(pre):", "Requires(post):")):
                    body = line.split(":", 1)[1]
                    for item in re.split(r"\s+", body):
                        token = re.sub(r"[<>=].*", "", item)
                        token = token.strip(",")
                        if token and not token.startswith("%"):
                            add(token, path)

    return names, evidence


def build_systems(files: list[Path]) -> list[str]:
    names = {path.name for path in files}
    systems = set()
    if "CMakeLists.txt" in names or "CMakePresets.json" in names:
        systems.add("CMake")
    if "meson.build" in names:
        systems.add("Meson")
    if names.intersection({"configure.ac", "configure.in", "Makefile.am"}):
        systems.add("Autotools")
    if "configure" in names and "Makefile" in names:
        systems.add("Autotools")
    if "Cargo.toml" in names:
        systems.add("Cargo")
    if "go.mod" in names:
        systems.add("Go")
    if "package.json" in names:
        systems.add("npm")
    if names.intersection({"pyproject.toml", "setup.py"}):
        systems.add("Python")
    if names.intersection({"BUILD", "BUILD.bazel", "MODULE.bazel", "WORKSPACE"}):
        systems.add("Bazel")
    if "Makefile" in names:
        systems.add("Make")
    if any(path.name == "control" and path.parent.name == "debian" for path in files):
        systems.add("Debian")
    return sorted(systems)


def source_map(paths: list[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for path in paths:
        result.setdefault(normalize(Path(path).name), []).append(path)
    return result


def make_row(item: dict[str, str], by_name: dict[str, list[str]]) -> dict[str, str]:
    source_path = item["path"]
    root = ROOT / source_path
    files = collect_files(root)
    dependencies, evidence = dependency_names(files)
    worktree_status, worktree_changes = source_worktree_status(source_path)
    matched: set[str] = set()
    unmatched: set[str] = set()
    for dependency in dependencies:
        alias = ALIASES.get(dependency.casefold())
        if alias:
            if alias in {path for paths in by_name.values() for path in paths}:
                matched.add(alias)
            else:
                unmatched.add(dependency)
            continue
        found = by_name.get(normalize(dependency), [])
        if len(found) == 1 and found[0] != source_path:
            matched.add(found[0])
        else:
            unmatched.add(dependency)

    return {
        "path": source_path,
        "build_scope": item["build_scope"],
        "locked_revision": item["revision"],
        "checkout_status": source_checkout_status(source_path, item["revision"]),
        "worktree_status": worktree_status,
        "worktree_changes": worktree_changes,
        "build_systems": ";".join(build_systems(files)),
        "build_files": ";".join(path.name if path.name != "control" else "debian/control" for path in files),
        "declared_dependencies": ";".join(sorted(dependencies, key=lambda name: (name.casefold(), name))),
        "dependency_evidence": ";".join(
            f"{name}@{','.join(sorted(evidence[name]))}"
            for name in sorted(evidence, key=lambda name: (name.casefold(), name))
        ),
        "matched_source_paths": ";".join(sorted(matched)),
        "unmatched_dependency_names": ";".join(sorted(unmatched, key=lambda name: (name.casefold(), name))),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare output without writing")
    args = parser.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    entries = lock.get("sources")
    if not isinstance(entries, list):
        raise SystemExit("sources.lock.json doit contenir une liste `sources`")

    raw_gitlinks = subprocess.run(
        ["git", "ls-files", "--stage", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    indexed = {}
    for record in raw_gitlinks.split(b"\0"):
        if not record:
            continue
        header, path = record.split(b"\t", 1)
        mode, revision, stage = header.decode("ascii").split()
        if mode == "160000":
            indexed[path.decode("utf-8", "surrogateescape")] = revision
    locked = {item["path"]: item["revision"] for item in entries}
    if indexed != locked:
        missing = sorted(set(indexed) - set(locked))
        extra = sorted(set(locked) - set(indexed))
        wrong = sorted(path for path in set(indexed) & set(locked) if indexed[path] != locked[path])
        raise SystemExit(f"sources.lock.json désaligné avec l’index: absents={missing}, extra={extra}, SHA={wrong}")

    by_name = source_map(list(locked))
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        rows = list(pool.map(lambda item: make_row(item, by_name), entries))
    rows.sort(key=lambda row: row["path"])

    import io

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = buffer.getvalue()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            print(f"Audit absent ou périmé : {OUTPUT.relative_to(ROOT)}", file=sys.stderr)
            return 1
        print(f"Audit vérifié : {len(rows)} sous-modules directs")
        return 0

    OUTPUT.write_text(content, encoding="utf-8")
    statuses = {}
    for row in rows:
        statuses[row["checkout_status"]] = statuses.get(row["checkout_status"], 0) + 1
    print(f"Audit généré : {len(rows)} sous-modules directs, états checkout={statuses}")
    print(f"Sortie : {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
