# Périmètre du premier build — VFD-OS v1

- **Version :** 1.0
- **Date :** 2026-12-03
- **Statut :** périmètre du bootstrap VFD autonome ; fermeture du graphe et build officiel non validés. Le prototype Buildroot console a été validé séparément.
- **Décision parente :** [ADR-0001 — Plateforme de bootstrap](ADR-0001-bootstrap-platform.md)
- **Inventaire :** [submodules-inventory-v1.csv](submodules-inventory-v1.csv)
- **Verrou de sources :** [sources.lock.json](sources.lock.json)

## But du jalon

Construire depuis les sources un système VFD-OS x86_64 démarrant en UEFI dans QEMU/OVMF, avec Linux, glibc, systemd, une invite console et un dépôt de paquets RPM VFD-OS. Ce jalon ne produit pas encore une ISO installable ni un bureau graphique.

## Composants admis dans le périmètre

L’allowlist est maintenue par `scripts/refresh-source-inventory.py`. Les autres sous-modules restent hors du graphe de build jusqu’à l’ouverture d’un jalon qui les requiert.

| Groupe | Sous-modules retenus | Rôle |
| --- | --- | --- |
| Toolchain et ABI | `toolchain/binutils-gdb`, `toolchain/gcc`, `third_party/glibc`, `linux` | Compiler le système cible x86_64 Linux/glibc ; le commit courant doit être aligné sur les versions de l’ADR avant le build. |
| Base console | `utilities/bash`, `utilities/coreutils`, `utilities/findutils`, `utilities/gawk`, `utilities/grep`, `utilities/gzip`, `utilities/sed`, `utilities/tar`; `system/systemd`, `system/util-linux`, `system/kmod`, `system/shadow`, `system/pam`, `system/tzdata`, `system/ca-certificates`, `system/dosfstools`, `system/e2fsprogs` | Shell, outils de base, services et formats nécessaires au système minimal. Chaque paquet aura une recette et des dépendances explicites. |
| Démarrage | `boot/grub`, `boot/dracut` | Chargeur UEFI et création de l’initramfs. L’image OVMF utilisée pour les tests doit aussi être versionnée et tracée comme entrée de build/test. |
| Paquets et dépôt | `packaging/rpm`, `packaging/dnf5`, `packaging/libsolv`, `packaging/createrepo`; `utilities/curl`; `third_party/expat`, `third_party/libarchive`, `third_party/libffi`, `third_party/libxml2`, `third_party/pcre2`, `third_party/sqlite`, `third_party/xz`, `third_party/zlib`, `third_party/zstd`; `libraries/json-c`; `security/libgcrypt`, `security/libgpg-error`, `security/openssl` | Construire les RPM VFD-OS, résoudre les dépendances, générer les métadonnées et accéder au dépôt. La fermeture réelle reste à vérifier ; ajouter toute dépendance amont manquante comme source épinglée avant de construire. |

Les listes de composants sont des **sélections de périmètre**, pas une déclaration que tous les liens de dépendance sont complets. Il n’existe pas encore de recettes VFD-OS décrivant ce graphe ; le premier travail d’implémentation est de transformer cette allowlist en recettes avec dépendances de build et d’exécution.

## Hors du graphe du jalon initial

- musl et LLVM/Clang, qui créeraient une deuxième libc ou toolchain de référence ;
- Qt, KDE/Plasma, Wayland/Xorg, gestionnaire de connexion et applications graphiques ;
- Calamares et Anaconda ; l’installateur vient après le démarrage console et la génération reproductible du rootfs ;
- APT/DPKG, Flatpak, les recettes Kali/Void, Buildroot, mkosi et osbuild ;
- outils de sécurité, services serveur, langages et runtimes non requis pour le bootstrap ;
- U-Boot, Limine, shim, Secure Boot et architectures autres que x86_64.

Un composant différé n’est ajouté au graphe que par une modification versionnée de cette décision et une recette qui explique pourquoi il est nécessaire.

## Écarts bloquants connus

Le verrou de sources fixe les révisions actuellement enregistrées par les gitlinks ; il ne rend pas ces révisions conformes aux versions retenues dans l’ADR. Les divergences déjà relevées pour Linux, glibc, GCC, systemd, dracut, GRUB, RPM, DNF5 et Qt/KDE doivent être résolues dans un changement de gitlinks dédié avant tout build du jalon correspondant. Les dépendances amont sans sous-module ou recette VFD-OS doivent être identifiées pendant la fermeture du graphe.

## Critères pour fermer ce périmètre

1. Une recette versionnée par composant retenu, dépendances de build/exécution et licence documentées.
2. Aucun accès de build à une branche flottante ; les fetchs utilisent les révisions de `sources.lock.json`.
3. Construction propre de la toolchain et du rootfs minimal depuis les sources épinglées.
4. Démarrage QEMU/OVMF en UEFI, console fonctionnelle et RPM signé installé/vérifié depuis un dépôt local.
5. Les licences, avis de copyright, sources correspondantes et preuves de provenance sont présentes dans les artefacts publiés.
