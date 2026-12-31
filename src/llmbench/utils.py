from __future__ import annotations

import re

_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9_-]+:(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<file>[^/]+)$")


def short_model(model: str) -> str:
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