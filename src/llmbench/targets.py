from __future__ import annotations

import json
from pathlib import Path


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