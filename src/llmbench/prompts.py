from __future__ import annotations

# Reprend l'idée de BenchCode.py (legacy) : un contexte de projet volumineux.
BIG_FILE = "\n\n".join(
    f"def helper_{i}(x):\n    '''Helper {i}.'''\n    return x * {i} + {i % 7}"
    for i in range(150)
)
SYSTEM = (
    "Tu es un agent de code expert. Réponds avec du code Python correct et concis. "
    "Si une tâche demande une modification de fichier, utilise l'outil fourni."
)
LARGE_PROMPT = (
    f"Voici un module Python existant :\n```python\n{BIG_FILE}\n```\n"
    "Analyse ce module, puis propose une fonction `summarize_helpers(n: int) -> dict` "
    "qui calcule pour les n premiers helpers leur somme, leur minimum et leur maximum. "
    "Donne le code Python complet, documenté, avec validation de n et quelques tests pytest. "
    "Explique brièvement les cas limites."
)
CODE_CONTEXT = """# src/utils.py

def normalize_name(name: str) -> str:
    return name.strip().lower()


def unique_names(names: list[str]) -> list[str]:
    # TODO: preserve the first occurrence and normalized spelling
    return names
"""
CODE_TASK = (
    "Dans le contexte fourni, modifie src/utils.py : implémente unique_names pour "
    "supprimer les doublons en ignorant majuscules et espaces, tout en conservant "
    "la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec "
    "path, old_str et new_str."
)
CODE_CONTEXT_RUST = """// src/utils.rs

fn normalize_name(name: &str) -> String {
    name.trim().to_lowercase()
}

fn unique_names(names: Vec<String>) -> Vec<String> {
    // TODO: preserve the first occurrence and normalized spelling
    names
}
"""
CODE_TASK_RUST = (
    "Dans le contexte fourni, modifie src/utils.rs : implémente unique_names pour "
    "supprimer les doublons en ignorant majuscules et espaces, tout en conservant "
    "la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec "
    "path, old_str et new_str."
)
CODE_CONTEXT_LINUX = """#!/usr/bin/env bash
# src/utils.sh

normalize_name() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

unique_names() {
    # TODO: preserve the first occurrence and normalized spelling
    printf '%s\n' "$@"
}
"""
CODE_TASK_LINUX = (
    "Dans le contexte fourni, modifie src/utils.sh : implémente unique_names pour "
    "supprimer les doublons en ignorant majuscules et espaces, tout en conservant "
    "la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec "
    "path, old_str et new_str."
)
CODE_CONTEXT_PS = """# src/utils.ps1

function Normalize-Name {
    param([string]$Name)
    $Name.Trim().ToLowerInvariant()
}

function Get-UniqueNames {
    param([string[]]$Names)
    # TODO: preserve the first occurrence and normalized spelling
    return $Names
}
"""
CODE_TASK_PS = (
    "Dans le contexte fourni, modifie src/utils.ps1 : implémente Get-UniqueNames pour "
    "supprimer les doublons en ignorant majuscules et espaces, tout en conservant "
    "la première forme d'origine et l'ordre. Utilise obligatoirement edit_file avec "
    "path, old_str et new_str."
)

EDIT_FILE_TOOL = [{
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "Remplace une portion exacte d'un fichier du projet.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_str": {"type": "string"},
                "new_str": {"type": "string"},
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
}]

GIT_TOOL = [{
    "type": "function",
    "function": {
        "name": "run_git",
        "description": "Exécute une commande git dans un dépôt.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "cwd": {"type": "string"},
            },
            "required": ["command"],
        },
    },
}]

GIT_CONTEXT = """# dépôt git existant

État courant:
- une modification non commitée dans src/utils.py (ajout d'une fonction)
- rien d'autre en attente
"""
GIT_TASK = (
    "Dans le contexte fourni, committe la modification de src/utils.py avec un "
    "message conventionnel 'feat: ajouter la fonction'. Utilise obligatoirement "
    "l'outil run_git avec une commande git valide."
)