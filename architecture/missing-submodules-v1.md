# Sources amont manquantes — audit initial VFD-OS

- **Version :** 1.0
- **Date :** 2026-12-03
- **Base historique :** 257 sous-modules dans le premier `architecture/submodules-inventory-v1.csv`
- **Statut :** cette liste date de la base initiale et a été dépassée par l’ajout de nouveaux gitlinks. Utiliser maintenant [repository-audit-v1.md](repository-audit-v1.md) et [submodule-dependency-audit-v1.csv](submodule-dependency-audit-v1.csv) pour l’inventaire courant ; les dépendances restent à fermer par recettes et compilation.

## Comment lire cette liste

« Manquant » signifie qu’aucun sous-module de même source n’apparaît dans `.gitmodules` à la date de l’audit. Cela ne signifie pas que chaque projet doit forcément devenir un sous-module : une recette pourra intégrer un composant autonome si son archive et son checksum sont verrouillés dans `sources.lock.json`. Les noms ci-dessous sont les projets amont candidats, pas des révisions approuvées.

Les listes Plasma/Qt proviennent des `CMakeLists.txt` des checkouts actuels (`desktop/plasma-desktop`, `plasma-workspace`, `kwin`, `systemsettings`, `plasma-nm`, `sddm`). Ces checkouts sont des instantanés de développement et ne correspondent pas encore aux versions cohérentes de l’ADR-0001. Il faudra refaire cet audit sur la combinaison exacte Qt/KDE choisie avant de figer les pins.

## Bloquants pour le dépôt de paquets v1

| Projet amont absent | Chemin de sous-module proposé | Pourquoi il est requis ou à trancher |
| --- | --- | --- |
| `popt` | `third_party/popt` | RPM le déclare comme dépendance de construction et d’exécution. |
| `file` / `libmagic` | `third_party/file` | RPM en a besoin pour analyser les types de fichiers lors de la construction de paquets. |
| `debugedit` | `toolchain/debugedit` | Outils de séparation des informations de débogage RPM ; peut être désactivé seulement si la politique de paquets le décide. |
| `rpm-sequoia` | `security/rpm-sequoia` | Implémentation OpenPGP recommandée par RPM pour signer/vérifier les paquets. Le désactiver rendrait impossible la vérification OpenPGP dans l’amorce. Vérifier sa fermeture Rust avec la version RPM retenue. |
| `librepo` | `packaging/librepo` | Dépendance directe du build DNF5 pour les téléchargements et métadonnées des dépôts. |
| `fmt` | `third_party/fmt` | Dépendance de build DNF5 déclarée par son spec amont. |
| `toml11` | `third_party/toml11` | Dépendance de build DNF5 déclarée par son spec amont. |
| `libcap` | `security/libcap` | RPM active les capacités POSIX par défaut. Le module présent `security/libcap-ng` est un projet distinct et ne remplace pas l’API `libcap`. |
| `acl` | `third_party/acl` | Bibliothèque ACL utilisée par RPM quand la prise en charge ACL est activée. |
| `attr` | `third_party/attr` | Bibliothèque d’attributs étendus requise par le socle ACL sur Linux. |

### Dépendances conditionnelles du gestionnaire de paquets

Ces sources sont absentes mais peuvent être différées en désactivant explicitement les fonctionnalités correspondantes dans les recettes initiales :

- `libmodulemd` (`packaging/libmodulemd`) : métadonnées modulaires DNF5 ; hors besoin si VFD-OS ne publie pas de modules.
- `sdbus-c++` (`third_party/sdbus-cpp`) : intégration D-Bus/systemd optionnelle de DNF5.
- `libpkgmanifest` (`packaging/libpkgmanifest`) : greffon de manifeste DNF5 optionnel.
- `bzip2` (`third_party/bzip2`) : prise en charge de formats de compression RPM ; à inclure seulement si les formats d’archives concernés sont conservés.
- `scdoc` (`toolchain/scdoc`) : pages de manuel de certains composants, non nécessaire au démarrage minimal.

RPM et DNF5 déclarent ces dépendances dans leurs instructions amont de construction : [RPM INSTALL](https://github.com/rpm-software-management/rpm/blob/master/INSTALL), [DNF5 spec](https://github.com/rpm-software-management/dnf5/blob/main/dnf5.spec). Les options exactes doivent être vérifiées sur les tags choisis, et non déduites de `master` pour la release.

## Bloquants pour la session Plasma actuellement référencée

### KDE Frameworks et modules Plasma

| Projets absents du dépôt | Chemins proposés | Utilisés par |
| --- | --- | --- |
| Attica, KAuth, KCrash, KI18n, KCMUtils, KNewStuff, KNotifications, KNotifyConfig, KRunner | `desktop/attica`, `desktop/kauth`, `desktop/kcrash`, `desktop/ki18n`, `desktop/kcmutils`, `desktop/knewstuff`, `desktop/knotifications`, `desktop/knotifyconfig`, `desktop/krunner` | `plasma-desktop`, `plasma-workspace`, `systemsettings` |
| KGlobalAccel, KGuiAddons, KDBusAddons, KWidgetsAddons, KCodecs, Sonnet, KPackage, KIconThemes, KXmlGui, KSVG | `desktop/kglobalaccel`, `desktop/kguiaddons`, `desktop/kdbusaddons`, `desktop/kwidgetsaddons`, `desktop/kcodecs`, `desktop/sonnet`, `desktop/kpackage`, `desktop/kiconthemes`, `desktop/kxmlgui`, `desktop/ksvg` | Applications et bibliothèques Plasma |
| KItemModels, KItemViews, KDeclarative, KColorScheme, KService, KWindowSystem, KIdleTime, KArchive, KParts, KHolidays, KTextEditor, KTextWidgets, KWallet, KCompletion, KJobWidgets | `desktop/kitemmodels`, `desktop/kitemviews`, `desktop/kdeclarative`, `desktop/kcolorscheme`, `desktop/kservice`, `desktop/kwindowsystem`, `desktop/kidletime`, `desktop/karchive`, `desktop/kparts`, `desktop/kholidays`, `desktop/ktexteditor`, `desktop/ktextwidgets`, `desktop/kwallet`, `desktop/kcompletion`, `desktop/kjobwidgets` | `plasma-workspace`, `systemsettings` et les applications KDE retenues |
| Plasma Activities, Plasma Activities Stats, Plasma5Support, Polkit-Qt, KSysGuard, KDED | `desktop/plasma-activities`, `desktop/plasma-activities-stats`, `desktop/plasma5support`, `desktop/polkit-qt-1`, `desktop/ksysguard`, `desktop/kded` | `plasma-desktop`, `plasma-workspace`, `systemsettings` |
| KWayland, libkscreen, LayerShellQt, Plasma Wayland Protocols, KDecoration, KScreenLocker, KPipeWire, KNightTime | `desktop/kwayland`, `desktop/libkscreen`, `desktop/layer-shell-qt`, `desktop/plasma-wayland-protocols`, `desktop/kdecoration`, `desktop/kscreenlocker`, `desktop/kpipewire`, `desktop/knighttime` | KWin et Plasma Workspace |

Le dépôt contient déjà `extra-cmake-modules`, `kconfig`, `kcoreaddons`, `kio`, `kirigami`, `kwin`, `libplasma`, `plasma-desktop`, `plasma-workspace`, `systemsettings` et quelques autres composants KDE. La présence de ces dépôts ne ferme pas leurs dépendances.

### Qt et intégration réseau

- `qttools` (`desktop/qttools`) : outils Linguist/UiTools référencés par SDDM et KWin.
- `qt5compat` (`desktop/qt5compat`) : fournit Qt Core5Compat demandé par les checkouts Plasma/KWin actuels.
- `qtlocation` (`desktop/qtlocation`) et `qtpositioning` (`desktop/qtpositioning`) : modules Qt demandés par Plasma Workspace.
- `qtkeychain` (`desktop/qtkeychain`) : dépendance obligatoire de `plasma-nm` dans le checkout actuel.
- `networkmanager-qt` (`desktop/networkmanager-qt`) et `modemmanager-qt` (`desktop/modemmanager-qt`) : bibliothèques KDE utilisées par les applets réseau.
- `qcoro` (`desktop/qcoro`) : dépendance obligatoire déclarée par Plasma Workspace.
- `qtwebengine` (`desktop/qtwebengine`) : conditionnel ; requis par la construction actuelle du greffon OpenConnect de `plasma-nm`, mais peut être évité si ce greffon est désactivé.
- `libwacom` (`desktop/libwacom`) : requis par le KCM tablette quand `BUILD_KCM_TABLET` reste activé ; désactivable pour la première image QEMU.
- `kirigami-addons` (`desktop/kirigami-addons`) et `qqc2-desktop-style` (`desktop/qqc2-desktop-style`) : dépendances d’exécution facultatives pour plusieurs composants QML, à confirmer selon le groupe d’applications.

### Affichage, X11/XCB, Wayland et pilotes

Les sources actuelles de Plasma/KWin configurent un chemin Wayland et gardent les fonctionnalités X11/Xwayland activées par défaut. SDDM exige PAM, XCB et libXau ; PAM est présent, les sources XCB et libXau ne le sont pas. Un build sans X11 demanderait des options upstream compatibles puis une vérification des composants qui imposent encore X11.

| Famille absente | Projets amont candidats | Justification |
| --- | --- | --- |
| X11/XCB de base | `libX11`, `libxcb`, `libXau`, `libXdmcp`, `xcb-proto`, `xorgproto`, `xtrans` | Découverte X11/XCB par Plasma, KWin et SDDM. `xorg-server` seul ne fournit pas ces bibliothèques clientes. |
| Extensions et helpers XCB | `xcb-util`, `xcb-util-cursor`, `xcb-util-image`, `xcb-util-keysyms`, `xcb-util-renderutil`, `xcb-util-wm`, `libXext`, `libXfixes`, `libXi`, `libXrender`, `libXrandr`, `libXinerama`, `libXcursor`, `libXdamage`, `libXcomposite`, `libXRes`, `libICE`, `libSM` | Composants explicitement demandés par les modules XCB de KWin/Plasma. Le sous-graphe exact dépend des options retenues. |
| Wayland/entrée | `xkeyboard-config`, `libevdev`, `libcanberra` | Données de disposition clavier et dépendances de KWin/libinput ; libcanberra est exigé par KWin dans le checkout analysé. |
| Rendu/composition | `libepoxy`, `vulkan-loader`, `Vulkan-Headers`, `libxcvt`, `libdisplay-info`, `lcms2` | Dépendances de build/d’exécution de KWin activées ou requises par la configuration source actuelle. `mesa`, `libdrm`, `libinput`, `libxkbcommon`, Wayland et les protocoles freedesktop sont déjà référencés. |

La liste X11/XCB est une famille de sources à fermer, pas une affirmation que chaque extension sera activée. Une recette devra dériver les besoins réels de `find_package(XCB COMPONENTS ...)` et du serveur Xorg choisi. Sources consultées : [CMake Plasma Desktop](https://github.com/KDE/plasma-desktop/blob/master/CMakeLists.txt), [CMake Plasma Workspace](https://github.com/KDE/plasma-workspace/blob/master/CMakeLists.txt), [CMake KWin](https://github.com/KDE/kwin/blob/master/CMakeLists.txt), [installation SDDM](https://github.com/sddm/sddm/wiki/Installation), [exigences Qt Wayland](https://doc.qt.io/qt-6/wayland-requirements.html).

## Sources Vitte et identité VFD-OS

- Le sous-module racine `vittesh` existe déjà et doit être évalué comme composant réellement présent avant son intégration à la session.
- Les chemins `desktop/vitte-desktop`, `desktop/vitte-shell` et `desktop/vitte-gui` ne sont pas déclarés comme sous-modules dans `.gitmodules` et ne contiennent pas de sources versionnées dans le commit inventorié. Il manque donc des dépôts/révisions vérifiables ou une première implémentation dans VFD-OS ; ne pas créer de gitlinks vides.
- Logo, fond d’écran, thème Plasma/SDDM, réglages et valeurs par défaut VFD-OS sont des contenus du projet. Ils peuvent être ajoutés sous `branding/` et `config/` sans sous-modules amont.

## Autres entrées nécessaires qui ne doivent pas devenir des sous-modules cible

- `gmp`, `mpfr`, `mpc` et `isl` peuvent être les bibliothèques de build hôte de GCC ; si elles ne sont utilisées que pour compiler l’outil de bootstrap, elles sont déclarées comme dépendances hôte versionnées dans l’image de build et ne sont pas copiées dans VFD-OS.
- `QEMU`, OVMF, `xorriso`, mtools et les utilitaires d’image servent à tester/assembler, pas au rootfs cible. Ils doivent avoir une provenance et une version dans les manifestes d’environnement/artefacts.

## Ce qui peut être affirmé aujourd’hui

La liste ci-dessus couvre les dépendances directes explicites trouvées dans les sources présentes et les dépendances du gestionnaire de paquets retenu. Elle ne constitue pas encore « tout le graphe » : les bibliothèques transitives, les options exactes des recettes, les versions compatibles Qt/KDE, les dépendances des applications, et les besoins matériels hors QEMU demandent les recettes configurées puis une compilation propre. Ne pas ajouter tous ces candidats en une fois : sélectionner ceux requis par l’image v1, épingler leurs versions cohérentes, puis fermer le DAG recette par recette.
