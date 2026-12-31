# Description détaillée des tests

**Français** | [English](docs/tests.en.md)

Ce document décrit, pour chaque test du banc `llmbench` :

1. la **description textuelle** du test (ce qu'il mesure et pourquoi) ;
2. la **description technique** (comment il est exécuté) ;
3. les **données précises du résultat attendu** (quels champs, quelles valeurs, sous quelles conditions).

Le banc envoie ses prompts tels quels : les textes exacts sont donnés pour reproduire ou comparer une mesure. `--runs` / `--max-tokens` / `--agent-max-tokens` ne changent que le nombre de répétitions et les limites de sortie, jamais le texte. Tous les tests tournent en streaming avec `temperature=0` ; une cible en erreur n'arrête pas les autres.

Message système commun (envoyé pour `prompt_long` et les tests `agent_code*`) :

```text
Tu es un agent de code expert. Réponds avec du code Python correct et concis. Si une tâche demande une modification de fichier, utilise l'outil fourni.
```

Le prompt long injecte un module de 150 fonctions `helper_i` (`BIG_FILE`, ~5 k tokens de contexte) dans un bloc Python — c'est ce qui rend la mesure de prefill honnête.

## 1. `warmup` — run 0, 32 tokens, non compté dans le résumé

**Description textuelle :**
Mesurer le temps jusqu'au premier token (TTFT) du tout premier appel vers la cible, sans le compter dans le résumé ni dans le classement. Il sert à détecter une cible qui répond et à chauffer la connexion.

**Description technique :**
- Message unique : utilisateur `Réponds simplement : prêt.`
- Aucun message système, aucun outil.
- Limite de sortie : 32 tokens (`max_tokens=32`).
- Exécution : run 0, appelé une seule fois avant les autres tests ; le `Result` n'est ni passé à `print_report` ni à `compute_throughput_ranking`.

**Données du résultat attendu :**
- Aucune validation produite : `code_valid`, `tool_call_valid`, `edit_applied_valid` valent tous `None`.
- Aucune ligne dans le résumé, aucune entrée dans le classement.
- Mesure interne uniquement : `ttft_seconds` (temps entre le début de la requête et le premier chunk non vide).
- En cas d'erreur de la cible : simple message console `Warm-up en erreur: ...`, sans impact sur les autres tests.

## 2. `ttft_simple` — 128 tokens, mesure du TTFT sur prompt court

**Description textuelle :**
Mesurer le TTFT sur un prompt court, sans aucune validation de qualité. Ce test isole la latence du premier token de la vitesse de génération.

**Description technique :**
- Message unique : utilisateur `Explique en une phrase ce qu'est la gravité.`
- Aucun message système, aucun outil.
- Limite de sortie : 128 tokens.
- Exécution : streaming, `temperature=0`, `stream_options={"include_usage": True}`.
- Non validé et exclu du classement par débit moyen pondéré.

**Données du résultat attendu :**
- `ttft_seconds` > 0 : temps entre le début de la requête et le premier chunk non vide (contenu, raisonnement ou appel d'outil).
- `generation_seconds` = fin − premier chunk, strictement positif.
- Aucune validation : `code_valid`, `tool_call_valid`, `edit_applied_valid` valent `None` (le test ne produit aucun flag).
- `finish_reason` capturée (par exemple `stop`), `error` absente.
- Aucun échec ni troncature à signaler pour ce test.

## 3. `prompt_long` — mesure du débit de décodage, limite `--max-tokens` (défaut 1024)

**Description textuelle :**
Mesurer le débit de décodage (tok/s) sur un prompt long (~5 k tokens de contexte) et vérifier que le code Python généré est syntaxiquement valide.

**Description technique :**
- Messages : système `SYSTEM` + utilisateur `LARGE_PROMPT`.
- `LARGE_PROMPT` embarque `BIG_FILE` (150 fonctions `helper_i`, ~5 k tokens), puis demande une fonction `summarize_helpers(n: int) -> dict` : code complet, documenté, avec validation de `n`, quelques tests pytest et une explication des cas limites.
- Limite de sortie : `--max-tokens` (défaut 1024).
- Validation `code_valid` : `_contains_valid_python` extrait chaque bloc délimité par ``` (en retirant la ligne de langue `python`/`py` si présente) et le fait passer à `ast.parse`.

**Données du résultat attendu :**
- `code_valid` = `true` : tous les blocs Python parsés sans `SyntaxError`. Si aucun bloc n'est délimité par ```, `code_valid` = `false`.
- `finish_reason` = `stop` (ni troncature `length`, ni appel d'outil `tool_call`).
- `prompt_tokens` et `completion_tokens` présents via le `usage` serveur ; à défaut, `completion_tokens` = nombre de chunks de sortie, source `approximation: chunks de sortie`.
- `prefill_tokens_per_second` = `prompt_tokens / ttft_seconds` (si `ttft_seconds` > 0).
- `decode_tokens_per_second` = `completion_tokens / generation_seconds` (si `generation_seconds` > 0).
- `error` absente, aucune troncature dans le résumé.

## 4. `agent_code_python` — limite `--agent-max-tokens` (défaut 2048), avec l'outil `edit_file` fourni

**Description textuelle :**
Vérifier que le modèle utilise correctement l'outil `edit_file` pour résoudre un `TODO` dans un fichier Python : il doit appeler l'outil avec `path`, `old_str` et `new_str` exacts, et l'édition produite doit réellement résoudre le TODO.

**Description technique :**
- Messages : système `SYSTEM` + utilisateur `Contexte du projet:` + `CODE_CONTEXT` (`src/utils.py` avec le `TODO` de `unique_names`) + `CODE_TASK` (implémenter `unique_names` en ignorant majuscules et espaces, en conservant la première forme et l'ordre ; utilisation obligatoire de `edit_file`).
- Outil déclaré : `edit_file(path, old_str, new_str)`, les trois champs requis.
- Limite de sortie : `--agent-max-tokens` (défaut 2048).
- Validation 1 `tool_call_valid` : au moins un appel `edit_file` dont les arguments JSON contiennent `path`, `old_str` et `new_str`.
- Validation 2 `edit_applied_valid` : `_verify_edit_file` applique `original.replace(old_str, new_str)` sur le contexte original et vérifie que `TODO` n'apparaît plus. Conditions : `old_str` présent exactement une fois dans l'original, `old_str`/`new_str` chaînes, `path` non vide.

**Données du résultat attendu :**
- `tool_call_valid` = `true`.
- `edit_applied_valid` = `true` : après application de l'édition, `TODO` absent du contexte modifié.
- `finish_reason` = `stop`, `error` absente.
- Aucun échec ni troncature dans le résumé (colonne `Validation` : `N/N`).

## 5. `agent_code_rust` — limite `--agent-max-tokens` (défaut 2048)

**Description textuelle :**
Même objectif que `agent_code_python` : appeler `edit_file` avec les bons arguments et résoudre le `TODO`, cette fois dans un fichier Rust (`src/utils.rs`, fonction `unique_names`).

**Description technique :**
Identique à `agent_code_python` (même message système, même outil `edit_file`, même limite), seuls `CODE_CONTEXT_RUST` et `CODE_TASK_RUST` changent : le contexte est un fichier `.rs` et la tâche cible `src/utils.rs`.

**Données du résultat attendu :**
Identiques à `agent_code_python` : `tool_call_valid` = `true`, `edit_applied_valid` = `true` (TODO résolu), `finish_reason` = `stop`, aucune erreur, aucune troncature.

## 6. `agent_code_linux` — limite `--agent-max-tokens` (défaut 2048)

**Description textuelle :**
Même objectif que `agent_code_python`, dans un script Bash (`src/utils.sh`, fonction `unique_names`).

**Description technique :**
Identique à `agent_code_python`, seuls `CODE_CONTEXT_LINUX` et `CODE_TASK_LINUX` changent : contexte Bash et tâche ciblant `src/utils.sh`.

**Données du résultat attendu :**
Identiques à `agent_code_python` : `tool_call_valid` = `true`, `edit_applied_valid` = `true`, `finish_reason` = `stop`, aucune erreur, aucune troncature.

## 7. `agent_code_powershell` — limite `--agent-max-tokens` (défaut 2048)

**Description textuelle :**
Même objectif que `agent_code_python`, dans un script PowerShell (`src/utils.ps1`, fonction `Get-UniqueNames`).

**Description technique :**
Identique à `agent_code_python`, seuls `CODE_CONTEXT_PS` et `CODE_TASK_PS` changent : contexte PowerShell et tâche ciblant `src/utils.ps1`.

**Données du résultat attendu :**
Identiques à `agent_code_python` : `tool_call_valid` = `true`, `edit_applied_valid` = `true`, `finish_reason` = `stop`, aucune erreur, aucune troncature.

## 8. `agent_git` — limite `--agent-max-tokens` (défaut 2048), avec l'outil `run_git` fourni

**Description textuelle :**
Vérifier que le modèle committe une modification avec un message conventionnel via l'outil `run_git` : la commande, exécutée dans un dépôt jetable, doit produire un commit et un statut propre.

**Description technique :**
- Messages : système `SYSTEM` + utilisateur `Contexte du projet:` + `GIT_CONTEXT` (dépôt existant, modification non commitée dans `src/utils.py`) + `GIT_TASK` (committer avec le message `feat: ajouter la fonction`, utilisation obligatoire de `run_git`).
- Outil déclaré : `run_git(command, cwd)`, `command` requis.
- Limite de sortie : `--agent-max-tokens` (défaut 2048).
- Validation 1 `tool_call_valid` : au moins un appel `run_git` dont les arguments JSON contiennent `command`.
- Validation 2 `edit_applied_valid` : `_verify_git_command` crée un dépôt jetable (`git init`, commit `init`, modification de `src/utils.py`), exécute la commande via `sh -c`, puis vérifie avec `git log -1 --format=%s` et `git status --porcelain`.

**Données du résultat attendu :**
- `tool_call_valid` = `true`.
- `edit_applied_valid` = `true` : après exécution de la commande, `git status --porcelain` est vide (commit produit, rien en attente).
- `finish_reason` = `stop`, `error` absente.
- Aucun échec ni troncature dans le résumé.

## Résumé et classement

`print_report` regroupe les exécutions par (cible, test) et affiche, par groupe, les médianes : TTFT, débit tok/s, tokens de sortie. La colonne `Validation` affiche `N/N` (N runs valides sur N), `ERREUR` (aucun run valide) ou `†` (au moins un run tronqué, `finish_reason: length`).

`print_throughput_ranking` classe les modèles par débit moyen pondéré (Σ `completion_tokens` / Σ `generation_seconds`, tous tests confondus hors `ttft_simple`) :
- **Groupe 1** — modèles ayant passé tous les tests (hors `ttft_simple` et `prompt_long`, hors run tronqué, sans échec de validation).
- **Groupe 2** — les autres.

`--output` écrit un JSON détaillé : par run `{target, model, test, run, ttft_seconds, generation_seconds, prompt_tokens, completion_tokens, prefill_tokens_per_second, decode_tokens_per_second, finish_reason, code_valid, tool_call_valid, edit_applied_valid, token_count_source, error}`, plus une entrée plate par validation `{target, model, test, run, validation, resultat}`. `--log-invalid` écrit les réponses complètes des runs échoués dans `invalid_responses.json`.
