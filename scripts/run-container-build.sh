#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"

if [ "$#" -lt 1 ]; then
    printf '%s\n' "Usage: run-container-build.sh {toolchain|base|all|component NAME}" >&2
    exit 2
fi

if [ "$(uname -s)" = Linux ]; then
    exec python3 "$ROOT/vfd" build "$@"
fi

ENGINE=${VFD_CONTAINER_ENGINE:-}
if [ -z "$ENGINE" ]; then
    if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
        ENGINE=docker
    elif command -v podman >/dev/null 2>&1; then
        ENGINE=podman
    fi
fi
if [ -z "$ENGINE" ]; then
    printf '%s\n' "Podman ou Docker est requis pour lancer le build VFD dans un environnement Linux." >&2
    exit 2
fi

if [ "$ENGINE" = podman ] && [ "$(uname -s)" = Darwin ]; then
    MACHINE_NAMES=$("$ENGINE" machine list --quiet 2>/dev/null | tr -d '*' || true)
    case " $MACHINE_NAMES " in
        *" $VFD_PODMAN_MACHINE "*) "$ENGINE" machine start "$VFD_PODMAN_MACHINE" || true ;;
        *)
            "$ENGINE" machine init \
                --provider "$VFD_VM_PROVIDER" \
                --cpus "$VFD_VM_CPUS" \
                --memory "$VFD_VM_MEMORY_MIB" \
                --disk-size "$VFD_VM_DISK_GIB" \
                --now "$VFD_PODMAN_MACHINE"
            ;;
    esac
fi

IMAGE=vfd-os-buildroot-host:local
if ! "$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1; then
    "$ENGINE" build --file "$ROOT/build/host/Containerfile" --tag "$IMAGE" "$ROOT/build/host"
fi
VOLUME=vfd-os-voyager49-build-work
SYSROOT_VOLUME=vfd-os-voyager49-sysroot
TARGET_VOLUME=vfd-os-voyager49-target-root
"$ENGINE" volume create "$VOLUME" >/dev/null
"$ENGINE" volume create "$SYSROOT_VOLUME" >/dev/null
"$ENGINE" volume create "$TARGET_VOLUME" >/dev/null
# Preserve argument boundaries; recipe names and actions are single tokens.
"$ENGINE" run --rm \
    --volume "$ROOT:/workspace" \
    --volume "$VOLUME:/workspace/build/out/native" \
    --volume "$SYSROOT_VOLUME:/workspace/build/out/sysroot-voyager_49" \
    --volume "$TARGET_VOLUME:/workspace/build/out/target-root-voyager_49" \
    --workdir /workspace \
    --env VFD_BUILD_JOBS \
    --env "VFD_SOURCE_STATUS_PREVERIFIED=${VFD_SOURCE_STATUS_PREVERIFIED:-0}" \
    --env VFD_BUILD_WORK_ROOT=/workspace/build/out/native \
    --entrypoint python3 \
    "$IMAGE" /workspace/vfd build "$@"
