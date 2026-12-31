#!/usr/bin/env python3
"""
Benchmark LLM orienté agent de code.
pip install openai
"""
import argparse
import ast
import asyncio
import json
import re
import statistics
import time
from dataclasses import dataclass, field

from openai import AsyncOpenAI

# ---------------------------------------------------------------- Scénarios

# Faux fichier source pour gonfler le contexte comme le ferait un agent
BIG_FILE = "\n\n".join(
    f"def helper_{i}(x):\n    '''Helper {i}.'''\n    return x * {i} + {i % 7}\n"
    for i in range(150)
)

SYSTEM = (
    "Tu es un agent de code expert. Tu réponds avec du code correct et concis. "
    "Mets le code dans des blocs ```python. N'ajoute pas d'explications inutiles."
)

TASKS = {
    "gen_courte": "Écris une fonction Python `is_palindrome(s: str) -> bool` avec tests pytest.",
    "gen_longue": (
        "Écris un module Python complet implémentant un LRU cache thread-safe "
        "avec TTL, statistiques de hit/miss, docstrings et tests pytest."
    ),
    "refactor": (
        f"Voici un fichier :\n```python\n{BIG_FILE}\n```\n"
        "Refactore-le en une seule fonction paramétrée `helper(x, i)` "
        "et donne le fichier complet résultant."
    ),
    "debug": (
        "Ce code plante, corrige-le et explique en une phrase :\n"
        "```python\ndef avg(xs):\n    return sum(xs) / len(xs)\nprint(avg([]))\n```"
    ),
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Modifie un fichier du projet.",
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
    }
]
TOOL_TASK = (
    "Dans le fichier src/utils.py, remplace `return x + 1` par `return x + 2` "
    "en utilisant l'outil edit_file."
)

# ------------------------------------------------------------------ Mesures


@dataclass
class Result:
    name: str
    ttft: float = 0.0
    gen_time: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    code_valid: bool | None = None
    tool_ok: bool | None = None
    error: str | None = None

    @property
    def decode_tps(self) -> float:
        return self.completion_tokens / self.gen_time if self.gen_time > 0 else 0.0

    @property
    def prefill_tps(self) -> float:
        return self.prompt_tokens / self.ttft if self.ttft > 0 else 0.0


def check_python(text: str) -> bool | None:
    blocks = re.findall(r"```(?:python|py)?\n(.*?)```", text, re.S)
    if not blocks:
        return False
    for b in blocks:
        try:
            ast.parse(b)
        except SyntaxError:
            return False
    return True


async def run_one(client, model, name, messages, max_tokens, tools=None, temperature=0.0):
    r = Result(name=name)
    text, tool_args = "", {}
    t0 = time.perf_counter()
    first = None
    approx_chunks = 0
    try:
        kwargs = dict(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=True,
            stream_options={"include_usage": True},
        )
        if tools:
            kwargs["tools"] = tools
        stream = await client.chat.completions.create(**kwargs)

        async for chunk in stream:
            if chunk.usage:
                r.prompt_tokens = chunk.usage.prompt_tokens
                r.completion_tokens = chunk.usage.completion_tokens
                details = getattr(chunk.usage, "prompt_tokens_details", None)
                if details and getattr(details, "cached_tokens", None):
                    r.cached_tokens = details.cached_tokens
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            piece = delta.content or ""
            # Certains modèles "reasoning" émettent un champ séparé
            piece_r = getattr(delta, "reasoning_content", None) or ""
            if delta.tool_calls:
                for tc in delta.tool_calls:
                    if tc.function and tc.function.arguments:
                        piece += tc.function.arguments
                        tool_args.setdefault("raw", "")
                        tool_args["raw"] += tc.function.arguments
            if piece or piece_r:
                if first is None:
                    first = time.perf_counter()
                approx_chunks += 1
                text += piece
        end = time.perf_counter()
    except Exception as e:  # noqa: BLE001
        r.error = str(e)[:200]
        return r, ""

    if first is None:
        r.error = "aucun token reçu"
        return r, ""

    r.ttft = first - t0
    r.gen_time = end - first
    if r.completion_tokens == 0:  # serveur sans usage en stream
        r.completion_tokens = approx_chunks

    if tools:
        try:
            args = json.loads(tool_args.get("raw", ""))
            r.tool_ok = all(k in args for k in ("path", "old_str", "new_str"))
        except json.JSONDecodeError:
            r.tool_ok = False
    else:
        r.code_valid = check_python(text)
    return r, text


# ---------------------------------------------------------------- Scénarios


async def bench_single_turn(client, model, max_tokens, runs):
    results = []
    for name, task in TASKS.items():
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]
        for _ in range(runs):
            r, _ = await run_one(client, model, name, msgs, max_tokens)
            results.append(r)
    return results


async def bench_tool_calling(client, model, runs):
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": TOOL_TASK}]
    return [(await run_one(client, model, "tool_call", msgs, 512, tools=TOOLS))[0]
            for _ in range(runs)]


async def bench_multi_turn(client, model, max_tokens, turns=4):
    """Contexte qui grossit : révèle l'efficacité du prefix cache."""
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Contexte projet :\n```python\n{BIG_FILE}\n```"}]
    results = []
    follow = [
        "Ajoute une fonction `helper_sum(xs)`.",
        "Ajoute des tests pour `helper_sum`.",
        "Ajoute le typage complet.",
        "Ajoute une docstring Google style.",
    ]
    for i in range(turns):
        msgs.append({"role": "user", "content": follow[i % len(follow)]})
        r, text = await run_one(client, model, f"multi_tour_{i+1}", msgs, max_tokens)
        results.append(r)
        msgs.append({"role": "assistant", "content": text or "ok"})
    return results


async def bench_concurrency(client, model, max_tokens, n):
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": TASKS["gen_longue"]}]
    t0 = time.perf_counter()
    out = await asyncio.gather(*[
        run_one(client, model, f"conc_{n}", msgs, max_tokens, temperature=0.7)
        for _ in range(n)
    ])
    wall = time.perf_counter() - t0
    results = [o[0] for o in out]
    total = sum(r.completion_tokens for r in results if not r.error)
    return results, total / wall


# ------------------------------------------------------------------ Rapport


def med(vals):
    vals = [v for v in vals if v]
    return statistics.median(vals) if vals else 0.0


def report(title, results):
    print(f"\n=== {title} ===")
    print(f"{'scénario':<16}{'n':>3}{'TTFT(s)':>9}{'prefill t/s':>13}"
          f"{'decode t/s':>12}{'tok out':>9}{'cache':>8}{'valide':>8}")
    groups = {}
    for r in results:
        groups.setdefault(r.name, []).append(r)
    for name, rs in groups.items():
        ok = [r for r in rs if not r.error]
        if not ok:
            print(f"{name:<16}{len(rs):>3}  ERREUR: {rs[0].error}")
            continue
        flags = [r.code_valid for r in ok if r.code_valid is not None] + \
                [r.tool_ok for r in ok if r.tool_ok is not None]
        valid = f"{sum(flags)}/{len(flags)}" if flags else "-"
        print(f"{name:<16}{len(ok):>3}{med([r.ttft for r in ok]):>9.2f}"
              f"{med([r.prefill_tps for r in ok]):>13.0f}"
              f"{med([r.decode_tps for r in ok]):>12.1f}"
              f"{med([r.completion_tokens for r in ok]):>9.0f}"
              f"{med([r.cached_tokens for r in ok]):>8.0f}{valid:>8}")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:11434/v1")
    p.add_argument("--api-key", default="x")
    p.add_argument("--model", required=True)
    p.add_argument("--max-tokens", type=int, default=1024)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--concurrency", type=int, nargs="*", default=[1, 4, 8])
    p.add_argument("--skip-tools", action="store_true")
    a = p.parse_args()

    client = AsyncOpenAI(base_url=a.base_url, api_key=a.api_key, timeout=600)

    print("Warm-up...")
    await run_one(client, a.model, "warmup",
                  [{"role": "user", "content": "Écris hello world en Python."}], 64)

    report("Génération mono-tour", await bench_single_turn(client, a.model, a.max_tokens, a.runs))
    report("Multi-tours (prefix cache)", await bench_multi_turn(client, a.model, a.max_tokens))
    if not a.skip_tools:
        report("Tool calling", await bench_tool_calling(client, a.model, a.runs))

    print("\n=== Concurrence (débit agrégé) ===")
    for n in a.concurrency:
        res, agg = await bench_concurrency(client, a.model, a.max_tokens, n)
        ok = [r for r in res if not r.error]
        print(f"{n:>3} agents | agrégé: {agg:7.1f} tok/s | "
              f"par agent: {med([r.decode_tps for r in ok]):6.1f} tok/s | "
              f"TTFT méd.: {med([r.ttft for r in ok]):.2f}s | erreurs: {len(res)-len(ok)}")


if __name__ == "__main__":
    asyncio.run(main())