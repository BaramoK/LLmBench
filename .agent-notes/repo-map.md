# Carte du dépôt — LLmBench

> Générée par le skill `repo-cartography`. À lire en premier sur une nouvelle
> tâche, à mettre à jour (pas à reconstruire) quand le dépôt change.
> Dernière mise à jour : 2026-12-24

## Objectif

LLmBench est un banc d'essai de modèles LLM : il mesure le TTFT, le débit de
décodage (tok/s) et la qualité de sortie (code Python valide, appel d'outil
`edit_file`) pour plusieurs cibles OpenAI-compatibles, puis imprime un résumé
(médianes) aligné en colonnes.

## Arborescence

- `BenchAll.py` — banc d'essai principal (async, client OpenAI) : cibles, tests,
  dataclass `Result` (dont `finish_reason`), `print_report` (marqueur † de
  troncature), `print_throughput_ranking` (classement par débit moyen pondéré), CLI
  (`--dry-run`, `--runs`, `--max-tokens`,
  `--agent-max-tokens`, `--api-key`, `--output`).
- `archives/Bench.py`, `archives/BenchCode.py` — anciennes versions (mono-test,
  largeurs figées) ; conservées pour référence, ne pas modifier.
- `sync_targets.py` — synchronise un fichier de cibles (`targets_*.json`) depuis
  une base URL : `--url` + `--targets` ; la liste `GET /models` fait foi.
- `web.py` — interface web stdlib (`http.server`) : `GET /` (formulaire),
  `POST /sync` (sync_targets), `POST /bench` (BenchAll), résultats en texte brut.
- `targets.json` — configuration des cibles (base_url, model, token) ; ignoré par git.
- `targets_Local_API.json`, `targets_Remote_API.json` — variantes de cibles ; se choisissent via `--targets <fichier>` (défaut inchangé : `targets.json`).
- `targets _examle.json` — exemple de configuration (note : espace dans le nom).
- `README.md` — description du projet + exemple de `targets.json`.
- `TESTS.md` — détail des tests : prompts exacts, outil `edit_file`, validations,
  résumé et classement ; le README renvoie ici pour le contenu des tests.
- `.agent-notes/repo-map.md` — cette carte.

## Points d'entrée

- Lancer le banc : `python3 BenchAll.py --targets targets.json`
- Aperçu des cibles sans appel modèle : `python3 BenchAll.py --dry-run`
- Interface web : `python3 web.py [port]` (défaut 8000) → ouvrir http://127.0.0.1:8000
- Vérifier la syntaxe : `python3 -m py_compile BenchAll.py`

## Conventions

- Style / formatage : Python 3.10+ (`from __future__ import annotations`), type
  hints partout, f-strings pour la mise en forme ; aucun linter/formateur configuré.
- Nommage : les tests sont nommés d'après leur scénario (`ttft_simple`,
  `prompt_long`, `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell`, `agent_git`).
- Commits / branches : messages conventionnels (`fix(...)`, `chore(...)`,
  `docs(...)`) ; une branche par correctif.

## Dépendances clés

- `openai` — client OpenAI-compatibles pour interroger les cibles (seule
dépendance runtime ; `python -m pip install openai`).
- `statistics` — médianes du résumé (`print_report`).

## Zones à éviter

- `archives/` — anciennes versions à largeurs figées ; ne pas s'en servir pour les
  corrections de rendu (seul `BenchAll.py` est le banc actif).
- `__pycache__/` — compilés ; autrefois suivis par git, maintenant ignorés.
- `targets.json` — contient les tokens (secrets) ; ignoré par git, ne pas committer.
