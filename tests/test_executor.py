"""Tests for config_parser and task_executor."""

import asyncio
import json
import os
import tempfile
import pytest
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config_parser import parse_config, validate_config
from task_executor import run_task, execute_all


# --- Config Parser Tests ---

class TestConfigParser:
    def test_parse_yaml(self, tmp_path):
        cfg = tmp_path / "test.yaml"
        cfg.write_text("""
max_parallelism: 2
tasks:
  - name: t1
    command: echo hi
    timeout_sec: 5
    retry_count: 0
""")
        result = parse_config(str(cfg))
        assert result["max_parallelism"] == 2
        assert len(result["tasks"]) == 1
        assert result["tasks"][0]["name"] == "t1"

    def test_parse_json(self, tmp_path):
        cfg = tmp_path / "test.json"
        cfg.write_text(json.dumps({
            "max_parallelism": 3,
            "tasks": [{"name": "j1", "command": "echo json"}]
        }))
        result = parse_config(str(cfg))
        assert result["max_parallelism"] == 3
        assert result["tasks"][0]["command"] == "echo json"

    def test_defaults_applied(self, tmp_path):
        cfg = tmp_path / "test.yaml"
        cfg.write_text("""
tasks:
  - name: t1
    command: echo hi
""")
        result = parse_config(str(cfg))
        assert result["max_parallelism"] == 4
        assert result["tasks"][0]["timeout_sec"] == 60
        assert result["tasks"][0]["retry_count"] == 0
        assert result["tasks"][0]["env_vars"] == {}

    def test_missing_file(self):
        with pytest.raises(FileNotFoundError):
            parse_config("/nonexistent/path.yaml")

    def test_missing_tasks(self):
        with pytest.raises(ValueError, match="tasks"):
            validate_config({"max_parallelism": 1})

    def test_empty_tasks(self):
        with pytest.raises(ValueError, match="empty"):
            validate_config({"tasks": []})

    def test_invalid_parallelism(self):
        with pytest.raises(ValueError, match="max_parallelism"):
            validate_config({"max_parallelism": -1, "tasks": [{"name": "t", "command": "echo"}]})

    def test_missing_name(self):
        with pytest.raises(ValueError, match="name"):
            validate_config({"tasks": [{"command": "echo"}]})

    def test_invalid_timeout(self):
        with pytest.raises(ValueError, match="timeout_sec"):
            validate_config({"tasks": [{"name": "t", "command": "echo", "timeout_sec": -5}]})


# --- Task Executor Tests ---

class TestTaskExecutor:
    def test_simple_success(self):
        task = {"name": "echo", "command": "echo hello", "timeout_sec": 10, "retry_count": 0, "env_vars": {}}
        result = asyncio.run(run_task(task))
        assert result["status"] == "succeeded"
        assert result["exit_code"] == 0
        assert "hello" in result["stdout"]
        assert result["attempts"] == 1

    def test_failure(self):
        task = {"name": "fail", "command": "exit 1", "timeout_sec": 10, "retry_count": 0, "env_vars": {}}
        result = asyncio.run(run_task(task))
        assert result["status"] == "failed"
        assert result["exit_code"] == 1

    def test_timeout(self):
        task = {"name": "slow", "command": "sleep 30", "timeout_sec": 1, "retry_count": 0, "env_vars": {}}
        result = asyncio.run(run_task(task))
        assert result["status"] == "failed"
        assert "Timed out" in result["stderr"]

    def test_retry_then_fail(self):
        task = {"name": "retry-fail", "command": "exit 1", "timeout_sec": 10, "retry_count": 1, "env_vars": {}}
        result = asyncio.run(run_task(task))
        assert result["status"] == "failed"
        assert result["attempts"] == 2

    def test_env_vars(self):
        task = {"name": "env", "command": "echo $TEST_VAR", "timeout_sec": 10, "retry_count": 0, "env_vars": {"TEST_VAR": "works"}}
        result = asyncio.run(run_task(task))
        assert result["status"] == "succeeded"
        assert "works" in result["stdout"]

    def test_execute_all(self):
        config = {
            "max_parallelism": 2,
            "tasks": [
                {"name": "t1", "command": "echo one", "timeout_sec": 10, "retry_count": 0, "env_vars": {}},
                {"name": "t2", "command": "echo two", "timeout_sec": 10, "retry_count": 0, "env_vars": {}},
                {"name": "t3", "command": "echo three", "timeout_sec": 10, "retry_count": 0, "env_vars": {}},
            ]
        }
        output = asyncio.run(execute_all(config))
        assert output["total"] == 3
        assert output["succeeded"] == 3
        assert output["failed"] == 0
        assert "executed_at" in output
        assert len(output["results"]) == 3

    def test_execute_all_mixed(self):
        config = {
            "max_parallelism": 4,
            "tasks": [
                {"name": "ok", "command": "echo ok", "timeout_sec": 10, "retry_count": 0, "env_vars": {}},
                {"name": "bad", "command": "exit 1", "timeout_sec": 10, "retry_count": 0, "env_vars": {}},
            ]
        }
        output = asyncio.run(execute_all(config))
        assert output["total"] == 2
        assert output["succeeded"] == 1
        assert output["failed"] == 1
