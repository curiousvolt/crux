"""Agent energy calculator: python main.py COMMAND ..."""
import sys

from agent import run_cache, run_cache_energy, run_loop
from choose import run_choose, run_quality
from compare import run_batch, run_compare
from designs import run_design
from energy import run_call, run_context, run_task
from fit import run_fit, run_score
from measure import run_measure

COMMANDS = {
    "measure": run_measure, "context": run_context, "call": run_call, "task": run_task,
    "fit": run_fit, "score": run_score, "loop": run_loop, "cache": run_cache,
    "cache-energy": run_cache_energy, "design": run_design, "batch": run_batch, "compare": run_compare,
    "quality": run_quality, "choose": run_choose,
}

if __name__ == "__main__":
    command, *arguments = sys.argv[1:] or [""]
    if command not in COMMANDS:
        sys.exit(f"Unknown command: {command}")
    COMMANDS[command](arguments)
