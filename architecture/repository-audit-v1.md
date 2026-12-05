# Audit du dépôt et du graphe de compilation — VFD-OS

- **Date du relevé :** 2026-12-04
- **Base :** gitlinks de l’index du dépôt et sources locales présentes
- **Jeu de sources :** `ed6e8087d21900641577f4c519239214ce1f8c33debe7d6d181dfef2e56f2ee2`
- **Décisions d’architecture :** [ADR-0001](ADR-0001-bootstrap-platform.md), [ADR-0002](ADR-0002-source-governance.md), [ADR-0003](ADR-0003-build-engine.md), [périmètre du premier build](initial-build-set-v1.md)
- **Inventaires complets :** [sources verrouillées](sources.lock.json), [inventaire des sources](submodules-inventory-v1.csv), [dépendances déclarées](submodule-dependency-audit-v1.csv)

## Résultat de l’inspection

Le dépôt contient **604 sous-modules Git directs**. Le bootstrap console et le dépôt de paquets couvrent **23 sources `bootstrap-console` et 18 sources `gestion-paquets`**. Le profil cible VFD Voyager 49 ajoute **79 sources `voyager-49-workstation`**, soit **120 sources sélectionnées** au total ; les **484 autres sources restent différées**. Ces 120 chemins sont une sélection de périmètre, pas un graphe de build fermé : les recettes et dépendances transitives restent à écrire et à vérifier.

Le verrou initial ne contenait que 257 entrées. `architecture/sources.lock.json` et `architecture/submodules-inventory-v1.csv` ont été régénérés à partir des 604 gitlinks actuellement indexés. Sept gitlinks du socle ont été alignés sur les releases retenues dans ADR-0001 ; aucun sous-module n’a été supprimé ou déplacé.

Parmi les 604 checkouts directs, **600 correspondent au SHA du gitlink indexé**. Quatre sources différées ont un checkout local différent. Elles restent intactes :

| Sous-module | SHA verrouillé | Checkout local |
| --- | --- | --- |
| `applications/ark` | `92c7a8d93f94e214612cadb3b600ce88c8541473` | `028d05dc9e4cc867f9f0e3d3494571aa4d82e888` |
| `applications/cockpit` | `f447659429cda70aa7b9d629ffb7ced254d060de` | `b7de6156607a02d729eb5ed51b0ae618b1afab5c` |
| `applications/emacs` | `23dceb61f3dfc3c726c8c6752b274d0e62147d35` | `d502a18eb858802b8e79a7b2222ce2f46b6d2c44` |
| `applications/evolution-data-server` | `878cb6bcc0bc2e3ce9b147d4d81f1d42db0c6ed5` | `fb55127c744e7c7a53b9e4617b41a8aa205d4486` |

Les 120 checkouts sélectionnés correspondent à leur SHA indexé. Les quatre HEAD divergents appartiennent à des sous-modules différés. La colonne `checkout_status` du CSV contient le contrôle des 604 sources.

Le relevé des worktrees trouve **14 sous-modules modifiés localement** parmi les 604 ; leurs changements sont conservés. Trois appartiennent au profil Voyager : `applications/kate` (21 fichiers suivis et 3 non suivis), `firmware/linux-firmware` (66 suivis et 1 non suivi) et `linux`. Les éditions locales initiales du noyau et de Kate sont sauvegardées dans [`local-worktree-backups/`](local-worktree-backups/). Le checkout Linux 6.18.66 reste signalé modifié sur le volume APFS insensible à la casse : ce commit contient des chemins qui ne diffèrent que par la casse, que ce volume ne peut pas représenter simultanément. Il faudra exporter l’arbre Git dans un système de fichiers Linux sensible à la casse avant de compiler le noyau. Le CSV limite les exemples de chaque worktree à 40 entrées pour éviter de recopier d’énormes arbres de fichiers supprimés ou non suivis dans le rapport.

## Méthode et limites de l’inventaire des dépendances

`scripts/audit-source-dependencies.py` inspecte les fichiers de build et manifestes à la racine de chacun des 604 sous-modules. Il relève les systèmes de build et les dépendances nommées dans CMake, Meson, Autotools, Cargo, Go, npm, Python, Bazel et les fichiers de paquet disponibles. Le CSV conserve les noms déclarés, les fichiers de preuve, les noms associés à un autre sous-module du dépôt et les noms sans correspondance directe.

Ce relevé est statique. Pour les 120 composants sélectionnés, il trouve un fichier de build racine pour 118 composants et 1 044 occurrences de noms sans correspondance directe avec un sous-module du dépôt. Ces occurrences ne sont pas 1 044 dépendances obligatoires : le scanner ne sait pas séparer complètement les cibles CMake importées, les bibliothèques hôte, les options facultatives et les exigences actives. Un nom correspondant à une source du dépôt n’est pas nécessairement activé dans le build. Les sous-modules imbriqués dans les sources amont ne sont pas ajoutés au verrou du dépôt racine par ce scanner. La fermeture transitive n’est acquise qu’après sélection explicite des options, recettes versionnées et compilation propre.

Les listes du CSV montrent des projets utilisant plusieurs systèmes de build à la fois, souvent pour des composants ou plateformes différents. Il ne faut donc pas appliquer le même jeu de dépendances à chaque projet, ni compiler automatiquement tous les répertoires du dépôt.

L’inspection récursive compte **1 202 gitlinks** au total : les 604 directs et 598 sous-modules imbriqués. Le rapport [récursif](recursive-submodule-status-v1.csv) enregistre **603 correspondances**, **7 HEAD divergents** et **592 sous-modules imbriqués non initialisés**. Les sept divergences incluent quatre checkouts directs différés et trois gitlinks visibles seulement dans le checkout local divergent de Cockpit. Les sous-modules imbriqués ne sont pas initialisés automatiquement : six utilitaires GNU retenus (coreutils, findutils, grep, gzip, sed, tar) ont notamment besoin de leurs gitlinks Gnulib avant bootstrap, et la fermeture récursive OpenSSL/RPM doit être activée au cas par cas.

## Incompatibilités de versions avec l’architecture retenue

Ces valeurs ont été lues dans les fichiers de version des checkouts locaux ; les cibles viennent de l’ADR-0001. Les sept écarts du socle sont maintenant résolus dans les gitlinks de l’index et `sources.lock.json`.

| Composant | Version observée dans la source verrouillée | Version retenue | État |
| --- | --- | --- | --- |
| Linux | `6.18.66` (`linux/Makefile`) | `6.18.66` | Correspondance ; export sensible à la casse requis sur cet hôte |
| glibc | `2.44` (`third_party/glibc/version.h`) | `2.44` | Correspondance |
| GCC | `16.2.0` (`toolchain/gcc/gcc/BASE-VER`) | `16.2.0` | Correspondance |
| Binutils | `2.47` (`toolchain/binutils-gdb/bfd/version.m4`) | `2.47` | Correspondance ; build croisé réussi |
| systemd | `260.6` (`system/systemd/meson.version`) | `260.6` | Correspondance |
| GRUB | `2.14` (`boot/grub/configure.ac`) | `2.14` | Correspondance |
| RPM | `6.1.0` (`packaging/rpm/CMakeLists.txt`) | `6.1.0` | Correspondance |
| DNF5 | `5.4.8.0` (`packaging/dnf5/VERSION.cmake`) | `5.4.8.0` | Correspondance de version ; dépendances et recettes non validées |
| Qt / KDE | Pins de commits présents, mais pas de combinaison de releases v1 vérifiée | Qt `6.12.0` LTS, Plasma `6.8.3` | Non validé ; reconstruire le graphe sur les releases retenues |

Les versions retenues et les gitlinks sont maintenant alignés pour Linux, glibc, GCC, Binutils, systemd, GRUB et RPM. Les commits de Qt/KDE restent à réconcilier avec une combinaison de releases compatible ; la dépendance transitive et les recettes restent aussi à fermer. Un SHA verrouillé assure l’identité du checkout, pas à lui seul la compatibilité du graphe.

## Dépendances manquantes ou hors périmètre du build v1

### Pile RPM / DNF5 / dépôt

Les fichiers amont actuels déclarent les besoins suivants :

- **RPM 6.1.0** exige Lua 5.2+, `popt`, zlib, `libmagic` et libarchive. Les options amont activent aussi par défaut la prise en charge Sequoia, bzip2, capabilities, ACL, audit, SELinux, D-Bus, libdw/libelf, zstd, liblzma et readline. Le chemin de signature OpenPGP prévu par l’ADR dépend de Sequoia.
- **DNF5 5.4.8.0** déclare `librepo`, fmt, json-c, OpenSSL, libsolv, SQLite et toml11. Ses choix de build activent aussi par défaut ACL, ModuleMD, l’intégration systemd/D-Bus et les tests.
- **createrepo_c** exige BZip2, curl, libxml2, OpenSSL, zlib, GLib/GIO, liblzma, SQLite, RPM et zstd. Ses options activent par défaut zchunk et ModuleMD.

| Dépendance | Situation dans les 604 sources directes | Conséquence |
| --- | --- | --- |
| `popt` | Absente | Bloque RPM dans sa configuration amont actuelle |
| `file` / `libmagic` | Absente | Bloque RPM dans sa configuration amont actuelle |
| `rpm-sequoia` | Absente | Bloque la signature/vérification OpenPGP retenue |
| `librepo` | Absente | Dépendance obligatoire de DNF5 |
| `toml11` | Absente | Dépendance de build obligatoire de DNF5 |
| `readline` | Absente | Activée par défaut par RPM ; ajouter une source ou désactiver explicitement |
| `libdw` / `libelf` | Absentes | Activées par défaut par RPM ; fournir elfutils ou désactiver ces fonctions |
| `scdoc` | Source `toolchain/scdoc` absente et outil non listé dans l’image hôte | RPM demande le binaire `scdoc` à la configuration ; le fournir comme outil hôte épinglé ou depuis une source verrouillée |
| `acl`, `attr` | Absentes | Sources nécessaires si la prise en charge ACL est conservée |
| `libcap` | Absente ; `security/libcap-ng` est un projet distinct | Ne pas traiter libcap-ng comme remplacement de libcap |
| BZip2 | Absente | Dépendance requise par createrepo_c ; également activée par défaut dans RPM |
| `debugedit` | Absente | À ajouter si la politique de paquets produit les paquets de débogage RPM |
| Lua | Présente sous `runtime/lua`, mais différée | Promouvoir dans le périmètre et ajouter une recette pour RPM |
| fmt | Présente sous `libraries/fmt`, mais différée | Promouvoir dans le périmètre DNF5 |
| ModuleMD / zchunk | ModuleMD absent ; aucune source zchunk trouvée | Désactiver explicitement les options DNF5/createrepo ou ajouter et verrouiller les sources |
| `sdbus-c++` | Absente | Peut être évitée pour le premier client DNF5 en désactivant le serveur et l’intégration D-Bus si la recette confirme ce chemin |

Certaines sources nécessaires à des fonctionnalités optionnelles sont déjà présentes mais classées différées, notamment `system/dbus`, `system/polkit`, `security/audit`, `security/selinux`, `security/libseccomp`, `security/cryptsetup`, `security/gnutls`, `libraries/glib` et `security/libfido2`. Les recettes doivent choisir les options avant de les inclure dans l’allowlist. Le chemin `third_party/fmt` proposé dans l’ancien audit est absent, mais la source fmt existe sous `libraries/fmt`.

### Base console et image installable

- `system/kbd` n’est pas présent. Calamares et le contrat de l’image live demandent `ckbcomp` ; cette source devient nécessaire au jalon ISO graphique.
- Le périmètre console de 41 sources ne comprend pas certaines bibliothèques situées ailleurs dans les 604 liens. Les dépendances de systemd, PAM et shadow doivent être fixées selon les options retenues ; leur simple présence dans la branche différée ne suffit pas.
- Le bureau Vitte (`desktop/vitte-desktop`, `desktop/vitte-shell`, `desktop/vitte-gui`) reste absent. Cela ne bloque pas Plasma, bureau choisi pour la première image graphique.
- L’audit historique `missing-submodules-v1.md` a été effectué sur l’ancienne base de 257. Plusieurs propositions y sont déjà résolues dans l’inventaire courant ; par exemple `fmt` est maintenant présent sous un autre chemin. Ce fichier est conservé comme trace de l’audit initial, pas comme état actuel de la fermeture des dépendances.

## Ordre de compilation recommandé pour le jalon console

L’ordre ci-dessous suit les phases des ADR-0001 et ADR-0003. Les commandes et options restent à écrire dans des recettes par SHA ; ce graphe n’affirme pas que les recettes existent déjà.

| Étape | Composants / résultat | Prérequis et dépendances |
| --- | --- | --- |
| 0 | Hôte de build Ubuntu 24.04 x86_64 et outils hôte | Make, GCC/G++, bison, flex, gawk, m4, texinfo, GMP, MPFR, MPC, ISL, CMake/Meson/Ninja et dépendances hôte versionnées ; ne rien copier de l’hôte dans la cible |
| 1 | Binutils croisés `x86_64-vfdos-linux-gnu` | Source Binutils alignée sur 2.47 |
| 2 | GCC bootstrap C | Binutils ; GCC 16.2.0 ; bibliothèques de build hôte explicites |
| 3 | En-têtes Linux installés dans le sysroot | GCC bootstrap ; noyau aligné sur 6.18.66 |
| 4 | glibc bootstrap / fichiers de démarrage | En-têtes Linux, compilateur et Binutils ; glibc 2.44 |
| 5 | libgcc cible de bootstrap | GCC et objets de démarrage glibc |
| 6 | glibc complète | En-têtes, fichiers de démarrage et libgcc |
| 7 | GCC cible final, C et C++ | glibc complète ; produit le compilateur de paquets VFD-OS |
| 8 | Noyau Linux et modules x86_64 | Toolchain finale et configuration VFD-OS ; produit les modules utilisés par dracut |
| 9 | Bibliothèques de base du dépôt | Construire les feuilles d’abord : zlib, xz, zstd, expat, libffi, SQLite, OpenSSL et libgpg-error ; puis libgcrypt, libarchive, libxml2, PCRE2, json-c, curl et libsolv selon les dépendances effectivement activées |
| 10 | Prérequis RPM/DNF5/createrepo manquants | Ajouter des sources verrouillées et recettes pour popt, file/libmagic, rpm-sequoia et librepo ; ajouter toml11, BZip2, ACL/attr et libcap si ces fonctionnalités restent activées ; construire aussi Lua et fmt depuis leurs sources différées |
| 11 | RPM, DNF5 et createrepo_c | Après leurs bibliothèques ; décider explicitement ModuleMD, zchunk, ACL, D-Bus, Lua et débogage ; produire et vérifier un dépôt RPM local |
| 12 | Utilitaires et services de base | Bash, coreutils, findutils, gawk, grep, gzip, sed, tar ; construire util-linux et kmod avant systemd ; PAM avant shadow ; configurer systemd avec un jeu explicite de fonctionnalités |
| 13 | GRUB et initramfs | GRUB natif hôte et modules UEFI depuis la source 2.14 retenue ; dracut après le noyau, les modules et systemd |
| 14 | Rootfs cible depuis le dépôt VFD-OS | Installer avec le DNF5 construit ; inclure noyau, modules, systemd, utilitaires, locales, manifeste de provenance et configuration de démarrage |
| 15 | Démarrage QEMU/OVMF | Construire l’image minimale, vérifier l’UEFI, la console et le dépôt RPM avant d’ouvrir le jalon Plasma/Calamares |

Les deux relations de dépendance explicites les plus importantes dans la pile paquets sont `libgpg-error → libgcrypt → RPM` et `libsolv + librepo + toml11 + fmt + RPM → DNF5`. `createrepo_c` vient après RPM, GLib/GIO et ses bibliothèques de compression. Les utilitaires de boot et le noyau se construisent avec la toolchain cible ; dracut et l’image attendent les artefacts du noyau.

Après validation du système console seulement, ouvrir le graphe workstation ci-dessous. Il indique l’ordre par couches, pas un ordre total entre chaque dépôt : les arêtes précises devront provenir des recettes calées sur une combinaison Qt/KDE cohérente. Ne pas compiler les 484 sources différées en bloc.

## Ordre prévisionnel de compilation Voyager 49

| Étape | Composants / résultat | Prérequis et dépendances à fermer |
| --- | --- | --- |
| 16 | Outils de build cible et métadonnées CMake | Python, Perl, pkg-config, CMake, Ninja, gettext, extra-cmake-modules ; outils hôte distincts des paquets cibles |
| 17 | Bibliothèques graphiques feuilles | FreeType, fontconfig, HarfBuzz, libxkbcommon, libinput, libdrm et bibliothèques de compression déjà construites |
| 18 | Affichage Wayland et pilotes | wayland-protocols avant Wayland/QtWayland ; Mesa après libdrm et les en-têtes/API graphiques retenus ; figer les pilotes Mesa et les options sans dépendance implicite à l’hôte |
| 19 | Qt 6.12 LTS | QtBase d’abord ; puis QtShaderTools, QtDeclarative, QtSvg, QtTools, traductions et QtWayland après les protocoles Wayland |
| 20 | KDE Frameworks | extra-cmake-modules et Qt ; construire les bibliothèques feuilles (KCoreAddons, KI18n, KConfig, KArchive, KDBusAddons, KWidgetsAddons, etc.) avant KIO, KXmlGui, Kirigami et les services partagés |
| 21 | Session graphique | Wayland/Mesa, Qt et Frameworks avant KWin et libplasma ; ensuite Plasma Workspace/Desktop, intégrations, portail KDE, SDDM, PowerDevil, NetworkManager, Plasma-NM et PipeWire/Plasma-PA |
| 22 | Applications sélectionnées | Après les Frameworks et services : Dolphin, Kate, KCalc, Okular, Spectacle, Discover et Partition Manager ; vérifier séparément les backends Discover et leurs dépendances de catalogue/paquets |
| 23 | Calamares | Après Qt/KDE nécessaires à l’interface et après systemd, GRUB, outils de partitionnement, `ckbcomp`, rsync et unsquashfs ; ajouter une source verrouillée pour `system/kbd`, absente actuellement |
| 24 | Rootfs cible et rootfs live | Construire/publier leurs RPM depuis le dépôt VFD-OS, installer un ensemble de paquets déterministe avec DNF5, ajouter manifeste, noyau, modules, locales, comptes, services et configurations live/installateur |
| 25 | Initramfs et ISO live UEFI | dracut assemble l’initramfs après les modules noyau ; créer les deux SquashFS ; GRUB UEFI compilé depuis la source validée et xorriso assemblent l’image ; produire manifeste et SHA-256 |

Les étapes 16 à 25 ne sont pas encore des recettes. Les pins courants Qt/KDE sont des commits de branches de développement et ne prouvent pas l’alignement sur Qt 6.12.0/Plasma 6.8.3. Le build doit s’arrêter avant cette phase tant que les versions, les gitlinks et les dépendances absentes ne sont pas fermés.

## Ordre de compilation du prototype ISO

Le prototype console s’appuie sur le DAG et les règles existants du sous-module Buildroot ; il ne compile pas la pile RPM/DNF VFD-OS. L’ordre utile est :

1. Préparer l’hôte Linux et les outils de build/ISO.
2. Charger `distribution/buildroot.defconfig` et résoudre la toolchain interne x86_64/glibc ainsi que ses en-têtes Linux 6.18.66.
3. Construire les outils hôte puis Binutils, GCC et glibc croisés nécessaires aux paquets cibles.
4. Construire BusyBox et le squelette init/getty ; appliquer `rootfs/` pour l’identité et le message console.
5. Construire Linux 6.18.66 avec EFI stub, console série et configuration QEMU ; intégrer l’archive initramfs générée.
6. Construire GRUB BIOS i386-pc et UEFI x86_64-efi ainsi que les outils hôte xorriso, mtools et dosfstools.
7. Assembler `rootfs.iso9660` avec le noyau, GRUB et `boot/grub.cfg`, puis copier l’artefact versionné et son SHA-256.
8. Démarrer l’ISO dans QEMU en BIOS puis avec OVMF/UEFI ; ouvrir le shell série, exécuter des commandes BusyBox et contrôler `/etc/os-release`.

## État de réalisation observé

`build/recipes/` contient maintenant des recettes pour Binutils 2.47, GCC bootstrap C 16.2.0 et les en-têtes Linux. `./vfd plan all` s’arrête encore sur **117 recettes absentes sur 120**. La recette Binutils désactive GDB, gprofng et gold, puis construit les outils de cross-assemblage nécessaires. Elle a compilé et installé les binutils `x86_64-vfdos-linux-gnu-*` dans `build/out/toolchain-voyager_49/`, sur l’hôte Linux aarch64 du conteneur. GCC bootstrap a également compilé et installé un exécutable GCC 16.2.0 qui annonce `x86_64-vfdos-linux-gnu` comme cible. La recette Linux exporte le commit 6.18.66 avec `git archive` et installe les headers UAPI dans le sysroot natif; un contrôle C produit un objet ELF64 x86_64 incluant `linux/version.h` (code 397890). Les worktrees sont contrôlés sur l’hôte, les répertoires intermédiaires et le sysroot vivent dans des volumes Linux natifs afin d’éviter les accès lents et les collisions de casse sur le partage macOS. Le composeur `scripts/build-live-iso.py` exige toujours deux rootfs complets, leurs manifestes et GRUB compilé depuis les sources VFD-OS. L’identité de release déclarée est `VFD Voyager 49` / `voyager_49`; elle ne signifie pas que cette image workstation a été assemblée.

Le prototype console Buildroot a produit `build/out/artifacts/VFD-prototype-voyager_49-x86_64.iso` (12 Mio). QEMU a confirmé en BIOS et UEFI un shell root interactif, `uname -s` égal à Linux et `PRETTY_NAME="VFD Voyager 49"`; son SHA-256 est vérifié. L’ancienne `vfd-os-0.1.0-x86_64.iso` reste conservée. Ce prototype ne contient ni Plasma ni Calamares. L’hôte actuel est macOS arm64 ; le wrapper Docker vers Ubuntu a compilé Binutils 2.47 et construit GCC bootstrap. Le disque disposait d’environ 24 Gio libres au début de cette reprise. La workstation reste incomplète : 118 recettes manquent, trois worktrees sélectionnés sont modifiés, le checkout Linux est incompatible avec la casse APFS et les dépendances restent à fermer.
