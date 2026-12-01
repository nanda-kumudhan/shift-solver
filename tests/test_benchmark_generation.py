from itertools import product

import pytest

from shift_solver.baseline import greedy_schedule
from shift_solver.benchmarks.generate import GeneratorConfig, MODES, generate_disruption, generate_problem, workload
from shift_solver.disruptions import apply_disruption
from shift_solver.models import SchedulingProblem
from shift_solver.recovery_models import OriginalSchedule, RecoveryRequest
from shift_solver.recovery_validation import calculate_changes
from shift_solver.validation import validate_schedule


@pytest.mark.parametrize("seed", range(5))
def test_seeded_facilities_problems_are_valid_and_reproducible(seed):
    config = workload("small", "constrained")
    problem = generate_problem(config, seed)
    assert problem == generate_problem(config, seed)
    assert problem != generate_problem(config, seed + 1)
    assert len(problem.workers) == 10 and len(problem.shifts) == 20
    assert SchedulingProblem.model_validate_json(problem.model_dump_json()) == problem
    assert validate_schedule(problem, greedy_schedule(problem)).valid


@pytest.mark.parametrize("mode", MODES)
def test_disruptions_target_actual_schedules_without_mutation(mode):
    problem = generate_problem(workload("small", "easy"), 41)
    original = greedy_schedule(problem)
    before = problem.model_copy(deep=True)
    disruption = generate_disruption(problem, original, seed=17, mode=mode)
    assert disruption == generate_disruption(problem, original, seed=17, mode=mode)
    RecoveryRequest(original_problem=problem, original_schedule=OriginalSchedule(assignments=original), disruption=disruption)
    changed = apply_disruption(problem, disruption)
    losses = calculate_changes(original, (), changed).directly_lost
    assert bool(losses) == (mode != "unaffected")
    assert problem == before


def test_shortage_and_coverable_extremes():
    from shift_solver.solver import solve_schedule
    easy = generate_problem(workload("small", "easy"), 3)
    assert solve_schedule(easy).coverage.fraction == 1
    no_staff = generate_problem(GeneratorConfig(scarce_probability=0, qualification_demand=1), 3)
    result = solve_schedule(no_staff)
    assert result.status == "optimal" and result.coverage.filled_positions == 0
    assert generate_disruption(no_staff, (), seed=1, mode="single").absences == ()


def test_generated_tiny_recovery_matches_exhaustive_enumeration():
    from shift_solver.recovery import recover_schedule
    for seed in range(4):
        problem = generate_problem(GeneratorConfig(workers=2, shifts=3, days=1), seed)
        original = greedy_schedule(problem)
        disruption = generate_disruption(problem, original, seed=seed, mode="partial")
        changed = apply_disruption(problem, disruption)
        pairs = [(w.id, s.id) for w in changed.workers for s in changed.shifts]
        from shift_solver.models import Assignment
        best = (0, 0)
        for bits in product((False, True), repeat=len(pairs)):
            chosen = tuple(Assignment(worker_id=w, shift_id=s) for (w, s), bit in zip(pairs, bits) if bit)
            if validate_schedule(changed, chosen).valid:
                best = max(best, (len(chosen), len(set(chosen) & set(original))))
        request = RecoveryRequest(original_problem=problem, original_schedule=OriginalSchedule(assignments=original), disruption=disruption)
        result = recover_schedule(request)
        assert (len(result.assignments), len(result.changes.retained)) == best


@pytest.mark.parametrize("values", [{"min_staff": 3, "max_staff": 1}, {"skills": ["x", "x"]},
                                         {"days": 0}, {"overlap_probability": 2}])
def test_invalid_generator_configuration(values):
    with pytest.raises(ValueError):
        GeneratorConfig(**values)
