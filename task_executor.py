"""Multi-task parallel executor with retry logic and structured output."""

import asyncio
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

from config_parser import parse_config

# Global shutdown flag
_shutdown = False


def _handle_signal(signum, frame):
    global _shutdown
    _shutdown = True


signal.signal(signal.SIGINT, _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)


async def run_task(task: dict) -> dict:
    """Run a single task with retry and timeout logic."""
    name = task["name"]
    command = task["command"]
    timeout_sec = task["timeout_sec"]
    retry_count = task["retry_count"]
    env_vars = task.get("env_vars", {})

    env = os.environ.copy()
    env.update({str(k): str(v) for k, v in env_vars.items()})

    result = {
        "name": name,
        "command": command,
        "attempts": 0,
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "status": "failed",
        "started_at": None,
        "finished_at": None,
    }

    for attempt in range(retry_count + 1):
        if _shutdown:
            result["status"] = "cancelled"
            result["stderr"] = "Shutdown requested"
            break

        result["attempts"] = attempt + 1
        result["started_at"] = datetime.now(timezone.utc).isoformat()

        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_sec
            )
            result["exit_code"] = proc.returncode
            result["stdout"] = stdout.decode(errors="replace")
            result["stderr"] = stderr.decode(errors="replace")
            result["finished_at"] = datetime.now(timezone.utc).isoformat()

            if proc.returncode == 0:
                result["status"] = "succeeded"
                break
        except asyncio.TimeoutError:
            result["exit_code"] = -1
            result["stderr"] = f"Timed out after {timeout_sec}s"
            result["finished_at"] = datetime.now(timezone.utc).isoformat()
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
        except Exception as e:
            result["exit_code"] = -1
            result["stderr"] = str(e)
            result["finished_at"] = datetime.now(timezone.utc).isoformat()

        # Exponential backoff before retry (skip on last attempt)
        if attempt < retry_count and not _shutdown:
            backoff = min(2 ** attempt, 30)
            await asyncio.sleep(backoff)

    return result


async def execute_all(config: dict) -> dict:
    """Execute all tasks with bounded parallelism."""
    tasks = config["tasks"]
    max_p = config["max_parallelism"]
    semaphore = asyncio.Semaphore(max_p)

    async def sem_task(task):
        async with semaphore:
            return await run_task(task)

    started = datetime.now(timezone.utc)
    results = await asyncio.gather(*(sem_task(t) for t in tasks))
    finished = datetime.now(timezone.utc)

    succeeded = sum(1 for r in results if r["status"] == "succeeded")
    failed = len(results) - succeeded

    return {
        "executed_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_sec": round((finished - started).total_seconds(), 3),
        "total": len(results),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }


def main():
    if len(sys.argv) < 2:
        print("Usage: python task_executor.py <config.yaml|config.json>", file=sys.stderr)
        sys.exit(1)

    config_path = sys.argv[1]
    config = parse_config(config_path)
    output = asyncio.run(execute_all(config))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
