#!/usr/bin/env python3
"""Refresh the submodule inventory and immutable source lock from the parent Git tree."""

from __future__ import annotations

import configparser
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "architecture"
LOCAL_GIT_ENV = dict(os.environ, GIT_NO_LAZY_FETCH="1")

BOOTSTRAP_CORE = {
    "linux",
    "third_party/glibc",
    "toolchain/gcc",
    "toolchain/binutils-gdb",
    "utilities/bash",
    "utilities/coreutils",
    "utilities/findutils",
    "utilities/gawk",
    "utilities/grep",
    "utilities/gzip",
    "utilities/sed",
    "utilities/tar",
    "system/systemd",
    "system/util-linux",
    "system/kmod",
    "system/shadow",
    "system/pam",
    "system/tzdata",
    "system/ca-certificates",
    "system/dosfstools",
    "system/e2fsprogs",
    "boot/dracut",
    "boot/grub",
}

PACKAGE_MANAGEMENT = {
    "packaging/rpm",
    "packaging/dnf5",
    "packaging/libsolv",
    "packaging/createrepo",
    "utilities/curl",
    "third_party/expat",
    "third_party/libarchive",
    "third_party/libffi",
    "third_party/libxml2",
    "third_party/pcre2",
    "third_party/sqlite",
    "third_party/xz",
    "third_party/zlib",
    "third_party/zstd",
    "libraries/json-c",
    "security/libgcrypt",
    "security/libgpg-error",
    "security/openssl",
}
VOYAGER_49_PROFILE = ROOT / "distribution/voyager_49.profile.json"
VOYAGER_49_RELEASE = set(
    json.loads(VOYAGER_49_PROFILE.read_text(encoding="utf-8"))["source_roots"]
)


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def role_for(path: str) -> str:
    prefix_roles = {
        "applications": "Applications utilisateur",
        "boot": "Démarrage, firmware et initramfs",
        "desktop": "Environnement graphique et composants Qt/KDE",
        "distribution": "Assemblage et image système",
        "documentation": "Documentation et référentiels",
        "firmware": "Firmware matériel",
        "infrastructure": "Infrastructure de compilation et publication",
        "installer": "Installateur système",
        "libraries": "Bibliothèques partagées",
        "packages": "Recettes ou métapaquets d’autres distributions",
        "packaging": "Format, solveur et dépôt de paquets",
        "runtime": "Langages et runtimes",
        "scripts": "Outils de développement",
        "security": "Sécurité, audit, réseau et bibliothèques associées",
        "services": "Services système et applications serveur",
        "system": "Services et outils du système de base",
        "tests": "Tests et validation",
        "third_party": "Bibliothèques ou composants amont",
        "toolchain": "Compilateurs et outils de construction",
        "upstream": "Outils de construction d’images amont",
        "utilities": "Utilitaires utilisateur et système",
        "vittesh": "Composant Vitte/Vittesh",
    }
    if path == "linux":
        return "Noyau Linux"
    return prefix_roles.get(path.split("/", 1)[0], "Rôle à préciser")


def commit_date(path: str, revision: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT / path), "show", "-s", "--format=%cs", revision],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
            env=LOCAL_GIT_ENV,
        ).strip()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        return "inconnue (objet absent du checkout local)"


def license_evidence(path: str, revision: str) -> str:
    try:
        names = subprocess.check_output(
            ["git", "-C", str(ROOT / path), "ls-tree", "--name-only", revision],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
            env=LOCAL_GIT_ENV,
        ).splitlines()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        return "gitlink absent du clone local"
    candidates = sorted(
        name
        for name in names
        if re.match(r"^(LICENSE|LICENCE|COPYING|COPYRIGHT)(?:$|[._-].*|[0-9].*)", name, re.I)
    )
    return "; ".join(candidates) if candidates else "aucun candidat à la racine du gitlink"


def main() -> None:
    config = configparser.ConfigParser(interpolation=None)
    config_text = subprocess.check_output(["git", "show", ":.gitmodules"], cwd=ROOT, text=True)
    config.read_string(config_text)

    tree = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT)
    gitlinks: dict[str, str] = {}
    for record in tree.split(b"\0"):
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, revision, stage = header.decode("ascii").split()
        if mode == "160000":
            if stage != "0":
                raise SystemExit("Gitlink en conflit dans l’index; résoudre avant de générer le verrou")
            gitlinks[name.decode("utf-8", "surrogateescape")] = revision

    entries = []
    for section in config.sections():
        if not section.startswith("submodule "):
            continue
        fields = config[section]
        path = fields.get("path")
        if not path:
            continue
        revision = gitlinks.get(path)
        if not revision:
            continue
        if path in BOOTSTRAP_CORE:
            scope = "bootstrap-console"
        elif path in PACKAGE_MANAGEMENT:
            scope = "gestion-paquets"
        elif path in VOYAGER_49_RELEASE:
            scope = "voyager-49-workstation"
        else:
            scope = "différé"
        date = commit_date(path, revision)
        evidence = license_evidence(path, revision)
        maintenance = f"Non audité; date du commit épinglé: {date}"
        dependency_status = "Non cartographiées; recette et fermeture du graphe à définir"
        architecture_status = "Cible VFD-OS x86_64; compatibilité de ce composant à confirmer"
        license_status = "À auditer; les fichiers candidats ne suffisent pas à établir les licences de tous les fichiers"
        entries.append(
            {
                "path": path,
                "role": role_for(path),
                "upstream_url": fields.get("url", ""),
                "revision": revision,
                "branch_hint": fields.get("branch", ""),
                "build_scope": scope,
                "license_evidence": evidence,
                "license_audit": license_status,
                "target_architecture": architecture_status,
                "dependencies": dependency_status,
                "maintenance": maintenance,
            }
        )

    entries.sort(key=lambda item: item["path"])
    if set(gitlinks) != {item["path"] for item in entries}:
        missing = sorted(set(gitlinks) - {item["path"] for item in entries})
        raise SystemExit(f"Entrées gitlink absentes de .gitmodules: {missing}")

    ARCH.mkdir(parents=True, exist_ok=True)
    csv_path = ARCH / "submodules-inventory-v1.csv"
    import io

    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=list(entries[0].keys()), lineterminator="\n")
    writer.writeheader()
    writer.writerows(entries)
    csv_content = csv_buffer.getvalue()

    canonical_sources = "\n".join(
        f"{item['path']}\t{item['upstream_url']}\t{item['revision']}" for item in entries
    ) + "\n"
    source_set_sha256 = hashlib.sha256(canonical_sources.encode("utf-8")).hexdigest()

    lock = {
        "schema_version": 1,
        "source_set_sha256": source_set_sha256,
        "source_set_hash_inputs": "SHA-256 sur les lignes triées path<TAB>upstream_url<TAB>gitlink_SHA, avec LF final; les branch_hint sont exclus car non exécutoires.",
        "revision_policy": "Chaque révision est le SHA complet du gitlink indexé avec son URL amont. Les branches .gitmodules sont des indications de mise à jour seulement.",
        "build_scope_policy": "Le bootstrap-console, la gestion-paquets et les composants source_roots du profil VFD Voyager 49 sont sélectionnés. Les dépendances transitives restent bloquantes tant qu’elles n’ont pas de recette et une source verrouillée.",
        "sources": [
            {
                "path": item["path"],
                "url": item["upstream_url"],
                "revision": item["revision"],
                "branch_hint": item["branch_hint"] or None,
                "build_scope": item["build_scope"],
            }
            for item in entries
        ],
    }
    lock_content = json.dumps(lock, ensure_ascii=False, indent=2) + "\n"

    if "--check" in sys.argv:
        lock_path = ARCH / "sources.lock.json"
        if not lock_path.exists() or lock_path.read_text(encoding="utf-8") != lock_content:
            raise SystemExit("Verrou périmé: architecture/sources.lock.json")
        if not csv_path.exists():
            raise SystemExit("Inventaire absent: architecture/submodules-inventory-v1.csv")
        with csv_path.open(encoding="utf-8", newline="") as handle:
            recorded = {row["path"]: row for row in csv.DictReader(handle)}
        expected_pins = {
            item["path"]: (item["upstream_url"], item["revision"], item["branch_hint"], item["build_scope"])
            for item in entries
        }
        recorded_pins = {
            path: (row["upstream_url"], row["revision"], row["branch_hint"], row["build_scope"])
            for path, row in recorded.items()
        }
        if recorded_pins != expected_pins:
            raise SystemExit("Inventaire périmé: les chemins, URL, SHA ou périmètres ne correspondent pas aux gitlinks indexés")
        print(f"Verrou vérifié: {len(entries)} sous-modules, source_set_sha256={source_set_sha256}")
        print("Les colonnes d’audit du CSV sont des observations; les actualiser avec le mode génération après revue des sources.")
        return

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(csv_content)
    (ARCH / "sources.lock.json").write_text(lock_content, encoding="utf-8")
    print(f"Inventaire: {len(entries)} sous-modules; source_set_sha256={source_set_sha256}")
    print(f"Généré: {csv_path.relative_to(ROOT)} et architecture/sources.lock.json")


if __name__ == "__main__":
    main()
