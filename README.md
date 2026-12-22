# LLmBench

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
- `targets _examle.json` — exemple de configuration (note : espace dans le nom).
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

## Scénarios et prompts envoyés

Le banc envoie ses prompts tels quels : voici les textes exacts, pour reproduire
ou comparer une mesure. `--runs` / `--max-tokens` / `--agent-max-tokens` ne
changent que le nombre de répétitions et les limites de sortie, jamais le texte.
Tous les tests tournent en streaming avec `temperature=0` ; une cible en erreur
n'arrête pas les autres.

Message système commun (envoyé pour `prompt_long` et les tests `agent_code`) :

```text
Tu es un agent de code expert. Réponds avec du code Python correct et concis. Si une tâche demande une modification de fichier, utilise l'outil fourni.
```

Le prompt long injecte un module de 150 fonctions `helper_i` (`BIG_FILE`, ~5 k
tokens de contexte) dans un bloc Python — c'est ce qui rend la mesure de prefill
honnête.

### 1. `warmup` — run 0, 32 tokens, non compté dans le résumé

```text
Réponds simplement : prêt.
```

### 2. `ttft_simple` — 128 tokens, mesure le TTFT sur prompt court

```text
Explique en une phrase ce qu'est la gravité.
```

### 3. `prompt_long` — mesure le débit de décodage, limite `--max-tokens` (défaut 1024)

- system : le message système ci-dessus
- user :

````text
Voici un module Python existant :
```python
def helper_0(x):
    '''Helper 0.'''
    return x * 0 + 0
… 149 fonctions de plus, générées par BIG_FILE
```
Analyse ce module, puis propose une fonction `summarize_helpers(n: int) -> dict`
qui calcule pour les n premiers helpers leur somme, leur minimum et leur maximum.
Donne le code Python complet, documenté, avec validation de n et quelques tests
pytest. Explique brièvement les cas limites.
````

### 4. `agent_code_python` — limite `--agent-max-tokens` (défaut 2048), avec l'outil `edit_file` fourni

- system : le message système ci-dessus
- user :

````text
Contexte du projet:
# src/utils.py

def normalize_name(name: str) -> str:
    return name.strip().lower()


def unique_names(names: list[str]) -> list[str]:
    # TODO: preserve the first occurrence and normalized spelling
    return names


Dans le contexte fourni, modifie src/utils.py : implémente unique_names pour
supprimer les doublons en ignorant majuscules et espaces, tout en conservant
la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec
path, old_str et new_str.
````

Outil déclaré pour les tests `agent_code*` :

```json
{
  "type": "function",
  "function": {
    "name": "edit_file",
    "description": "Remplace une portion exacte d'un fichier du projet.",
    "parameters": {
      "type": "object",
      "properties": {
        "path": {"type": "string"},
        "old_str": {"type": "string"},
        "new_str": {"type": "string"}
      },
      "required": ["path", "old_str", "new_str"]
    }
  }
}
```

Les trois autres variantes, chacune avec le même message système, le même outil
`edit_file` et la même limite de sortie (`--agent-max-tokens`, défaut 2048) ;
seule change la nature du fichier à modifier :

- `agent_code_rust` : le contexte projet est un fichier Rust (`src/utils.rs`,
  fonctions `normalize_name` / `unique_names` en Rust).
- `agent_code_linux` : le contexte projet est un script bash (`src/utils.sh`).
- `agent_code_powershell` : le contexte projet est un script PowerShell
  (`src/utils.ps1`, fonctions `Normalize-Name` / `Get-UniqueNames`).

Validations produites par chaque test :

- `prompt_long` : `code_valid` = chaque bloc délimité par ``` est parsé via
  `ast.parse` (la ligne de langue `python`/`py` est retirée avant analyse) ; un
  seul bloc mal formé invalide le test.
- `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell` : `tool_call_valid` = au moins un appel `edit_file`
  dont les arguments JSON contiennent bien `path`, `old_str` et `new_str`.
- `finish_reason` est capturé pour chaque run : une run terminée sur `length`
  est tronquée et marquée `†` dans le résumé (voir ci-dessous).
- `token_count_source` indique si les tokens viennent du `usage` du serveur
  (`"usage serveur"`) ou d'un comptage de chunks de sortie
  (`"approximation: chunks de sortie"`).

### Résumé

`print_report` groupe les runs par (cible, test) et affiche la médiane de TTFT,
de débit et de tokens ; la colonne « Validation » donne le ratio de runs valides,
un `†` signalant qu'au moins un run du groupe a été tronqué
(`finish_reason: length`). Les colonnes sont alignées avec des largeurs
dynamiques ; un groupe sans run valide affiche `ERREUR`.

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
```

Options :

| Option | Défaut | Effet |
| --- | --- | --- |
| `--targets` | `targets.json` (à côté du script) | Fichier de configuration des cibles |
| `--runs` | `1` | Répétitions par test ; le résumé prend la médiane |
| `--max-tokens` | `1024` | Limite de sortie du prompt long |
| `--agent-max-tokens` | `2048` | Limite de sortie des tests `agent_code_*` |
| `--api-key` | clé de chaque cible | Remplace la clé pour toutes les cibles |
| `--output` | — | Écrit les résultats détaillés au format JSON |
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
