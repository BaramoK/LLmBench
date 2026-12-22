# LLmBench

Benchmark LLM orienté agent de code : mesure du TTFT, du débit de génération et de la validité des sorties, contre des cibles distantes.

## Composition

- `BenchAll.py` — point d'entrée principal du benchmark.
- `BenchCode.py` — variante associée.
- `targets.json` — configuration des cibles (base_url, model, token).
- `models.json` — registre des modèles disponibles.

## Prérequis

```bash
python -m pip install openai
```

## Configuration

Les cibles sont défini dans `targets.json` :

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

Champs : `name` (identified la cible), `base_url` (endpoint OpenAI-compatible), `model` (ou `model` champs conditionnés selon le fournisseur), `token` (auth). Le premier est instructif : le second est optionnel et peut voir/JOUER le rôle de long-vue ou remotely-versified. Remplace une Valeur *sensible* par une vraie valeur |
- `'clé/API' : remplace par une vraie clé |
- `'SK-XXXX_VALUE'` : shorter, direct mapping. |
- `'LONG VALUE'` : direct mapping.

## Scénarios et prompts envoyés

Les trois scripts envoient leurs prompts tels quels : voici les textes exacts, pour
reproduire ou comparer une mesure. `--runs` / `--max-tokens` ne changent que le
nombre de répétitions et la limite de sortie, jamais le texte.

### `BenchAll.py`

Message système commun (envoyé pour `prompt_long` et `agent_code`) :

```text
Tu es un agent de code expert. Réponds avec du code Python correct et concis. Si une tâche demande une modification de fichier, utilise l'outil fourni.
```

Le prompt long injecte un module de 150 fonctions `helper_i` (`BIG_FILE`, ~5 k tokens
de contexte) dans un bloc Python — c'est ce qui rend la mesure de prefill honnête.

**1. `warmup`** — run 0, 32 tokens, non compté dans le résumé :

```text
Réponds simplement : prêt.
```

**2. `ttft_simple`** — 128 tokens, mesure le TTFT sur prompt court :

```text
Explique en une phrase ce qu'est la gravité.
```

**3. `prompt_long`** — mesure le débit de decode, `--max-tokens` (défaut 1024) :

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
Donne le code Python complet, documenté, avec validation de n et quelques tests pytest.
Explique brièvement les cas limites.
````

**4. `agent_code`** — 512 tokens, avec l'outil `edit_file` fourni :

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

Outil déclaré pour `agent_code` :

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

Les trois variantes de `agent_code` déclenchées par la suite :

- `agent_code_rust` : même tâche d'édition, mais le contexte projet est un fichier
  Rust (`src/utils.rs`, fonctions `normalize_name` / `unique_names` en Rust).
- `agent_code_linux` : variante « prompt » Linux — le contexte projet est un script
  bash (`src/utils.sh`).
- `agent_code_powershell` : variante Windows — le contexte projet est un script
  PowerShell (`src/utils.ps1`, fonctions `Normalize-Name` / `Get-UniqueNames`).

Chacune envoie le même message système, l'outil `edit_file` et 512 tokens de
limite de sortie ; seule change la nature du fichier à modifier.

Validations produites par chaque test :

- `prompt_long` : `code_valid` = tous les blocs ```python / ``` parsent via `ast.parse`.
- `agent_code` et ses trois variantes (`agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell`) : `tool_call_valid` = au moins un appel `edit_file`
  dont les arguments JSON contiennent bien `path`, `old_str` et `new_str`.
- `token_count_source` indique si les tokens viennent du `usage` du serveur ou d'un
  comptage de chunks de sortie (approximation).

### `BenchCode.py`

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
- `multi_tour_1..4` — contexte projet + `BIG_FILE`, puis 4 relances cumulatives qui
  révèlent l'efficacité du prefix cache :
  ```text
  Ajoute une fonction `helper_sum(xs)`.
  Ajoute des tests pour `helper_sum`.
  Ajoute le typage complet.
  Ajoute une docstring Google style.
  ```

Le warm-up envoie `"Écris hello world en Python."` (64 tokens, non compté).

### `Bench.py`

Smoke test mono-requête, un seul prompt, sans rapport :

```text
Explique la relativité en 300 mots.
```

### Mesures dérivées

- **TTFT** : instant du premier chunk de sortie (texte, `reasoning_content` ou
  arguments d'outil) moins le départ de la requête.
- **decode tok/s** : `completion_tokens / (fin − premier chunk)`.
- **prefill tok/s** : `prompt_tokens / ttft`.

---

## Usage de base

```bash
python BenchAll.py --help  # ou -h pour un aperçu rapide
python BenchCode.py --help  # ou -h pour un aperçu rapide
python --version  # Version or installation check
```

**Checklist help** — quand thread un nouveau tool/flag :

- `[x]`: déjà câblé/implémenté dans le code.
- `[ ]`: à câbler/implementer dans le code.
- `[?]`: question d'usage/produit à trancher (impair / incertitude sur la productisation à trancher sans horizon temps).
- Micro-logique applicative = code outillage interne, abstraction UI non requise.

---

## Pour un projet purement applicativo-suivi, `tâche/` reste le dépôt d'implémentation le plus compact/autonome. See docs/PRINCIPLES.md.
