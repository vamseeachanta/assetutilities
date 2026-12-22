# Check a Linux workstation after a hardware change

Run `python scripts/diagnostics/linux_workstation.py` on the workstation.
Compare the counts before and after connecting a display, audio adapter or
network cable. The script reads local Linux device information. It prints
no device names, addresses or host identifiers and makes no network requests.

| JSON field | What to look for |
|---|---|
| `connected_displays` | The kernel detects a connected display on each counted connector. |
| `enabled_displays` | Each counted connector also has an encoder. For a two-screen desk, check that both are enabled, then move a window between them to confirm extended desktop mode. |
| `playback_devices` | ALSA exposes playback endpoints. A graphics card can expose several. Select the intended output and listen for a test sound. |
| `wired_links_up` | Device-backed Ethernet interfaces report an operational link. The check excludes common Wi-Fi markers and virtual bridges. Test connectivity separately. |

A zero means no matching entries were visible. A JSON `null` means the
information was unavailable or ambiguous. Containers and remote desktops
may hide the physical devices. The report cannot verify a storage share,
an authorized remote login, internet reliability or physical switch wiring.
Keep machine details and access arrangements in private operations records.

The checks use Linux [display connector state](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/drm_sysfs.c),
[ALSA playback naming](https://docs.kernel.org/sound/designs/procfile.html)
and [network operational state](https://docs.kernel.org/networking/operstates.html).
