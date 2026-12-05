#!/usr/bin/env python3
"""Record direct and nested submodule checkout state without updating submodules."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "architecture/sources.lock.json"
OUTPUT = ROOT / "architecture/recursive-submodule-status-v1.csv"
FIELDS = (
    "path",
    "direct_source",
    "build_scope",
    "depth",
    "locked_revision_observed",
    "checkout_state",
    "reference_hint",
    "parent_checkout_state",
)
LINE_RE = re.compile(r"^([ +-U])([0-9a-f]{40,64})\s+(\S+)(?:\s+\((.*)\))?$")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare output without writing")
    args = parser.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    direct = {item["path"]: item for item in lock["sources"]}
    direct_paths = sorted(direct, key=len, reverse=True)
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    proc = subprocess.Popen(
        ["git", "submodule", "status", "--recursive"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    assert proc.stdout is not None
    rows = []
    direct_checkout_states = {}
    for line in proc.stdout:
        match = LINE_RE.match(line.rstrip("\n"))
        if not match:
            proc.kill()
            raise SystemExit(f"Ligne inattendue de git submodule status: {line.rstrip()}")
        marker, revision, path, hint = match.groups()
        root_source = next(
            (candidate for candidate in direct_paths if path == candidate or path.startswith(candidate + "/")),
            None,
        )
        if root_source is None:
            proc.kill()
            raise SystemExit(f"Sous-module récursif sans source parente dans le verrou: {path}")
        if marker == "-":
            state = "uninitialized"
        elif marker == "+":
            state = "head-mismatch"
        elif marker == "U":
            state = "conflict"
        else:
            state = "match"
        if path == root_source:
            direct_checkout_states[root_source] = state
        rows.append(
            {
                "path": path,
                "direct_source": root_source,
                "build_scope": direct[root_source]["build_scope"],
                "depth": str(path.count("/") - root_source.count("/") + 1),
                "locked_revision_observed": revision,
                "checkout_state": state,
                "reference_hint": hint or "",
                "parent_checkout_state": "pending",
            }
        )
    return_code = proc.wait()
    stderr = proc.stderr.read() if proc.stderr else ""
    if return_code:
        raise SystemExit(f"git submodule status a échoué ({return_code}): {stderr.strip()}")

    for row in rows:
        row["parent_checkout_state"] = direct_checkout_states.get(row["direct_source"], "unknown")

    rows.sort(key=lambda row: row["path"])
    import io

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = buffer.getvalue()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            print(f"Audit absent ou périmé : {OUTPUT.relative_to(ROOT)}", file=sys.stderr)
            return 1
        print(f"État récursif vérifié : {len(rows)} références")
        return 0

    OUTPUT.write_text(content, encoding="utf-8")
    counts = Counter(row["checkout_state"] for row in rows)
    by_scope = Counter(
        (row["build_scope"], row["checkout_state"]) for row in rows
    )
    selected_uninitialized = [
        row["path"] for row in rows
        if row["build_scope"] != "différé" and row["checkout_state"] == "uninitialized"
    ]
    print(f"État récursif : {len(rows)} références, états={dict(counts)}")
    print(f"État par périmètre : {dict(by_scope)}")
    print(f"Sous-modules imbriqués non initialisés sous le build initial : {len(selected_uninitialized)}")
    print(f"Sortie : {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
