# Développement dans VS Code

Ce guide concerne uniquement le développement, pas une installation de production de GLPI.
Ouvrir le dossier du dépôt (celui qui contient `.git`, `.vscode` et `composer.json`) dans VS Code. Accepter les extensions recommandées, notamment [Tasks](https://marketplace.visualstudio.com/items?itemName=actboy168.tasks). Sans extension, les tâches restent disponibles avec **Terminal > Run Task** (`Ctrl+Shift+P` puis `Tasks: Run Task`). `Ctrl+Shift+B` compile les traductions.

## Prérequis

- Toutes les tâches : Python 3.9+ accessible dans le PATH. Git est nécessaire pour les checks locaux et les tâches GitHub. Sous Windows, installer Python avec le lanceur `py` (`py -3 --version`) ou ajouter `python.exe` au PATH (`python --version`). Les tâches Windows passent par `glpi-dev-windows.ps1` et détectent automatiquement `py.exe`, `python.exe` ou `python3.exe`. Redémarrer complètement VS Code après une modification du PATH. Le paramètre `-ExecutionPolicy Bypass` concerne uniquement le processus de tâche et ne modifie pas la politique globale ; une stratégie de groupe peut toujours bloquer le script. Sous Linux/macOS, `python3 --version`.
- Traductions : aucun logiciel supplémentaire nécessaire avec le compilateur UTF-8 intégré. GNU gettext (`msgfmt --version`) est facultatif et recommandé pour les validations approfondies. Sous Windows, utiliser une distribution GNU gettext (par exemple MSYS2 avec le répertoire contenant `msgfmt.exe` ajouté au PATH Windows), puis redémarrer VS Code. Linux : `sudo apt install gettext` (Debian/Ubuntu), macOS : `brew install gettext` (ajouter son répertoire `bin` au PATH si nécessaire).
- Checks locaux complets : Docker Desktop en mode conteneurs Linux (Windows/macOS), ou Docker Engine (Linux), lancé et accessible (`docker info`). Les images de CI sont téléchargées depuis GHCR si absentes. Aucune installation locale de GLPI, PHP ou Composer n'est nécessaire pour ce mode.
- Quick : PHP CLI et Node.js installés sur le poste, en plus de Python/Git. GNU gettext est facultatif.
- GitHub CI : GitHub CLI installé, avec les droits de déclencher les workflows du dépôt. Les tâches GitHub CI et Watch GitHub CI vérifient automatiquement le compte actif sur GitHub.com via l’API ; si la session manque ou est invalide, elles lancent `gh auth login --hostname github.com --web` puis vérifient à nouveau la connexion. Suivre les instructions du terminal et du navigateur. En cas d’annulation, d’erreur réseau ou de jeton d’environnement invalide (`GH_TOKEN` / `GITHUB_TOKEN`), la tâche s’arrête sans déclencher de workflow. Aucun jeton n’est enregistré dans le projet ; GitHub CLI gère ses identifiants. Une connexion valide ne garantit pas les permissions du dépôt.

## Boutons dans la barre d’état

| Bouton | Effet |
|---|---|
| PO → MO | Compile tous les fichiers `locales/*.po` avec GNU gettext si disponible, sinon avec le compilateur Python intégré. |
| Checks | Choix GLPI/PHP, puis `static` ou `full`. Exécute les contrôles sur le code local enregistré, y compris les fichiers non commités. |
| Quick | Syntaxe PHP/JS et validation PO sans Docker. |
| Release | Compile les traductions et génère un ZIP local installable dans `dist/`. |
| GitHub CI | Déclenche le workflow distant sur la branche publiée saisie. Ne réalise ni commit ni push. |

Les boutons ne portent plus de préfixe de plugin. Les tâches supplémentaires sont disponibles dans la palette : `Validate PO`, `Verify MO`, `Check one tool`, `PHPUnit only`, `Watch GitHub CI`. Ouvrir un seul dépôt par fenêtre VS Code pour éviter les boutons identiques.

## Traductions

Les fichiers `.pot` ne sont pas compilés. Les `.po` et les `.mo` restent à versionner. Toutes les compilations sont réalisées dans un dossier temporaire avant remplacement des `.mo`, de sorte qu'un échec de compilation ne modifie aucun `.mo` existant. Un fichier inchangé n'est pas réécrit. Les deux compilateurs excluent les entrées fuzzy et obsolètes. `Verify MO` compare les paires de chaînes originales/traduites, et non les octets ou les tables de hachage du fichier. `Validate PO` ne modifie aucun catalogue. Sans GNU gettext, le compilateur intégré vérifie la syntaxe UTF-8, les doublons, les pluriels et la lisibilité du MO ; il ne réalise pas toutes les validations de GNU gettext (notamment les spécificateurs de format PHP). Les PO non UTF-8 nécessitent GNU gettext.

## Release locale

Le bouton Release lit la constante de version dans `setup.php`, vérifie la première version et la clé du manifeste XML, compile les traductions, puis écrit `dist/<plugin>-<version>.zip`. Il inclut les modifications locales enregistrées, même sans commit. Le ZIP contient un dossier racine au nom technique du plugin. Extraire ce dossier dans `plugins/` de GLPI. Un ZIP de même version est remplacé seulement après génération et validation de la nouvelle archive. Aucun commit, tag, push ou publication GitHub ; les checks CI ne sont pas exécutés par ce bouton.

Liste autorisée : `setup.php`, `hook.php`, `LICENSE`, manifeste XML, `logo.png`, `composer.json`, les fichiers d'exécution de `src/`, `templates/`, `public/`, `resources/` et les `.mo` correspondant aux `.po`. Les fichiers `.po`, `.pot`, sources graphiques modifiables de `public/examples/sources/`, docs, tests, outils, Git et VS Code ne sont pas embarqués. Les images d'exemple utilisées par PimpMyGLPI et les préréglages CSS sont conservés. Si un nouveau dossier/type de fichier d'exécution est ajouté, maintenir la liste dans `release()`. L'ajout d'une dépendance Composer externe bloque la release pour éviter une archive incomplète.

## Checks locaux

Sous Windows, si Docker est absent : `winget install -e --id Docker.DockerDesktop` (vérifier les prérequis WSL 2 et les conditions de licence de Docker Desktop en entreprise). Démarrer Docker Desktop en mode conteneurs Linux, redémarrer VS Code puis vérifier `docker info`. Le runner recherche également Docker dans les emplacements habituels de Windows. Sans Docker, le bouton GitHub CI reste utilisable pour la branche distante (avec GitHub CLI). Aucun remplacement silencieux d'un check local par un check distant.


Le runner utilise les images `ghcr.io/glpi-project/githubactions-glpi-apache` de la CI officielle épinglée dans `.github/workflows/continuous-integration.yml` (v1.32.0). La matrice minimale du workflow est reprise :

| GLPI | PHP | Base de données (mode full) |
|---|---|---|
| 11.0.x | 8.2 | MySQL 8.0 |
| 11.0.x | 8.5 | MariaDB 10.6 |
| 12.0.x | 8.3 | MySQL 8.0 |
| 12.0.x | 8.5 | MariaDB 10.11 |

`all` exécute les quatre entrées séquentiellement. Les images sont des tags évolutifs comme en CI ; `docker pull <image>` permet de rafraîchir une image mise en cache.

Le mode `static` lance PHP Parallel Lint, PHP-CS-Fixer (check), PHPStan, Psalm, Rector (dry-run), licence headers et TwigCS. Le mode `full` ajoute l'installation et l'activation du plugin dans une base de données neuve, puis PHPUnit. Les binaires sont recherchés d'abord dans le plugin puis dans le core, comme dans la CI. Aucun auto-fix n'est effectué. Chaque contrôle est enregistré PASS/FAIL, et un échec produit un code de sortie non nul. `Check one tool` permet de limiter le temps de diagnostic.

Le runner copie uniquement les fichiers suivis et non ignorés (y compris les changements locaux enregistrés) dans un instantané temporaire, monté en lecture seule. Les analyses s'exécutent sur une copie dans le conteneur ; aucun montage du `.git` réel ni d'une base locale. Les secrets non suivis doivent rester ignorés par Git ; `.env*`, `.gh_token`, `vendor`, `var`, `dist` et `composer.lock` sont exclus. Un réseau et une base jetables sont créés pour PHPUnit, sans port exposé sur le poste. Les conteneurs, volumes anonymes et réseau créés sont supprimés à la fin (y compris en cas d'échec normal ou Ctrl+C). Après arrêt forcé du processus ou de Docker, vérifier `docker ps -a` et `docker network ls` pour les ressources `<plugin>-ci-...` éventuelles et supprimer uniquement celles de ce lancement.

**Limites :** la CI locale ne reproduit pas toutes les vérifications GitHub (contrôles liés aux pull requests, URLs du manifeste, conflits de dépendances avec le core, nettoyage après désinstallation, artefacts et tests E2E éventuels). Le bouton GitHub CI exécute le workflow original dans son intégralité sur la branche distante ; suivre le résultat avec `Watch GitHub CI` (sélection du run). Le succès de la commande de déclenchement ne signifie pas que les tests ont réussi. Ne pas utiliser une base GLPI de production pour les tests.

## Terminal (sans extension VS Code)

Sous Windows, remplacer `python3` par `py -3` (ou `python` si le lanceur py est absent) :

```sh
python3 .vscode/glpi-dev.py locales compile
python3 .vscode/glpi-dev.py locales verify
python3 .vscode/glpi-dev.py release
python3 .vscode/glpi-dev.py ci 11.0.x/8.2
python3 .vscode/glpi-dev.py ci all --mode full
python3 .vscode/glpi-dev.py ci 12.0.x/8.3 --check psalm
python3 .vscode/glpi-dev.py github main
```

Les tâches, scripts et cette documentation sont exclus des releases `git archive`. Le workflow GitHub existant reste inchangé. Si la CI officielle change de matrice ou de commandes, maintenir le runner local en conséquence.
