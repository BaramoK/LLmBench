from __future__ import annotations

"""Synchronise un fichier de cibles (targets_*.json) depuis une base URL.

La liste des modèles renvoyée par GET {base_url}/models fait foi :
- on supprime les modèles qui n'y sont plus ;
- on conserve/met à jour ceux qui y sont (token préservé) ;
- on ajoute les nouveaux modèles renvoyés.
"""

import argparse
import json
import urllib.request


def fetch_model_ids(base_url: str) -> list[str]:
    url = base_url.rstrip("/") + "/models"
    with urllib.request.urlopen(url, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return [item["id"] for item in payload["data"]]


def sync_file(remote_ids: list[str], base_url: str, existing: list[dict]) -> list[dict]:
    by_model = {entry["model"]: entry for entry in existing}
    synced: list[dict] = []
    for model_id in remote_ids:
        if model_id in by_model:
            synced.append(by_model[model_id])
        else:
            synced.append({"name": model_id, "base_url": base_url, "model": model_id})
    return synced


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Base URL de l'API (ex: https://host/v1)")
    parser.add_argument("--targets", required=True, help="Fichier de cibles à synchroniser")
    args = parser.parse_args()

    remote_ids = fetch_model_ids(args.url)
    try:
        with open(args.targets, encoding="utf-8") as fh:
            existing: list[dict] = json.load(fh)
    except FileNotFoundError:
        existing = []

    synced = sync_file(remote_ids, args.url, existing)

    with open(args.targets, "w", encoding="utf-8") as fh:
        json.dump(synced, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


if __name__ == "__main__":
    main()