# ABOUTME: Tests for the generic thread and process executor of the Excel utilities.
# ABOUTME: Checks worker limits, sequential fallback, failed items and batching.

import copy

import pandas as pd
import pytest
from assetutilities.modules.excel_utilities import parallel_processor
from assetutilities.modules.excel_utilities.parallel_processor import (
    ParallelExecutor,
    ParallelProcessingConfig,
    process_csv_files_parallel,
    process_excel_groups_parallel,
    transform_dataframes_parallel,
)


def _double(frame):
    return frame * 2


def _fail_on_two(item):
    if item == 2:
        raise ValueError("two")
    return item * 10


def _double_batch(batch):
    return [item * 2 for item in batch]


@pytest.fixture
def four_cores(monkeypatch):
    monkeypatch.setattr(parallel_processor.multiprocessing, "cpu_count", lambda: 4)


@pytest.mark.parametrize(
    ("setting", "tasks", "kind", "workers", "text"),
    [
        ("auto", 0, "cpu_bound", 4, "CPU-bound default"),
        (None, 0, "io_bound", 4, "limited by 4 CPU cores"),
        ("auto", 2, "io_bound", 2, "then adjusted to 2 tasks"),
        (3, 0, "io_bound", 3, "user-specified"),
        (3, 2, "io_bound", 2, "adjusted to 2 tasks"),
        (0, 0, "io_bound", 1, "user-specified"),
        ("many", 0, "io_bound", 4, "fallback default"),
    ],
)
def test_worker_count(four_cores, setting, tasks, kind, workers, text):
    count, message = ParallelProcessingConfig.get_optimal_workers(setting, tasks, kind)
    assert count == workers
    assert text in message


@pytest.mark.parametrize(
    ("settings", "items", "use_parallel"),
    [({"enabled": False}, 5, False), ({}, 1, False), ({"max_workers": 2}, 5, True)],
)
def test_parallel_is_used_only_when_enabled_and_useful(settings, items, use_parallel):
    executor = ParallelExecutor({"parallel_processing": settings})
    parallel, workers, _ = executor.should_use_parallel(items)
    assert parallel is use_parallel
    assert workers == (2 if use_parallel else 1)


@pytest.mark.parametrize("run", ["execute_parallel_threads", "execute_parallel_processes"])
def test_a_failed_item_becomes_none_and_progress_counts_the_rest(run):
    progress = []
    results = getattr(ParallelExecutor(), run)(
        _fail_on_two, [1, 2, 3], max_workers=2, callback=lambda *a: progress.append(a)
    )
    # Results come in order of completion.
    assert sorted(results, key=str) == [10, 30, None]
    assert [done for done, _, _ in progress] == [1, 2]
    assert {total for _, total, _ in progress} == {3}


@pytest.mark.parametrize("run", ["execute_parallel_threads", "execute_parallel_processes"])
def test_disabled_parallel_runs_in_order_in_this_thread(run):
    executor = ParallelExecutor({"parallel_processing": {"enabled": False}})
    assert getattr(executor, run)(lambda item: item + 1, [1, 2, 3]) == [2, 3, 4]


@pytest.mark.parametrize(("size", "batches"), [(2, 3), (None, 1)])
def test_batches_are_flattened(size, batches):
    seen = []

    def record(batch):
        seen.append(batch)
        return _double_batch(batch)

    result = ParallelExecutor().batch_process(record, [1, 2, 3, 4, 5], batch_size=size)
    assert sorted(result) == [2, 4, 6, 8, 10]
    assert len(seen) == batches


def test_convenience_functions_process_every_item():
    groups = [{"id": 1}, {"id": 2}]
    assert sorted(process_excel_groups_parallel(groups, lambda g: g["id"])) == [1, 2]
    assert sorted(process_csv_files_parallel(["a", "b"], str.upper)) == ["A", "B"]


@pytest.mark.parametrize("config", [None, {}, {"parallel_processing": {"max_workers": 2}}])
def test_dataframes_are_transformed_with_cpu_bound_workers(monkeypatch, config):
    kinds = []
    real = ParallelProcessingConfig.get_optimal_workers

    def record(config_workers, num_tasks, task_type):
        kinds.append(task_type)
        return real(config_workers, num_tasks, task_type)

    monkeypatch.setattr(
        ParallelProcessingConfig, "get_optimal_workers", staticmethod(record)
    )
    before = copy.deepcopy(config)
    frames = [pd.DataFrame({"a": [1]}), pd.DataFrame({"a": [2]})]
    result = transform_dataframes_parallel(frames, _double, config)
    assert sorted(frame["a"].iloc[0] for frame in result) == [2, 4]
    assert kinds == ["cpu_bound"]
    assert config == before


def _as_floats(batch):
    return [float(item) for item in batch]


@pytest.mark.parametrize("processes", [True, False])
def test_failed_batch_cannot_return_partial_readings(processes):
    with pytest.raises(ValueError, match="bad"):
        ParallelExecutor().batch_process(_as_floats, [10, 20, "bad", 40], 2, processes)


@pytest.mark.parametrize("size", [-1, 0, True, 1.5])
def test_invalid_batch_size_is_rejected(size):
    with pytest.raises(ValueError, match="batch_size"):
        ParallelExecutor().batch_process(_double_batch, [3, 4], size)
