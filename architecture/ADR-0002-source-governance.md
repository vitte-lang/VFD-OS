# ADR-0002 — Gouvernance des sources, correctifs et binaires

- **Version :** 1.0
- **Date :** 2026-12-03
- **Statut :** règles retenues pour le prototype ; audit de licences et chaîne de build à réaliser
- **Périmètre :** sous-modules et artefacts du premier système VFD-OS
- **Décisions liées :** [ADR-0001](ADR-0001-bootstrap-platform.md), [périmètre du build initial](initial-build-set-v1.md)

## Source de vérité des révisions

1. Le SHA complet du gitlink dans l’index Git est la révision amont exacte proposée pour un build. `architecture/sources.lock.json` en est l’export lisible ; son empreinte `source_set_sha256` couvre les chemins, URL et SHA complets.
2. La propriété `branch` de `.gitmodules` indique uniquement où chercher une mise à jour. Elle ne choisit jamais le contenu d’un build.
3. Un build propre initialise les sous-modules aux gitlinks du commit parent (`git submodule update --init --recursive`). Les recettes ne lancent jamais `git submodule update --remote` et ne consomment jamais `main`, `master`, `stable` ou une autre branche comme référence de build.
4. Toute mise à jour modifie explicitement le gitlink, indexe le gitlink et `.gitmodules`, régénère le verrou et l’inventaire avec `python3 scripts/refresh-source-inventory.py`, précise le tag amont visé, compare le diff depuis l’ancien SHA et met à jour les recettes, licences, correctifs et dépendances concernés. Le changement de SHA et son verrou sont revus et commis ensemble.
5. Avant le build, `python3 scripts/refresh-source-inventory.py --check` doit confirmer que le verrou et les colonnes d’identité des sources de l’inventaire correspondent aux gitlinks indexés. Les observations de licence et date du CSV peuvent dépendre des objets présents dans le clone local ; le mode génération les actualise. Un build de release part d’un checkout propre du commit qui contient ces fichiers. Le verrou ne prétend pas que les révisions actuelles satisfont les versions de l’ADR : les écarts connus bloquent le build jusqu’à correction.

## Correctifs VFD-OS

- Porter les correctifs hors des sous-modules, sous `patches/<composant>/NNNN-description.patch`; ne pas modifier silencieusement le checkout amont.
- Chaque répertoire de correctifs contient un `series` ordonné et un `README.md` qui indique le composant/SHA amont visé, le problème et la justification, le statut upstream (soumis, accepté, refusé ou spécifique à VFD-OS), le lien amont, la licence du correctif et les étapes de validation.
- À partir d’un checkout propre du SHA verrouillé, appliquer les patchs dans l’ordre de `series`, en vérifiant d’abord chaque patch avec `git apply --check <fichier.patch>`, puis en l’appliquant avec `git apply <fichier.patch>`. La recette échoue si un patch manque, ne s’applique plus ou vise une autre version.
- Un correctif ne peut être appliqué qu’à la révision pour laquelle il est déclaré. Un changement de SHA amont exige de réexaminer et rejouer les correctifs, puis de mettre à jour leur documentation.
- Les correctifs génériques doivent être proposés en amont. Après acceptation dans une release, retirer le correctif local dans le même changement de sources.
- Les changements de configuration VFD-OS vont dans les recettes et fichiers de configuration du projet, et non dans les sources amont, sauf correctif nécessaire documenté.

## Inventaire, licences et dépendances

- `submodules-inventory-v1.csv` inventorie chaque gitlink et l’URL déclarée, la révision verrouillée, l’indication de branche, le rôle, les indices de licence trouvés à la racine et l’état d’audit.
- La présence d’un fichier `COPYING` ou `LICENSE` n’est pas une conclusion juridique. Avant redistribution, déterminer les licences des composants et fichiers réellement compilés, exceptions, notices, marques, obligations de sources et compatibilités. Enregistrer les identifiants SPDX vérifiés par composant et conserver les avis exigés.
- Les dépendances ne sont admises dans l’image que par des recettes VFD-OS déclarées. Les dépendances de build, outils de l’hôte et dépendances d’exécution sont séparées ; une dépendance transitive ou téléchargée implicitement doit devenir une source explicitement verrouillée et attribuée.
- Produire une SBOM SPDX ou CycloneDX par image et par publication de dépôt, avec URL amont, SHA source, licence, correctifs VFD-OS, versions des recettes et relation source/binaire.

## Exigences de compilation et provenance

- Enregistrer l’image/environnement du build, architecture hôte, versions de tous les outils hôtes, variables d’environnement pertinentes, commandes, logs, dates UTC et identifiants des sources verrouillées.
- L’image hôte de build et sa toolchain de bootstrap restent un choix d’implémentation à figer avant les builds reproductibles. Jusqu’à cette décision, chaque exécution doit au minimum publier les versions exactes des outils hôtes, l’environnement utilisé et les entrées externes ; QEMU et OVMF sont tracés comme outils/firmware de test.
- N’utiliser que les artefacts de bootstrap nécessaires de l’hôte pour amorcer le compilateur. Ne pas copier de binaire hôte dans le rootfs cible. Toute exception transitoire est isolée, nommée dans le manifeste et remplacée par une reconstruction depuis les sources VFD-OS avant la release.
- Enregistrer pour chaque artefact le SHA-256, le paquet et sa recette, les sources d’entrée, les correctifs, la SBOM et les notices de licence. À terme, viser des builds reproductibles et comparer les sorties d’environnements indépendants.
- Les RPM et métadonnées du dépôt sont signés avec une clé de publication OpenPGP VFD-OS. La clé privée ne se trouve ni dans Git ni dans l’environnement de build ordinaire ; seules les clés publiques et instructions de vérification sont distribuées avec le système.
- Les binaires importés ou fournis par l’hôte (par exemple OVMF de QEMU pendant le développement) ne font pas partie du système cible. Leur version, origine, licence et checksum sont toutefois enregistrés comme entrées de test.

## Mise à jour et publication

Une mise à jour de composant suit cette séquence : proposer la version/tag amont, vérifier le dépôt et le SHA, lire les changements et avis de sécurité, évaluer la licence et les dépendances, mettre à jour la recette et les correctifs, régénérer inventaire/verrou/SBOM, construire depuis un environnement propre, valider le démarrage ou les tests du composant, puis signer et publier les paquets et métadonnées. Une mise à jour de branche sans revue de diff n’est pas une mise à jour acceptable.

## État de l’audit

L’inventaire actualisé couvre les 606 gitlinks directs présents dans `.gitmodules` et dans l’index. Au relevé du 2026-12-06, les 606 checkouts directs correspondent au SHA indexé, mais 16 worktrees internes restent modifiés localement. Un push du dépôt parent ne publie pas ces modifications internes : chaque gitlink n’enregistre que le SHA du commit de son sous-module. Pour chaque entrée, les licences détaillées, la compatibilité x86_64, la fermeture des dépendances et l’état de maintenance amont restent à vérifier. La date de commit épinglé, si disponible localement, est un indice de fraîcheur de la révision ; elle ne prouve pas qu’un projet amont est maintenu. Aucune release VFD-OS ne doit être déclarée conforme à ces règles tant que les audits du périmètre retenu ne sont pas clos. Voir [l’audit du dépôt et des dépendances](repository-audit-v1.md) et le [CSV de dépendances déclarées](submodule-dependency-audit-v1.csv).
