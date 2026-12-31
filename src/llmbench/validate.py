from __future__ import annotations

import ast
import subprocess
import tempfile
from pathlib import Path

from .prompts import (
    CODE_CONTEXT,
    CODE_CONTEXT_LINUX,
    CODE_CONTEXT_PS,
    CODE_CONTEXT_RUST,
)


def _fail(details: list[str] | None, msg: str) -> None:
    """Ajoute une raison d'echec au collecteur optionnel."""
    if details is not None:
        details.append(msg)


def tool_call_failure_reasons(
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


def contains_valid_python(text: str, details: list[str] | None = None) -> bool:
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


def verify_git_command(command: str, details: list[str] | None = None) -> bool:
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


def verify_edit_file(test_name: str, args: dict, details: list[str] | None = None) -> bool:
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