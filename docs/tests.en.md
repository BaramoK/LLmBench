# Detailed description of the tests

[English](docs/tests.en.md) | [Français](docs/tests.md)

This document describes, for each test of the `llmbench` benchmark:

1. the **textual description** of the test (what it measures and why);
2. the **technical description** (how it is executed);
3. the **precise expected result data** (which fields, which values, under which conditions).

The benchmark sends its prompts as-is: the exact texts are given to reproduce or compare a measurement. `--runs` / `--max-tokens` / `--agent-max-tokens` only change the number of repetitions and the output limits, never the text. All tests run in streaming with `temperature=0`; a target in error does not stop the others.

Common system message (sent for `prompt_long` and the `agent_code*` tests):

```text
Tu es un agent de code expert. Réponds avec du code Python correct et concis. Si une tâche demande une modification de fichier, utilise l'outil fourni.
```

The long prompt injects a module of 150 `helper_i` functions (`BIG_FILE`, ~5 k tokens of context) in a Python block — that is what makes the prefill measurement honest.

## 1. `warmup` — run 0, 32 tokens, not counted in the summary

**Textual description:**
Measure the time to first token (TTFT) of the very first call to the target, without counting it in the summary or the ranking. It is used to detect a responding target and to warm up the connection.

**Technical description:**
- Single message: user `Réponds simplement : prêt.`
- No system message, no tool.
- Output limit: 32 tokens (`max_tokens=32`).
- Execution: run 0, called once before the other tests; the `Result` is neither passed to `print_report` nor to `compute_throughput_ranking`.

**Expected result data:**
- No validation produced: `code_valid`, `tool_call_valid`, `edit_applied_valid` are all `None`.
- No line in the summary, no entry in the ranking.
- Internal measurement only: `ttft_seconds` (time between the start of the request and the first non-empty chunk).
- If the target errors: a console message `Warm-up en erreur: ...` only, no impact on the other tests.

## 2. `ttft_simple` — 128 tokens, TTFT measurement on a short prompt

**Textual description:**
Measure the TTFT on a short prompt, with no quality validation at all. This test isolates the first-token latency from the generation speed.

**Technical description:**
- Single message: user `Explique en une phrase ce qu'est la gravité.`
- No system message, no tool.
- Output limit: 128 tokens.
- Execution: streaming, `temperature=0`, `stream_options={"include_usage": True}`.
- Not validated and excluded from the weighted throughput ranking.

**Expected result data:**
- `ttft_seconds` > 0: time between the start of the request and the first non-empty chunk (content, reasoning or tool call).
- `generation_seconds` = end − first chunk, strictly positive.
- No validation: `code_valid`, `tool_call_valid`, `edit_applied_valid` are `None` (the test produces no flag).
- `finish_reason` captured (e.g. `stop`), `error` absent.
- No failure or truncation to report for this test.

## 3. `prompt_long` — decode throughput measurement, limit `--max-tokens` (default 1024)

**Textual description:**
Measure the decode throughput (tok/s) on a long prompt (~5 k tokens of context) and verify that the generated Python code is syntactically valid.

**Technical description:**
- Messages: system `SYSTEM` + user `LARGE_PROMPT`.
- `LARGE_PROMPT` embeds `BIG_FILE` (150 `helper_i` functions, ~5 k tokens), then asks for a `summarize_helpers(n: int) -> dict` function: complete, documented code, with `n` validation, a few pytest tests and an explanation of edge cases.
- Output limit: `--max-tokens` (default 1024).
- Validation `code_valid`: `_contains_valid_python` extracts each block delimited by ``` (removing the `python`/`py` language line if present) and parses it with `ast.parse`.

**Expected result data:**
- `code_valid` = `true`: every Python block parses without `SyntaxError`. If no block is delimited by ```, `code_valid` = `false`.
- `finish_reason` = `stop` (neither truncation `length`, nor tool call `tool_call`).
- `prompt_tokens` and `completion_tokens` present via the server `usage`; otherwise `completion_tokens` = number of output chunks, source `approximation: chunks de sortie`.
- `prefill_tokens_per_second` = `prompt_tokens / ttft_seconds` (if `ttft_seconds` > 0).
- `decode_tokens_per_second` = `completion_tokens / generation_seconds` (if `generation_seconds` > 0).
- `error` absent, no truncation in the summary.

## 4. `agent_code_python` — limit `--agent-max-tokens` (default 2048), with the `edit_file` tool provided

**Textual description:**
Verify that the model correctly uses the `edit_file` tool to resolve a `TODO` in a Python file: it must call the tool with exact `path`, `old_str` and `new_str`, and the resulting edit must actually resolve the TODO.

**Technical description:**
- Messages: system `SYSTEM` + user `Contexte du projet:` + `CODE_CONTEXT` (`src/utils.py` with the `unique_names` TODO) + `CODE_TASK` (implement `unique_names` ignoring case and spaces, keeping the first original form and the order; mandatory use of `edit_file`).
- Tool declared: `edit_file(path, old_str, new_str)`, all three fields required.
- Output limit: `--agent-max-tokens` (default 2048).
- Validation 1 `tool_call_valid`: at least one `edit_file` call whose JSON arguments contain `path`, `old_str` and `new_str`.
- Validation 2 `edit_applied_valid`: `_verify_edit_file` applies `original.replace(old_str, new_str)` to the original context and checks that `TODO` no longer appears. Conditions: `old_str` present exactly once in the original, `old_str`/`new_str` strings, `path` non-empty.

**Expected result data:**
- `tool_call_valid` = `true`.
- `edit_applied_valid` = `true`: after applying the edit, `TODO` absent from the modified context.
- `finish_reason` = `stop`, `error` absent.
- No failure and no truncation in the summary (`Validation` column: `N/N`).

## 5. `agent_code_rust` — limit `--agent-max-tokens` (default 2048)

**Textual description:**
Same goal as `agent_code_python`: call `edit_file` with the right arguments and resolve the `TODO`, this time in a Rust file (`src/utils.rs`, function `unique_names`).

**Technical description:**
Identical to `agent_code_python` (same system message, same `edit_file` tool, same limit); only `CODE_CONTEXT_RUST` and `CODE_TASK_RUST` change: the context is a `.rs` file and the task targets `src/utils.rs`.

**Expected result data:**
Identical to `agent_code_python`: `tool_call_valid` = `true`, `edit_applied_valid` = `true` (TODO resolved), `finish_reason` = `stop`, no error, no truncation.

## 6. `agent_code_linux` — limit `--agent-max-tokens` (default 2048)

**Textual description:**
Same goal as `agent_code_python`, in a Bash script (`src/utils.sh`, function `unique_names`).

**Technical description:**
Identical to `agent_code_python`; only `CODE_CONTEXT_LINUX` and `CODE_TASK_LINUX` change: Bash context and task targeting `src/utils.sh`.

**Expected result data:**
Identical to `agent_code_python`: `tool_call_valid` = `true`, `edit_applied_valid` = `true`, `finish_reason` = `stop`, no error, no truncation.

## 7. `agent_code_powershell` — limit `--agent-max-tokens` (default 2048)

**Textual description:**
Same goal as `agent_code_python`, in a PowerShell script (`src/utils.ps1`, function `Get-UniqueNames`).

**Technical description:**
Identical to `agent_code_python`; only `CODE_CONTEXT_PS` and `CODE_TASK_PS` change: PowerShell context and task targeting `src/utils.ps1`.

**Expected result data:**
Identical to `agent_code_python`: `tool_call_valid` = `true`, `edit_applied_valid` = `true`, `finish_reason` = `stop`, no error, no truncation.

## 8. `agent_git` — limit `--agent-max-tokens` (default 2048), with the `run_git` tool provided

**Textual description:**
Verify that the model commits a modification with a conventional message via the `run_git` tool: the command, executed in a throwaway repository, must produce a commit and a clean status.

**Technical description:**
- Messages: system `SYSTEM` + user `Contexte du projet:` + `GIT_CONTEXT` (existing repository, uncommitted modification in `src/utils.py`) + `GIT_TASK` (commit with the message `feat: ajouter la fonction`, mandatory use of `run_git`).
- Tool declared: `run_git(command, cwd)`, `command` required.
- Output limit: `--agent-max-tokens` (default 2048).
- Validation 1 `tool_call_valid`: at least one `run_git` call whose JSON arguments contain `command`.
- Validation 2 `edit_applied_valid`: `_verify_git_command` creates a throwaway repository (`git init`, commit `init`, modification of `src/utils.py`), executes the command via `sh -c`, then verifies with `git log -1 --format=%s` and `git status --porcelain`.

**Expected result data:**
- `tool_call_valid` = `true`.
- `edit_applied_valid` = `true`: after executing the command, `git status --porcelain` is empty (commit produced, nothing pending).
- `finish_reason` = `stop`, `error` absent.
- No failure and no truncation in the summary.

## Summary and ranking

`print_report` groups executions by (target, test) and displays, per group, the medians: TTFT, tok/s throughput, output tokens. The `Validation` column shows `N/N` (N valid runs out of N), `ERREUR` (no valid run) or `†` (at least one truncated run, `finish_reason: length`).

`print_throughput_ranking` ranks models by weighted average throughput (Σ `completion_tokens` / Σ `generation_seconds`, all tests combined except `ttft_simple`):
- **Group 1** — models that passed all tests (except `ttft_simple` and `prompt_long`, except truncated runs, without validation failure).
- **Group 2** — the others.

`--output` writes a detailed JSON: per run `{target, model, test, run, ttft_seconds, generation_seconds, prompt_tokens, completion_tokens, prefill_tokens_per_second, decode_tokens_per_second, finish_reason, code_valid, tool_call_valid, edit_applied_valid, token_count_source, error}`, plus one flat entry per validation `{target, model, test, run, validation, resultat}`. `--log-invalid` writes the full responses of failed runs to `invalid_responses.json`.
