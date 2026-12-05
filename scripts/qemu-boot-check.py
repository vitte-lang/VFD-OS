#!/usr/bin/env python3
"""Boot the live ISO in QEMU and run a command in its serial-console shell."""

from __future__ import annotations

import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def fail(message: str, output: bytes) -> int:
    sys.stderr.write(message + "\n")
    if output:
        sys.stderr.write(output.decode("utf-8", errors="replace")[-12000:])
        if not output.endswith(b"\n"):
            sys.stderr.write("\n")
    return 1


def wait_for(
    process: subprocess.Popen[bytes],
    output: bytearray,
    needles: tuple[bytes, ...],
    deadline: float,
    start: int = 0,
) -> bytes | None:
    descriptor = process.stdout.fileno() if process.stdout else -1
    recent_output = output[start:]
    for needle in needles:
        if needle in recent_output:
            return needle
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return None
        ready, _, _ = select.select([descriptor], [], [], min(0.25, max(0.0, deadline - time.monotonic())))
        if not ready:
            continue
        chunk = os.read(descriptor, 4096)
        if not chunk:
            continue
        output.extend(chunk)
        recent_output = output[start:]
        for needle in needles:
            if needle in recent_output:
                return needle
    return None


def boot_once(iso: Path, memory: int, timeout: int, *, firmware: tuple[Path, Path] | None = None) -> tuple[bool, bytes, str]:
    mode = "UEFI" if firmware else "BIOS"
    command = [
        "qemu-system-x86_64",
        "-machine", "pc,accel=tcg",
        "-m", str(memory),
        "-smp", "2",
        "-cdrom", str(iso),
        "-boot", "order=d",
        "-display", "none",
        "-monitor", "none",
        "-serial", "stdio",
        "-no-reboot",
    ]
    temporary_directory: tempfile.TemporaryDirectory[str] | None = None
    if firmware:
        code, variables = firmware
        temporary_directory = tempfile.TemporaryDirectory(prefix="vfd-os-ovmf-")
        writable_variables = Path(temporary_directory.name) / "OVMF_VARS.fd"
        shutil.copyfile(variables, writable_variables)
        command.extend(
            [
                "-drive", f"if=pflash,format=raw,unit=0,file={code},readonly=on",
                "-drive", f"if=pflash,format=raw,unit=1,file={writable_variables}",
            ]
        )

    output = bytearray()
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + timeout
    try:
        boot_marker = wait_for(
            process,
            output,
            (b"VFD Voyager 49 live console", b"VFD-OS login:", b"login:"),
            deadline,
        )
        if boot_marker is None:
            return False, bytes(output), f"{mode}: QEMU n’a pas atteint la console série du système live."
        if process.stdin is None:
            return False, bytes(output), f"{mode}: console série QEMU non connectée à l’entrée du vérificateur."
        if boot_marker == b"VFD Voyager 49 live console":
            prompt = wait_for(
                process,
                output,
                (b"# ",),
                min(deadline, time.monotonic() + 20),
                start=len(output),
            )
            if prompt != b"# ":
                return False, bytes(output), f"{mode}: le shell live n’a pas présenté son invite root."
        else:
            process.stdin.write(b"root\n")
            process.stdin.flush()

            prompt_offset = len(output)
            prompt = wait_for(
                process,
                output,
                (b"#", b"Password:"),
                min(deadline, time.monotonic() + 15),
                start=prompt_offset,
            )
            if prompt == b"Password:":
                process.stdin.write(b"\n")
                process.stdin.flush()
                prompt = wait_for(
                    process,
                    output,
                    (b"#",),
                    min(deadline, time.monotonic() + 10),
                    start=len(output),
                )
            if prompt != b"#":
                return False, bytes(output), f"{mode}: la session root n’a pas ouvert de shell interactif."

        command_offset = len(output)
        process.stdin.write(
            b"echo __VFDOS_QEMU_COMMAND_OK__; uname -s; cat /etc/os-release; echo __VFDOS_QEMU_DONE__\n"
        )
        process.stdin.flush()
        done = wait_for(
            process,
            output,
            (b"\r\n__VFDOS_QEMU_DONE__\r\n",),
            deadline,
            start=command_offset,
        )
        command_output = bytes(output[command_offset:])
        if done is None:
            return False, bytes(output), f"{mode}: le shell n’a pas terminé la commande de vérification."
        if (
            b"\r\n__VFDOS_QEMU_COMMAND_OK__\r\n" not in command_output
            or b"\r\nLinux\r\n" not in command_output
            or b"PRETTY_NAME=\"VFD Voyager 49\"" not in command_output
        ):
            return False, bytes(output), f"{mode}: noyau, shell ou os-release inattendu."
        return True, bytes(output), f"{mode}: noyau Linux, shell interactif et identité VFD Voyager 49 validés."
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if process.stdin:
            process.stdin.close()
        if process.stdout:
            process.stdout.close()
        if temporary_directory:
            temporary_directory.cleanup()


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: qemu-boot-check.py ISO MEMORY_MB TIMEOUT_SECONDS", file=sys.stderr)
        return 2

    iso = Path(sys.argv[1]).resolve()
    memory = int(sys.argv[2])
    timeout = int(sys.argv[3])
    if not iso.is_file() or iso.stat().st_size == 0:
        print(f"ISO absent or empty: {iso}", file=sys.stderr)
        return 2

    firmware_directory = iso.parent / "firmware"
    code = firmware_directory / "OVMF_CODE.fd"
    variables = firmware_directory / "OVMF_VARS.fd"
    if not code.is_file() or not variables.is_file():
        return fail("Firmware OVMF absent : le test UEFI QEMU ne peut pas être exécuté.", b"")

    passed = True
    for firmware in (None, (code, variables)):
        success, transcript, message = boot_once(iso, memory, timeout, firmware=firmware)
        if success:
            print(message)
        else:
            passed = False
            fail(message, transcript)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
