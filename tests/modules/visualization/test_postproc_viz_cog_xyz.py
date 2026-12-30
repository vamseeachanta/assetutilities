import os
import sys

import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from test_utils import get_test_file_path

from assetutilities.engine import engine


def run_visualization_polar(input_file):
    if input_file is not None and not os.path.isfile(input_file):
        input_file = get_test_file_path(input_file, os.path.dirname(__file__))
    result = engine(input_file)
    return result


def test_visualization_polar(monkeypatch):
    curves = {}
    savefig = plt.savefig

    def capture_curves(*args, **kwargs):
        for line in plt.gca().lines:
            curves[line.get_label()] = line.get_xydata()
        return savefig(*args, **kwargs)

    monkeypatch.setattr(plt, "savefig", capture_curves)
    input_file = "postproc_viz_cog_xyz.yml"
    result = run_visualization_polar(input_file)
    assert result is not None

    for group, amplitude in (("No Tug", 1.0), ("Tug", 0.5)):
        for motion in ("Surge (X)", "Sway (Y)", "Heave (Z)"):
            points = curves[f"{group}, {motion}"]
            np.testing.assert_array_equal(points[:, 0], np.arange(0, 360, 15))
            assert np.isfinite(points[:, 1]).all()
            assert points[:, 1].max() == amplitude
