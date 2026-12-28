# LLmBench

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Stars](https://img.shields.io/github/stars/BaramoK/LLmBench?style=social)

[Français](README.md) | **English**

LLM benchmark oriented toward code agents: measures TTFT, decode throughput and
output validity (Python code, `edit_file` tool call) against remote
OpenAI-compatible targets, then summarizes with medians.

## Composition

- `BenchAll.py` — active benchmark: scenarios, validations and median summary.
- `archives/Bench.py`, `archives/BenchCode.py` — old versions (single-test,
  fixed widths), kept for reference; do not use them for rendering fixes.
- `targets.json` — target configuration (base_url, model, token); ignored by
  git because it contains API keys.
- `sync_targets.py` — syncs a targets file from a base URL:
  `python3 sync_targets.py --url <base_url> --targets <file>`; the model list
  returned by `GET {base_url}/models` is authoritative.
- `.agent-notes/repo-map.md` — repository map: tree, conventions, entry points.

## Prerequisites

Python 3.10+ and a single runtime dependency:

```bash
python -m pip install openai
python3 BenchAll.py --help  # CLI options
```

## Configuration

Targets are defined in `targets.json` (copy `targets _examle.json`):

```json
[
  {
    "name": "glm-5.3-flash",
    "base_url": "https://api.mammouth.ai/v1",
    "model": "glm-5.3-flash",
    "token": "..."
  }
]
```

Fields:

- `base_url` — OpenAI-compatible endpoint (required).
- `model` — model identifier at the target (required).
- `name` — target label in reports; default: the value of `model`.
- `token` — per-target API key (legacy alias: `api_key`). When absent, the key
  is `x` — useful for a local target without authentication.

## Test scenarios

The benchmark runs a warm-up then seven tests. For the full detail (exact prompts
sent, `edit_file` tool, validations and summary): see [TESTS.en.md](TESTS.en.md).

| Test | Goal | Measure |
| --- | --- | --- |
| `warmup` | run 0, not counted in the summary | — |
| `ttft_simple` | short prompt | TTFT |
| `prompt_long` | long prompt (~5 k tokens of context) | decode throughput |
| `agent_code_python` | file modification via the `edit_file` tool | tool call validity |
| `agent_code_rust` | same, Rust file | tool call validity |
| `agent_code_linux` | same, bash script | tool call validity |
| `agent_code_powershell` | same, PowerShell script | tool call validity |
| `agent_git` | git operation via the `run_git` tool | tool call validity + effective git command |

All tests run with streaming and `temperature=0`; a target in error does not
stop the others.

## Derived metrics

- **TTFT**: time of the first output chunk (text, `reasoning_content` or tool
  arguments) minus the request start.
- **decode tok/s**: `completion_tokens / (end − first chunk)`.
- **prefill tok/s**: `prompt_tokens / ttft`.

## Usage

```bash
python3 BenchAll.py                          # default targets from targets.json
python3 BenchAll.py --dry-run                # validate config without model calls
python3 BenchAll.py --runs 3 --output results.json
python3 BenchAll.py --targets targets_Remote_API.json    # pick another targets file
python3 BenchAll.py --targets targets_Local_API.json
```

Options:

| Option | Default | Effect |
| --- | --- | --- |
| `--targets` | `targets.json` (next to the script) | Targets configuration file; lets you choose between `targets_Local_API.json` and `targets_Remote_API.json`: `--targets targets_Remote_API.json` |
| `--runs` | `1` | Repetitions per test; the summary takes the median |
| `--max-tokens` | `1024` | Output limit for the long prompt |
| `--agent-max-tokens` | `2048` | Output limit for the `agent_code_*` tests |
| `--api-key` | per-target key | Overrides the key for all targets |
| `--output` | — | Writes the detailed results as JSON: `results` (dataclass `Result` per run), `validations` (one entry per validation: test, validation, result) and `classement` |
| `--dry-run` | — | Validates and prints the targets, without contacting the models |

Output: one line per run during execution, then the median summary;
`--output` adds the full detail (dataclass `Result`: target, model, test,
run, tokens, throughput, validations, `finish_reason`, error). Exit codes:
`0` success;
`2` configuration, argument or write error.

## Archived versions

Two old scripts are kept in `archives/` — unmaintained, useful only to compare
old measurements.

### `archives/BenchCode.py`

Four single-turn tasks (`TASKS`), each sent with the same system message —
`"Tu es un agent de code expert. Tu réponds avec du code correct et concis. Mets le
code dans des blocs ```python. N'ajoute pas d'explications inutiles."`:

````text
gen_courte : Écris une fonction Python `is_palindrome(s: str) -> bool` avec tests pytest.

gen_longue : Écris un module Python complet implémentant un LRU cache thread-safe
             avec TTL, statistiques de hit/miss, docstrings et tests pytest.

refactor   : Voici un fichier :
             ```python
             def helper_0(x): ...
             ```
             Refactore-le en une seule fonction paramétrée `helper(x, i)`
             et donne le fichier complet résultant.

debug      : Ce code plante, corrige-le et explique en une phrase :
             ```python
             def avg(xs):
                 return sum(xs) / len(xs)
             print(avg([]))
             ```
````

The two other scenarios:

- `tool_call` (same system message):
  ```text
  Dans le fichier src/utils.py, remplace `return x + 1` par `return x + 2`
  en utilisant l'outil edit_file.
  ```
- `multi_tour_1..4` — project context + `BIG_FILE`, then 4 cumulative relaunches
  that reveal the prefix cache efficiency:
  ```text
  Ajoute une fonction `helper_sum(xs)`.
  Ajoute des tests pour `helper_sum`.
  Ajoute le typage complet.
  Ajoute une docstring Google style.
  ```

The warm-up sends `"Écris hello world en Python."` (64 tokens, not counted).

### `archives/Bench.py`

Single-request smoke test, one prompt, no report:

```text
Explique la relativité en 300 mots.
```