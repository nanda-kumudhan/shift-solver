"""Render descriptive charts from recorded outcomes, without running any solvers."""

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
from statistics import mean

from shift_solver.benchmarks.analysis import describe, summarise

LABELS = {"greedy": "Greedy", "fresh": "Fresh CP-SAT", "recovery": "Recovery"}
COLOURS = {"greedy": "#64748b", "fresh": "#2563eb", "recovery": "#15803d"}


def plot(results: Path, output: Path):
    # Use a non-interactive backend and keep font caches inside the caller's output.
    output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib-cache"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    data = json.loads(results.read_text())
    rows = [r for r in data["runs"] if not r["algorithm"].startswith("initial")]
    sizes = [s for s in ("small", "medium", "large", "stress", "custom", "fixture") if any(r["size"] == s for r in rows)]
    regimes = sorted({r["regime"] for r in rows})
    summary = summarise(rows)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "axes.axisbelow": True, "grid.alpha": 0.2,
                         "font.family": "DejaVu Sans", "savefig.dpi": 160})

    def save(fig, name, caption):
        fig.text(0.02, 0.015, caption, fontsize=8, color="#475569")
        fig.tight_layout(rect=(0, 0.07, 1, 0.95))
        fig.savefig(output / (name + ".png"), facecolor="white")
        plt.close(fig)

    fig, axes = plt.subplots(1, len(regimes), figsize=(6 * len(regimes), 4.8), squeeze=False)
    for ax, regime in zip(axes[0], regimes):
        for index, algorithm in enumerate(LABELS):
            values = [[r["coverage_fraction"] * 100 for r in rows if r["size"] == size and r["regime"] == regime
                       and r["algorithm"] == algorithm and r.get("validation_valid") is True] for size in sizes]
            x = [i + (index - 1) * 0.25 for i in range(len(sizes))]
            bars = ax.bar(x, [mean(v) if v else math.nan for v in values], width=0.24,
                          color=COLOURS[algorithm], label=LABELS[algorithm])
            for point, bar, v in zip(x, bars, values):
                if v:
                    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, f"n={len(v)}", ha="center", fontsize=7)
                else:
                    ax.text(point, 3, "n=0\nno result", ha="center", fontsize=7)
        ax.set(title=regime.title(), ylabel="Mean staffing coverage (%)", xticks=range(len(sizes)), xticklabels=sizes, ylim=(0, 112), xlim=(-0.6, len(sizes)-0.4))
        ax.legend(loc="upper center", ncol=3, frameon=False, fontsize=8)
    fig.suptitle("Synthetic staffing coverage")
    save(fig, "coverage", "Valid schedules only; no result is not plotted as zero coverage. n = algorithm runs; regimes and sizes remain separate.")

    fig, axes = plt.subplots(len(regimes), 2, figsize=(12, 4 * len(regimes)), squeeze=False)
    for row_index, regime in enumerate(regimes):
        for col, baseline in enumerate(("fresh", "greedy")):
            ax = axes[row_index, col]
            for offset, field, label, colour in ((-0.15, "baseline_retention_at_equal_coverage", LABELS[baseline], COLOURS[baseline]),
                                                (0.15, "recovery_retention_at_equal_coverage", "Recovery", COLOURS["recovery"])):
                values = [[r[field] * 100 for r in summary["comparisons"] if r["regime"] == regime and r["size"] == size
                           and r["baseline"] == baseline and r["equal_coverage"]] for size in sizes]
                bars = ax.bar([i + offset for i in range(len(sizes))], [mean(v) if v else math.nan for v in values],
                              width=0.29, label=label, color=colour)
                for bar, v in zip(bars, values):
                    ax.text(bar.get_x()+bar.get_width()/2, (bar.get_height() + 1) if v else 3,
                            f"n={len(v)}", ha="center", fontsize=7)
            ax.set(title=f"{regime.title()} · versus {LABELS[baseline]}", ylabel="Mean original assignments retained (%)",
                   xticks=range(len(sizes)), xticklabels=sizes, ylim=(0, 112), xlim=(-0.6, len(sizes)-0.4))
            ax.legend(loc="upper center", ncol=2, frameon=False, fontsize=8)
    fig.suptitle("Retention only where both schedules are valid and coverage is equal")
    save(fig, "retention", "Each pair uses the same original schedule and disruption. Different-coverage and unavailable solutions are excluded, with n shown.")

    fig, axes = plt.subplots(1, len(regimes), figsize=(6 * len(regimes), 4.8), squeeze=False)
    for ax, regime in zip(axes[0], regimes):
        for index, algorithm in enumerate(LABELS):
            values = [[r["algorithm_seconds"] for r in rows if r["size"] == size and r["regime"] == regime
                       and r["algorithm"] == algorithm and r["outcome"] == "completed"] for size in sizes]
            stats = [describe(v) for v in values]
            x = [i + (index-1)*0.08 for i in range(len(sizes))]
            ax.plot(x, [s["median"] if s["n"] else math.nan for s in stats], marker="o", label=LABELS[algorithm], color=COLOURS[algorithm])
            ax.plot(x, [s["p95"] if s["n"] else math.nan for s in stats], linestyle="--", color=COLOURS[algorithm], alpha=0.65)
        counts = ["/".join(str(sum(r["size"] == size and r["regime"] == regime and r["algorithm"] == a and r["outcome"] == "completed" for r in rows)) for a in LABELS) for size in sizes]
        ax.set(title=regime.title(), ylabel="Algorithm time (seconds, log scale)", yscale="log",
               xticks=range(len(sizes)), xticklabels=[f"{s}\n{n}" for s,n in zip(sizes, counts)])
        ax.legend()
    fig.suptitle("Runtime by synthetic workload · solid median, dashed 95th percentile")
    save(fig, "runtime", "n: Greedy/Fresh/Recovery. Large calls include unknowns and survivor fallbacks; see outcomes. Cancellations excluded. This is not HTTP latency.")

    modes = [m for m in ("single", "multiple", "partial", "reduced", "scarce", "unaffected") if any(r.get("mode") == m for r in rows)]
    fig, axes = plt.subplots(1, len(sizes), figsize=(5 * len(sizes), 4.8), squeeze=False)
    for ax, size in zip(axes[0], sizes):
        for index, algorithm in enumerate(LABELS):
            values = [[r["unfilled"] for r in rows if r["size"] == size and r["mode"] == mode
                       and r["algorithm"] == algorithm and r.get("validation_valid") is True] for mode in modes]
            ax.bar([i + (index-1)*0.25 for i in range(len(modes))], [mean(v) if v else math.nan for v in values], width=0.24, label=LABELS[algorithm], color=COLOURS[algorithm])
        counts = ["/".join(str(sum(r["size"] == size and r["mode"] == mode and r["algorithm"] == a and r.get("validation_valid") is True for r in rows)) for a in LABELS) for mode in modes]
        ax.set(title=size.title(), ylabel="Mean unfilled positions", xticks=range(len(modes)), xticklabels=[f"{m}\n{n}" for m,n in zip(modes, counts)], ylim=(0, None))
        ax.tick_params(axis="x", rotation=35)
        ax.set_ylim(0, max(1.0, ax.get_ylim()[1] * 1.18))
        ax.legend(loc="upper center", ncol=3, frameon=False, fontsize=8)
    fig.suptitle("Remaining shortages by disruption type")
    save(fig, "shortages", "n below modes: Greedy/Fresh/Recovery. Each size combines its seed/regime mix; missing solutions are excluded. Modes differ in duration and worker count.")

    fig, ax = plt.subplots(figsize=(12, 5))
    groups = [(size, algorithm) for size in sizes for algorithm in LABELS]
    counts = [Counter((r.get("status") if r["outcome"] == "completed" else r["outcome"])
                      for r in rows if r["size"] == size and r["algorithm"] == algorithm) for size, algorithm in groups]
    outcomes = ("optimal", "feasible", "valid", "unknown", "wall_timeout", "worker_error", "not_started", "blocked_original", "invalid_schedule", "infeasible", "invalid", "interrupted")
    bottom = [0] * len(groups)
    colours = ("#15803d", "#60a5fa", "#64748b", "#f59e0b", "#dc2626", "#7f1d1d", "#d1d5db", "#a78bfa", "#be185d", "#991b1b", "#9f1239", "#525252")
    for outcome, colour in zip(outcomes, colours):
        heights = [c[outcome] for c in counts]
        if any(heights):
            ax.bar(range(len(groups)), heights, bottom=bottom, color=colour, label=outcome)
            bottom = [a+b for a,b in zip(bottom, heights)]
    ax.set(ylabel="Number of algorithm attempts", xticks=range(len(groups)),
           xticklabels=[f'{size}\n{LABELS[algo]}' for size, algo in groups], ylim=(0, None))
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1))
    fig.suptitle("Actual outcomes, including unavailable and incomplete results")
    save(fig, "outcomes", "Greedy 'valid' has no optimality proof. Feasible/unknown never imply infeasibility. Process wall timeouts are external cancellations.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plot(args.results, args.output)


if __name__ == "__main__":
    main()
