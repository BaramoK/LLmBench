from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from . import prompts, validate
from .utils import short_model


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
        result.code_valid = validate.contains_valid_python("".join(text_parts), details)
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
            result._invalid_details["tool_call"] = validate.tool_call_failure_reasons(
                tool_parts, tool_names, json_errors, "run_git", "command")
        details = [] if log_invalid else None
        ok = False
        for _, args in valid_calls:
            if validate.verify_git_command(args.get("command"), details):
                ok = True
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
            result._invalid_details["tool_call"] = validate.tool_call_failure_reasons(
                tool_parts, tool_names, json_errors, "edit_file", "path/old_str/new_str")
        details = [] if log_invalid else None
        ok = False
        for _, args in valid_calls:
            if validate.verify_edit_file(test_name, args, details):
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


def _tests_matrix(max_tokens: int, agent_max_tokens: int):
    nl = chr(10)
    return [
        ("ttft_simple", [{"role": "user", "content": "Explique en une phrase ce qu'est la gravité."}], 128, None),
        ("prompt_long", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": prompts.LARGE_PROMPT},
        ], max_tokens, None),
        ("agent_code_python", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": "Contexte du projet:" + nl + prompts.CODE_CONTEXT + nl * 2 + prompts.CODE_TASK},
        ], agent_max_tokens, prompts.EDIT_FILE_TOOL),
        ("agent_code_rust", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": "Contexte du projet:" + nl + prompts.CODE_CONTEXT_RUST + nl * 2 + prompts.CODE_TASK_RUST},
        ], agent_max_tokens, prompts.EDIT_FILE_TOOL),
        ("agent_code_linux", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": "Contexte du projet:" + nl + prompts.CODE_CONTEXT_LINUX + nl * 2 + prompts.CODE_TASK_LINUX},
        ], agent_max_tokens, prompts.EDIT_FILE_TOOL),
        ("agent_code_powershell", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": "Contexte du projet:" + nl + prompts.CODE_CONTEXT_PS + nl * 2 + prompts.CODE_TASK_PS},
        ], agent_max_tokens, prompts.EDIT_FILE_TOOL),
        ("agent_git", [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": "Contexte du projet:" + nl + prompts.GIT_CONTEXT + nl * 2 + prompts.GIT_TASK},
        ], agent_max_tokens, prompts.GIT_TOOL),
    ]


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
        print(f"\n--- {short_model(target['name'])} ---")
        warmup = await run_stream(
            client, target, "warmup", [{"role": "user", "content": "Réponds simplement : prêt."}], 32, 0
        )
        if warmup.error:
            print(f"Warm-up en erreur: {warmup.error}")
        for test_name, messages, output_limit, tools in _tests_matrix(max_tokens, agent_max_tokens):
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
