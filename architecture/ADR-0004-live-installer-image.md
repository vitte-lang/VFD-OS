# ADR-0004 — ISO live et installateur VFD-OS

- **Version :** 1.0
- **Date :** 2026-12-03
- **Statut :** cible graphique/installable définie ; seul le prototype console Buildroot a été produit ; rootfs KDE/Calamares et démarrages installateur non construits
- **Décision parente :** [ADR-0001 — Plateforme de bootstrap](ADR-0001-bootstrap-platform.md)
- **Moteur de build :** [ADR-0003 — Moteur et environnement](ADR-0003-build-engine.md)

## Choix de l’installateur

Calamares est retenu pour la première image graphique/installable. Le dépôt le référence déjà en sous-module à `installer/calamares`, commit `95aa33fd2f0ea6f081fe604fb84eb829fc806d86`; son `CMakeLists.txt` déclare Calamares 3.3.15. Ses modules séparés couvrent l’interface d’installation, le partitionnement, la copie d’un rootfs SquashFS, la création d’utilisateur, la configuration systemd et l’installation GRUB UEFI.

Anaconda reste une alternative référencée, mais n’est pas intégrée dans le graphe : Calamares correspond mieux au rootfs VFD-OS construit par nos recettes et permet de garder une configuration/installateur courte. Le sous-module amont n’est pas une configuration de distribution : VFD-OS fournit ses propres `settings.conf`, modules, identité et parcours.

Les paramètres amont de Calamares ne sont pas réutilisés tels quels. L’exemple fourni dans son sous-module contient notamment une séquence initcpio/initramfs et une identité générique. VFD-OS utilise systemd, dracut et un initramfs déjà produit par les recettes ; les modules initcpio et initramfs de Calamares sont donc exclus. L’installateur copie dans le système cible le rootfs VFD-OS empaqueté, puis prépare utilisateur, locales, services et GRUB.

## Partitionnement et premier démarrage installé

En démarrant l’installateur en UEFI, le choix automatique « effacer le disque » crée une table GPT avec :

1. une partition système EFI FAT32 de 512 Mio, montée sur `/boot/efi`, label `VFD-ESP` ;
2. une partition ext4 utilisant le reste du disque, montée sur `/`, label `VFD-ROOT` (minimum recommandé 20 Gio).

Il n’y a pas de partition `/home` ni de swap au premier jalon. Le chiffrement, LVM, le démarrage BIOS et Secure Boot sont désactivés tant que leurs chemins de démarrage et de récupération ne sont pas construits et testés. Le choix de partitionnement initial est volontairement vide afin de demander une action explicite avant toute écriture ; la page de résumé précède la confirmation finale. L’interface de partitionnement manuel est cachée pour que l’unique disposition automatique du prototype reste celle qui a été définie. Calamares choisit GPT lorsque son média a démarré en UEFI.

GRUB installe l’entrée UEFI `VFD-OS` et une copie de secours `EFI/BOOT/BOOTX64.EFI`. Une seule image est publiée pour x86_64/UEFI. Le système installé contient le noyau, les modules et l’initramfs dracut VFD-OS issus du rootfs cible. Le chargeur installé régénère `/boot/grub/grub.cfg` dans le chroot.

## Compte, langue et services

- L’écran utilisateur crée un compte normal interactif avec shell Bash, répertoire personnel privé (`0700`) et appartenance à `wheel` ; `sudo` est configuré pour ce groupe.
- Le compte `root` ne reçoit pas de mot de passe de connexion ; l’ouverture de session automatique est désactivée.
- Le mot de passe utilisateur doit compter au moins 8 caractères et au plus 128. `libpwquality` applique aussi les règles si cette bibliothèque est présente dans le build Calamares.
- Le français (`fr_FR.UTF-8`) et l’anglais (`en_US.UTF-8`) sont générés par la libc VFD-OS. L’interface part de la langue du système live, configurée en français ; l’utilisateur peut choisir une autre locale si le catalogue de glibc la contient. Le fuseau initial est `Europe/Paris`, modifiable dans l’installateur.
- La disposition clavier est sélectionnable ; `systemd-localed` est utilisé pour reporter le réglage dans la cible.
- `NetworkManager.service`, `sddm.service` et le démarrage par défaut `graphical.target` sont obligatoires pour une installation graphique. Aucun profil Wi-Fi de la session live n’est copié vers le compte installé.

Le rootfs cible doit contenir `locale-gen`, les tables de locale et `/etc/locale.gen`, `useradd`, `groupadd`, `usermod`, `sudo`, le service systemd de SDDM et NetworkManager, une session Plasma `.desktop`, `grub-install`, `grub-mkconfig`, `grub-probe` et `efibootmgr`. Le rootfs live doit contenir Calamares, `ckbcomp`, `rsync`, `unsquashfs` et le module dracut `dmsquash-live`. Les deux manifestes déclarent les locales compilées, les options noyau requises (EXT4, SquashFS/gzip, boucle, ISO9660 et OverlayFS) et les modules dracut utilisés. L’assembleur bloque si ces prérequis ou les fichiers attendus manquent.

## Format de l’image live

La chaîne produit deux rootfs depuis les recettes et les paquets VFD-OS, sans importer un rootfs d’une autre distribution :

- `LiveOS/vfdos-live.squashfs` : session graphique live, Calamares et outils d’installation ;
- `LiveOS/vfdos-target.squashfs` : rootfs propre à installer ;
- `images/vmlinuz` et `images/initramfs.img` : noyau et initramfs dracut du live ;
- menu GRUB avec démarrage normal et entrée diagnostic dracut.

Le label du média est `VFDOSLIVE`. La ligne de commande dracut indique `root=live:CDLABEL=VFDOSLIVE`, `rd.live.dir=LiveOS` et `rd.live.squashimg=vfdos-live.squashfs`. L’installateur décompresse le second SquashFS depuis `/run/initramfs/live/LiveOS/vfdos-target.squashfs`.

`./vfd assemble live-iso` ajoute la configuration Calamares VFD-OS à une copie de travail du rootfs live, produit les deux SquashFS, puis assemble l’ISO avec les outils GRUB natifs compilés depuis la révision épinglée VFD-OS (`grub-mkrescue`/`grub-mkimage` et modules `x86_64-efi`) plus `xorriso`. Il n’utilise pas le GRUB précompilé de l’hôte dans l’image publiée. Le composeur écrit ensuite :

- l’ISO `VFD-OS-<version>-x86_64-uefi.iso` ;
- un manifeste de composants fusionné à partir des deux manifestes rootfs ;
- un manifeste d’image indiquant version, cible, provenance, outils et sommes des artefacts ;
- un fichier de contrôle SHA-256 de l’ISO.

Le manifeste rootfs exigé suit [`build/manifests/rootfs-components.schema.json`](../build/manifests/rootfs-components.schema.json). Il enregistre le commit du projet et le SHA-256 du `sources.lock.json` courant ; chaque révision de composant doit correspondre au gitlink verrouillé, ou au commit projet pour les composants propres au dépôt. `install/VERSION` et `VERSION` valent `voyager_49` ; cette identité n’implique pas que l’ISO complète ou l’installateur soient déjà construits.

## Gestion des erreurs et diagnostic

Calamares demande une confirmation avant l’exécution des tâches destructives. Les boutons d’annulation et de navigation sont masqués pendant les écritures. Une erreur de partitionnement, d’extraction, de locale ou de bootloader arrête l’installation ; la page finale ne propose pas de redémarrage automatique. L’utilisateur peut redémarrer explicitement après une réussite.

Le menu live fournit une entrée `diagnostic` avec les traces dracut et un shell d’urgence. Pendant et après une erreur d’installation, consulter le journal Calamares dans `/var/log/calamares.log` s’il est activé par le build, puis les journaux du démarrage avec `journalctl -b`. La documentation demande de conserver le code d’erreur et le journal avant une nouvelle tentative.

## Construction et validation

Hôte requis : Linux x86_64 décrit dans `build/host/`, avec `xorriso`, `mksquashfs` et `rsync`. Le build VFD-OS doit en plus produire les outils GRUB natifs et les modules UEFI à partir de `boot/grub`; l’assembleur refuse d’utiliser à leur place le GRUB de la distribution hôte. La fabrication SquashFS s’exécute en root pour préserver les propriétaires du rootfs. Les étapes sont :

1. construire la toolchain et le rootfs cible depuis les sources VFD-OS épinglées ;
2. construire le rootfs live avec Plasma, SDDM, NetworkManager, Calamares et le module live dracut ;
3. écrire un manifeste conforme pour chacun des deux rootfs ;
4. lancer `./vfd prepare`, puis `sudo ./vfd assemble live-iso` ;
5. vérifier le SHA-256, puis démarrer l’ISO dans QEMU/OVMF avant toute installation physique.

Les recettes ne construisent pas encore ces rootfs. `rootfs/` contient actuellement seulement l’identité et le message console du prototype ; aucun rootfs KDE ou Calamares n’est disponible. L’ISO Buildroot console déjà validée n’est pas l’image décrite ici. Les critères restent un démarrage live UEFI, l’ouverture de Calamares, une installation dans un disque virtuel GPT vierge, le redémarrage UEFI installé, la création d’une session SDDM et la vérification d’un cycle de mise à jour RPM/DNF.

Le sous-module `system/kbd` (fournissant notamment les keymaps console et `ckbcomp`) n’existe pas encore dans `.gitmodules`. Il faut ajouter une source VFD-OS épinglée, sa licence et ses recettes avant d’activer l’écran clavier et de prétendre que le graphe live est fermé. Le précontrôle de l’ISO refusera un live rootfs sans `ckbcomp`.

## Références amont

- [Guide utilisateur Calamares](https://calamares.io/docs/users-guide/) et [documentation du partitionnement](https://calamares.io/docs/partitions/).
- [Manuel GNU GRUB](https://www.gnu.org/software/grub/manual/grub/grub.html), commande `grub-mkrescue`.
- [Documentation dracut de démarrage live](https://github.com/dracut-ng/dracut/blob/main/man/dracut.cmdline.7.adoc), options `root=live`, `rd.live.dir` et `rd.live.squashimg`.
