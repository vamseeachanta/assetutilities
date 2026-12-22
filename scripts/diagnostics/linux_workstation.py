"""Count displays, audio outputs and wired links using only local Linux sysfs."""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import re


def _count(directory: Path, matches: Callable[[Path], bool]) -> int | None:
    """Keep unavailable device information distinct from a count of zero."""
    try:
        return sum(matches(entry) for entry in directory.iterdir())
    except (OSError, UnicodeError):
        return None


def _attribute(path: Path) -> str:
    return path.read_text(encoding="ascii").strip()


def _displays(drm: Path) -> tuple[int | None, int | None]:
    try:
        connected = []
        for entry in drm.iterdir():
            if not re.fullmatch(r"card[0-9]+-.+", entry.name):
                continue
            status = _attribute(entry / "status")
            if status == "connected":
                connected.append(entry)
            elif status != "disconnected":
                return None, None
    except (OSError, UnicodeError):
        return None, None

    try:
        states = [_attribute(entry / "enabled") for entry in connected]
    except (OSError, UnicodeError):
        return len(connected), None
    if set(states) - {"enabled", "disabled"}:
        return len(connected), None
    return len(connected), states.count("enabled")


def _wired_up(entry: Path) -> bool:
    # ARPHRD_ETHER also covers Wi-Fi and virtual bridges.
    return (
        (entry / "device").exists()
        and not (entry / "wireless").exists()
        and not (entry / "phy80211").exists()
        and _attribute(entry / "type") == "1"
        and _attribute(entry / "operstate") == "up"
    )


def inspect_devices(classes: Path) -> dict[str, int | None]:
    """Report device counts without exposing host or interface identifiers."""
    connected, enabled = _displays(classes / "drm")
    return {
        "connected_displays": connected,
        "enabled_displays": enabled,
        "playback_devices": _count(
            classes / "sound",
            lambda entry: re.fullmatch(r"pcmC[0-9]+D[0-9]+p", entry.name) is not None,
        ),
        "wired_links_up": _count(classes / "net", _wired_up),
    }


if __name__ == "__main__":
    print(json.dumps(inspect_devices(Path("/sys/class")), indent=2))
