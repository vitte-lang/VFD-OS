#!/usr/bin/env python3
"""Assemble the first Voyager 49 console live ISO from the built target root."""

from __future__ import annotations

import gzip
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/out"
TARGET = OUT / "target-root-voyager_49"
KERNEL = OUT / "buildroot/images/bzImage"
GRUB_PREFIX = OUT / "host-tools"
GRUB_MKRESCUE = GRUB_PREFIX / "bin/grub-mkrescue"
ARTIFACTS = OUT / "artifacts"
ISO = ARTIFACTS / "VFD-voyager_49-console-x86_64.iso"
INITRAMFS = ARTIFACTS / "VFD-voyager_49-console-x86_64.initramfs.cpio.gz"


def fail(message: str) -> int:
    print(f"build-console-iso: {message}", file=sys.stderr)
    return 2


def rootfs_members(root: Path) -> list[str]:
    members = ["."]
    for current, directories, files in os.walk(root, topdown=True, followlinks=False):
        directories.sort()
        files.sort()
        current_path = Path(current)
        for name in directories:
            path = current_path / name
            members.append("./" + path.relative_to(root).as_posix())
        for name in files:
            path = current_path / name
            members.append("./" + path.relative_to(root).as_posix())
    return sorted(set(members), key=os.fsencode)


def make_initramfs(root: Path, destination: Path, temporary: Path) -> None:
    members = rootfs_members(root)
    archive = temporary / "rootfs.cpio"
    with archive.open("wb") as output:
        subprocess.run(
            ["cpio", "--null", "--create", "--format=newc", "--owner=0:0", "--reproducible"],
            cwd=root,
            input=b"\0".join(os.fsencode(member) for member in members) + b"\0",
            stdout=output,
            check=True,
        )
    with archive.open("rb") as source, destination.open("wb") as compressed:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=compressed, mtime=0) as stream:
            shutil.copyfileobj(source, stream, length=1024 * 1024)


def required_target_files() -> list[str]:
    required = (
        "init",
        "etc/os-release",
        "etc/issue",
        "usr/bin/bash",
        "usr/bin/ls",
        "lib64/ld-linux-x86-64.so.2",
        "lib64/libc.so.6",
        "usr/lib64/libgcc_s.so.1",
        "usr/lib64/libstdc++.so.6",
    )
    return [relative for relative in required if not (TARGET / relative).exists()]


def main() -> int:
    if platform.system() != "Linux" or platform.machine().lower() not in {
        "x86_64", "amd64", "aarch64", "arm64"
    }:
        return fail("l’assemblage doit s’exécuter dans un conteneur Linux x86_64 ou ARM64.")
    if shutil.which("cpio") is None:
        return fail("outil cpio absent du conteneur hôte.")
    for path in (KERNEL, GRUB_MKRESCUE, OUT / "grub/i386-pc/modinfo.sh", OUT / "grub/x86_64-efi/modinfo.sh", TARGET):
        if not path.exists():
            return fail(f"composant absent : {path.relative_to(ROOT)}")
    if not os.access(GRUB_MKRESCUE, os.X_OK):
        return fail("grub-mkrescue construit depuis le sous-module GRUB n’est pas exécutable.")
    missing = required_target_files()
    if missing:
        return fail("rootfs cible incomplet; fichiers absents : " + ", ".join(missing))

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vfd-console-iso-", dir=OUT) as temporary_name:
        temporary = Path(temporary_name)
        stage = temporary / "iso"
        (stage / "boot/grub").mkdir(parents=True)
        shutil.copy2(KERNEL, stage / "boot/bzImage")
        staged_initramfs = stage / "boot/initramfs.cpio.gz"
        make_initramfs(TARGET, staged_initramfs, temporary)
        (stage / "boot/grub/grub.cfg").write_text(
            """set default=0
set timeout=4
set timeout_style=menu

menuentry 'VFD Voyager 49 Live console (x86_64)' {
    linux /boot/bzImage init=/init console=tty0 console=ttyS0,115200n8 loglevel=4
    initrd /boot/initramfs.cpio.gz
}
""",
            encoding="utf-8",
        )

        fd, temporary_iso_name = tempfile.mkstemp(prefix=".vfd-console-", suffix=".iso", dir=ARTIFACTS)
        os.close(fd)
        temporary_iso = Path(temporary_iso_name)
        temporary_iso.unlink()
        environment = os.environ.copy()
        environment["PATH"] = str(GRUB_PREFIX / "bin") + os.pathsep + environment.get("PATH", "")
        try:
            subprocess.run(
                [str(GRUB_MKRESCUE), "--output", str(temporary_iso), str(stage)],
                cwd=ROOT,
                env=environment,
                check=True,
            )
            if not temporary_iso.is_file() or temporary_iso.stat().st_size < 1024 * 1024:
                raise RuntimeError("grub-mkrescue n’a pas produit une image ISO valide.")
            boot_report = subprocess.run(
                ["xorriso", "-indev", str(temporary_iso), "-report_el_torito", "plain"],
                cwd=ROOT,
                env=environment,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            ).stdout
            if "El Torito boot img" not in boot_report or "BIOS" not in boot_report or "UEFI" not in boot_report:
                raise RuntimeError("l’ISO GRUB ne contient pas les entrées El Torito BIOS et UEFI attendues :\n" + boot_report)
            shutil.copy2(staged_initramfs, temporary / INITRAMFS.name)
            os.replace(temporary_iso, ISO)
            os.replace(temporary / INITRAMFS.name, INITRAMFS)
            digest_builder = hashlib.sha256()
            with ISO.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest_builder.update(block)
            digest = digest_builder.hexdigest()
            (ISO.with_suffix(ISO.suffix + ".sha256")).write_text(
                f"{digest}  {ISO.name}\n", encoding="ascii"
            )
        finally:
            temporary_iso.unlink(missing_ok=True)

    print(f"ISO live console créée : {ISO.relative_to(ROOT)} ({ISO.stat().st_size:,} octets)")
    print(f"Initramfs : {INITRAMFS.relative_to(ROOT)} ({INITRAMFS.stat().st_size:,} octets)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
        print(f"build-console-iso: échec : {error}", file=sys.stderr)
        raise SystemExit(1)
