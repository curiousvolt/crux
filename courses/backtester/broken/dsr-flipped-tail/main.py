"""Command dispatch only. Each command lives in the module for its stage."""
import sys

from backtest import run_backtest
from bars import run_bars
from classify import run_gate, run_predict
from costs import run_costs
from dsr import run_dsr
from event_loop import run_event_loop
from features import run_features
from labels import run_labels
from metrics import run_metrics
from orders import run_orders
from pipeline import run_pipeline
from portfolio import run_portfolio
from ridge import run_ridge
from sizing import run_size
from splits import run_plan, run_splits

COMMANDS = {
    "bars": run_bars,
    "metrics": run_metrics,
    "run": run_event_loop,
    "portfolio": run_portfolio,
    "costs": run_costs,
    "orders": run_orders,
    "backtest": run_backtest,
    "features": run_features,
    "labels": run_labels,
    "splits": run_splits,
    "plan": run_plan,
    "ridge": run_ridge,
    "predict": run_predict,
    "gate": run_gate,
    "size": run_size,
    "dsr": run_dsr,
    "pipeline": run_pipeline,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("usage: main.py COMMAND ARGS...  commands: " + " ".join(COMMANDS), file=sys.stderr)
        return 2
    try:
        COMMANDS[sys.argv[1]](sys.argv[2:])
    except (ValueError, KeyError, OSError, IndexError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
