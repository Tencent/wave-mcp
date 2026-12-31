"""Resuming a downsampled reply must start at the exact time of the second row."""
import pytest

from fstgen import write_fst
from wave_mcp.analysis import sampling
from wave_mcp.analysis.clocking import sample_table
from wave_mcp.analysis.values import read_values
from wave_mcp.sources.fst_source import FstSource
from wave_mcp.timeutil import time_to_fst_units


@pytest.mark.parametrize("exp", [-15, -12, -9, -7, 0, 1])
@pytest.mark.parametrize("base", [0, 100, 12345, 220000, 9999900, 2**53])
def test_resume_from_is_exact(tmp_path, exp, base):
    times = [base + i * 5 for i in range(10)]
    changes = []
    for i, t in enumerate(times):
        changes.extend([(t, "clk", str(i % 2)), (t, "q", str(i % 2))])
    path = write_fst(str(tmp_path / "w.fst"), {"clk": 1, "q": 1},
                     changes, timescale_exp=exp)
    fst = FstSource(path)
    try:
        result = read_values(fst, ["top.q"], 0, times[-1], 3)["signals"][0]
        assert result["sampled"] is True
        second = result["values"][1]["time_units"]
        resumed = time_to_fst_units(result["resume_from"], exp)
        assert resumed == second
        rest = read_values(fst, ["top.q"], resumed, times[-1], 100)["signals"][0]
        assert [r["time_units"] for r in rest["values"]] == [
            t for t in times if t >= second
        ]

        cycles = sample_table(fst, ["top.q"], "top.clk", 0, times[-1],
                              edge="both", limit=3)
        assert cycles["sampled"] is True
        assert time_to_fst_units(cycles["resume_from"], exp) ==             cycles["cycles"][1]["time_units"]
    finally:
        fst.close()


def test_generic_rows_keep_existing_resume_behavior():
    rows = [{"time": f"{i}ns"} for i in range(5)]
    assert sampling.downsample(rows, 3)["resume_from"] == "2ns"
    assert "resume_from" not in sampling.downsample(rows, 1)
    assert "resume_from" not in sampling.downsample(list(range(5)), 3)
    assert "sampled" not in sampling.downsample(rows, 5)
