# LLmBench

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Stars](https://img.shields.io/github/stars/BaramoK/LLmBench?style=social)

**Français** | [English](README.en.md)

Banc d'essai LLM orienté agent de code : mesure du TTFT, du débit de décodage et
de la validité des sorties (code Python, appel d'outil `edit_file`) contre des
cibles distantes OpenAI-compatibles, puis résumé en médianes.

## Composition

- `BenchAll.py` — banc d'essai actif : scénarios, validations et résumé en
  médianes.
- `archives/Bench.py`, `archives/BenchCode.py` — anciennes versions (mono-test,
  largeurs figées), conservées pour référence ; ne pas s'en servir pour les
  corrections de rendu.
- `targets.json` — configuration des cibles (base_url, model, token) ; ignoré par
  git car il contient les clés API.
- `sync_targets.py` — synchronise un fichier de cibles depuis une base URL :
  `python3 sync_targets.py --url <base_url> --targets <fichier>` ; la liste des
  modèles renvoyée par `GET {base_url}/models` fait foi.
- `.agent-notes/repo-map.md` — carte du dépôt : arborescence, conventions,
  points d'entrée.

## Prérequis

Python 3.10+ et une seule dépendance runtime :

```bash
python -m pip install openai
python3 BenchAll.py --help  # options CLI
```

## Configuration

Les cibles sont définies dans `targets.json` (copier `targets _examle.json`) :

```json
[
  {
    "name": "glm-5.3-flash",
    "base_url": "https://api.mammouth.ai/v1",
    "model": "glm-5.3-flash",
    "token": "..."
  }
]
```

Champs :

- `base_url` — endpoint OpenAI-compatible (obligatoire).
- `model` — identifiant du modèle chez la cible (obligatoire).
- `name` — label de la cible dans les rapports ; défaut : la valeur de `model`.
- `token` — clé d'API par cible (alias legacy : `api_key`). Absente, la clé vaut
  `x` — utile pour une cible locale sans authentification.

## Scénarios de test

Le banc exécute un warm-up puis sept tests. Pour le détail complet (prompts exacts
envoyés, outil `edit_file`, validations et résumé) : voir [TESTS.md](TESTS.md).

| Test | Objectif | Mesure |
| --- | --- | --- |
| `warmup` | run 0, non compté dans le résumé | — |
| `ttft_simple` | prompt court | TTFT |
| `prompt_long` | prompt long (~5 k tokens de contexte) | débit de décodage |
| `agent_code_python` | modification de fichier via l'outil `edit_file` | validité du tool call |
| `agent_code_rust` | idem, fichier Rust | validité du tool call |
| `agent_code_linux` | idem, script bash | validité du tool call |
| `agent_code_powershell` | idem, script PowerShell | validité du tool call |
| `agent_git` | opération git via l'outil `run_git` | validité du tool call + commande git effective |

Tous les tests tournent en streaming avec `temperature=0` ; une cible en erreur
n'arrête pas les autres.

## Mesures dérivées

- **TTFT** : instant du premier chunk de sortie (texte, `reasoning_content` ou
  arguments d'outil) moins le départ de la requête.
- **decode tok/s** : `completion_tokens / (fin − premier chunk)`.
- **prefill tok/s** : `prompt_tokens / ttft`.

## Usage

```bash
python3 BenchAll.py                          # cibles de targets.json par défaut
python3 BenchAll.py --dry-run                # valide la config sans appel modèle
python3 BenchAll.py --runs 3 --output results.json
python3 BenchAll.py --targets targets_Remote_API.json    # choisir un autre fichier de cibles
python3 BenchAll.py --targets targets_Local_API.json
```

Options :

| Option | Défaut | Effet |
| --- | --- | --- |
| `--targets` | `targets.json` (à côté du script) | Fichier de configuration des cibles ; permet de choisir entre `targets_Local_API.json` et `targets_Remote_API.json` : `--targets targets_Remote_API.json` |
| `--runs` | `1` | Répétitions par test ; le résumé prend la médiane |
| `--max-tokens` | `1024` | Limite de sortie du prompt long |
| `--agent-max-tokens` | `2048` | Limite de sortie des tests `agent_code_*` |
| `--api-key` | clé de chaque cible | Remplace la clé pour toutes les cibles |
| `--output` | — | Écrit les résultats détaillés au format JSON : `results` (dataclass `Result` par run), `validations` (une entrée par validation : test, validation, resultat) et `classement` |
| `--dry-run` | — | Valide et affiche les cibles, sans contacter les modèles |

Sortie : une ligne par run pendant l'exécution, puis le résumé en médianes ;
`--output` ajoute le détail complet (dataclass `Result` : cible, modèle, test,
run, tokens, débits, validations, `finish_reason`, erreur). Codes de sortie :
`0` succès ;
`2` erreur de configuration, d'arguments ou d'écriture.

## Versions archivées

Deux scripts anciens sont conservés dans `archives/` — non maintenus, utiles
seulement pour comparer d'anciennes mesures.

### `archives/BenchCode.py`

Quatre tâches mono-tour (`TASKS`), chacune envoyée avec le même message système —
`"Tu es un agent de code expert. Tu réponds avec du code correct et concis. Mets le
code dans des blocs ```python. N'ajoute pas d'explications inutiles."` :

````text
gen_courte : Écris une fonction Python `is_palindrome(s: str) -> bool` avec tests pytest.

gen_longue : Écris un module Python complet implémentant un LRU cache thread-safe
             avec TTL, statistiques de hit/miss, docstrings et tests pytest.

refactor   : Voici un fichier :
             ```python
             def helper_0(x): ...
             ```
             Refactore-le en une seule fonction paramétrée `helper(x, i)`
             et donne le fichier complet résultant.

debug      : Ce code plante, corrige-le et explique en une phrase :
             ```python
             def avg(xs):
                 return sum(xs) / len(xs)
             print(avg([]))
             ```
````

Les deux autres scénarios :

- `tool_call` (même message système) :
  ```text
  Dans le fichier src/utils.py, remplace `return x + 1` par `return x + 2`
  en utilisant l'outil edit_file.
  ```
- `multi_tour_1..4` — contexte projet + `BIG_FILE`, puis 4 relances cumulatives
  qui révèlent l'efficacité du prefix cache :
  ```text
  Ajoute une fonction `helper_sum(xs)`.
  Ajoute des tests pour `helper_sum`.
  Ajoute le typage complet.
  Ajoute une docstring Google style.
  ```

Le warm-up envoie `"Écris hello world en Python."` (64 tokens, non compté).

### `archives/Bench.py`

Smoke test mono-requête, un seul prompt, sans rapport :

```text
Explique la relativité en 300 mots.
```
