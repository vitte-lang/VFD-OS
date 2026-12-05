# ADR-0003 — Moteur et environnement de build

- **Version :** 1.0
- **Date :** 2026-12-03
- **Statut :** pilote v1 et DAG implémentés ; Binutils 2.47, GCC bootstrap C 16.2.0, headers Linux 6.18.66 et glibc bootstrap headers/startup compilés ; 116 sources du profil restent sans recette ; ISO prototype console validée BIOS/UEFI dans QEMU
- **Périmètre :** bootstrap x86_64 UEFI du système VFD-OS autonome

## Choix

VFD-OS utilise un orchestrateur propre, lancé par `./vfd`, avec des recettes déclaratives versionnées dans `build/recipes/`. Les recettes exécutent des commandes explicites depuis les sources vérifiées ; le pilote contrôle l’ordre, les dépendances, les journaux et les manifestes. Le shell de l’hôte n’est pas le moteur de build et aucune branche amont ne peut choisir le code compilé.

Ce choix garde le graphe de compilation et la politique de paquets sous contrôle VFD-OS. Il demande au projet d’écrire et maintenir ses recettes ; c’est le travail explicite du jalon, et non une dépendance cachée à un arbre de paquets d’une autre distribution.

## Comparaison des options déjà référencées

| Piste | Ce qu’elle apporte | Décision pour le bootstrap VFD-OS |
| --- | --- | --- |
| Buildroot | Système intégré de Makefiles/recettes pour toolchain croisée, noyau, paquets et images rootfs. Bon candidat pour un système embarqué compact. | Non retenu comme autorité du build VFD-OS officiel. Le sous-module existant peut produire un prototype minimal de démarrage (noyau, BusyBox, ISO) pour valider le matériel virtuel et le parcours QEMU ; ce prototype ne remplace ni les recettes propres, ni la toolchain, ni le dépôt RPM/DNF décidés dans l’ADR-0001. |
| mkosi | Outil de construction d’images qui s’appuie sur les gestionnaires de paquets des distributions et leurs dépôts. Pratique pour composer et tester une image depuis des paquets disponibles. | Non retenu pour amorcer le système : il consomme un gestionnaire et des paquets préexistants, tandis que le premier RPM/DNF VFD-OS doit lui-même être construit depuis les sources. Réévaluer plus tard comme outil de test/composition, après publication du dépôt VFD-OS. |
| osbuild | Moteur de pipelines JSON qui transforme un arbre de fichiers et des entrées en artefacts, dont des images OS ; des stages peuvent installer des RPM fournis comme sources. | Différé à la fabrication des images. Il ne remplace ni les recettes de compilation amont ni le bootstrap de la toolchain. Il pourrait assembler une ISO/disque lorsque le rootfs VFD-OS existe. |
| Orchestrateur propre | Fige directement les gitlinks, appelle les builds upstream, modélise le DAG VFD-OS et produit nos RPM, sysroot, rootfs et images. | Retenu. Il a le plus grand coût de développement initial, mais évite qu’un moteur conçu autour d’une autre distribution devienne notre source de vérité. |

Cette comparaison s’appuie sur les descriptions amont : [manuel Buildroot](https://buildroot.buildroot.org/downloads/manual/manual.html), [mkosi](https://github.com/systemd/mkosi) et [manifestes osbuild](https://osbuild.org/docs/developer-guide/projects/osbuild/manifest/). Le choix et son adéquation au dépôt sont une décision d’architecture VFD-OS.

Le jalon de première ISO live console est une exception de prototypage bornée : `distribution/buildroot.defconfig` et le sous-module Buildroot produisent un initramfs BusyBox x86_64 et une ISO GRUB. La sortie sert à valider le démarrage, la console et les scripts d’image. Elle n’est pas un build officiel des paquets VFD-OS et n’altère pas le DAG cible de l’ADR-0001. Le moteur propre reste la voie officielle dès que ses recettes sont disponibles.

## Point d’entrée et commandes

`./vfd` est l’unique interface projet :

```text
./vfd prepare
./vfd sources [--sync]
./vfd plan [all|toolchain|nom-de-recette|chemin-source]
./vfd build toolchain
./vfd build all
./vfd build component <nom>
./vfd assemble live-iso
./vfd clean [--drop-cache]
./vfd prototype {build|iso|test-boot}
```

`sources` vérifie que les gitlinks de l’index correspondent à `sources.lock.json`, puis contrôle les HEAD et worktrees du profil ; `--sync` n’initialise que les sources sélectionnées absentes, sans récursion. `plan` valide les recettes et calcule le DAG. `build` n’exécute que des commandes argv explicites, sur sources verrouillées, et échoue si une recette ou dépendance manque. Le pilote écrit les journaux et manifestes de sorties ; la réutilisation de résultats par manifeste, la création de RPM et l’installation hôte ne sont pas encore implémentées. Sur macOS, `scripts/run-container-build.sh` lance le pilote dans l’image Ubuntu 24.04 via Podman ou Docker. Les worktrees sont prévalidés sur l’hôte ; des volumes Linux natifs contiennent les répertoires de compilation, temporaires, staging, sysroot et rootfs afin d’éviter les accès lents et les collisions de casse sur le partage macOS. Les outils installés, journaux et manifestes restent sous `build/out/`. Binutils 2.47, GCC bootstrap C 16.2.0 et headers Linux 6.18.66 ont compilé depuis leurs gitlinks verrouillés ; un objet C x86_64 incluant `linux/version.h` a été compilé avec le GCC produit. `prepare` vérifie les outils hôte et sorties GRUB, tandis que `assemble live-iso` exige les rootfs et GRUB avant de créer une image. `clean` et l’installation automatique des dépendances hôte ne sont pas implémentés.

Au jalon installateur, `./vfd prepare` vérifie les outils hôte d’assemblage et `./vfd assemble live-iso` appelle le composeur décrit par [ADR-0004](ADR-0004-live-installer-image.md). Le composeur exige toujours les rootfs, leurs manifestes et GRUB construits par le projet ; l’existence du pilote de recettes ne signifie pas que ces artefacts sont disponibles.

## Phases et toolchain

La construction doit suivre les phases documentées dans les recettes :

1. outils hôte temporaires sur un hôte Linux x86_64 ;
2. Binutils croisés, puis GCC de bootstrap C ;
3. en-têtes Linux installés dans le sysroot cible ;
4. headers/objets de démarrage glibc, puis libgcc cible ;
5. glibc complète, puis GCC cible final, avec C/C++ et runtime VFD-OS ;
6. paquets de base depuis la toolchain finalisée ;
7. dépôt RPM, rootfs puis image UEFI QEMU.

Préfixe de compilation cible : `x86_64-vfdos-linux-gnu`. Les outils Voyager 49 restent visibles sous `build/out/toolchain-voyager_49/`; sysroot et racine cible utilisent les volumes Linux `sysroot-voyager_49` et `target-root-voyager_49` dans le conteneur macOS. Les anciens répertoires de sortie sur l’hôte restent intacts. Aucun binaire hôte n’est installé dans la cible. Les gitlinks Linux 6.18.66, glibc 2.44, GCC 16.2.0 et Binutils 2.47 sont maintenant alignés avec ADR-0001. Binutils, GCC bootstrap et headers Linux se construisent dans l’environnement Linux aarch64. Le build complet exige encore les recettes restantes.

## Hôte de référence

- Linux x86_64 ; environnement de référence : Ubuntu 24.04 LTS x86_64, également fourni comme `build/host/Containerfile`.
- Python 3.11 ou plus récent pour le driver, Git, Make, GCC/G++, les outils GNU de bootstrap et les dépendances listées dans `build/host/ubuntu-24.04-packages.txt`.
- QEMU x86_64 et OVMF sont nécessaires au test de démarrage ; xorriso, mtools et les utilitaires filesystem seront nécessaires à la phase d’image.
- Ubuntu ne sert qu’à exécuter les outils de build. Ses binaires ne sont pas copiés dans VFD-OS. Les versions d’outils, paquets hôte et firmware de test sont enregistrées dans le manifeste de build.
- Le conteneur utilise `ubuntu:24.04` comme ligne de base. Avant une release reproductible, l’image OCI et les paquets hôte devront aussi être épinglés par digest/version ; le manifeste actuel documente l’environnement, mais ne garantit pas encore un build bit-à-bit reproductible.

## Répertoires de sortie et traçabilité

Les sorties ignorées par Git sont sous `build/out/` :

- `cache/downloads/` : archives téléchargées avec URL et checksum vérifiés ;
- `cache/build/` : objets réutilisables indexés par source, recette, dépendances et hôte ;
- `toolchain-voyager_49/` : outils de cross-compilation installés et visibles depuis l’hôte ;
- `sysroot-voyager_49/`, `target-root-voyager_49/` : sysroot et racine système, sur les volumes Linux natifs du conteneur macOS pour préserver la casse ;
- `artifacts/` : RPM, dépôt et images publiables ;
- `logs/` : sortie complète par action, horodatée en UTC ;
- `manifests/` : manifeste JSON par action/artefact, avec commit du projet, SHA-256 du jeu de sources, commande, versions de l’hôte, état, codes retour, dépendances, checksum des sorties et références aux logs.

La clé de cache prévue doit inclure source, recette et environnement, puis vérifier les sommes des sorties. Ce cache et `clean` sont encore à implémenter ; le pilote v1 n’efface rien et ne prétend pas réutiliser un build sans manifeste valide.

## État d’implémentation

Le pilote `scripts/build_driver.py` vérifie les 604 gitlinks contre le verrou, les HEAD sélectionnés, les recettes JSON, les dépendances, les cycles, l’ordre, les commandes explicites et les sorties. Le schéma est dans `build/recipes/schema.json`. Les recettes `binutils`, `gcc-bootstrap`, `linux-headers` et `glibc-bootstrap-headers` couvrent quatre sources du profil ; les builds ont réussi et chaque sortie possède un manifeste SHA-256. GCC annonce la cible `x86_64-vfdos-linux-gnu` et compile un objet incluant `stdio.h` et le header Linux 6.18.66 dans le sysroot du volume. Il manque encore 116 recettes de sources au profil Voyager 49. Le prototype séparé utilise le sous-module Buildroot pour produire une ISO console x86_64 avec Linux 6.18.66, BusyBox et initramfs. L’image rebrandée `build/out/artifacts/VFD-prototype-voyager_49-x86_64.iso` a démarré sous QEMU en BIOS et UEFI ; les tests ont ouvert le shell root, exécuté `uname -s` et contrôlé `PRETTY_NAME="VFD Voyager 49"` dans `/etc/os-release`. L’ancienne ISO `vfd-os-0.1.0-x86_64.iso` est conservée comme artefact historique.

Cette validation ne couvre pas la distribution autonome VFD. Les recettes restantes, les paquets RPM/DNF5, systemd/dracut et la fermeture du profil [`VFD Voyager 49`](../distribution/voyager_49.profile.json) restent à construire. Les versions principales Linux, glibc, GCC, Binutils, systemd, GRUB et RPM sont maintenant alignées avec ADR-0001. L’hôte actuel est macOS arm64 ; la compilation Binutils a été réalisée dans le conteneur Linux, tandis que le checkout du noyau exige un export sur un système de fichiers sensible à la casse. Le disque dispose d’environ 24 Gio libres : assez pour poursuivre les étapes de toolchain, pas pour garantir la compilation et l’assemblage complets de la workstation.
