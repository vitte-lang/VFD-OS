#!/usr/bin/env python3
"""Assemble a VFD-OS UEFI live/install ISO from project-built root filesystems."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any


REPO = Path(__file__).resolve().parents[1]
MANIFEST_RELATIVE = Path("usr/share/vfd-os/build-manifest.json")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z_.+-]{0,63}$")
REVISION_RE = re.compile(r"^[a-f0-9]{40,64}$")
ISO_LABEL = "VFDOSLIVE"


class BuildError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise BuildError(f"Fichier requis absent : {path}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise BuildError(f"Impossible de lire le JSON {path} : {error}") from error
    if not isinstance(data, dict):
        raise BuildError(f"Le document JSON doit être un objet : {path}")
    return data


def require_path(path: Path, description: str, *, executable: bool = False) -> None:
    if not path.exists():
        raise BuildError(f"Entrée manquante ({description}) : {path}")
    if executable and not os.access(path, os.X_OK):
        raise BuildError(f"Fichier non exécutable ({description}) : {path}")


def find_executable(root: Path, candidates: tuple[str, ...], description: str) -> Path:
    for candidate in candidates:
        path = root / candidate
        if path.exists() and os.access(path, os.X_OK):
            return path
    choices = ", ".join(str(root / item) for item in candidates)
    raise BuildError(f"{description} absent du rootfs ({choices})")


def validate_rootfs_manifest(
    root: Path,
    expected_kind: str,
    version: str,
    source_hash: str,
    project_commit: str | None,
    locked_sources: dict[str, str],
) -> dict[str, Any]:
    manifest_path = root / MANIFEST_RELATIVE
    manifest = load_json(manifest_path)
    expected = {
        "schema_version": 1,
        "product": "VFD-OS",
        "image_version": version,
        "rootfs_kind": expected_kind,
        "architecture": "x86_64",
        "target_triplet": "x86_64-vfdos-linux-gnu",
        "source_set_sha256": source_hash,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            raise BuildError(
                f"{manifest_path}: {key} vaut {manifest.get(key)!r}, attendu {value!r}"
            )
    if not isinstance(manifest.get("kernel_release"), str) or not manifest["kernel_release"]:
        raise BuildError(f"{manifest_path}: kernel_release doit être renseigné")
    manifest_commit = manifest.get("project_commit")
    if not isinstance(manifest_commit, str) or not REVISION_RE.fullmatch(manifest_commit):
        raise BuildError(f"{manifest_path}: project_commit doit être un SHA complet")
    if project_commit is not None and manifest_commit != project_commit:
        raise BuildError("Les rootfs live et cible proviennent de commits de projet différents")
    for field in ("kernel_features", "initramfs_modules", "locales"):
        if not isinstance(manifest.get(field), list) or not all(isinstance(item, str) for item in manifest[field]):
            raise BuildError(f"{manifest_path}: {field} doit être une liste de chaînes")
    required_features = {"CONFIG_BLK_DEV_LOOP", "CONFIG_EXT4_FS", "CONFIG_ISO9660_FS", "CONFIG_OVERLAY_FS", "CONFIG_SQUASHFS", "CONFIG_SQUASHFS_ZLIB"}
    missing_features = required_features.difference(manifest["kernel_features"])
    if missing_features:
        raise BuildError(f"{manifest_path}: capacités noyau manquantes : {', '.join(sorted(missing_features))}")
    required_locales = {"fr_FR.UTF-8", "en_US.UTF-8"}
    missing_locales = required_locales.difference(manifest["locales"])
    if missing_locales:
        raise BuildError(f"{manifest_path}: locales compilées manquantes : {', '.join(sorted(missing_locales))}")
    required_initramfs = {"rootfs-block"}
    if expected_kind == "live":
        required_initramfs.add("dmsquash-live")
    missing_modules = required_initramfs.difference(manifest["initramfs_modules"])
    if missing_modules:
        raise BuildError(f"{manifest_path}: modules dracut manquants : {', '.join(sorted(missing_modules))}")
    components = manifest.get("components")
    if not isinstance(components, list) or not components:
        raise BuildError(f"{manifest_path}: components doit être une liste non vide")
    for component in components:
        if not isinstance(component, dict):
            raise BuildError(f"{manifest_path}: composant invalide")
        for key in ("name", "version", "source_path", "source_revision", "license_spdx"):
            if not isinstance(component.get(key), str) or not component[key]:
                raise BuildError(f"{manifest_path}: champ composant invalide : {key}")
        if not REVISION_RE.fullmatch(component["source_revision"]):
            raise BuildError(
                f"{manifest_path}: révision non épinglée pour {component['name']} : "
                f"{component['source_revision']}"
            )
        source_path = PurePosixPath(component["source_path"])
        if source_path.is_absolute() or ".." in source_path.parts:
            raise BuildError(f"{manifest_path}: chemin source non relatif ou hors projet : {component['source_path']}")
        source_key = component["source_path"].rstrip("/")
        matching_locked_paths = [
            path for path in locked_sources
            if source_key == path or source_key.startswith(path.rstrip("/") + "/")
        ]
        if matching_locked_paths:
            locked_path = max(matching_locked_paths, key=len)
            expected_revision = locked_sources[locked_path]
        else:
            if not (REPO / source_path).exists():
                raise BuildError(f"{manifest_path}: chemin source inconnu : {component['source_path']}")
            expected_revision = manifest_commit
        if component["source_revision"] != expected_revision:
            raise BuildError(
                f"{manifest_path}: {component['name']} n'est pas aligné sur la provenance "
                f"déclarée pour {component['source_path']} (attendu {expected_revision})"
            )
    return manifest


def validate_rootfs_contents(live: Path, target: Path, live_manifest: dict[str, Any], target_manifest: dict[str, Any]) -> None:
    live_locales = set(live_manifest["locales"])
    target_locales = set(target_manifest["locales"])
    if not live_locales.issubset(target_locales):
        missing = ", ".join(sorted(live_locales - target_locales))
        raise BuildError(f"Locales disponibles dans le live mais absentes de la cible : {missing}")
    for root, kind, manifest in ((live, "live", live_manifest), (target, "target", target_manifest)):
        if manifest["kernel_release"] != live_manifest["kernel_release"]:
            raise BuildError("Les rootfs live et cible déclarent des versions de noyau différentes")
        require_path(root / "etc/os-release", f"identité du rootfs {kind}")
        require_path(root / "usr/lib/modules" / manifest["kernel_release"], f"modules du noyau {kind}")
        require_path(root / "usr/share/zoneinfo/Europe/Paris", f"base de fuseaux horaires {kind}")

    find_executable(live, ("usr/bin/calamares", "bin/calamares"), "Calamares")
    find_executable(live, ("usr/bin/startplasma-wayland", "usr/bin/startplasma-x11"), "session Plasma live")
    find_executable(live, ("usr/bin/unsquashfs", "usr/sbin/unsquashfs", "bin/unsquashfs", "sbin/unsquashfs"), "unsquashfs live")
    find_executable(live, ("usr/bin/rsync", "bin/rsync"), "rsync live")
    find_executable(live, ("usr/bin/ckbcomp", "usr/sbin/ckbcomp", "bin/ckbcomp", "sbin/ckbcomp"), "ckbcomp live")
    require_path(live / "etc/locale.conf", "locale par défaut du système live")
    for rel in ("etc/passwd", "etc/group", "etc/shadow", "etc/locale.gen"):
        require_path(target / rel, f"configuration cible {rel}")
    root_shadow = next(
        (line.split(":") for line in (target / "etc/shadow").read_text(encoding="utf-8").splitlines() if line.startswith("root:")),
        None,
    )
    if root_shadow is None or len(root_shadow) < 2 or not root_shadow[1].startswith(("!", "*")):
        raise BuildError("Le compte root du rootfs cible doit être verrouillé avant l'installation")
    sudoers = target / "etc/sudoers"
    require_path(sudoers, "configuration sudo cible")
    sudoers_text = sudoers.read_text(encoding="utf-8")
    if not any(line.strip() in {"#includedir /etc/sudoers.d", "@includedir /etc/sudoers.d"} for line in sudoers_text.splitlines()):
        raise BuildError("/etc/sudoers doit inclure /etc/sudoers.d pour activer le groupe wheel")
    locale_gen_lines = (target / "etc/locale.gen").read_text(encoding="utf-8").splitlines()
    locale_gen_names = set()
    for line in locale_gen_lines:
        fields = line.strip().lstrip("#").strip().split()
        if len(fields) == 2:
            locale_gen_names.add(fields[0])
    missing_gen_locales = target_locales - locale_gen_names
    if missing_gen_locales:
        raise BuildError("Locales du manifeste absentes de /etc/locale.gen : " + ", ".join(sorted(missing_gen_locales)))
    live_locale_conf = (live / "etc/locale.conf").read_text(encoding="utf-8").splitlines()
    if "LANG=fr_FR.UTF-8" not in live_locale_conf:
        raise BuildError("Le système live doit démarrer avec LANG=fr_FR.UTF-8")
    find_executable(target, ("usr/bin/locale-gen", "usr/sbin/locale-gen", "bin/locale-gen", "sbin/locale-gen"), "locale-gen")
    find_executable(target, ("usr/bin/useradd", "usr/sbin/useradd", "bin/useradd", "sbin/useradd"), "useradd")
    find_executable(target, ("usr/bin/groupadd", "usr/sbin/groupadd", "bin/groupadd", "sbin/groupadd"), "groupadd")
    find_executable(target, ("usr/bin/usermod", "usr/sbin/usermod", "bin/usermod", "sbin/usermod"), "usermod")
    find_executable(target, ("usr/bin/passwd", "usr/bin/chpasswd", "usr/sbin/passwd", "usr/sbin/chpasswd"), "outil mot de passe")
    find_executable(target, ("usr/bin/sudo", "usr/sbin/sudo", "bin/sudo", "sbin/sudo"), "sudo")
    find_executable(target, ("usr/bin/bash", "bin/bash"), "Bash")
    find_executable(target, ("usr/bin/chown", "bin/chown"), "chown")
    find_executable(target, ("usr/bin/grub-install", "usr/sbin/grub-install", "bin/grub-install", "sbin/grub-install"), "grub-install")
    find_executable(target, ("usr/bin/grub-mkconfig", "usr/sbin/grub-mkconfig", "bin/grub-mkconfig", "sbin/grub-mkconfig"), "grub-mkconfig")
    find_executable(target, ("usr/bin/grub-probe", "usr/sbin/grub-probe", "bin/grub-probe", "sbin/grub-probe"), "grub-probe")
    find_executable(target, ("usr/bin/efibootmgr", "usr/sbin/efibootmgr", "bin/efibootmgr", "sbin/efibootmgr"), "efibootmgr")
    find_executable(target, ("usr/lib/systemd/systemd", "lib/systemd/systemd", "sbin/init"), "systemd")
    find_executable(target, ("usr/bin/systemctl", "bin/systemctl"), "systemctl")
    find_executable(target, ("usr/bin/startplasma-wayland", "usr/bin/startplasma-x11"), "session Plasma cible")
    require_path(target / "usr/lib/grub/x86_64-efi", "modules GRUB EFI x86_64")
    require_path(target / "etc/grub.d/10_linux", "script GRUB de détection du noyau")
    require_path(target / "etc/default/grub", "configuration GRUB cible")
    for unit in ("sddm.service", "NetworkManager.service"):
        if not any((target / base / unit).exists() for base in ("usr/lib/systemd/system", "lib/systemd/system")):
            raise BuildError(f"Service systemd cible absent : {unit}")
    if not any((target / base).exists() for base in ("usr/share/wayland-sessions", "usr/share/xsessions")):
        raise BuildError("Aucun répertoire de session de bureau n'est présent dans le rootfs cible")
    session_files = [
        path for base in ("usr/share/wayland-sessions", "usr/share/xsessions")
        for path in (target / base).glob("*.desktop")
    ]
    if not session_files:
        raise BuildError("Aucune session .desktop n'est présente pour SDDM dans le rootfs cible")
    target_kernels = [path for path in (target / "boot").glob("vmlinuz*") if path.is_file()]
    target_initrds = [
        path for pattern in ("initramfs.img", "initramfs-*.img", "initrd.img", "initrd-*.img")
        for path in (target / "boot").glob(pattern) if path.is_file()
    ]
    if not target_kernels or not target_initrds:
        raise BuildError("Le rootfs cible doit contenir au moins un noyau et un initramfs dans /boot")


def one_boot_file(root: Path, patterns: tuple[str, ...], description: str, explicit: Path | None) -> Path:
    if explicit is not None:
        path = explicit.resolve()
        require_path(path, description)
        return path
    candidates: set[Path] = set()
    boot = root / "boot"
    for pattern in patterns:
        candidates.update(path.resolve() for path in boot.glob(pattern) if path.is_file())
    if len(candidates) != 1:
        choices = ", ".join(str(item) for item in sorted(candidates)) or "aucun"
        raise BuildError(
            f"Il faut exactement un fichier {description} dans {boot}; trouvés : {choices}. "
            "Passez --kernel ou --initramfs pour lever l'ambiguïté."
        )
    return next(iter(candidates))


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    print("+", " ".join(command), flush=True)
    try:
        subprocess.run(command, cwd=cwd, env=env, check=True)
    except FileNotFoundError as error:
        raise BuildError(f"Outil absent : {command[0]}") from error
    except subprocess.CalledProcessError as error:
        raise BuildError(f"Commande échouée (code {error.returncode}) : {command[0]}") from error


def version_output(command: str) -> str:
    try:
        result = subprocess.run([command, "--version"], check=False, text=True, capture_output=True)
    except OSError:
        return "unavailable"
    output = (result.stdout or result.stderr).strip().splitlines()
    return output[0] if output else "unknown"


def write_json(path: Path, data: dict[str, Any]) -> bytes:
    encoded = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(encoded)
    return encoded


def merge_components(live: dict[str, Any], target: dict[str, Any]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for root_kind, manifest in (("live", live), ("target", target)):
        for entry in manifest["components"]:
            key = (
                entry["name"],
                entry["version"],
                entry["source_path"],
                entry["source_revision"],
            )
            item = merged.setdefault(key, {**entry, "included_in": []})
            if root_kind not in item["included_in"]:
                item["included_in"].append(root_kind)
    result = list(merged.values())
    for item in result:
        item["included_in"].sort()
    return sorted(result, key=lambda item: (item["name"].casefold(), item["version"], item["source_path"]))


def installer_config_hash() -> str:
    inputs = [REPO / "install/VERSION"]
    inputs.extend(sorted((REPO / "install/calamares").rglob("*")))
    inputs.extend(sorted((REPO / "install/live/overlay").rglob("*")))
    digest = hashlib.sha256()
    for path in sorted({item for item in inputs if item.is_file()}):
        digest.update(path.relative_to(REPO).as_posix().encode("utf-8") + b"\0")
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def stage_configs(live_root: Path, stage_root: Path, version: str) -> None:
    run(["rsync", "-aHAX", "--numeric-ids", f"{live_root}/", f"{stage_root}/"])
    overlay = REPO / "install/live/overlay"
    run(["rsync", "-aHAX", "--numeric-ids", f"{overlay}/", f"{stage_root}/"])

    calamares_etc = stage_root / "etc/calamares"
    modules_target = calamares_etc / "modules"
    branding_target = calamares_etc / "branding/vfdos"
    modules_target.mkdir(parents=True, exist_ok=True)
    branding_target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "install/calamares/settings.conf", calamares_etc / "settings.conf")
    for config in sorted((REPO / "install/calamares/modules").glob("*.conf")):
        shutil.copy2(config, modules_target / config.name)
    for source in (REPO / "install/calamares/branding/vfdos").iterdir():
        if source.is_file():
            content = source.read_text(encoding="utf-8").replace("@IMAGE_VERSION@", version)
            (branding_target / source.name).write_text(content, encoding="utf-8")


def assemble(args: argparse.Namespace) -> int:
    if not sys.platform.startswith("linux") or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise BuildError("La fabrication de l'ISO doit être exécutée sur Linux x86_64.")
    if os.geteuid() != 0:
        raise BuildError("Exécutez l'assemblage en root pour préserver les propriétaires du rootfs dans SquashFS.")

    for tool in ("mksquashfs", "xorriso", "rsync"):
        if shutil.which(tool) is None:
            raise BuildError(f"Outil hôte absent : {tool}; consultez build/host/ubuntu-24.04-packages.txt")

    grub_mkrescue = args.grub_mkrescue.resolve()
    grub_mkimage = args.grub_mkimage.resolve()
    grub_platform_dir = args.grub_platform_dir.resolve()
    require_path(grub_mkrescue, "grub-mkrescue construit depuis les sources VFD-OS", executable=True)
    require_path(grub_mkimage, "grub-mkimage construit depuis les sources VFD-OS", executable=True)
    require_path(grub_platform_dir / "modinfo.sh", "métadonnées des modules GRUB x86_64-efi")
    require_path(grub_platform_dir / "normal.mod", "module GRUB x86_64-efi normal")
    require_path(grub_platform_dir / "linux.mod", "module GRUB x86_64-efi linux")
    require_path(grub_platform_dir / "iso9660.mod", "module GRUB x86_64-efi iso9660")

    live_root = args.live_rootfs.resolve()
    target_root = args.target_rootfs.resolve()
    for root, label in ((live_root, "rootfs live VFD-OS"), (target_root, "rootfs cible VFD-OS")):
        if not root.is_dir():
            raise BuildError(f"{label} absent : {root}. Les recettes VFD-OS doivent produire ce rootfs d'abord.")

    version_path = args.version_file.resolve()
    try:
        version = args.image_version or version_path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise BuildError(f"Impossible de lire la version d'image {version_path}: {error}") from error
    if not VERSION_RE.fullmatch(version):
        raise BuildError(f"Version d'image invalide : {version!r}")

    source_lock_path = args.source_lock.resolve()
    source_lock = load_json(source_lock_path)
    source_hash = source_lock.get("source_set_sha256")
    if not isinstance(source_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", source_hash):
        raise BuildError(f"source_set_sha256 invalide dans {source_lock_path}")
    locked_sources = {
        item["path"]: item["revision"]
        for item in source_lock.get("sources", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("revision"), str)
    }

    live_manifest_path = live_root / MANIFEST_RELATIVE
    target_manifest_path = target_root / MANIFEST_RELATIVE
    live_manifest = validate_rootfs_manifest(live_root, "live", version, source_hash, None, locked_sources)
    target_manifest = validate_rootfs_manifest(
        target_root,
        "target",
        version,
        source_hash,
        live_manifest["project_commit"],
        locked_sources,
    )
    validate_rootfs_contents(live_root, target_root, live_manifest, target_manifest)

    kernel = one_boot_file(live_root, ("vmlinuz", "vmlinuz-*"), "noyau live", args.kernel)
    initramfs = one_boot_file(
        live_root,
        ("initramfs.img", "initramfs-*.img", "initrd.img", "initrd-*.img"),
        "initramfs live",
        args.initramfs,
    )
    if not initramfs.stat().st_size:
        raise BuildError(f"L'initramfs live est vide : {initramfs}")

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact_stem = f"VFD-OS-{version}-x86_64-uefi"
    iso_path = out_dir / f"{artifact_stem}.iso"
    manifest_path = out_dir / f"{artifact_stem}-manifest.json"
    components_path = out_dir / f"{artifact_stem}-components.json"
    checksum_path = out_dir / f"{artifact_stem}.iso.sha256"

    with tempfile.TemporaryDirectory(prefix="vfdos-live-iso-", dir=out_dir) as work_dir_name:
        work_dir = Path(work_dir_name)
        stage = work_dir / "iso"
        live_stage = work_dir / "live-rootfs"
        liveos = stage / "LiveOS"
        images = stage / "images"
        grub_dir = stage / "boot/grub"
        for path in (live_stage, liveos, images, grub_dir, stage / "VFD-OS"):
            path.mkdir(parents=True, exist_ok=True)

        stage_configs(live_root, live_stage, version)
        run(["mksquashfs", str(live_stage), str(liveos / "vfdos-live.squashfs"), "-noappend", "-comp", "gzip", "-no-progress"])
        run(["mksquashfs", str(target_root), str(liveos / "vfdos-target.squashfs"), "-noappend", "-comp", "gzip", "-no-progress"])
        shutil.copy2(kernel, images / "vmlinuz")
        shutil.copy2(initramfs, images / "initramfs.img")
        payload_manifest = {
            "live_rootfs": {
                "file_in_iso": "LiveOS/vfdos-live.squashfs",
                "sha256": sha256_file(liveos / "vfdos-live.squashfs"),
                "size_bytes": (liveos / "vfdos-live.squashfs").stat().st_size,
            },
            "target_rootfs": {
                "file_in_iso": "LiveOS/vfdos-target.squashfs",
                "sha256": sha256_file(liveos / "vfdos-target.squashfs"),
                "size_bytes": (liveos / "vfdos-target.squashfs").stat().st_size,
            },
            "kernel": {"file_in_iso": "images/vmlinuz", "sha256": sha256_file(images / "vmlinuz")},
            "initramfs": {"file_in_iso": "images/initramfs.img", "sha256": sha256_file(images / "initramfs.img")},
        }

        components = {
            "schema_version": 1,
            "product": "VFD-OS",
            "image_version": version,
            "architecture": "x86_64",
            "target_triplet": "x86_64-vfdos-linux-gnu",
            "project_commit": live_manifest["project_commit"],
            "source_set_sha256": source_hash,
            "installer_config_sha256": installer_config_hash(),
            "components": merge_components(live_manifest, target_manifest),
        }
        components_bytes = (json.dumps(components, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (stage / "VFD-OS/components-manifest.json").write_bytes(components_bytes)
        (stage / "VFD-OS/image-version.txt").write_text(f"{version}\n", encoding="utf-8")

        grub_cfg = f'''set timeout=10
set default=0

menuentry 'VFD Voyager {version} — démarrer en mode live' {{
    search --no-floppy --label {ISO_LABEL} --set=root
    linux /images/vmlinuz root=live:CDLABEL={ISO_LABEL} rd.live.dir=LiveOS rd.live.squashimg=vfdos-live.squashfs rd.live.overlay.overlayfs=1 ro quiet
    initrd /images/initramfs.img
}}

menuentry 'VFD Voyager {version} — diagnostic live' {{
    search --no-floppy --label {ISO_LABEL} --set=root
    linux /images/vmlinuz root=live:CDLABEL={ISO_LABEL} rd.live.dir=LiveOS rd.live.squashimg=vfdos-live.squashfs rd.live.overlay.overlayfs=1 rd.shell=1 rd.debug rd.live.debug=1 loglevel=7
    initrd /images/initramfs.img
}}
'''
        (grub_dir / "grub.cfg").write_text(grub_cfg, encoding="utf-8")

        temporary_iso = work_dir / iso_path.name
        run(
            [
                str(grub_mkrescue),
                "--output",
                str(temporary_iso),
                f"--grub-mkimage={grub_mkimage}",
                f"--directory={grub_platform_dir}",
                "--product-name=VFD Voyager",
                f"--product-version={version}",
                "-volid",
                ISO_LABEL,
                str(stage),
            ],
            env={**os.environ, "PATH": str(grub_mkrescue.parent) + os.pathsep + os.environ.get("PATH", "")},
        )
        require_path(temporary_iso, "ISO assemblée")
        if not temporary_iso.stat().st_size:
            raise BuildError("grub-mkrescue a produit une ISO vide")
        os.replace(temporary_iso, iso_path)

    components_path.write_bytes(components_bytes)
    components_hash = sha256_file(components_path)
    artifact_manifest = {
        "schema_version": 1,
        "product": "VFD-OS",
        "image_version": version,
        "architecture": "x86_64",
        "firmware": ["UEFI"],
        "target_triplet": "x86_64-vfdos-linux-gnu",
        "project_commit": live_manifest["project_commit"],
        "created_utc": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "source_set_sha256": source_hash,
        "installer_config_sha256": installer_config_hash(),
        "image_assembler_sha256": sha256_file(Path(__file__).resolve()),
        "kernel_release": live_manifest["kernel_release"],
        "rootfs_manifests": {
            "live": {"path": str(live_manifest_path.relative_to(live_root)), "sha256": sha256_file(live_manifest_path)},
            "target": {"path": str(target_manifest_path.relative_to(target_root)), "sha256": sha256_file(target_manifest_path)},
        },
        "component_manifest": {"file": components_path.name, "sha256": components_hash},
        "build_tools": {
            "grub_mkrescue": version_output(str(grub_mkrescue)),
            "grub_mkimage": version_output(str(grub_mkimage)),
            "mksquashfs": version_output("mksquashfs"),
            "xorriso": version_output("xorriso"),
        },
        "artifacts": {
            **payload_manifest,
            "iso": {"file": iso_path.name, "size_bytes": iso_path.stat().st_size, "sha256": sha256_file(iso_path)},
        },
    }
    write_json(manifest_path, artifact_manifest)
    iso_hash = sha256_file(iso_path)
    checksum_path.write_text(f"{iso_hash}  {iso_path.name}\n", encoding="ascii")
    print(f"ISO : {iso_path}")
    print(f"Manifeste composants : {components_path}")
    print(f"Manifeste image : {manifest_path}")
    print(f"SHA-256 : {checksum_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-rootfs", type=Path, default=REPO / "build/out/rootfs/live")
    parser.add_argument("--target-rootfs", type=Path, default=REPO / "build/out/rootfs/target")
    parser.add_argument("--kernel", type=Path, help="noyau du rootfs live si plusieurs sont présents")
    parser.add_argument("--initramfs", type=Path, help="initramfs du rootfs live si plusieurs sont présents")
    parser.add_argument("--grub-mkrescue", type=Path, default=REPO / "build/out/host-tools/bin/grub-mkrescue")
    parser.add_argument("--grub-mkimage", type=Path, default=REPO / "build/out/host-tools/bin/grub-mkimage")
    parser.add_argument("--grub-platform-dir", type=Path, default=REPO / "build/out/grub/x86_64-efi")
    parser.add_argument("--out-dir", type=Path, default=REPO / "build/out/artifacts")
    parser.add_argument("--version-file", type=Path, default=REPO / "install/VERSION")
    parser.add_argument("--image-version", help="remplace install/VERSION pour un build ponctuel")
    parser.add_argument("--source-lock", type=Path, default=REPO / "architecture/sources.lock.json")
    args = parser.parse_args()
    try:
        return assemble(args)
    except BuildError as error:
        print(f"Erreur: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
