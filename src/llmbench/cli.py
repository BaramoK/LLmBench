from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from .bench import Result, benchmark_target
from .report import compute_throughput_ranking, print_report, print_throughput_ranking
from .targets import load_targets


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, default=Path("targets.json"))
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
