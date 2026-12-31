"""Tests unitaires : fonctions pures du package, sans réseau ni modèle."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from llmbench.targets import load_targets
from llmbench.utils import short_model
from llmbench.report import median, compute_throughput_ranking
from llmbench.validate import contains_valid_python, verify_edit_file
from llmbench.bench import Result
from llmbench.sync import sync_file


FIXTURES = Path(__file__).parent / "fixtures"


class TestLoadTargets:
    def test_valid(self, tmp_path):
        p = tmp_path / "t.json"
        p.write_text(json.dumps([{"base_url": "http://x/v1", "model": "m", "token": "s"}]))
        out = load_targets(p)
        assert out == [{"name": "m", "base_url": "http://x/v1", "model": "m", "api_key": "s"}]

    def test_empty_list_raises(self, tmp_path):
        p = tmp_path / "t.json"
        p.write_text("[]")
        with pytest.raises(ValueError):
            load_targets(p)

    def test_missing_base_url_raises(self, tmp_path):
        p = tmp_path / "t.json"
        p.write_text(json.dumps([{"model": "m"}]))
        with pytest.raises(ValueError):
            load_targets(p)


class TestShortModel:
    def test_hf_id_shortened(self):
        assert short_model("hf:owner/repo-GGUF/file-quant.gguf") == "owner/file-quant"

    def test_plain_model_unchanged(self):
        assert short_model("gpt-4o") == "gpt-4o"


class TestMedian:
    def test_median_of_values(self):
        assert median([1, 2, 3]) == 2

    def test_all_none(self):
        assert median([None, None]) is None

    def test_filters_none(self):
        assert median([None, 5]) == 5


class TestContainsValidPython:
    def test_valid_block(self):
        assert contains_valid_python("```python\ndef f():\n    return 1\n```") is True

    def test_invalid_syntax(self):
        details: list[str] = []
        assert contains_valid_python("```python\ndef f(:\n```", details) is False
        assert details

    def test_no_block(self):
        details: list[str] = []
        assert contains_valid_python("rien du tout", details) is False
        assert details


class TestVerifyEditFile:
    def test_resolves_todo(self):
        args = {"path": "src/utils.py",
                "old_str": "    # TODO: preserve the first occurrence and normalized spelling\n    return names",
                "new_str": "    return list(dict.fromkeys(names))"}
        assert verify_edit_file("agent_code_python", args) is True

    def test_todo_not_resolved(self):
        args = {"path": "src/utils.py", "old_str": "return names", "new_str": "return []"}
        assert verify_edit_file("agent_code_python", args) is False


class TestSyncFile:
    def test_preserves_existing_token_and_adds_new(self):
        existing = [{"model": "old", "base_url": "http://x/v1", "token": "secret"}]
        out = sync_file(["old", "new"], "http://x/v1", existing)
        assert out[0]["token"] == "secret"
        assert out[1] == {"name": "new", "base_url": "http://x/v1", "model": "new"}


class TestRanking:
    def test_empty(self):
        assert compute_throughput_ranking([]) == {"ok": [], "exclu": []}