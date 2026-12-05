#!/usr/bin/env python3
"""Validate source locks, plan recipe DAGs, and run verified VFD build recipes."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "architecture/sources.lock.json"
PROFILE_PATH = ROOT / "distribution/voyager_49.profile.json"
RECIPES_DIR = ROOT / "build/recipes"
OUT = ROOT / "build/out"
TOOLCHAIN_ROOT = OUT / "toolchain-voyager_49"
TOOLCHAIN_COMPAT_ROOT = OUT / "toolchain"
SYSROOT_ROOT = OUT / "sysroot-voyager_49"
TARGET_ROOT = OUT / "target-root-voyager_49"
TRIPLET = "x86_64-vfdos-linux-gnu"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._+-]*$")
PHASES = {"toolchain", "base", "desktop", "installer"}
COMMAND_ROOTS = {"source", "build"}
OUTPUT_ROOTS = {"build", "prefix", "sysroot", "target", "toolchain"}
INSTALL_ROOTS = {"sysroot", "target", "toolchain", "none"}
class BuildError(RuntimeError):
    pass


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BuildError(f"Impossible de lire {path.relative_to(ROOT)} : {error}") from error
    if not isinstance(value, dict):
        raise BuildError(f"Le document doit être un objet JSON : {path.relative_to(ROOT)}")
    return value


def git(*args: str, cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )


def indexed_gitlinks() -> dict[str, str]:
    result = subprocess.run(
        ["git", "ls-files", "--stage", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    sources: dict[str, str] = {}
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, revision, _stage = header.decode("ascii").split()
        if mode == "160000":
            sources[raw_path.decode("utf-8", "surrogateescape")] = revision
    return sources


def source_metadata() -> tuple[list[str], dict[str, str]]:
    lock = load_json(LOCK_PATH)
    entries = lock.get("sources")
    if not isinstance(entries, list):
        raise BuildError("architecture/sources.lock.json ne contient pas `sources`.")
    locked = {
        item["path"]: item["revision"]
        for item in entries
        if isinstance(item, dict)
        and isinstance(item.get("path"), str)
        and isinstance(item.get("revision"), str)
    }
    indexed = indexed_gitlinks()
    if indexed != locked:
        missing = sorted(set(indexed) - set(locked))
        extra = sorted(set(locked) - set(indexed))
        changed = sorted(path for path in set(indexed) & set(locked) if indexed[path] != locked[path])
        raise BuildError(
            "Le verrou ne correspond pas aux gitlinks de l’index : "
            f"absents={missing}, supplémentaires={extra}, SHA différents={changed}"
        )
    profile = load_json(PROFILE_PATH)
    paths = profile.get("source_roots")
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise BuildError("Le profil Voyager doit définir `source_roots` comme liste de chemins.")
    if len(paths) != len(set(paths)):
        raise BuildError("Le profil Voyager contient des source_roots en double.")
    unknown = sorted(set(paths) - set(locked))
    if unknown:
        raise BuildError(f"Sources du profil absentes du verrou : {unknown}")
    return sorted(paths), locked


def checkout_head(source_path: str) -> str | None:
    path = ROOT / source_path
    if not path.is_dir() or not (path / ".git").exists():
        return None
    result = git("rev-parse", "HEAD", cwd=path, check=False)
    if result.returncode:
        return None
    return result.stdout.strip()


def checkout_changes(source_path: str) -> list[str] | None:
    path = ROOT / source_path
    if not path.is_dir() or not (path / ".git").exists():
        return None
    result = git("status", "--porcelain=v1", "--untracked-files=normal", cwd=path, check=False)
    if result.returncode:
        return None
    return [line.rstrip() for line in result.stdout.splitlines() if line.strip()]


def required_submodule_revisions(recipe: dict[str, Any], *, verify_worktrees: bool = False) -> dict[str, str]:
    source = recipe["source"]
    source_path = ROOT / source
    revisions: dict[str, str] = {}
    for relative in recipe.get("required_submodules", []):
        tree_entry = git("ls-tree", "HEAD", "--", relative, cwd=source_path, check=False)
        if tree_entry.returncode or not tree_entry.stdout.strip():
            raise BuildError(f"{recipe['name']}: gitlink requis absent de {source}/{relative}")
        header = tree_entry.stdout.strip().split("\t", 1)[0].split()
        if len(header) != 3 or header[0] != "160000" or header[1] != "commit":
            raise BuildError(f"{recipe['name']}: {source}/{relative} n’est pas un gitlink")
        expected = header[2]
        actual = checkout_head(f"{source}/{relative}")
        if actual != expected:
            raise BuildError(
                f"{recipe['name']}: sous-module {source}/{relative} attend {expected}, "
                f"HEAD vaut {actual or 'absent'}"
            )
        if verify_worktrees:
            changes = checkout_changes(f"{source}/{relative}")
            if changes is None or changes:
                count = len(changes) if changes is not None else 0
                raise BuildError(
                    f"{recipe['name']}: sous-module {source}/{relative} modifié ou inaccessible "
                    f"({count} entrées)"
                )
        revisions[relative] = actual
    return revisions


def verify_sources(*, sync_missing: bool = False) -> int:
    selected, locked = source_metadata()
    missing = [path for path in selected if checkout_head(path) is None]
    if missing and sync_missing:
        for source in missing:
            print(f"Initialisation du sous-module verrouillé : {source}", flush=True)
            git("submodule", "update", "--init", "--", source)
        missing = [path for path in selected if checkout_head(path) is None]

    absent: list[str] = []
    mismatched: list[tuple[str, str, str]] = []
    dirty: list[tuple[str, list[str]]] = []
    for source in selected:
        actual = checkout_head(source)
        if actual is None:
            absent.append(source)
        elif actual != locked[source]:
            mismatched.append((source, locked[source], actual))
        else:
            changes = checkout_changes(source)
            if changes is None:
                absent.append(source)
            elif changes:
                dirty.append((source, changes))
    if absent or mismatched or dirty:
        if absent:
            print("Sources sélectionnées non initialisées : " + ", ".join(absent), file=sys.stderr)
        if mismatched:
            for path, expected, actual in mismatched:
                print(f"HEAD différent : {path}: gitlink={expected}, HEAD={actual}", file=sys.stderr)
        if dirty:
            for path, changes in dirty:
                print(
                    f"Checkout modifié : {path} ({len(changes)} entrées; exemples: {' | '.join(changes[:5])})",
                    file=sys.stderr,
                )
        return 2
    print(
        f"Sources vérifiées : {len(selected)} sélectionnées, "
        f"{len(locked)} gitlinks verrouillés; aucun sous-module modifié."
    )
    return 0


def validate_recipe(path: Path, selected: set[str], locked: dict[str, str]) -> dict[str, Any]:
    recipe = load_json(path)
    required = {
        "schema_version",
        "name",
        "source",
        "revision",
        "version",
        "phase",
        "build_system",
        "license_spdx",
        "install_root",
        "install_subdir",
        "build_dependencies",
        "runtime_dependencies",
        "commands",
        "outputs",
    }
    optional = {"source_mode", "build_directory", "required_submodules"}
    missing = sorted(required - set(recipe))
    extra = sorted(set(recipe) - required - optional)
    if missing or extra:
        raise BuildError(f"{path.relative_to(ROOT)}: champs absents={missing}, inconnus={extra}")
    name = recipe["name"]
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise BuildError(f"{path.relative_to(ROOT)}: nom de recette invalide : {name!r}")
    if path.stem != name:
        raise BuildError(f"{path.relative_to(ROOT)}: le nom de fichier doit être {name}.json")
    if recipe["schema_version"] != 1:
        raise BuildError(f"{name}: schema_version doit valoir 1")
    source_mode = recipe.get("source_mode", "worktree")
    if not isinstance(source_mode, str) or source_mode not in {"worktree", "git-archive"}:
        raise BuildError(f"{name}: source_mode doit valoir worktree ou git-archive")
    required_submodules = recipe.get("required_submodules", [])
    if (
        not isinstance(required_submodules, list)
        or not all(isinstance(item, str) and item for item in required_submodules)
        or len(required_submodules) != len(set(required_submodules))
    ):
        raise BuildError(f"{name}: required_submodules doit être une liste de chemins distincts")
    for item in required_submodules:
        submodule_path = PurePosixPath(item)
        if submodule_path.is_absolute() or ".." in submodule_path.parts or "." in submodule_path.parts:
            raise BuildError(f"{name}: chemin de sous-module invalide : {item!r}")
    if required_submodules and source_mode != "worktree":
        raise BuildError(f"{name}: les sous-modules requis imposent source_mode=worktree")
    build_directory = recipe.get("build_directory")
    if build_directory is not None:
        if not isinstance(build_directory, str) or not build_directory:
            raise BuildError(f"{name}: build_directory doit être un chemin relatif non vide")
        build_directory_path = PurePosixPath(build_directory)
        if build_directory_path.is_absolute() or ".." in build_directory_path.parts:
            raise BuildError(f"{name}: build_directory sort de build/out/build : {build_directory!r}")
    source = recipe["source"]
    if not isinstance(source, str):
        raise BuildError(f"{name}: source doit être une chaîne")
    project_source = source.startswith("project:")
    project_relative: PurePosixPath | None = None
    if project_source:
        project_relative = PurePosixPath(source.removeprefix("project:"))
        if (
            project_relative.is_absolute()
            or not project_relative.parts
            or ".." in project_relative.parts
            or "." in project_relative.parts
        ):
            raise BuildError(f"{name}: chemin de source projet invalide : {source!r}")
        project_file = ROOT.joinpath(*project_relative.parts)
        if (
            not project_file.exists()
            or project_file.is_symlink()
            or not (project_file.is_file() or project_file.is_dir())
        ):
            raise BuildError(f"{name}: source projet absente ou non régulière : {source!r}")
    elif source not in selected:
        raise BuildError(f"{name}: source hors profil ou inconnue : {source!r}")
    if project_source and source_mode != "worktree":
        raise BuildError(f"{name}: une source projet exige source_mode=worktree")
    revision = recipe["revision"]
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40,64}", revision):
        raise BuildError(f"{name}: revision doit être un SHA complet")
    if project_source:
        project_file = ROOT.joinpath(*project_relative.parts)
        expected_project_revision = output_digest(project_file) if project_file.is_dir() else sha256_path(project_file)
        if revision != expected_project_revision:
            raise BuildError(
                f"{name}: revision du fichier projet différente de son SHA-256 "
                f"(attendu {expected_project_revision})"
            )
    elif revision != locked.get(source):
        raise BuildError(f"{name}: revision ne correspond pas au gitlink verrouillé de {source}")
    for field in ("version", "build_system", "license_spdx"):
        if not isinstance(recipe[field], str) or not recipe[field].strip():
            raise BuildError(f"{name}: {field} doit être une chaîne non vide")
    if not isinstance(recipe["phase"], str) or recipe["phase"] not in PHASES:
        raise BuildError(f"{name}: phase doit être parmi {sorted(PHASES)}")
    if not isinstance(recipe["install_root"], str) or recipe["install_root"] not in INSTALL_ROOTS:
        raise BuildError(f"{name}: install_root doit être parmi {sorted(INSTALL_ROOTS)}")
    install_subdir = recipe["install_subdir"]
    if not isinstance(install_subdir, str):
        raise BuildError(f"{name}: install_subdir doit être un chemin relatif")
    install_subdir_path = PurePosixPath(install_subdir)
    if install_subdir_path.is_absolute() or ".." in install_subdir_path.parts:
        raise BuildError(f"{name}: install_subdir sort de sa racine : {install_subdir!r}")
    if recipe["install_root"] == "none" and install_subdir:
        raise BuildError(f"{name}: install_subdir doit être vide avec install_root=none")
    for field in ("build_dependencies", "runtime_dependencies"):
        values = recipe[field]
        if not isinstance(values, list) or not all(isinstance(item, str) and NAME_RE.fullmatch(item) for item in values):
            raise BuildError(f"{name}: {field} doit être une liste de noms de recettes")
        if len(values) != len(set(values)):
            raise BuildError(f"{name}: {field} contient des doublons")
    commands = recipe["commands"]
    if not isinstance(commands, list) or not commands:
        raise BuildError(f"{name}: commands doit contenir au moins une commande explicite")
    for index, command in enumerate(commands):
        if not isinstance(command, dict) or set(command) != {"name", "cwd", "argv", "env"}:
            raise BuildError(f"{name}: commande {index} doit définir name, cwd, argv et env")
        if not isinstance(command["name"], str) or not command["name"].strip():
            raise BuildError(f"{name}: commande {index} sans nom")
        cwd = command["cwd"]
        if not isinstance(cwd, str) or cwd.split("/", 1)[0] not in COMMAND_ROOTS:
            raise BuildError(f"{name}: cwd doit commencer par source/ ou build/")
        pure_cwd = PurePosixPath(cwd)
        if pure_cwd.is_absolute() or ".." in pure_cwd.parts:
            raise BuildError(f"{name}: cwd sort de l’arbre de build : {cwd!r}")
        argv = command["argv"]
        if not isinstance(argv, list) or not argv or not all(isinstance(arg, str) for arg in argv):
            raise BuildError(f"{name}: argv doit être une liste de chaînes non vide")
        env = command["env"]
        if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
            raise BuildError(f"{name}: env doit être un dictionnaire chaîne/chaîne")
    outputs = recipe["outputs"]
    if not isinstance(outputs, list) or not outputs:
        raise BuildError(f"{name}: outputs doit contenir au moins une sortie attendue")
    for output in outputs:
        if not isinstance(output, dict) or set(output) != {"root", "path"}:
            raise BuildError(f"{name}: chaque sortie doit définir root et path")
        if not isinstance(output["root"], str) or output["root"] not in OUTPUT_ROOTS:
            raise BuildError(f"{name}: racine de sortie invalide : {output['root']!r}")
        if not isinstance(output["path"], str):
            raise BuildError(f"{name}: chemin de sortie invalide : {output['path']!r}")
        output_path = PurePosixPath(output["path"])
        if output_path.is_absolute() or not output_path.parts or ".." in output_path.parts:
            raise BuildError(f"{name}: chemin de sortie invalide : {output['path']!r}")
    return recipe


def load_recipes() -> tuple[dict[str, dict[str, Any]], list[str], dict[str, str]]:
    selected, locked = source_metadata()
    selected_set = set(selected)
    recipes: dict[str, dict[str, Any]] = {}
    for path in sorted(RECIPES_DIR.glob("*.json")):
        if path.name == "schema.json":
            continue
        recipe = validate_recipe(path, selected_set, locked)
        if recipe["name"] in recipes:
            raise BuildError(f"Nom de recette en double : {recipe['name']}")
        recipes[recipe["name"]] = recipe

    for name, recipe in recipes.items():
        missing_dependencies = sorted(
            set(recipe["build_dependencies"] + recipe["runtime_dependencies"]) - set(recipes)
        )
        if missing_dependencies:
            raise BuildError(f"{name}: recettes de dépendances absentes : {missing_dependencies}")
    return recipes, selected, locked


def selected_targets(recipes: dict[str, dict[str, Any]], selected: list[str], target: str) -> set[str]:
    if target == "all":
        covered = {recipe["source"] for recipe in recipes.values()}
        missing = [path for path in selected if path not in covered]
        if missing:
            raise BuildError(f"Recettes absentes pour {len(missing)}/{len(selected)} sources du profil :\n  " + "\n  ".join(missing))
        return set(recipes)
    if target in PHASES:
        names = {name for name, recipe in recipes.items() if recipe["phase"] == target}
        if not names:
            raise BuildError(f"Aucune recette de phase `{target}` n’est présente.")
        return names
    if target not in recipes:
        matches = [name for name, recipe in recipes.items() if recipe["source"] == target]
        if len(matches) == 1:
            return {matches[0]}
        if matches:
            raise BuildError(f"Plusieurs recettes utilisent {target}: {', '.join(sorted(matches))}; choisissez un nom de recette.")
        raise BuildError(f"Recette inconnue : {target}")
    return {target}


def dependency_order(recipes: dict[str, dict[str, Any]], targets: set[str]) -> list[str]:
    order: list[str] = []
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(name: str) -> None:
        mark = state.get(name, 0)
        if mark == 2:
            return
        if mark == 1:
            start = stack.index(name)
            raise BuildError("Cycle de dépendances : " + " -> ".join(stack[start:] + [name]))
        recipe = recipes.get(name)
        if recipe is None:
            raise BuildError(f"Recette de dépendance absente : {name}")
        state[name] = 1
        stack.append(name)
        for dependency in sorted(recipe["build_dependencies"]):
            visit(dependency)
        stack.pop()
        state[name] = 2
        order.append(name)

    for target in sorted(targets):
        visit(target)
    return order


def plan(target: str = "all") -> int:
    try:
        recipes, selected, _locked = load_recipes()
        targets = selected_targets(recipes, selected, target)
        order = dependency_order(recipes, targets)
    except BuildError as error:
        print(f"Plan VFD Voyager {Path(PROFILE_PATH).stem}: {error}", file=sys.stderr)
        return 2
    print(f"Ordre de compilation ({len(order)} recettes) :")
    for index, name in enumerate(order, 1):
        recipe = recipes[name]
        print(f"{index:03d}. [{recipe['phase']}] {name} <- {recipe['source']} ({recipe['version']})")
    return 0


def source_archive(recipe: dict[str, Any]) -> tuple[Path, str]:
    source_path = ROOT / recipe["source"]
    archive_dir = OUT / "source-archives"
    archive_dir.mkdir(parents=True, exist_ok=True)
    safe_source = recipe["source"].replace("/", "_")
    archive_path = archive_dir / f"{safe_source}-{recipe['revision']}.tar.gz"
    metadata_path = archive_path.with_suffix(".json")

    actual = checkout_head(recipe["source"])
    if actual != recipe["revision"]:
        raise BuildError(
            f"Source non alignée pour {recipe['name']}: {recipe['source']} "
            f"attend {recipe['revision']}, HEAD vaut {actual or 'absent'}"
        )

    metadata: dict[str, Any] | None = None
    if archive_path.is_file() and metadata_path.is_file():
        try:
            metadata = load_json(metadata_path)
        except BuildError:
            metadata = None
        if (
            metadata
            and metadata.get("source") == recipe["source"]
            and metadata.get("revision") == recipe["revision"]
            and metadata.get("sha256") == sha256_path(archive_path)
        ):
            return archive_path, metadata["sha256"]

    temporary_archive = archive_path.with_name(archive_path.name + f".tmp-{os.getpid()}")
    try:
        with temporary_archive.open("wb") as stream:
            archive = subprocess.Popen(
                ["git", "archive", "--format=tar", recipe["revision"]],
                cwd=source_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
            )
            assert archive.stdout is not None and archive.stderr is not None
            compressed = subprocess.run(
                ["gzip", "-1"],
                stdin=archive.stdout,
                stdout=stream,
                stderr=subprocess.PIPE,
                check=False,
            )
            archive.stdout.close()
            archive_status = archive.wait()
            archive_error = archive.stderr.read().decode("utf-8", errors="replace").strip()
        if archive_status or compressed.returncode:
            raise BuildError(
                f"{recipe['name']}: export Git/gzip en échec "
                f"(git={archive_status}, gzip={compressed.returncode}): "
                f"{archive_error or compressed.stderr.decode('utf-8', errors='replace').strip()}"
            )
        digest = sha256_path(temporary_archive)
        os.replace(temporary_archive, archive_path)
        metadata_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source": recipe["source"],
                    "revision": recipe["revision"],
                    "sha256": digest,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return archive_path, digest
    except OSError as error:
        raise BuildError(f"{recipe['name']}: impossible de créer l’archive source : {error}") from error
    finally:
        temporary_archive.unlink(missing_ok=True)


def source_tree(recipe: dict[str, Any], *, verify_worktree: bool = True) -> Path:
    if recipe["source"].startswith("project:"):
        relative = PurePosixPath(recipe["source"].removeprefix("project:"))
        path = ROOT.joinpath(*relative.parts)
        actual = (
            output_digest(path)
            if path.is_dir() and not path.is_symlink()
            else sha256_path(path)
            if path.is_file() and not path.is_symlink()
            else None
        )
        if actual != recipe["revision"]:
            raise BuildError(
                f"Source projet non alignée pour {recipe['name']}: {recipe['source']} "
                f"attend {recipe['revision']}, SHA-256 vaut {actual or 'absent'}"
            )
        return (path if path.is_dir() else path.parent).resolve()
    path = ROOT / recipe["source"]
    actual = checkout_head(recipe["source"])
    if actual != recipe["revision"]:
        raise BuildError(
            f"Source non alignée pour {recipe['name']}: {recipe['source']} "
            f"attend {recipe['revision']}, HEAD vaut {actual or 'absent'}"
        )
    required_submodule_revisions(recipe, verify_worktrees=verify_worktree)
    if recipe.get("source_mode", "worktree") == "git-archive":
        archive_path, archive_digest = source_archive(recipe)
        if sys.platform.startswith("linux"):
            work_root = build_work_root()
            source_cache = work_root / "sources" / Path(*PurePosixPath(recipe["source"]).parts)
            extraction = source_cache / recipe["revision"]
            marker = extraction / ".vfd-source-archive.json"
            if extraction.is_dir() and marker.is_file():
                data = load_json(marker)
                if (
                    data.get("source") == recipe["source"]
                    and data.get("revision") == recipe["revision"]
                ):
                    if data.get("sha256") != archive_digest:
                        marker.write_text(
                            json.dumps(
                                {
                                    "schema_version": 1,
                                    "source": recipe["source"],
                                    "revision": recipe["revision"],
                                    "sha256": archive_digest,
                                },
                                indent=2,
                                sort_keys=True,
                            )
                            + "\n",
                            encoding="utf-8",
                        )
                    return extraction
                raise BuildError(f"{recipe['name']}: l’export source présent ne correspond pas à l’archive verrouillée")
            if extraction.exists():
                raise BuildError(f"{recipe['name']}: export source incomplet dans {extraction}")
            source_cache.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="extract-", dir=source_cache) as temporary:
                temporary_path = Path(temporary)
                result = subprocess.run(
                    ["tar", "-xf", str(archive_path), "-C", str(temporary_path)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                if result.returncode:
                    raise BuildError(
                        f"{recipe['name']}: extraction git-archive en échec ({result.returncode}): "
                        f"{result.stderr.strip()}"
                    )
                (temporary_path / ".vfd-source-archive.json").write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "source": recipe["source"],
                            "revision": recipe["revision"],
                            "sha256": archive_digest,
                        },
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                os.replace(temporary_path, extraction)
            return extraction
        return path.resolve()

    if verify_worktree:
        changes = checkout_changes(recipe["source"])
        if changes is None:
            raise BuildError(f"Impossible de contrôler l’état du checkout : {recipe['source']}")
        if changes:
            raise BuildError(
                f"Source modifiée hors patch déclaré : {recipe['source']} "
                f"({len(changes)} entrées; exemples: {' | '.join(changes[:5])})"
            )
    return path.resolve()


def prepare_build(
    target: str, *, verify_worktrees: bool = True
) -> tuple[dict[str, dict[str, Any]], list[str], dict[str, Path]]:
    recipes, selected, _locked = load_recipes()
    targets = selected_targets(recipes, selected, target)
    order = dependency_order(recipes, targets)
    source_paths: dict[str, Path] = {}
    for name in order:
        recipe = recipes[name]
        source_paths[name] = source_tree(recipe, verify_worktree=verify_worktrees)
    return recipes, order, source_paths


def preflight(target: str) -> int:
    try:
        recipes, order, sources = prepare_build(target, verify_worktrees=True)
    except BuildError as error:
        print(f"Prévalidation VFD Voyager {Path(PROFILE_PATH).stem} : {error}", file=sys.stderr)
        return 2
    source_count = len({recipes[name]["source"] for name in order})
    print(
        f"Sources prévalidées pour {len(order)} recettes et {source_count} sources verrouillées; "
        "HEAD verrouillés et worktrees propres ou export Git exact préparé."
    )
    return 0


def expand(value: str, substitutions: dict[str, str]) -> str:
    try:
        return value.format_map(substitutions)
    except (KeyError, ValueError) as error:
        raise BuildError(f"Variable ou format interdit dans {value!r} : {error}") from error


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_work_root() -> Path:
    return Path(os.environ.get("VFD_BUILD_WORK_ROOT", str(OUT))).resolve()


def build_context(recipe: dict[str, Any]) -> dict[str, str]:
    native = bool(os.environ.get("VFD_BUILD_WORK_ROOT"))
    return {
        "triplet": TRIPLET,
        "sysroot": SYSROOT_ROOT.name,
        "target_root": TARGET_ROOT.name,
        "toolchain": TOOLCHAIN_ROOT.name,
        "build_directory": recipe.get("build_directory", recipe["name"]),
        "work_root": "container-native-volume" if native else "build/out",
        "sysroot_storage": "container-native-volume" if native else "build/out",
    }


def output_digest(path: Path) -> str:
    if path.is_file():
        return sha256_path(path)
    digest_builder = hashlib.sha256()
    for child in sorted(item for item in path.rglob("*") if item.is_file()):
        digest_builder.update(child.relative_to(path).as_posix().encode("utf-8") + b"\0")
        digest_builder.update(bytes.fromhex(sha256_path(child)))
    return digest_builder.hexdigest()


def manifest_cache_valid(
    name: str,
    recipe: dict[str, Any],
    dependency_manifests: dict[str, str],
) -> bool:
    manifest_path = OUT / "manifests/recipes" / f"{name}.json"
    if not manifest_path.is_file():
        return False
    try:
        manifest = load_json(manifest_path)
        expected_dependencies = {
            dependency: dependency_manifests[dependency]
            for dependency in recipe["build_dependencies"]
        }
        expected_recipe_sha = hashlib.sha256(
            json.dumps(recipe, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if (
            manifest.get("schema_version") != 1
            or manifest.get("recipe") != name
            or manifest.get("source") != recipe["source"]
            or manifest.get("source_revision") != recipe["revision"]
            or manifest.get("version") != recipe["version"]
            or manifest.get("project_version") != (ROOT / "VERSION").read_text(encoding="utf-8").strip()
            or manifest.get("recipe_sha256") != expected_recipe_sha
            or manifest.get("build_dependencies") != expected_dependencies
            or manifest.get("build_host") != {"system": platform.system(), "machine": platform.machine()}
            or manifest.get("build_context") != build_context(recipe)
            or manifest.get("source_submodules", {})
            != required_submodule_revisions(recipe, verify_worktrees=False)
        ):
            return False
        recorded_outputs = manifest.get("outputs")
        if not isinstance(recorded_outputs, list) or len(recorded_outputs) != len(recipe["outputs"]):
            return False
        work_root = build_work_root()
        build_directory = recipe.get("build_directory", name)
        build = (work_root / "build" / Path(*PurePosixPath(build_directory).parts)).resolve()
        prefix = (work_root / "prefix" / name).resolve()
        roots = {
            "build": build,
            "prefix": prefix,
            "sysroot": SYSROOT_ROOT.resolve(),
            "target": TARGET_ROOT.resolve(),
            "toolchain": TOOLCHAIN_ROOT.resolve(),
        }
        expected_output_records = {
            (item.get("root"), item.get("path")): item
            for item in recorded_outputs
            if isinstance(item, dict)
        }
        for output in recipe["outputs"]:
            root = output["root"]
            relative = output["path"]
            record = expected_output_records.get((root, relative))
            if record is None:
                return False
            base = roots[root]
            path = (base / relative).resolve()
            try:
                path.relative_to(base)
            except ValueError:
                return False
            if not path.exists() or output_digest(path) != record.get("sha256"):
                return False
        return True
    except (BuildError, KeyError, OSError, TypeError, ValueError):
        return False


def merge_prefix(source: Path, destination: Path, recipe_name: str) -> None:
    """Merge staged files without silently replacing another recipe's payload."""
    for item in sorted(source.rglob("*")):
        relative = item.relative_to(source)
        target_path = destination / relative
        if item.is_dir() and not item.is_symlink():
            target_path.mkdir(parents=True, exist_ok=True)
            continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if item.is_symlink():
            link_target = os.readlink(item)
            if target_path.is_symlink() and os.readlink(target_path) == link_target:
                continue
            if target_path.exists() or target_path.is_symlink():
                raise BuildError(f"{recipe_name}: collision de fichier installé sur {target_path}")
            target_path.symlink_to(link_target)
            continue
        if target_path.is_symlink():
            raise BuildError(f"{recipe_name}: sortie régulière en collision avec un lien sur {target_path}")
        if target_path.is_file():
            if sha256_path(item) == sha256_path(target_path):
                continue
            raise BuildError(f"{recipe_name}: collision de contenu installé sur {target_path}")
        if target_path.exists():
            raise BuildError(f"{recipe_name}: type de sortie incompatible sur {target_path}")
        shutil.copy2(item, target_path)


def run_recipe(
    name: str,
    recipe: dict[str, Any],
    dependency_manifests: dict[str, str],
    source: Path,
) -> None:
    work_root = build_work_root()
    sysroot = SYSROOT_ROOT.resolve()
    target = TARGET_ROOT.resolve()
    toolchain = TOOLCHAIN_ROOT.resolve()
    build_directory = recipe.get("build_directory", name)
    build = (work_root / "build" / Path(*PurePosixPath(build_directory).parts)).resolve()
    try:
        build.relative_to(work_root / "build")
    except ValueError as error:
        raise BuildError(f"{name}: build_directory sort de build/out/build") from error
    prefix = (work_root / "prefix" / name).resolve()
    for directory in (build, prefix, sysroot, target, toolchain):
        directory.mkdir(parents=True, exist_ok=True)
    raw_jobs = os.environ.get("VFD_BUILD_JOBS", str(max(1, os.cpu_count() or 1)))
    try:
        jobs_value = int(raw_jobs)
    except ValueError as error:
        raise BuildError(f"VFD_BUILD_JOBS doit être un entier positif, reçu : {raw_jobs!r}") from error
    if jobs_value < 1:
        raise BuildError(f"VFD_BUILD_JOBS doit être supérieur à zéro, reçu : {jobs_value}")
    jobs = str(jobs_value)
    substitutions = {
        "source": str(source),
        "build": str(build),
        "prefix": str(prefix),
        "sysroot": str(sysroot),
        "target": str(target),
        "toolchain": str(toolchain),
        "toolchain_compat": str(TOOLCHAIN_COMPAT_ROOT),
        "project": str(ROOT),
        "jobs": jobs,
        "triplet": TRIPLET,
    }
    log_dir = OUT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{name}.log"
    clean_env = {
        "PATH": str(toolchain / "bin") + os.pathsep + os.defpath,
        "HOME": str(work_root / "home"),
        "TMPDIR": str(work_root / "tmp"),
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
    }
    Path(clean_env["HOME"]).mkdir(parents=True, exist_ok=True)
    Path(clean_env["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        for command in recipe["commands"]:
            cwd_spec = command["cwd"].split("/", 1)
            base = source if cwd_spec[0] == "source" else build
            cwd = base.joinpath(*PurePosixPath(cwd_spec[1]).parts) if len(cwd_spec) > 1 else base
            if cwd_spec[0] == "source" and not cwd.is_dir():
                raise BuildError(f"{name}: répertoire source absent (les recettes ne créent rien dans les sources) : {cwd}")
            if cwd_spec[0] == "build":
                cwd.mkdir(parents=True, exist_ok=True)
            argv = [expand(argument, substitutions) for argument in command["argv"]]
            env = dict(clean_env)
            env.update({key: expand(value, substitutions) for key, value in command["env"].items()})
            log.write(f"$ ({command['name']}) cwd={cwd}\n")
            log.write("argv=" + json.dumps(argv, ensure_ascii=False) + "\n")
            log.flush()
            print(f"[{name}] {command['name']}", flush=True)
            try:
                result = subprocess.run(argv, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
            except OSError as error:
                raise BuildError(f"{name}: impossible de lancer {command['name']!r}: {error}") from error
            if result.returncode:
                raise BuildError(f"{name}: commande {command['name']!r} en échec ({result.returncode}); journal {log_path}")

    roots = {
        "build": build,
        "prefix": prefix,
        "sysroot": sysroot,
        "target": target,
        "toolchain": toolchain,
    }
    if recipe["install_root"] != "none":
        destination = roots[recipe["install_root"]] / recipe["install_subdir"]
        destination.mkdir(parents=True, exist_ok=True)
        merge_prefix(prefix, destination, name)

    resolved_outputs: list[dict[str, str]] = []
    for output in recipe["outputs"]:
        output_root = roots[output["root"]]
        path = (output_root / output["path"]).resolve()
        try:
            path.relative_to(output_root)
        except ValueError as error:
            raise BuildError(f"{name}: sortie hors de sa racine : {output['root']}/{output['path']}") from error
        if not path.exists():
            raise BuildError(f"{name}: sortie déclarée absente : {output['root']}/{output['path']}")
        digest = output_digest(path)
        resolved_outputs.append({"root": output["root"], "path": output["path"], "sha256": digest})

    manifest = {
        "schema_version": 1,
        "recipe": name,
        "source": recipe["source"],
        "source_revision": recipe["revision"],
        "version": recipe["version"],
        "install_root": recipe["install_root"],
        "install_subdir": recipe["install_subdir"],
        "project_version": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "build_host": {"system": platform.system(), "machine": platform.machine()},
        "build_context": build_context(recipe),
        "recipe_sha256": hashlib.sha256(json.dumps(recipe, sort_keys=True).encode("utf-8")).hexdigest(),
        "build_dependencies": {dependency: dependency_manifests[dependency] for dependency in recipe["build_dependencies"]},
        "source_submodules": required_submodule_revisions(recipe, verify_worktrees=False),
        "completed_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "outputs": resolved_outputs,
    }
    manifest_dir = OUT / "manifests/recipes"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{name}.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    dependency_manifests[name] = sha256_path(manifest_path)


def build(target: str) -> int:
    try:
        if sys.platform != "linux" or platform.machine().lower() not in {"x86_64", "amd64", "aarch64", "arm64"}:
            raise BuildError("Le build croisé VFD requiert Linux x86_64 ou aarch64; utilisez l’environnement build/host.")
        # On macOS, the source worktrees were checked on the host before Docker
        # mounted them. Repeating `git status` through that bind mount is very
        # slow for large upstream repositories. HEADs are still checked here.
        verify_worktrees = os.environ.get("VFD_SOURCE_STATUS_PREVERIFIED") != "1"
        recipes, order, source_paths = prepare_build(target, verify_worktrees=verify_worktrees)
        dependency_manifests: dict[str, str] = {}
        for name in order:
            recipe = recipes[name]
            manifest_path = OUT / "manifests/recipes" / f"{name}.json"
            if manifest_cache_valid(name, recipe, dependency_manifests):
                dependency_manifests[name] = sha256_path(manifest_path)
                print(f"[{name}] manifeste et sorties vérifiés; build réutilisé", flush=True)
                continue
            source = source_paths[name]
            run_recipe(name, recipe, dependency_manifests, source)
    except BuildError as error:
        print(f"Build VFD Voyager {Path(PROFILE_PATH).stem}: {error}", file=sys.stderr)
        return 2
    return 0
