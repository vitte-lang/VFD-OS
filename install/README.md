# Démarrer et installer VFD-OS

## État actuel

La version préparée est `voyager_49` (VFD Voyager 49). La configuration Calamares et l’assembleur sont dans le dépôt, mais les recettes ne construisent pas encore les rootfs live et cible. L’ISO complète Voyager 49 n’est donc pas encore produite. Le prototype console minimal Buildroot est disponible sous `build/out/artifacts/VFD-prototype-voyager_49-x86_64.iso` ; il a été démarré sous QEMU en BIOS et UEFI. Ne présentez pas cette image console comme l’édition graphique installable.

## Construire l’ISO quand les rootfs seront disponibles

La construction d’image se fait sur Linux x86_64 selon [`ADR-0003`](../architecture/ADR-0003-build-engine.md). Installez les outils listés dans [`build/host/ubuntu-24.04-packages.txt`](../build/host/ubuntu-24.04-packages.txt), puis vérifiez l’hôte :

```sh
./vfd prepare
```

Les recettes doivent produire `build/out/rootfs/live`, `build/out/rootfs/target`, les outils GRUB natifs depuis le code épinglé de VFD-OS (`build/out/host-tools/bin/`) et les modules UEFI (`build/out/grub/x86_64-efi/`). Chaque rootfs contient `usr/share/vfd-os/build-manifest.json` conforme à [`rootfs-components.schema.json`](../build/manifests/rootfs-components.schema.json), ainsi que le noyau, l’initramfs et les composants attendus. L’assembleur préserve les rootfs sources et écrit dans `build/out/artifacts/` :

```sh
sudo ./vfd assemble live-iso
```

Si plusieurs noyaux ou initramfs sont présents, précisez `--kernel` et `--initramfs`. Pour une autre destination, utilisez `--out-dir`. Le manifeste de composants, le manifeste d’image et le fichier `.sha256` sont produits à côté de l’ISO.

Pour un essai d’installation avant d’écrire une clé, créez un disque virtuel et démarrez avec OVMF. Sur Ubuntu 24.04, les chemins firmware montrés ci-dessous sont ceux du paquet `ovmf` ; utilisez `dpkg -L ovmf` si le nom du fichier varie :

```sh
qemu-img create -f qcow2 /tmp/vfdos-test.qcow2 40G
cp /usr/share/OVMF/OVMF_VARS_4M.fd /tmp/VFD-OS_VARS.fd
qemu-system-x86_64 -machine q35 -m 4096 \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,file=/tmp/VFD-OS_VARS.fd \
  -cdrom build/out/artifacts/VFD-OS-voyager_49-x86_64-uefi.iso \
  -drive file=/tmp/vfdos-test.qcow2,if=virtio,format=qcow2 -boot menu=on
```

Choisissez le disque virtuel dans Calamares, installez, puis redémarrez la VM sans le lecteur CD pour vérifier le démarrage du système installé. Cette procédure ne valide pas les pilotes de machines physiques.

## Vérifier et écrire une clé USB

Vérifiez d’abord l’image sur Linux :

```sh
sha256sum -c VFD-OS-voyager_49-x86_64-uefi.iso.sha256
```

Écriture depuis Linux (remplacez `/dev/sdX` par le périphérique entier de la clé, jamais une partition telle que `/dev/sdX1`) :

```sh
lsblk
sudo umount /dev/sdX1  # répéter pour les partitions de la clé qui sont montées
sudo dd if=VFD-OS-voyager_49-x86_64-uefi.iso of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

Sur macOS, l’écriture est possible même si l’ISO ne peut pas y être construite :

```sh
diskutil list
diskutil unmountDisk /dev/diskN
sudo dd if=VFD-OS-voyager_49-x86_64-uefi.iso of=/dev/rdiskN bs=4m
sync
```

Choisissez le bon disque à partir de la capacité et du nom de la clé. `dd` écrase intégralement le périphérique de destination.

## Démarrer le live et installer

1. Démarrez d’abord l’ISO dans QEMU/OVMF ; sur une machine physique, ouvrez le menu de démarrage du firmware et choisissez l’entrée UEFI de la clé.
2. Pour ce prototype, désactivez Secure Boot et le mode CSM/Legacy. La cible prise en charge est x86_64 UEFI.
3. Dans le bureau live, lancez « Installer VFD-OS » et choisissez langue, fuseau et clavier.
4. Pour la disposition automatique prise en charge, sélectionnez le disque entier et « Effacer le disque ». Le résumé doit indiquer GPT, une partition EFI FAT32 de 512 Mio et une racine ext4 occupant le reste. Cette action efface les données du disque sélectionné.
5. Créez le compte utilisateur et son mot de passe. Le compte `root` reste verrouillé ; les privilèges administrateur passent par `sudo` et le groupe `wheel`.
6. Vérifiez le résumé avant de confirmer l’installation. Ne coupez pas l’alimentation pendant l’écriture.
7. Après le message de réussite, redémarrez depuis l’écran de fin et retirez la clé lorsque le firmware le demande. Le premier démarrage doit afficher GRUB puis SDDM.

En cas d’erreur, conservez le texte de l’erreur et `/var/log/calamares.log` si présent. L’entrée « diagnostic live » du menu GRUB active les traces dracut et le shell d’urgence. Une nouvelle ISO ne sera déclarée installable qu’après un test complet dans un disque virtuel vierge sous QEMU/OVMF.
