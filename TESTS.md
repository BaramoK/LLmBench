# Description détaillée des tests

**Français** | [English](TESTS.en.md)

Ce document détaille les scénarios, les prompts exacts envoyés, les validations
et le résumé produit par `BenchAll.py`. Le README renvoie ici pour tout ce qui
concerne le contenu des tests.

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

Les trois autres variantes partagent le même message système, le même outil
`edit_file` et la même limite de sortie (`--agent-max-tokens`, défaut 2048) ;
seule change la nature du fichier à modifier.

### 5. `agent_code_rust` — limite `--agent-max-tokens` (défaut 2048)

- system : le message système commun ci-dessus
- user :

````text
Contexte du projet:
// src/utils.rs

fn normalize_name(name: &str) -> String {
    name.trim().to_lowercase()
}

fn unique_names(names: Vec<String>) -> Vec<String> {
    // TODO: preserve the first occurrence and normalized spelling
    names
}


Dans le contexte fourni, modifie src/utils.rs : implémente unique_names pour
supprimer les doublons en ignorant majuscules et espaces, tout en conservant
la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec
path, old_str et new_str.
````

Validation : `tool_call_valid` (même définition que `agent_code_python`).

### 6. `agent_code_linux` — limite `--agent-max-tokens` (défaut 2048)

- system : le message système commun ci-dessus
- user :

````text
Contexte du projet:
#!/usr/bin/env bash
# src/utils.sh

normalize_name() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

unique_names() {
    # TODO: preserve the first occurrence and normalized spelling
    printf '%s\n' "$@"
}


Dans le contexte fourni, modifie src/utils.sh : implémente unique_names pour
supprimer les doublons en ignorant majuscules et espaces, tout en conservant
la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec
path, old_str et new_str.
````

Validation : `tool_call_valid` (même définition que `agent_code_python`).

### 7. `agent_code_powershell` — limite `--agent-max-tokens` (défaut 2048)

- system : le message système commun ci-dessus
- user :

````text
Contexte du projet:
# src/utils.ps1

function Normalize-Name {
    param([string]$Name)
    $Name.Trim().ToLowerInvariant()
}

function Get-UniqueNames {
    param([string[]]$Names)
    # TODO: preserve the first occurrence and normalized spelling
    return $Names
}


Dans le contexte fourni, modifie src/utils.ps1 : implémente Get-UniqueNames pour
supprimer les doublons en ignorant majuscules et espaces, tout en conservant
la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec
path, old_str et new_str.
````

Validation : `tool_call_valid` (même définition que `agent_code_python`).

### 8. `agent_git` — limite `--agent-max-tokens` (défaut 2048), avec l'outil `run_git` fourni

- system : le message système commun ci-dessus
- user :

````text
Contexte du projet:
# dépôt git existant

État courant:
- une modification non commitée dans src/utils.py (ajout d'une fonction)
- rien d'autre en attente

Dans le contexte fourni, committe la modification de src/utils.py avec un
message conventionnel 'feat: ajouter la fonction'. Utilise obligatoirement
l'outil run_git avec une commande git valide.
````

Outil déclaré pour `agent_git` :

```json
{
  "type": "function",
  "function": {
    "name": "run_git",
    "description": "Exécute une commande git dans un dépôt.",
    "parameters": {
      "type": "object",
      "properties": {
        "command": {"type": "string"},
        "cwd": {"type": "string"}
      },
      "required": ["command"]
    }
  }
}
```

Validation : `tool_call_valid` = au moins un appel `run_git` dont les arguments
JSON contiennent `command`.

Validations produites par chaque test :

- `prompt_long` : `code_valid` = chaque bloc délimité par ``` est parsé via
  `ast.parse` (la ligne de langue `python`/`py` est retirée avant analyse) ; un
  seul bloc mal formé invalide le test.
- `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell` : `tool_call_valid` = au moins un appel `edit_file`
  dont les arguments JSON contiennent bien `path`, `old_str` et `new_str`.
- `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell` : `edit_applied_valid` = l'édition produite, appliquée
  sur le contexte original du test, fait disparaître le `TODO`. Mesure la
  capacité réelle, pas la seule conformité au format de l'appel.
- `agent_git` : `tool_call_valid` = au moins un appel `run_git` dont les
  arguments JSON contiennent `command`.
- `agent_git` : `git_command_valid` = la commande produite, exécutée dans un
  dépôt jetable, donne un commit et un arbre de travail propre (vérifié par
  `git status` en lecture seule). Mesure la capacité réelle, pas la seule
  conformité au format.
- `finish_reason` est capturé pour chaque run : une run terminée sur `length`
  est tronquée et marquée `†` dans le résumé (voir ci-dessous).
- `token_count_source` indique si les tokens viennent du `usage` du serveur
  (`"usage serveur"`) ou d'un comptage de chunks de sortie
  (`"approximation: chunks de sortie"`).
- `--output` ajoute une section `validations` : une entrée plate par validation
  produite par chaque run (`{target, model, test, run, validation, resultat}`),
  où `resultat` est `true`/`false`/`null`, ou le message d'erreur si le run a
  échoué. Cela permet de retrouver le détail de chaque validation (test +
  résultat) sans recalculer le ratio du résumé.

### Résumé

`print_report` groupe les runs par (cible, test) et affiche la médiane de TTFT,
de débit et de tokens ; la colonne « Validation » donne le ratio de runs valides,
un `†` signalant qu'au moins un run du groupe a été tronqué
(`finish_reason: length`). Les colonnes sont alignées avec des largeurs
dynamiques ; un groupe sans run valide affiche `ERREUR`.

Après le résumé, `print_throughput_ranking` affiche un classement des modèles par
**débit moyen pondéré** (`Σ completion_tokens / Σ generation_seconds`, tous tests et tous
runs confondus), en ignorant `ttft_simple`. Un modèle ayant raté au moins une
validation `agent_code` (tool call invalide, erreur réseau ou validation absente)
est exclu du classement.