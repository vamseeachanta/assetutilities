"""Count displays, audio outputs and wired links using only local Linux sysfs."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
from pathlib import Path
import re

# RFC 2863 states documented in Linux Documentation/networking/operstates.rst.
# "unknown" and unrecognized values are ambiguous and must report None.
_WIRED_NOT_UP_STATES = frozenset(
    {"down", "lowerlayerdown", "dormant", "testing", "notpresent"}
)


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


def _wired_links_up(net: Path) -> int | None:
    """Count device-backed wired Ethernet links; return None when ambiguous."""
    try:
        up = 0
        for entry in net.iterdir():
            # ARPHRD_ETHER also covers Wi-Fi and virtual bridges.
            if (
                not (entry / "device").exists()
                or (entry / "wireless").exists()
                or (entry / "phy80211").exists()
            ):
                continue
            arp_type = _attribute(entry / "type")
            if not arp_type.isdigit():
                return None
            if arp_type != "1":
                continue
            operstate = _attribute(entry / "operstate")
            if operstate == "up":
                up += 1
            elif operstate not in _WIRED_NOT_UP_STATES:
                return None
        return up
    except (OSError, UnicodeError):
        return None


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
        "wired_links_up": _wired_links_up(classes / "net"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sys-class",
        type=Path,
        default=Path("/sys/class"),
        help="sysfs class root to inspect (default: /sys/class)",
    )
    args = parser.parse_args(argv)
    print(json.dumps(inspect_devices(args.sys_class), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
