"""Rebuild descriptive Markdown tables and stage counts from recorded results."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import mean

from shift_solver.benchmarks.analysis import summarise


def number(value, digits=3):
    return "—" if value is None else f"{value:.{digits}f}"


def tables(data: dict) -> str:
    summary = summarise(data["runs"], data["manifest"]["planned_cases"])
    lines = ["# Recorded descriptive summaries", "", "Runtime is completed algorithm calls, including unknown outcomes, in seconds. Quality statistics use valid schedules only. No process timeout is treated as zero runtime or zero coverage.", "",
             "| Size | Regime | Algorithm | Completed / attempts | Valid schedules | Time min / median / p95 / max (s) | Coverage mean / median (%) | Retention mean / median (%) | Coverage / retention proof rate (%) | Unknown overall | External cancellations | Validation failures |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for g in summary["groups"]:
        stats = g["algorithm_seconds"]
        time = " / ".join(number(stats[k]) for k in ("min", "median", "p95", "max"))
        quality = []
        for field in ("coverage_fraction", "retention_fraction"):
            quality.append(" / ".join(number(g[field][k] * 100 if g[field][k] is not None else None, 2) for k in ("mean", "median")))
        proofs = " / ".join(number(g[k] * 100 if g[k] is not None else None, 1)
                            for k in ("coverage_proof_rate", "retention_proof_rate"))
        lines.append(f'| {g["size"]} | {g["regime"]} | {g["algorithm"]} | {g["completed"]}/{g["attempts"]} | {g["valid_schedules"]} | {time} | {quality[0]} | {quality[1]} | {proofs} | {g["unknown_count"]} | {g["external_timeout_count"]} | {g["validation_failures"]} |')
    lines += ["", "p95: type 7, interpolation at `(n-1)*0.95`. Retention above is descriptive for available schedules; use the matched comparisons below to compare stability. Proof rates use completed calls (including unknown outcomes); greedy proof rates are not applicable.", "",
              "| Size | Baseline | Both valid / attempted pairs | Recovery coverage wins / ties / losses | Equal-coverage pairs | Retention wins / ties / losses | Mean retention baseline → recovery (%) at equal coverage |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for size in sorted({r["size"] for r in summary["comparisons"]}):
        for baseline in ("fresh", "greedy"):
            pairs = [r for r in summary["comparisons"] if r["size"] == size and r["baseline"] == baseline]
            valid = [r for r in pairs if r["both_valid"]]
            equal = [r for r in pairs if r["equal_coverage"]]
            coverage = [sum(r["coverage_delta"] > 0 for r in valid), sum(r["coverage_delta"] == 0 for r in valid), sum(r["coverage_delta"] < 0 for r in valid)]
            retention = [sum(r["retained_delta_at_equal_coverage"] > 0 for r in equal), sum(r["retained_delta_at_equal_coverage"] == 0 for r in equal), sum(r["retained_delta_at_equal_coverage"] < 0 for r in equal)]
            percentages = (f'{mean(r["baseline_retention_at_equal_coverage"] for r in equal)*100:.2f} → {mean(r["recovery_retention_at_equal_coverage"] for r in equal)*100:.2f}' if equal else "—")
            lines.append(f'| {size} | {baseline} | {len(valid)}/{len(pairs)} | {" / ".join(map(str,coverage))} | {len(equal)} | {" / ".join(map(str,retention))} | {percentages} |')
    lines += ["", "Unavailable solutions are not counted as a coverage win or loss. A retention win requires equal filled-position counts and two independently valid schedules.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.results.read_text())
    args.output.write_text(tables(data))
    counts = {"coverage": Counter(), "retention": Counter()}
    for row in data["runs"]:
        if row["algorithm"] != "recovery":
            continue
        if row["outcome"] != "completed":
            for counter in counts.values():
                counter["unavailable"] += 1
            continue
        with gzip.open(args.results.parent / row["raw_file"], "rt") as stream:
            raw = json.load(stream)
        for stage, counter in counts.items():
            counter[raw["stages"][stage]["status"] or "not_run"] += 1
    args.output.with_suffix(".stages.json").write_text(json.dumps(counts, indent=2) + "\n")


if __name__ == "__main__":
    main()
