"""Supervisor entry point for the packaged evaluation harness."""
import argparse
import json

from .evaluation import evaluate
from .store import Store


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluate enrolled consenting subjects against private ground truth.")
    parser.add_argument("--data", default="data", help="Directory containing enrolled subject records")
    parser.add_argument("--truth", required=True, help="Private ground-truth JSON, kept outside discovery inputs")
    parser.add_argument("--mode", choices=("live", "offline"), default="offline")
    parser.add_argument("--cache", default="data/receipts", help="Public response receipt directory")
    parser.add_argument("--out", default="data/evaluation")
    args = parser.parse_args(argv)
    result = evaluate(Store(args.data), args.truth, args.cache, args.mode, args.out)
    print(json.dumps({"synthetic": result["synthetic"], "cohort_size": result["cohort_size"],
                      "metrics": result["metrics"]["full"]}, indent=2))


if __name__ == "__main__":
    main()
