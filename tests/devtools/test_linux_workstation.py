"""Exercise the workstation check against synthetic Linux device classes."""

import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts/diagnostics/linux_workstation.py"
)


@pytest.fixture
def inspect_devices():
    return runpy.run_path(str(SCRIPT))["inspect_devices"]


def device(path, **values):
    path.mkdir(parents=True)
    for name, value in values.items():
        (path / name).write_text(value + "\n", encoding="ascii")
    return path


def test_report_counts_active_connectors_playback_and_wired_links(
    tmp_path, inspect_devices
):
    drm = tmp_path / "drm"
    device(drm / "card0")
    device(drm / "card0-HDMI-A-1", status="connected", enabled="enabled")
    device(drm / "card1-DP-1", status="connected", enabled="enabled")
    device(drm / "card1-DP-2", status="connected", enabled="disabled")
    device(drm / "card1-DP-3", status="disconnected", enabled="disabled")
    for name in ("pcmC0D3p", "pcmC0D3c", "pcmC10D12p", "controlC0"):
        device(tmp_path / "sound" / name)
    net = tmp_path / "net"
    (device(net / "private-name", type="1", operstate="up") / "device").mkdir()
    (device(net / "down", type="1", operstate="down") / "device").mkdir()
    device(net / "bridge", type="1", operstate="up")
    device(net / "loopback", type="772", operstate="up")
    for marker in ("wireless", "phy80211"):
        radio = device(net / marker, type="1", operstate="up")
        (radio / "device").mkdir()
        (radio / marker).mkdir()

    before = sorted(tmp_path.rglob("*"))
    result = inspect_devices(tmp_path)
    assert result == {
        "connected_displays": 3,
        "enabled_displays": 2,
        "playback_devices": 2,
        "wired_links_up": 1,
    }
    assert "private-name" not in json.dumps(result)
    assert sorted(tmp_path.rglob("*")) == before


def test_unavailable_classes_differ_from_empty_ones(tmp_path, inspect_devices):
    assert inspect_devices(tmp_path) == {
        "connected_displays": None,
        "enabled_displays": None,
        "playback_devices": None,
        "wired_links_up": None,
    }
    for name in ("drm", "sound", "net"):
        (tmp_path / name).mkdir()
    assert set(inspect_devices(tmp_path).values()) == {0}


def test_partial_information_does_not_report_a_false_zero(tmp_path, inspect_devices):
    device(tmp_path / "drm/card0-HDMI-A-1", status="connected")
    device(tmp_path / "sound/pcmC1D2p")
    (device(tmp_path / "net/eth", type="1") / "device").mkdir()
    result = inspect_devices(tmp_path)
    assert result["enabled_displays"] is None
    assert result["connected_displays"] == 1
    assert result["wired_links_up"] is None
    assert result["playback_devices"] == 1


@pytest.mark.parametrize(
    "status,enabled,connected_count",
    [("unknown", "disabled", None), ("connected", "unknown", 1)],
)
def test_unknown_connector_states(
    tmp_path, inspect_devices, status, enabled, connected_count
):
    device(tmp_path / "drm/card1-DP-1", status=status, enabled=enabled)
    result = inspect_devices(tmp_path)
    assert result["connected_displays"] == connected_count
    assert result["enabled_displays"] is None


@pytest.mark.parametrize(
    "operstate,expected",
    [
        ("up", 1),
        ("down", 0),
        ("lowerlayerdown", 0),
        ("dormant", 0),
        ("testing", 0),
        ("notpresent", 0),
        ("unknown", None),
        ("unexpected", None),
    ],
)
def test_wired_operstate_distinguishes_ambiguous_from_down(
    tmp_path, inspect_devices, operstate, expected
):
    (device(tmp_path / "net/eth0", type="1", operstate=operstate) / "device").mkdir()
    result = inspect_devices(tmp_path)
    assert result["wired_links_up"] == expected


def test_ambiguous_interface_type_reports_null_without_breaking_regular_files(
    tmp_path, inspect_devices
):
    net = tmp_path / "net"
    net.mkdir()
    # Real Linux /sys/class/net can contain regular files like bonding_masters.
    (net / "bonding_masters").write_text("", encoding="ascii")
    (device(net / "eth0", type="1", operstate="up") / "device").mkdir()
    (device(net / "ib0", type="32") / "device").mkdir()
    assert inspect_devices(tmp_path)["wired_links_up"] == 1

    (device(net / "broken0", type="not-a-number", operstate="up") / "device").mkdir()
    assert inspect_devices(tmp_path)["wired_links_up"] is None


def test_cli_reports_json_for_custom_sys_class(tmp_path):
    device(tmp_path / "drm/card0-DP-1", status="connected", enabled="enabled")
    device(tmp_path / "sound/pcmC0D0p")
    (device(tmp_path / "net/enp1s0", type="1", operstate="up") / "device").mkdir()
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--sys-class", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ""
    assert json.loads(proc.stdout) == {
        "connected_displays": 1,
        "enabled_displays": 1,
        "playback_devices": 1,
        "wired_links_up": 1,
    }
