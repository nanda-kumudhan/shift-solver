"""One resource-limited measurement subprocess; no database or HTTP imports."""

import argparse
import gzip
import json
from pathlib import Path
import resource


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("algorithm", choices=("initial", "initial-greedy", "greedy", "fresh", "recovery"))
    parser.add_argument("budget", type=float)
    parser.add_argument("memory_mib", type=int)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_AS, (args.memory_mib * 1024**2,) * 2)
    from shift_solver.benchmarks.measure import measure
    from shift_solver.recovery_models import RecoveryRequest
    with gzip.open(args.input, "rt") as stream:
        request = RecoveryRequest.model_validate(json.load(stream))
    result = measure(request, args.algorithm, args.budget)
    args.output.write_text(json.dumps(result, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
