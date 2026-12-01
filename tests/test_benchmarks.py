import argparse
import csv
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from shift_solver.benchmarks.analysis import describe, percentile, summarise
from shift_solver.benchmarks.measure import fresh_with_overall_budget, measure
from shift_solver.benchmarks.runner import canonical, isolated, run, write_json
from shift_solver.models import Assignment


def test_canonical_skill_sets_across_hash_seeds(problem):
    data = problem.model_copy(update={"workers": (problem.workers[0].model_copy(update={"skills": frozenset(["z", "a"])}),)})
    assert canonical(data)["workers"][0]["skills"] == ["a", "z"]
    script = ("import json; from shift_solver.benchmarks.generate import generate_problem, workload; "
              "from shift_solver.benchmarks.runner import canonical; "
              "print(json.dumps(canonical(generate_problem(workload('small','constrained'),41)),sort_keys=True))")
    outputs = [subprocess.check_output([sys.executable, "-c", script],
        env={**os.environ, "PYTHONHASHSEED": str(seed)}, text=True) for seed in (1, 52)]
    assert outputs[0] == outputs[1]


def test_recorded_generator_skill_order_reproduces_the_problem():
    from shift_solver.benchmarks.generate import GeneratorConfig, generate_problem, workload
    config = workload("small", "constrained")
    recorded = canonical(config)
    restored = GeneratorConfig.model_validate(recorded)
    assert generate_problem(restored, 1) == generate_problem(config, 1)


@pytest.mark.parametrize("algorithm", ["greedy", "fresh", "recovery"])
def test_actual_measurements_and_independent_metrics(replacement_request, algorithm):
    result = measure(replacement_request, algorithm, 1)
    assert result["outcome"] == "completed" and result["validation_valid"] is True
    assert (result["original_filled"], result["surviving_filled"], result["filled"]) == (1, 0, 1)
    assert (result["retained"], result["removed"], result["added"], result["direct_losses"]) == (0, 1, 1, 1)
    assert result["algorithm_seconds"] >= 0 and result["audit_seconds"] >= 0
    if algorithm == "greedy":
        assert result["solve_seconds"] is None and result["coverage_proven_optimal"] is None
    else:
        assert result["coverage_proven_optimal"]


def test_explicit_greedy_original_has_no_optimisation_proof(replacement_request):
    result = measure(replacement_request, "initial-greedy", 1)
    assert result["validation_valid"] is True
    assert result["coverage_proven_optimal"] is None


def test_unknown_result_is_distinct_from_valid_empty_schedule(replacement_request):
    result = measure(replacement_request, "fresh", 0)
    assert result["status"] == "unknown" and result["filled"] is None
    assert result["validation_valid"] is None and result["assignments"] is None
    fallback = measure(replacement_request, "recovery", 0)
    assert fallback["status"] == "feasible" and fallback["assignments"] == []
    assert fallback["validation_valid"] is True and fallback["filled"] == 0
    assert not fallback["coverage_proven_optimal"] and not fallback["retention_proven_optimal"]


def test_invalid_schedule_is_recorded_not_counted_as_coverage(replacement_request, monkeypatch):
    monkeypatch.setattr("shift_solver.benchmarks.measure.greedy_schedule", lambda _: (Assignment(worker_id="unknown", shift_id="morning"),))
    result = measure(replacement_request, "greedy", 1)
    assert result["outcome"] == "invalid_schedule" and result["validation_valid"] is False
    assert result["filled"] is None and result["validation_errors"]
    assert result["assignments"][0]["worker_id"] == "unknown"


def test_fresh_budget_deducts_construction_without_changing_search(problem, monkeypatch):
    import shift_solver.benchmarks.measure as measurement
    clock = iter([0.0, 2.0])
    monkeypatch.setattr(measurement, "perf_counter", lambda: next(clock))
    limits = []
    monkeypatch.setattr(measurement, "_solve_model", lambda *a, time_limit_seconds: limits.append(time_limit_seconds))
    _, construction = fresh_with_overall_budget(problem, 1)
    assert limits == [0] and construction == 2


@pytest.mark.parametrize("values,expected", [([], None), ([4], 4), ([0, 10], 9.5), (list(range(1, 21)), 19.05)])
def test_type_seven_percentiles(values, expected):
    assert percentile(values) == pytest.approx(expected) if expected is not None else percentile(values) is None


def test_percentile_and_empty_descriptive_boundaries():
    assert describe([]) == dict(n=0, mean=None, median=None, p95=None, min=None, max=None)
    assert describe([3, 1, 2])["median"] == 2
    with pytest.raises(ValueError):
        percentile([1], 2)


def row(algorithm, filled, retained, **changes):
    return {"algorithm": algorithm, "case_id": "case", "repeat": 0, "size": "small", "regime": "easy", "mode": "single",
            "outcome": "completed", "status": "optimal", "validation_valid": True,
            "filled": filled, "retained": retained, "coverage_fraction": filled / 10, "retention_fraction": retained / 10,
            "coverage_proven_optimal": algorithm != "greedy", "algorithm_seconds": 2,
            "solve_seconds": 1, "peak_rss_mib": 90, **changes}


def test_retention_analysis_requires_equal_valid_coverage():
    rows = [row("fresh", 10, 3), row("recovery", 9, 9), row("greedy", 9, 7)]
    summary = summarise(rows)
    comparisons = {r["baseline"]: r for r in summary["comparisons"]}
    assert not comparisons["fresh"]["equal_coverage"]
    assert comparisons["fresh"]["coverage_delta"] == -1
    assert comparisons["fresh"]["retained_delta_at_equal_coverage"] is None
    assert comparisons["greedy"]["retained_delta_at_equal_coverage"] == 2
    assert summary["cases"]["completed"] == 1


def test_report_does_not_claim_retention_improvement_at_lower_coverage():
    from shift_solver.benchmarks.report import tables
    rows = [row("fresh", 10, 3), row("recovery", 9, 9), row("greedy", 9, 7)]
    text = tables({"manifest": {"planned_cases": 1}, "runs": rows})
    assert "| small | fresh | 1/1 | 0 / 0 / 1 | 0 | 0 / 0 / 0 | — |" in text
    assert "linear" not in text or "interpolation" in text
    assert "| small | greedy | 1/1 | 0 / 1 / 0 | 1 | 1 / 0 / 0 | 70.00 → 90.00 |" in text


def test_aggregation_keeps_timeouts_unknown_invalid_and_unstarted_visible():
    rows = [row("fresh", 0, 0, status="unknown", validation_valid=None),
            row("recovery", 1, 1, outcome="invalid_schedule", validation_valid=False),
            row("greedy", 0, 0, outcome="wall_timeout", validation_valid=None)]
    summary = summarise(rows, planned_cases=4)
    assert summary["cases"] == {"planned": 4, "recorded": 1, "completed": 0, "incomplete": 4,
                                "unstarted": 3, "with_three_valid_schedules": 0}
    by_algo = {r["algorithm"]: r for r in summary["groups"]}
    assert by_algo["fresh"]["unknown_rate"] == 1
    assert by_algo["recovery"]["validation_failures"] == 1
    assert by_algo["greedy"]["external_timeout_rate"] == 1
    assert by_algo["greedy"]["algorithm_seconds"]["n"] == 0


def args_for(tmp_path, request):
    path = tmp_path / "request.json"
    path.write_text(request.model_dump_json())
    return argparse.Namespace(output=tmp_path / "results", profile="smoke", sizes=[], seeds=[0], modes=["single"],
        requests=[path], solve_seconds=1.0, wall_seconds=10.0, overall_seconds=30.0,
        memory_mib=2048, disruption_fraction=0.2, repeats=1)


def test_real_isolated_smoke_and_json_csv_round_trip(tmp_path, replacement_request):
    args = args_for(tmp_path, replacement_request)
    manifest = run(args)
    assert manifest["state"] == "finished"
    result = json.loads((args.output / "results.json").read_text())
    assert len(result["runs"]) == 3
    assert len({r["input_sha256"] for r in result["runs"]}) == 1
    with (args.output / "runs.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert {r["algorithm"] for r in rows} == {"greedy", "fresh", "recovery"}
    for r in result["runs"]:
        with gzip.open(args.output / r["raw_file"], "rt") as stream:
            raw = json.load(stream)
        assert raw["assignments"] and raw["validation_valid"]
    archive_script = Path(__file__).resolve().parents[1] / "scripts/archive_benchmark.py"
    destination = tmp_path / "archived"
    subprocess.run([sys.executable, str(archive_script), str(args.output), str(destination)], check=True)
    assert json.loads((destination / "audit.json").read_text())["independently_valid"] == 3
    import tarfile
    with tarfile.open(destination / "evidence.tar.gz") as bundle:
        for r in result["runs"]:
            assert bundle.getmember(r["raw_file"]).uname == ""
            assert json.load(gzip.open(bundle.extractfile(r["raw_file"]), "rt"))["assignments"]
    with pytest.raises(ValueError, match="empty"):
        run(args)


def test_hard_process_timeout_cleans_up_without_returning_fake_schedule(tmp_path, replacement_request):
    path = tmp_path / "request.json.gz"
    write_json(path, replacement_request, compressed=True)
    result = isolated(path, tmp_path / "result.json", "greedy", 1, 0.000001, 2048)
    assert result["outcome"] == "wall_timeout" and result["status"] is None
    assert "assignments" not in result


def test_interruption_is_checkpointed(tmp_path, replacement_request, monkeypatch):
    args = args_for(tmp_path, replacement_request)
    def interrupt(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr("shift_solver.benchmarks.runner.isolated", interrupt)
    assert run(args)["state"] == "interrupted"
    data = json.loads((args.output / "results.json").read_text())
    assert data["runs"][0]["outcome"] == "interrupted"
    assert json.loads((args.output / "summary.json").read_text())["cases"]["incomplete"] == 1


def test_overall_limit_marks_unstarted_work(tmp_path, replacement_request):
    args = args_for(tmp_path, replacement_request)
    args.overall_seconds = 1e-9
    assert run(args)["state"] == "finished_with_incomplete"
    rows = json.loads((args.output / "results.json").read_text())["runs"]
    assert len(rows) == 3 and all(r["outcome"] == "not_started" for r in rows)


def test_optional_charts_read_recorded_outcomes(tmp_path, replacement_request):
    pytest.importorskip("matplotlib")
    from shift_solver.benchmarks.plots import plot
    rows = [{**row(a, 1, 0), **measure(replacement_request, a, 1), "algorithm": a}
            for a in ("greedy", "fresh", "recovery")]
    path = tmp_path / "results.json"
    path.write_text(json.dumps({"runs": rows}))
    plot(path, tmp_path / "charts")
    assert {p.name for p in (tmp_path / "charts").glob("*.png")} == {
        "coverage.png", "retention.png", "runtime.png", "shortages.png", "outcomes.png"}


def test_custom_workload_and_repeated_input_hashes(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"workers": 2, "shifts": 2, "days": 1}))
    args = argparse.Namespace(output=tmp_path / "results", profile="smoke", sizes=[], seeds=[3], modes=["unaffected"],
        requests=[], generator_config=config, solve_seconds=1.0, initial_seconds=1.0, wall_seconds=10.0,
        overall_seconds=30.0, memory_mib=2048, disruption_fraction=0.2, repeats=2)
    assert run(args)["state"] == "finished"
    rows = json.loads((args.output / "results.json").read_text())["runs"]
    comparisons = [r for r in rows if r["algorithm"] != "initial"]
    assert len(comparisons) == 6 and len({r["input_sha256"] for r in comparisons}) == 1
    assert all(r["worker_count"] == 2 and r["shift_count"] == 2 for r in comparisons)


@pytest.mark.parametrize("extra", [["--solve-seconds", "nan"], ["--repeats", "0"], ["--seeds", "1", "1"]])
def test_cli_rejects_invalid_benchmark_arguments(tmp_path, extra):
    completed = subprocess.run([sys.executable, "-m", "shift_solver.benchmarks", "--output", str(tmp_path / "out"), *extra], capture_output=True)
    assert completed.returncode == 2
