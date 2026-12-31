#!/usr/bin/env python3
"""Benchmark TTFT, generation throughput, and a code-agent tool call.

Each target may set its own API credential with ``token`` (or the legacy
``api_key`` alias), for example:
``{"base_url": "https://host/v1", "model": "model-id", "token": "..."}``.

Install the runtime dependency with: python -m pip install openai
Run with: python BenchAll.py --targets targets.json
"""
from __future__ import annotations

import argparse
import ast
import asyncio
import json
import re
import statistics
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Reprend l'idée de BenchCode.py : un contexte de projet volumineux.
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

@dataclass
class Result:
    target: str
    model: str
    test: str
    run: int
    ttft_seconds: float | None = None
    generation_seconds: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    prefill_tokens_per_second: float | None = None
    decode_tokens_per_second: float | None = None
    token_count_source: str | None = None
    finish_reason: str | None = None
    code_valid: bool | None = None
    tool_call_valid: bool | None = None
    edit_applied_valid: bool | None = None
    error: str | None = None


def load_targets(path: Path) -> list[dict[str, str]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Impossible de lire {path}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise ValueError("Le fichier targets doit contenir une liste JSON non vide.")
    targets = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"Cible #{index + 1}: une entrée doit être un objet JSON.")
        base_url, model = item.get("base_url"), item.get("model")
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError(f"Cible #{index + 1}: champ base_url absent ou vide.")
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f"Cible #{index + 1}: champ model absent ou vide.")
        token = item.get("token")
        api_key = item.get("api_key")
        if token is not None and not isinstance(token, str):
            raise ValueError(f"Cible #{index + 1}: champ token doit être une chaîne.")
        if api_key is not None and not isinstance(api_key, str):
            raise ValueError(f"Cible #{index + 1}: champ api_key doit être une chaîne.")
        targets.append({
            "name": str(item.get("name") or model),
            "base_url": base_url.strip(),
            "model": model.strip(),
            "api_key": token or api_key or "x",
        })
    return targets


_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9_-]+:(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<file>[^/]+)$")


def _short_model(model: str) -> str:
    """Raccourcit un identifiant complet pour l'affichage uniquement.

    ``hf:owner/repo-GGUF/file-quant.gguf`` -> ``owner/file-quant``.
    Tout ce qui ne suit pas ce pattern (ex. ``gpt-4o``) est retourné tel quel.
    """
    m = _MODEL_ID_RE.match(model.strip())
    if not m:
        return model
    name = m["file"]
    if name.endswith(".gguf"):
        name = name[: -len(".gguf")]
    return f"{m['owner']}/{name}"


def _has_output(delta: Any) -> bool:
    return bool(
        getattr(delta, "content", None)
        or getattr(delta, "reasoning_content", None)
        or getattr(delta, "tool_calls", None)
    )


async def run_stream(
    client: Any,
    target: dict[str, str],
    test_name: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    run_number: int,
    tools: list[dict[str, Any]] | None = None,
    log_invalid: bool = False,
) -> Result:
    result = Result(target=target["name"], model=target["model"], test=test_name, run=run_number)
    start = time.perf_counter()
    first_output: float | None = None
    end: float | None = None
    chunk_count = 0
    text_parts: list[str] = []
    tool_parts: dict[int, str] = {}
    tool_names: dict[int, str] = {}
    try:
        params: dict[str, Any] = {
            "model": target["model"], "messages": messages, "max_tokens": max_tokens,
            "temperature": 0, "stream": True, "stream_options": {"include_usage": True},
        }
        if tools:
            params["tools"] = tools
        stream = await client.chat.completions.create(**params)
        async for chunk in stream:
            usage = getattr(chunk, "usage", None)
            if usage:
                prompt_count = getattr(usage, "prompt_tokens", None)
                completion_count = getattr(usage, "completion_tokens", None)
                if prompt_count is not None:
                    result.prompt_tokens = prompt_count
                if completion_count is not None:
                    result.completion_tokens = completion_count
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            reason = getattr(choice, "finish_reason", None)
            if reason:
                result.finish_reason = str(reason)
            delta = choice.delta
            content = getattr(delta, "content", None)
            if content:
                text_parts.append(content)
            if _has_output(delta):
                if first_output is None:
                    first_output = time.perf_counter()
                chunk_count += 1
            for call in getattr(delta, "tool_calls", None) or []:
                index = getattr(call, "index", 0) or 0
                function = getattr(call, "function", None)
                if function:
                    if getattr(function, "name", None):
                        tool_names[index] = function.name
                    arguments = getattr(function, "arguments", None)
                    if arguments:
                        tool_parts[index] = tool_parts.get(index, "") + arguments
        end = time.perf_counter()
    except Exception as exc:  # Une cible en erreur ne doit pas arrêter les autres.
        result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        if log_invalid:
            result._raw_response = {
                "text": "".join(text_parts),
                "tool_calls": [{"name": tool_names.get(i), "arguments": a} for i, a in tool_parts.items()],
                "finish_reason": result.finish_reason,
            }
        return result

    if first_output is None or end is None:
        result.error = "Aucun contenu, raisonnement ou appel d'outil reçu."
        if log_invalid:
            result._raw_response = {
                "text": "".join(text_parts),
                "tool_calls": [{"name": tool_names.get(i), "arguments": a} for i, a in tool_parts.items()],
                "finish_reason": result.finish_reason,
            }
        return result
    result.ttft_seconds = first_output - start
    result.generation_seconds = max(0.0, end - first_output)
    if result.completion_tokens is not None:
        result.token_count_source = "usage serveur"
    else:
        result.completion_tokens = chunk_count
        result.token_count_source = "approximation: chunks de sortie"
    if result.prompt_tokens and result.ttft_seconds > 0:
        result.prefill_tokens_per_second = result.prompt_tokens / result.ttft_seconds
    if result.completion_tokens is not None and result.generation_seconds > 0:
        result.decode_tokens_per_second = result.completion_tokens / result.generation_seconds

    if log_invalid:
        result._invalid_details = {}
    if test_name == "prompt_long":
        details = [] if log_invalid else None
        result.code_valid = _contains_valid_python("".join(text_parts), details)
        if details is not None and result.code_valid is False:
            result._invalid_details["code"] = details or ["raison inconnue"]
    elif test_name == "agent_git":
        parsed_calls = []
        json_errors = []
        for index, arguments in tool_parts.items():
            try:
                parsed_calls.append((tool_names.get(index), json.loads(arguments)))
            except json.JSONDecodeError as exc:
                json_errors.append(f"arguments non JSON ({tool_names.get(index)}): {exc.msg}")
        valid_calls = [
            (name, args) for name, args in parsed_calls
            if name == "run_git" and isinstance(args, dict) and "command" in args
        ]
        result.tool_call_valid = bool(valid_calls)
        if not valid_calls and log_invalid:
            result._invalid_details["tool_call"] = _tool_call_failure_reasons(
                tool_parts, tool_names, json_errors, "run_git", "command")
        details = [] if log_invalid else None
        ok = False
        for _, args in valid_calls:
            if _verify_git_command(args.get("command"), details):
                ok = True
                break
        result.edit_applied_valid = ok
        if details is not None and not ok:
            result._invalid_details["edit_applied"] = details or ["aucune commande git n'a produit un depot propre"]
    elif test_name.startswith("agent_code"):
        parsed_calls = []
        json_errors = []
        for index, arguments in tool_parts.items():
            try:
                parsed_calls.append((tool_names.get(index), json.loads(arguments)))
            except json.JSONDecodeError as exc:
                json_errors.append(f"arguments non JSON ({tool_names.get(index)}): {exc.msg}")
        valid_calls = [
            (name, args) for name, args in parsed_calls
            if name == "edit_file" and isinstance(args, dict)
            and all(key in args for key in ("path", "old_str", "new_str"))
        ]
        result.tool_call_valid = bool(valid_calls)
        if not valid_calls and log_invalid:
            result._invalid_details["tool_call"] = _tool_call_failure_reasons(
                tool_parts, tool_names, json_errors, "edit_file", "path/old_str/new_str")
        details = [] if log_invalid else None
        ok = False
        for _, args in valid_calls:
            if _verify_edit_file(test_name, args, details):
                ok = True
                break
        result.edit_applied_valid = ok
        if details is not None and not ok:
            result._invalid_details["edit_applied"] = details or ["aucune edition n'a resolu le TODO"]
    if log_invalid:
        result._raw_response = {
            "text": "".join(text_parts),
            "tool_calls": [{"name": tool_names.get(i), "arguments": a} for i, a in tool_parts.items()],
            "finish_reason": result.finish_reason,
        }
    return result


def _fail(details: list[str] | None, msg: str) -> None:
    """Ajoute une raison d'echec au collecteur optionnel."""
    if details is not None:
        details.append(msg)


def _tool_call_failure_reasons(
    tool_parts: dict[int, str], tool_names: dict[int, str],
    json_errors: list[str], expected_name: str, expected_key: str,
) -> list[str]:
    """Explique pourquoi tool_call_valid a echoue."""
    reasons = list(json_errors)
    if not tool_parts:
        reasons.append("aucun appel d'outil recu")
    elif expected_name not in {tool_names.get(i) for i in tool_parts}:
        reasons.append(
            f"outil '{expected_name}' absent des appels recus: "
            f"{sorted(tool_names.get(i) for i in tool_parts)}")
    else:
        reasons.append(f"appels '{expected_name}' invalides (cle '{expected_key}' absente)")
    return reasons or ["raison inconnue"]


def _contains_valid_python(text: str, details: list[str] | None = None) -> bool:
    blocks = []
    fenced_sections = text.split("```")[1::2]
    for section in fenced_sections:
        lines = section.splitlines()
        if lines and lines[0].strip().lower() in ("python", "py"):
            lines = lines[1:]
        blocks.append(chr(10).join(lines).strip())
    if not blocks:
        _fail(details, "aucun bloc de code delimite par ``` trouve")
        return False
    for i, block in enumerate(blocks, 1):
        try:
            ast.parse(block)
        except SyntaxError as exc:
            _fail(details, f"SyntaxError bloc {i}: {exc.msg} (ligne {exc.lineno})")
            return False
    return True



async def benchmark_target(
    target: dict[str, str],
    runs: int,
    max_tokens: int,
    agent_max_tokens: int,
    api_key_override: str | None,
    log_invalid: bool = False,
) -> list[Result]:
    try:
        from openai import AsyncOpenAI
    except ImportError as exc:
        raise RuntimeError(
            "Le paquet openai est requis pour lancer le benchmark. "
            "Installe-le avec: python -m pip install openai"
        ) from exc
    client = AsyncOpenAI(
        base_url=target["base_url"], api_key=api_key_override or target["api_key"], timeout=600
    )
    results: list[Result] = []
    try:
        print(f"\n--- {_short_model(target['name'])} ---")
        warmup = await run_stream(
            client, target, "warmup", [{"role": "user", "content": "Réponds simplement : prêt."}], 32, 0
        )
        if warmup.error:
            print(f"Warm-up en erreur: {warmup.error}")
        tests = [
            ("ttft_simple", [{"role": "user", "content": "Explique en une phrase ce qu'est la gravité."}], 128, None),
            ("prompt_long", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": LARGE_PROMPT},
            ], max_tokens, None),
            ("agent_code_python", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Contexte du projet:" + chr(10) + CODE_CONTEXT + chr(10) * 2 + CODE_TASK},
            ], agent_max_tokens, EDIT_FILE_TOOL),
            ("agent_code_rust", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Contexte du projet:" + chr(10) + CODE_CONTEXT_RUST + chr(10) * 2 + CODE_TASK_RUST},
            ], agent_max_tokens, EDIT_FILE_TOOL),
            ("agent_code_linux", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Contexte du projet:" + chr(10) + CODE_CONTEXT_LINUX + chr(10) * 2 + CODE_TASK_LINUX},
            ], agent_max_tokens, EDIT_FILE_TOOL),
            ("agent_code_powershell", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Contexte du projet:" + chr(10) + CODE_CONTEXT_PS + chr(10) * 2 + CODE_TASK_PS},
            ], agent_max_tokens, EDIT_FILE_TOOL),
            ("agent_git", [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Contexte du projet:" + chr(10) + GIT_CONTEXT + chr(10) * 2 + GIT_TASK},
            ], agent_max_tokens, GIT_TOOL),
        ]
        for test_name, messages, output_limit, tools in tests:
            for run_number in range(1, runs + 1):
                result = await run_stream(
                    client, target, test_name, messages, output_limit, run_number, tools, log_invalid
                )
                results.append(result)
                if result.error:
                    print(f"{test_name} run {run_number}: ERREUR — {result.error}")
                else:
                    tps = result.decode_tokens_per_second
                    tps_text = f"{tps:.1f} tok/s" if tps is not None else "débit indisponible"
                    print(
                        f"{test_name} run {run_number}: TTFT {result.ttft_seconds:.3f}s, "
                        f"{tps_text}, sortie {result.completion_tokens} tokens "
                        f"({result.token_count_source})"
                    )
    finally:
        await client.close()
    return results


def median(values: list[float | int | None]) -> float | None:
    available = [value for value in values if value is not None]
    return statistics.median(available) if available else None


def print_report(results: list[Result]) -> None:
    print(chr(10) + "=== Résumé (médianes) ===")
    grouped: dict[tuple[str, str], list[Result]] = {}
    for result in results:
        grouped.setdefault((result.target, result.test), []).append(result)
    entetes = ("Cible", "Test", "TTFT", "Débit tok/s", "Tokens", "Validation")
    alignements = ("<", "<", ">", ">", ">", ">")
    largeurs = [38, 16, 9, 13, 9, 12]          # largeurs minimales (rendu d'origine)
    lignes: list[tuple[str, str, str, str, str, str]] = []
    any_truncated = False
    for (target, test_name), group in grouped.items():
        short = _short_model(target)
        good = [result for result in group if result.error is None]
        if not good:
            lignes.append((short, test_name, "ERREUR", "-", "-", "-"))
            continue
        dimensions = (
            ("code", [r.code_valid for r in good if r.code_valid is not None]),
            ("tool_call", [r.tool_call_valid for r in good if r.tool_call_valid is not None]),
            ("edit_applied", [r.edit_applied_valid for r in good if r.edit_applied_valid is not None]),
        )
        truncated = any(r.finish_reason == "length" for r in good)
        if truncated:
            any_truncated = True
        ttft = median([r.ttft_seconds for r in good])
        tps = median([r.decode_tokens_per_second for r in good])
        tokens = median([r.completion_tokens for r in good])
        for nom, flags in dimensions:
            if not flags:
                continue
            validation = f"{sum(flags)}/{len(flags)}"
            if truncated:
                validation += " †"
            lignes.append((
                short, f"{test_name}:{nom}",
                f"{ttft if ttft is not None else 0:.3f}s",
                f"{tps if tps is not None else 0:.1f}",
                f"{tokens if tokens is not None else 0:.0f}",
                validation,
            ))
    for ligne in (entetes, *lignes):             # élargit une colonne si une cellule déborde
        for colonne, cellule in enumerate(ligne):
            largeurs[colonne] = max(largeurs[colonne], len(cellule))

    def formater(cellules: tuple[str, ...]) -> str:
        return " ".join(
            f"{cellule:{align}{largeur}}"
            for cellule, align, largeur in zip(cellules, alignements, largeurs)
        )

    print(formater(entetes))
    for ligne in lignes:
        print(formater(ligne))
    if any_truncated:
        print("† = au moins un run du groupe tronqué (finish_reason: length).")


def _verify_git_command(command: str, details: list[str] | None = None) -> bool:
    """Execute la commande git produite dans un depot jetable, puis verifie
    le resultat avec des commandes de lecture seules (git log, git status).
    """
    if not isinstance(command, str) or not command.strip():
        _fail(details, "commande git vide ou absente")
        return False
    try:
        with tempfile.TemporaryDirectory() as root:
            def git(*args: str) -> str:
                out = subprocess.run(["git", *args], cwd=root,
                                    capture_output=True, text=True, timeout=30)
                return out.stdout.strip()
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
            subprocess.run(["git", "config", "user.email", "bench@local"],
                           cwd=root, capture_output=True)
            subprocess.run(["git", "config", "user.name", "bench"],
                           cwd=root, capture_output=True)
            (Path(root) / "src").mkdir()
            target = Path(root) / "src" / "utils.py"
            target.write_text("def helper():\n    pass\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"],
                           cwd=root, capture_output=True)
            target.write_text("def helper():\n    pass\n\ndef new_function():\n    pass\n",
                             encoding="utf-8")
            subprocess.run(["sh", "-c", command], cwd=root,
                           capture_output=True, timeout=30)
            message = git("log", "-1", "--format=%s")
            status = git("status", "--porcelain")
    except Exception as exc:
        _fail(details, f"exception pendant l'execution: {type(exc).__name__}: {exc}")
        return False
    if status != "":
        _fail(details, f"git status non vide apres la commande: {status!r}")
        return False
    return True


def _verify_edit_file(test_name: str, args: dict, details: list[str] | None = None) -> bool:
    """Applique l'edition produite sur le contexte original du test, puis verifie
    que le TODO est resolu. Mesure la capacite reelle, pas la seule conformite
    au format de l'appel d'outil.
    """
    original = {
        "agent_code_python": CODE_CONTEXT,
        "agent_code_rust": CODE_CONTEXT_RUST,
        "agent_code_linux": CODE_CONTEXT_LINUX,
        "agent_code_powershell": CODE_CONTEXT_PS,
    }.get(test_name)
    path, old_str, new_str = args.get("path"), args.get("old_str"), args.get("new_str")
    if original is None:
        _fail(details, "test inconnu: pas de contexte original")
        return False
    if not isinstance(old_str, str) or not isinstance(new_str, str):
        _fail(details, "old_str/new_str absents ou non-string")
        return False
    if not isinstance(path, str) or not path.strip():
        _fail(details, "path absent ou vide")
        return False
    if old_str not in original:
        _fail(details, "old_str introuvable dans le contexte original")
        return False
    if original.count(old_str) != 1:
        _fail(details, f"old_str apparait {original.count(old_str)} fois (attendu: 1)")
        return False
    edited = original.replace(old_str, new_str)
    if "TODO" in edited:
        _fail(details, "TODO encore present apres application de l'edition")
        return False
    return True


def _model_passed_all(group: list[Result]) -> bool:
    """Vrai si tous les tests du modele sont passés (hors ttft_simple, prompt_long et hors run tronqué)."""
    for r in group:
        if r.test in ("ttft_simple", "prompt_long"):
            continue
        if r.error is not None or r.finish_reason == "length":
            return False
        for flag in (r.tool_call_valid, r.edit_applied_valid):
            if flag is not None and flag is not True:
                return False
    return True


def compute_throughput_ranking(results: list[Result]) -> dict[str, list[dict[str, object]]]:
    """Classe les modèles par débit moyen pondéré (Σ tokens / Σ secondes), hors ttft_simple.

    Deux groupes : ceux qui ont passé tous les tests, puis les autres.
    """
    grouped: dict[str, list[Result]] = {}
    for result in results:
        grouped.setdefault(result.target, []).append(result)

    ok = {t: g for t, g in grouped.items() if _model_passed_all(g)}
    reste = {t: g for t, g in grouped.items() if not _model_passed_all(g)}

    def classe(cibles: dict[str, list[Result]]) -> list[dict[str, object]]:
        rows: list[tuple[str, float | None]] = []
        for target, group in cibles.items():
            usable = [
                r for r in group
                if r.test != "ttft_simple" and r.error is None
                and r.completion_tokens is not None and r.generation_seconds is not None
            ]
            total_tokens = sum(r.completion_tokens for r in usable)
            total_seconds = sum(r.generation_seconds for r in usable)
            rows.append((target, total_tokens / total_seconds if total_seconds > 0 else None))

        def sort_key(row: tuple[str, float | None]) -> tuple[int, float, str]:
            return (0 if row[1] is not None else 1, -(row[1] or 0.0), row[0])

        rows.sort(key=sort_key)
        return [
            {"rang": rank, "model": target, "debit": tps}
            for rank, (target, tps) in enumerate(rows, start=1)
        ]

    return {"ok": classe(ok), "exclu": classe(reste)}

def print_throughput_ranking(results: list[Result]) -> None:
    ranking = compute_throughput_ranking(results)
    entetes = ("Rang", "Modèle", "Débit moyen pondéré en tok/s")
    largeurs = [4, 18, 18]

    def formater(cellules: tuple[str, ...]) -> str:
        return " ".join(f"{c:<{l}}" for c, l in zip(cellules, largeurs))

    def afficher(titre: str, entrees: list[dict[str, object]]) -> None:
        lignes: list[tuple[str, str, str]] = [
            (str(e["rang"]), _short_model(str(e["model"])), f"{e['debit']:.1f}" if e['debit'] is not None else "-")
            for e in entrees
        ]
        for ligne in (entetes, *lignes):
            for colonne, cellule in enumerate(ligne):
                largeurs[colonne] = max(largeurs[colonne], len(cellule))
        print(chr(10) + f"=== {titre} ===")
        print(formater(entetes))
        for ligne in lignes:
            print(formater(ligne))

    afficher("Groupe 1 — modèles ayant passé tous les tests (hors ttft_simple, hors run tronqué)", ranking["ok"])
    afficher("Groupe 2 — modèles ayant raté au moins un test", ranking["exclu"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, default=Path(__file__).with_name("targets.json"))
    parser.add_argument("--runs", type=int, default=1, help="Nombre de répétitions par test (défaut: 1).")
    parser.add_argument("--max-tokens", type=int, default=1024, help="Limite de sortie du prompt long.")
    parser.add_argument("--agent-max-tokens", type=int, default=2048, help="Limite de sortie des tests agent_code_* (défaut: 2048).")
    parser.add_argument("--api-key", help="Remplace la clé configurée pour toutes les cibles (défaut: x).")
    parser.add_argument("--output", type=Path, help="Écrit les résultats détaillés au format JSON.")
    parser.add_argument("--dry-run", action="store_true", help="Valide et affiche les cibles sans contacter les modèles.")
    parser.add_argument("--log-invalid", action="store_true", help="Logge les réponses complètes des runs où une validation échoue dans invalid_responses.json.")
    return parser.parse_args()


def _validation_entries(results: list[Result]) -> list[dict[str, object]]:
    """Une entrée par validation produite par chaque run : (test, validation, resultat)."""
    entries: list[dict[str, object]] = []
    for r in results:
        for name, value in (
            ("code_valid", r.code_valid),
            ("tool_call_valid", r.tool_call_valid),
            ("edit_applied_valid", r.edit_applied_valid),
        ):
            if value is not None:
                entries.append({
                    "target": r.target, "model": r.model, "test": r.test,
                    "run": r.run, "validation": name, "resultat": value,
                })
        if r.error:
            entries.append({
                "target": r.target, "model": r.model, "test": r.test,
                "run": r.run, "validation": "error", "resultat": r.error,
            })
    return entries


async def async_main(args: argparse.Namespace) -> int:
    if args.runs < 1 or args.max_tokens < 1 or args.agent_max_tokens < 1:
        print("Erreur: --runs, --max-tokens et --agent-max-tokens doivent être supérieurs à zéro.")
        return 2
    try:
        targets = load_targets(args.targets)
    except ValueError as exc:
        print(f"Erreur de configuration: {exc}")
        return 2
    if args.dry_run:
        print(f"Configuration valide: {len(targets)} cible(s) dans {args.targets}")
        for target in targets:
            print(f"- {target['name']}: {target['model']} @ {target['base_url']}")
        return 0
    all_results: list[Result] = []
    for target in targets:
        try:
            all_results.extend(
                await benchmark_target(
                    target, args.runs, args.max_tokens, args.agent_max_tokens, args.api_key, args.log_invalid
                )
            )
        except RuntimeError as exc:
            print(f"Erreur: {exc}")
            return 2
    print_report(all_results)
    print_throughput_ranking(all_results)
    if args.log_invalid:
        invalid_entries = []
        for r in all_results:
            failed = (
                r.code_valid is False or r.tool_call_valid is False
                or r.edit_applied_valid is False or r.error is not None
            )
            if failed:
                invalid_entries.append({
                    "target": r.target, "model": r.model, "test": r.test,
                    "run": r.run, "error": r.error,
                    "code_valid": r.code_valid, "tool_call_valid": r.tool_call_valid,
                    "edit_applied_valid": r.edit_applied_valid,
                    "finish_reason": r.finish_reason,
                    "truncated": r.finish_reason == "length",
                    "ttft_seconds": r.ttft_seconds,
                    "generation_seconds": r.generation_seconds,
                    "prompt_tokens": r.prompt_tokens,
                    "completion_tokens": r.completion_tokens,
                    "validation_details": getattr(r, "_invalid_details", None),
                    "raw_response": getattr(r, "_raw_response", None),
                })
        if invalid_entries:
            try:
                Path("invalid_responses.json").write_text(
                    json.dumps(invalid_entries, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print(f"\nRéponses invalides loggées dans invalid_responses.json ({len(invalid_entries)} entrée(s))")
            except OSError as exc:
                print(f"Erreur d'écriture de invalid_responses.json: {exc}")
    if args.output:
        try:
            args.output.write_text(
                json.dumps(
                    {
                        "results": [asdict(result) for result in all_results],
                        "validations": _validation_entries(all_results),
                        "classement": compute_throughput_ranking(all_results),
                    },
                    ensure_ascii=False,
                    indent=2,
                ) + "\n",
                encoding="utf-8",
            )
            print(chr(10) + f"Résultats détaillés écrits dans {args.output}")
        except OSError as exc:
            print(f"Erreur d'écriture de {args.output}: {exc}")
            return 2
    return 0


def main() -> int:
    return asyncio.run(async_main(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
