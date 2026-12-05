#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"
BUILDROOT="$ROOT/$VFD_BUILDROOT_DIR"
OUTPUT="$ROOT/$VFD_BUILD_DIR"

if [ "$(uname -s)" != Linux ]; then
    ENGINE=${VFD_CONTAINER_ENGINE:-}
    if [ -z "$ENGINE" ]; then
        if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
            ENGINE=docker
        elif command -v podman >/dev/null 2>&1; then
            ENGINE=podman
        elif command -v docker >/dev/null 2>&1; then
            ENGINE=docker
        fi
    fi
    if [ -z "$ENGINE" ]; then
        printf '%s\n' "VFD-OS Buildroot doit compiler sous Linux; hôte détecté: $(uname -s)." >&2
        printf '%s\n' "Installez Podman ou Docker, puis relancez 'make iso'." >&2
        exit 2
    fi
    if [ "$(uname -s)" = Darwin ]; then
        AVAILABLE_KB=$(df -Pk "$ROOT" | awk 'END { print $4 }')
        MINIMUM_KB=2097152
        if [ -s "$OUTPUT/images/bzImage" ] && [ -x "$OUTPUT/host/bin/xorriso" ]; then
            MINIMUM_KB=1048576
        fi
        if [ "$AVAILABLE_KB" -lt "$MINIMUM_KB" ]; then
            printf 'Espace insuffisant pour le build Linux: %s Gio disponible(s), %s Gio requis.\n' \
                "$(awk -v kb="$AVAILABLE_KB" 'BEGIN { printf "%.1f", kb / 1048576 }')" \
                "$(awk -v kb="$MINIMUM_KB" 'BEGIN { printf "%.0f", kb / 1048576 }')" >&2
            exit 2
        fi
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
    "$ENGINE" build --file "$ROOT/build/host/Containerfile" --tag "$IMAGE" "$ROOT/build/host"
    "$ENGINE" run --rm \
        --volume "$ROOT:/workspace" \
        --workdir /workspace \
        --entrypoint /bin/bash \
        "$IMAGE" -lc 'make -C /workspace/infrastructure/buildroot O=/workspace/build/out/buildroot BR2_DL_DIR=/workspace/build/out/buildroot/cache/downloads BR2_DEFCONFIG=/workspace/distribution/buildroot.defconfig defconfig'
    GLIBC_VERSION=$(awk '$1 == "GLIBC_VERSION" && $2 == "=" { print $3; exit }' \
        "$BUILDROOT/package/glibc/glibc.mk")
    GCC_VERSION=$(sed -n 's/^BR2_GCC_VERSION="\([^"]*\)"/\1/p' "$OUTPUT/.config")
    LINUX_VERSION=$(sed -n 's/^BR2_LINUX_KERNEL_VERSION="\([^"]*\)"/\1/p' "$OUTPUT/.config")
    if [ -z "$GLIBC_VERSION" ]; then
        printf '%s\n' "Impossible de déterminer la version glibc du sous-module Buildroot." >&2
        exit 2
    fi
    if [ -z "$GCC_VERSION" ] || [ -z "$LINUX_VERSION" ]; then
        printf '%s\n' "Impossible de déterminer les versions GCC et Linux depuis la configuration Buildroot." >&2
        exit 2
    fi
    GLIBC_VOLUME=${VFD_GLIBC_BUILD_VOLUME:-vfdos-glibc-build}
    GCC_VOLUME=${VFD_GCC_BUILD_VOLUME:-vfdos-gcc-final-build}
    GCC_TARGET_VOLUME=${VFD_GCC_TARGET_BUILD_VOLUME:-vfdos-gcc-target-build}
    KMOD_VERSION=$(awk '$1 == "KMOD_VERSION" && $2 == "=" { print $3; exit }' \
        "$BUILDROOT/package/kmod/kmod.mk")
    KMOD_VOLUME=${VFD_KMOD_BUILD_VOLUME:-vfdos-host-kmod-build}
    LINUX_HEADERS_VOLUME=${VFD_LINUX_HEADERS_BUILD_VOLUME:-vfdos-linux-headers-build}
    LINUX_VOLUME=${VFD_LINUX_BUILD_VOLUME:-vfdos-linux-kernel-build}
    for volume in "$GLIBC_VOLUME" "$GCC_VOLUME" "$GCC_TARGET_VOLUME" "$KMOD_VOLUME" "$LINUX_HEADERS_VOLUME" "$LINUX_VOLUME"; do
        if ! "$ENGINE" volume inspect "$volume" >/dev/null 2>&1; then
            "$ENGINE" volume create "$volume" >/dev/null
        fi
    done
    run_linux_build() {
        "$ENGINE" run --rm \
            --volume "$ROOT:/workspace" \
            --volume "$GLIBC_VOLUME:/workspace/build/out/buildroot/build/glibc-$GLIBC_VERSION" \
            --volume "$GCC_VOLUME:/workspace/build/out/buildroot/build/host-gcc-final-$GCC_VERSION" \
            --volume "$GCC_TARGET_VOLUME:/workspace/build/out/buildroot/build/gcc-final-$GCC_VERSION" \
            --volume "$KMOD_VOLUME:/workspace/build/out/buildroot/build/host-kmod-$KMOD_VERSION" \
            --volume "$LINUX_HEADERS_VOLUME:/workspace/build/out/buildroot/build/linux-headers-$LINUX_VERSION" \
            --volume "$LINUX_VOLUME:/workspace/build/out/buildroot/build/linux-$LINUX_VERSION" \
            --workdir /workspace \
            --entrypoint /bin/bash \
            "$IMAGE" -lc 'bash /workspace/scripts/build.sh'
    }
    repair_kernel_source_extracts() {
        repaired=0
        for source_dir in "$OUTPUT"/build/linux-headers-* "$OUTPUT"/build/linux-*; do
            [ -d "$source_dir" ] || continue
            [ -f "$source_dir/.stamp_downloaded" ] || continue
            [ ! -f "$source_dir/.stamp_extracted" ] || continue
            source_name=${source_dir##*/}
            case "$source_name" in
                linux-headers-*) kernel_version=${source_name#linux-headers-} ;;
                linux-*) kernel_version=${source_name#linux-} ;;
                *) continue ;;
            esac
            archive="$OUTPUT/cache/downloads/linux/linux-$kernel_version.tar.xz"
            [ -s "$archive" ] || continue
            if ! command -v xzcat >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
                printf '%s\n' "Le partage macOS/VM refuse les liens de l’archive Linux et xzcat/tar sont requis pour réparer l’extraction." >&2
                return 1
            fi
            printf 'Réparation de l’extraction Linux %s côté hôte macOS.\n' "$kernel_version" >&2
            mkdir -p "$source_dir"
            xzcat "$archive" | tar -xf - -C "$source_dir" --strip-components=1 || return 1
            chmod -R u+rwX "$source_dir"
            touch "$source_dir/.stamp_extracted"
            repaired=1
        done
        [ "$repaired" -eq 1 ]
    }
    attempt=1
    while :; do
        if run_linux_build; then
            break
        else
            BUILD_STATUS=$?
        fi
        if [ "$attempt" -ge 3 ] || ! repair_kernel_source_extracts; then
            exit "$BUILD_STATUS"
        fi
        attempt=$((attempt + 1))
    done
    exit 0
fi

if [ ! -f "$BUILDROOT/Makefile" ]; then
    printf 'Sous-module Buildroot absent ou non initialisé: %s\n' "$BUILDROOT" >&2
    exit 2
fi

if [ ! -f "$ROOT/distribution/buildroot.defconfig" ] || [ ! -f "$ROOT/boot/grub.cfg" ]; then
    printf '%s\n' "Configuration de build ou menu GRUB manquant." >&2
    exit 2
fi

if [ -n "${VFD_BUILD_JOBS:-}" ]; then
    JOBS=$VFD_BUILD_JOBS
else
    JOBS=$(getconf _NPROCESSORS_ONLN 2>/dev/null || printf '2')
fi
case "$JOBS" in
    ''|*[!0-9]*) printf 'VFD_BUILD_JOBS doit être un entier positif: %s\n' "$JOBS" >&2; exit 2 ;;
esac

mkdir -p "$OUTPUT"
DOWNLOADS="$OUTPUT/cache/downloads"
mkdir -p "$DOWNLOADS"
# Docker Desktop's macOS bind mount can drop executable bits on generated
# host-tool scripts. Buildroot's host/bin directory contains executables only.
find "$OUTPUT/host/bin" -maxdepth 1 -type f ! -perm -0100 -exec chmod u+x {} +
make -C "$BUILDROOT" O="$OUTPUT" BR2_DL_DIR="$DOWNLOADS" \
    BR2_DEFCONFIG="$ROOT/distribution/buildroot.defconfig" defconfig
make -C "$BUILDROOT" O="$OUTPUT" BR2_DL_DIR="$DOWNLOADS" -j"$JOBS"

ISO="$OUTPUT/images/rootfs.iso9660"
if [ ! -s "$ISO" ]; then
    printf 'Build terminé sans ISO attendue: %s\n' "$ISO" >&2
    exit 1
fi

FIRMWARE_DIR="$ROOT/$VFD_ARTIFACT_DIR/firmware"
mkdir -p "$FIRMWARE_DIR"
if [ -r /usr/share/OVMF/OVMF_CODE_4M.fd ] && [ -r /usr/share/OVMF/OVMF_VARS_4M.fd ]; then
    cp /usr/share/OVMF/OVMF_CODE_4M.fd "$FIRMWARE_DIR/OVMF_CODE.fd"
    cp /usr/share/OVMF/OVMF_VARS_4M.fd "$FIRMWARE_DIR/OVMF_VARS.fd"
elif [ -r /usr/share/OVMF/OVMF_CODE.fd ] && [ -r /usr/share/OVMF/OVMF_VARS.fd ]; then
    cp /usr/share/OVMF/OVMF_CODE.fd "$FIRMWARE_DIR/OVMF_CODE.fd"
    cp /usr/share/OVMF/OVMF_VARS.fd "$FIRMWARE_DIR/OVMF_VARS.fd"
else
    printf '%s\n' "OVMF absent: l’ISO sera construite, mais le test UEFI QEMU sera indisponible." >&2
fi
printf 'Buildroot a produit %s\n' "$ISO"
