from __future__ import annotations

import statistics

from .bench import Result
from .utils import short_model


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
        short = short_model(target)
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
    for ligne in lignes:
        print(formater(ligne))
    if any_truncated:
        print("† = au moins un run du groupe tronqué (finish_reason: length).")
def print_throughput_ranking(results: list[Result]) -> None:
    ranking = compute_throughput_ranking(results)
    entetes = ("Rang", "Modèle", "Débit moyen pondéré en tok/s")
    largeurs = [4, 18, 18]

    def formater(cellules: tuple[str, ...]) -> str:
        return " ".join(f"{c:<{l}}" for c, l in zip(cellules, largeurs))

    def afficher(titre: str, entrees: list[dict[str, object]]) -> None:
        lignes: list[tuple[str, str, str]] = [
            (str(e["rang"]), short_model(str(e["model"])), f"{e['debit']:.1f}" if e['debit'] is not None else "-")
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