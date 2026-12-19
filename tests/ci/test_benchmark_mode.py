"""A plain run checks benchmark assertions once; timing is for --benchmark-only."""

import pytest


def test_plain_run_does_not_time_benchmarks(pytestconfig):
    if not pytestconfig.pluginmanager.hasplugin("benchmark"):
        pytest.skip("pytest-benchmark is not installed")
    if pytestconfig.getoption("benchmark_only") or pytestconfig.getoption(
        "benchmark_enable"
    ):
        pytest.skip("timings were asked for")
    assert pytestconfig.getoption("benchmark_disable")
