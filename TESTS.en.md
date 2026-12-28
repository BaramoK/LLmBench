# Detailed description of the tests

[Français](TESTS.md) | **English**

This document details the scenarios, the exact prompts sent, the validations
and the summary produced by `BenchAll.py`. The README links here for anything
concerning test content.

## Scenarios and prompts sent

The benchmark sends its prompts as-is: here are the exact texts, to reproduce
or compare a measurement. `--runs` / `--max-tokens` / `--agent-max-tokens` only
change the number of repetitions and the output limits, never the text.
All tests run with streaming and `temperature=0`; a target in error does not
stop the others.

Common system message (sent for `prompt_long` and the `agent_code` tests):

```text
Tu es un agent de code expert. Réponds avec du code Python correct et concis. Si une tâche demande une modification de fichier, utilise l'outil fourni.
```

The long prompt injects a module of 150 `helper_i` functions (`BIG_FILE`, ~5 k
tokens of context) in a Python block — that is what makes the prefill
measurement honest.

### 1. `warmup` — run 0, 32 tokens, not counted in the summary

```text
Réponds simplement : prêt.
```

### 2. `ttft_simple` — 128 tokens, measures TTFT on a short prompt

```text
Explique en une phrase ce qu'est la gravité.
```

### 3. `prompt_long` — measures decode throughput, limit `--max-tokens` (default 1024)

- system : the system message above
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

### 4. `agent_code_python` — limit `--agent-max-tokens` (default 2048), with the `edit_file` tool provided

- system : the system message above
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

Tool declared for the `agent_code*` tests:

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
The three other variants share the same system message, the same `edit_file`
tool and the same output limit (`--agent-max-tokens`, default 2048); only the
nature of the file to modify changes.

### 5. `agent_code_rust` — limit `--agent-max-tokens` (default 2048)

- system : the common system message above
- user :

````text
Contexte du projet:
// src/utils.rs

fn normalize_name(name: &str) -> String {
    name.trim().to_lowercase()
}

fn unique_names(names: Vec<String>) -> Vec<String> {
    # TODO: preserve the first occurrence and normalized spelling
    names
}


Dans le contexte fourni, modifie src/utils.rs : implémente unique_names pour
supprimer les doublons en ignorant majuscules et espaces, tout en conservant
la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec
path, old_str et new_str.
````

Validation: `tool_call_valid` (same definition as `agent_code_python`).

### 6. `agent_code_linux` — limit `--agent-max-tokens` (default 2048)

- system : the common system message above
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

Validation: `tool_call_valid` (same definition as `agent_code_python`).

### 7. `agent_code_powershell` — limit `--agent-max-tokens` (default 2048)

- system : the common system message above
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

Validation: `tool_call_valid` (same definition as `agent_code_python`).

### 8. `agent_git` — limit `--agent-max-tokens` (default 2048), with the `run_git` tool provided

- system : the common system message above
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

Tool declared for `agent_git`:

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

Validation: `tool_call_valid` = at least one `run_git` call whose JSON
arguments contain `command`.

Validations produced by each test:

- `prompt_long`: `code_valid` = every block delimited by ``` is parsed via
  `ast.parse` (the language line `python`/`py` is removed before analysis); a
  single malformed block invalidates the test.
- `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell`: `tool_call_valid` = at least one `edit_file` call
  whose JSON arguments contain `path`, `old_str` and `new_str`.
- `agent_code_python`, `agent_code_rust`, `agent_code_linux`,
  `agent_code_powershell`: `edit_applied_valid` = the produced edit, applied to
  the original context of the test, makes the `TODO` disappear. Measures real
  capability, not mere format compliance.
- `agent_git`: `tool_call_valid` = at least one `run_git` call whose JSON
  arguments contain `command`.
- `agent_git`: `git_command_valid` = the produced command, executed in a
  throwaway repo, yields a commit and a clean work tree (checked with read-only
  `git status`). Measures real capability, not mere format compliance.
- `finish_reason` is captured for every run: a run ending on `length` is
  truncated and marked `†` in the summary (see below).
- `token_count_source` indicates whether the tokens come from the server
  `usage` (`"usage serveur"`) or from a count of output chunks
  (`"approximation: chunks de sortie"`).
- `--output` adds a `validations` section: one flat entry per validation
  produced by each run (`{target, model, test, run, validation, resultat}`),
  where `resultat` is `true`/`false`/`null`, or the error message if the run
  failed. This lets you recover the per-validation detail (test + result)
  without recomputing the summary ratio.

### Summary

`print_report` groups runs by (target, test) and prints the median of TTFT,
throughput and tokens; the "Validation" column gives the ratio of valid runs,
a `†` signaling that at least one run of the group was truncated
(`finish_reason: length`). Columns are aligned with dynamic widths; a group
without a valid run prints `ERREUR`.

After the summary, `print_throughput_ranking` prints a ranking of models by
**weighted average throughput** (`Σ completion_tokens / Σ generation_seconds`,
all tests and all runs combined), ignoring `ttft_simple`. A model that failed at
least one `agent_code` validation (invalid tool call, network error or missing
validation) is excluded from the ranking.
        "new_str": {"type": "string"}
      },
      "required": ["path", "old_str", "new_str"]
    }
  }
}
```

The three other variants share the same system message, the same `edit_file`
tool and the same output limit (`--agent-max-tokens`, default 2048); only the
nature of the file to modify changes.