# Carte du dépôt — LLmBench

> Générée par le skill `repo-cartography`. À lire en premier sur une nouvelle
> tâche, à mettre à jour (pas à reconstruire) quand le dépôt change.
> Dernière mise à jour : 2026-12-31

## Objectif

LLmBench est un banc d'essai de modèles LLM : il mesure le TTFT, le débit de
décodage (tok/s) et la qualité de sortie (code Python valide, appel d'outil
`edit_file`) pour plusieurs cibles OpenAI-compatibles, puis imprime un résumé
(médianes) aligné en colonnes.

## Arborescence

- `src/llmbench/` — package installable (`pyproject.toml`, console scripts
  `llmbench` et `llmbench-sync`) :
  - `cli.py` — points d'entrée CLI (`--dry-run`, `--runs`, `--max-tokens`,
    `--agent-max-tokens`, `--api-key`, `--output`, `--log-invalid`).
  - `bench.py` — dataclass `Result`, `run_stream`, `benchmark_target`, matrice
    des tests (`ttft_simple`, `prompt_long`, `agent_code_*`, `agent_git`).
  - `validate.py` — validations : `contains_valid_python`, `verify_edit_file`,
    `verify_git_command`, `tool_call_failure_reasons`.
  - `report.py` — `print_report` (marqueur † de troncature),
    `print_throughput_ranking` (classement par débit moyen pondéré), `median`.
  - `targets.py` — `load_targets` (validation du fichier de cibles).
  - `sync.py` — synchronisation depuis une base URL (`GET /models` fait foi).
  - `prompts.py` — prompts, contextes et définitions d'outils des scénarios.
  - `utils.py` — `short_model` (raccourcissement d'identifiant pour affichage).
- `web/server.py` — interface web stdlib (`http.server`) : `GET /`,
  `POST /sync` (llmbench-sync), `POST /bench` (llmbench), résultats texte brut ;
  `_run()` injecte `PYTHONPATH=src` dans le sous-processus (le package n'est pas
  installé dans l'environnement cible).
- `tests/` — `test_units.py` (tests pytest des fonctions pures) +
  `fixtures/` (JSON : cibles, résultats, réponses invalides) + `cmd_test.txt`.
- `configs/targets.example.json` — exemple de configuration sans secrets.
- `docs/tests.md`, `docs/tests.en.md` — détail des tests : prompts exacts,
  validations, résumé et classement ; le README renvoie ici.
- `legacy/Bench.py`, `legacy/BenchCode.py` — anciennes versions ; ne pas modifier.
- `targets.json` — configuration des cibles (base_url, model, token) ; ignoré par git.
- `.agent-notes/repo-map.md` — cette carte.

## Points d'entrée

- Lancer le banc : `llmbench --targets targets.json` (ou `python -m llmbench`)
- Aperçu des cibles sans appel modèle : `llmbench --dry-run`
- Synchroniser : `llmbench-sync --url <base_url> --targets <fichier>`
- Interface web : `python3 web/server.py [port]` (défaut 8000) ; Docker :
  `docker compose up` (hôte/port via `LLMBENCH_WEB_HOST`/`LLMBENCH_WEB_PORT`,
  `targets.json` monté en volume lecture seule).
- Tests : `pytest tests/` (avec `PYTHONPATH=src` ou package installé)

## Conventions

- Style / formatage : Python 3.10+ (`from __future__ import annotations`), type
  hints partout, f-strings pour la mise en forme ; aucun linter/formateur configuré.
- Nommage : les tests sont nommés d'après leur scénario (`ttft_simple`,
  `prompt_long`, `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell`, `agent_git`).
- Commits / branches : messages conventionnels (`fix(...)`, `chore(...)`,
  `docs(...)`, `refactor(...)`) ; une branche par correctif.

## Dépendances clés

- `openai` — client OpenAI-compatibles pour interroger les cibles (seule
  dépendance runtime ; déclarée dans `pyproject.toml`).
- `statistics` — médianes du résumé (`report.median`).
- `pytest` — dépendance dev uniquement.

## Zones à éviter

- `legacy/` — anciennes versions à largeurs figées ; ne pas s'en servir pour les
  corrections de rendu.
- `__pycache__/`, `.pytest_cache/` — ignorés par git.
- `targets.json` — contient les tokens (secrets) ; ignoré par git, ne pas committer.