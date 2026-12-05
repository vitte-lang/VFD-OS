# ADR-0001 — Plateforme de bootstrap de VFD-OS

- **Version :** 1.0
- **Date :** 2026-12-03
- **Statut :** cible autonome retenue ; sept pins stables du socle alignés ; Binutils 2.47, GCC bootstrap C 16.2.0, headers Linux 6.18.66 et headers/objets de démarrage glibc 2.44 compilés ; libgcc, libc complète, toolchain finale et rootfs à construire
- **Issue liée :** [vitte-lang/VFD-OS#3](https://github.com/vitte-lang/VFD-OS/issues/3)

## Objectif

Définir une première cible technique pour construire VFD-OS depuis des sources épinglées et des recettes propres au projet. La machine de compilation peut utiliser un Linux existant ; le système installé ne doit pas être assemblé depuis un rootfs binaire préfabriqué d’une autre distribution.

L’édition utilisateur visée porte le nom **VFD Voyager 49** et l’identifiant de version `voyager_49`. Elle conserve les décisions de distribution ci-dessous : sources amont verrouillées, recettes VFD-OS, paquets RPM/DNF5, systemd, KDE Plasma et Calamares. Le profil de release est décrit dans [`distribution/voyager_49.profile.json`](../distribution/voyager_49.profile.json).

« Système propre » signifie ici une distribution VFD-OS intégrée, configurée et empaquetée par le projet. Le noyau, la libc, le bureau et les outils peuvent rester des projets amont compilés depuis leurs sources.

## Décisions

| Domaine | Décision v1 | Motif |
| --- | --- | --- |
| Architecture | x86_64, démarrage UEFI ; test principal avec QEMU et OVMF/EDK2 | Cible PC courante et chemin de test reproductible. Les autres architectures et le démarrage BIOS sont reportés. |
| Noyau | Linux 6.18.66, branche longterm 6.18.y au 2026-12-03 | Branche LTS en maintenance avec une durée de support annoncée jusqu’en décembre 2028. La révision exacte sera enregistrée dans le manifeste des sources. |
| ABI C | glibc 2.44 | Compatibilité la plus large avec Qt, KDE, systemd et l’écosystème logiciel visé. musl reste une piste distincte, pas une seconde libc dans l’image v1. |
| Compilateur | GCC 16.2.0 comme toolchain de référence | Version stable au moment de cette décision ; GCC 17.0.0 est une version de développement et ne sera pas utilisée pour le prototype. |
| Binutils | GNU Binutils 2.47 | Version stable retenue avec GCC 16.2.0 pour assembler et lier les composants x86_64. |
| Identifiant cible | `x86_64-vfdos-linux-gnu` | Identifie explicitement l’ABI Linux/glibc de VFD-OS dans les builds croisés. |
| Bootstrap | Compiler une toolchain croisée temporaire avec les outils de l’hôte ; construire les en-têtes Linux, glibc et le système minimal ; reconstruire ensuite GCC et les paquets de base depuis le sysroot VFD-OS | Les outils de l’hôte servent uniquement à amorcer la compilation et ne sont pas copiés dans l’image cible. |
| Init et services | systemd 260.6 | Intégration documentée pour les services, le matériel, les sessions de bureau et la gestion de l’alimentation. |
| Initramfs | dracut 113 | Le projet le référence déjà ; il permet de composer un initramfs à partir des pilotes et modules requis par chaque image. |
| Bootloader | GNU GRUB 2.14 pour UEFI x86_64 | Code source déjà référencé et parcours d’installation mature. Le Secure Boot est hors du premier prototype ; ses clés et son processus de signature seront définis séparément. |
| Paquets | Format RPM 6.1.0, client DNF5 5.4.8.0, recettes VFD-OS en fichiers spec, métadonnées de dépôt produites par `createrepo_c` ; aucun dépôt APT ni paquet DEB dans la cible v1 | Ces sources sont déjà référencées dans le dépôt et permettent à VFD-OS de maintenir ses propres paquets et son propre dépôt sans reprendre une base Debian. |
| Signature des paquets | Signatures OpenPGP des RPM et des métadonnées du dépôt ; clé privée conservée hors du dépôt et des journaux de build | Permet de vérifier l’origine des paquets installés et mis à jour. La clé publique VFD-OS sera distribuée dans l’image. |
| Bureau | Image de bootstrap minimale en console ; première image destinée aux utilisateurs avec Qt 6.12.0 LTS et KDE Plasma 6.8.3, construits depuis les sources amont épinglées | La pile KDE/Qt existe dans les sous-modules. Les répertoires `desktop/vitte-*` sont actuellement vides dans Git : le bureau Vitte ne peut pas être le bureau de la première image graphique. |

## Organisation des builds

1. Construire une toolchain x86_64 croisée GCC/Binutils dans un répertoire de bootstrap isolé.
2. Construire glibc, les en-têtes du noyau, les utilitaires minimaux, systemd, dracut et GRUB depuis les versions déclarées par VFD-OS.
3. Créer le dépôt RPM local, puis construire DNF5, RPM et les bibliothèques nécessaires dans cet environnement.
4. Construire les paquets VFD-OS et générer un rootfs depuis le dépôt VFD-OS avec DNF5.
5. Démarrer d’abord une image console en UEFI dans QEMU. Ajouter la pile Qt/KDE et Calamares après validation du système minimal.
6. Produire ensuite l’ISO live/installation VFD-OS, sans rootfs préfabriqué d’une distribution tierce.

Le choix du moteur d’orchestration est documenté dans [ADR-0003 — Moteur de build](ADR-0003-build-engine.md). Le driver VFD-OS contrôle les sources, les recettes et les phases ; il ne change pas la provenance des paquets du système cible.

## Alignement des pins et écarts restants

Le 2026-12-04, les sept sous-modules de base ont été repointés vers les versions stables retenues. Le verrou `architecture/sources.lock.json` a été régénéré depuis les gitlinks de l’index. Les SHA sont également consignés dans ce verrou.

| Sous-module | Version | SHA verrouillé |
| --- | --- | --- |
| `linux` | 6.18.66 | `2c7bb1d0212c23234a9f85123eb7a36eecc76776` |
| `third_party/glibc` | 2.44 | `556261af84e8dcaa7706032f41bdd101a55db0f0` |
| `toolchain/gcc` | 16.2.0 | `78d4ac73dd391005b895a6148cd9831e28e1208b` |
| `toolchain/binutils-gdb` | 2.47 | `6ce87bbc521cf46eaee9a1f7ef61cee2cdfb3e32` |
| `system/systemd` | 260.6 | `8277cc85f87015ec4854124841fca09b5c5e92b4` |
| `boot/grub` | 2.14 | `d38d6a1a9b79427848976f53d474392cd29c2a71` |
| `packaging/rpm` | 6.1.0 | `f832c7e69945248dd5bcfcacfd10c176ee300fa2` |

Les écarts restants avant une release sont les suivants :

- Les sous-modules Qt/KDE ne prouvent pas encore une combinaison compatible avec Qt 6.12.0 et Plasma 6.8.3 ; les pins de release sont à établir.
- dracut, DNF5 et les dépendances RPM/DNF5 doivent encore être vérifiés contre leurs versions et options retenues.
- Le volume APFS du checkout macOS ne représente pas les chemins Linux qui ne diffèrent que par la casse. Le commit Linux 6.18.66 est verrouillé et son checkout local est conservé, mais il faudra exporter son arbre Git dans un système de fichiers Linux sensible à la casse avant la compilation.
- Les modifications locales préexistantes de Linux et Kate sont conservées dans `architecture/local-worktree-backups/`; elles ne sont pas déclarées compatibles avec les releases stables avant revue.
- Les sources Vitte Desktop ne sont pas présentes dans l’arbre Git ; leur réintégration ne bloque pas la première image Plasma, mais sera nécessaire avant de déclarer un bureau Vitte disponible.

Chaque source retenue devra ensuite être verrouillée dans un manifeste contenant dépôt amont, tag ou commit complet, checksum, licence, correctifs VFD-OS et dépendances de build. Les branches telles que `main`, `master` ou `dev` ne sont pas des versions de build.

## Conditions de validation

Ces décisions sont des choix d’architecture, pas une preuve de compatibilité. Avant de les déclarer définitives pour une release :

- compiler la toolchain et le rootfs minimal depuis un environnement propre ;
- démarrer le noyau 6.18.y avec GRUB, dracut et systemd dans QEMU/OVMF ;
- vérifier qu’un RPM VFD-OS se construit, s’installe, se met à jour et se vérifie avec la clé publique ;
- tester la pile Qt/KDE depuis ses sources avant de publier l’ISO graphique.

Les révisions, correctifs, licences et règles de provenance sont détaillés dans [ADR-0002 — Gouvernance des sources, correctifs et binaires](ADR-0002-source-governance.md). Le périmètre des sources admises dans le premier build est tenu dans [initial-build-set-v1.md](initial-build-set-v1.md), avec l’inventaire et le verrou de SHA associés.

## Sources de versions consultées

- [Versions longterm du noyau Linux](https://www.kernel.org/releases.html)
- [Versions publiées de GCC](https://gcc.gnu.org/releases.html)
- [Statut stable de glibc](https://sourceware.org/glibc/)
- [Version courante de GNU Binutils](https://sourceware.org/binutils/)
- [Releases systemd](https://github.com/systemd/systemd/releases)
- [Releases RPM](https://rpm.org/releases/)
- [Changelog DNF5](https://github.com/rpm-software-management/dnf5/blob/main/CHANGELOG.md)
- [Qt 6.12 LTS](https://www.qt.io/blog/qt-6.12-released)
- [Releases stables de KDE Plasma](https://download.kde.org/stable/plasma/)
