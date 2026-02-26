"""YAML/JSON configuration parser for task definitions."""

import json
import yaml
from pathlib import Path


def parse_config(path: str) -> dict:
    """Parse a YAML or JSON config file and return validated config dict."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    raw = p.read_text()

    if p.suffix in (".yaml", ".yml"):
        config = yaml.safe_load(raw)
    elif p.suffix == ".json":
        config = json.loads(raw)
    else:
        # Try YAML first, fall back to JSON
        try:
            config = yaml.safe_load(raw)
        except yaml.YAMLError:
            config = json.loads(raw)

    return validate_config(config)


def validate_config(config: dict) -> dict:
    """Validate and normalize the config structure."""
    if not isinstance(config, dict):
        raise ValueError("Config must be a mapping")

    if "tasks" not in config or not isinstance(config["tasks"], list):
        raise ValueError("Config must contain a 'tasks' list")

    if len(config["tasks"]) == 0:
        raise ValueError("Tasks list must not be empty")

    max_p = config.get("max_parallelism", 4)
    if not isinstance(max_p, int) or max_p < 1:
        raise ValueError("max_parallelism must be a positive integer")
    config["max_parallelism"] = max_p

    for i, task in enumerate(config["tasks"]):
        if not isinstance(task, dict):
            raise ValueError(f"Task {i} must be a mapping")
        if "name" not in task or "command" not in task:
            raise ValueError(f"Task {i} must have 'name' and 'command'")
        task.setdefault("timeout_sec", 60)
        task.setdefault("retry_count", 0)
        task.setdefault("env_vars", {})

        if not isinstance(task["timeout_sec"], (int, float)) or task["timeout_sec"] <= 0:
            raise ValueError(f"Task '{task['name']}': timeout_sec must be positive")
        if not isinstance(task["retry_count"], int) or task["retry_count"] < 0:
            raise ValueError(f"Task '{task['name']}': retry_count must be non-negative")
        if not isinstance(task["env_vars"], dict):
            raise ValueError(f"Task '{task['name']}': env_vars must be a mapping")

    return config
