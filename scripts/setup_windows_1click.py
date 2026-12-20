#!/usr/bin/env python3
"""
Create a 1-click Windows Desktop shortcut ('Ibex Planner.lnk') that launches
IBEX // AETHER RK-2038 with zero console/terminal popups.

Usage on Windows:
    python scripts/setup_windows_1click.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    if sys.platform != "win32":
        print("This script creates a Windows Desktop shortcut and must be run on Windows.")
        return 1

    root = Path(__file__).resolve().parent.parent
    exe_path = root / "dist" / "IbexPlanner" / "IbexPlanner.exe"
    pyw_path = root / "IbexPlanner.pyw"

    if exe_path.exists():
        target = str(exe_path)
        arguments = ""
        workdir = str(exe_path.parent)
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        target = str(pythonw if pythonw.exists() else "pythonw.exe")
        arguments = f'"{pyw_path}"'
        workdir = str(root)

    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    shortcut_path = desktop / "Ibex Planner.lnk"
    icon_path = root / "assets" / "icons" / "ibex.ico"
    icon_clause = f"$s.IconLocation = '{icon_path},0'; " if icon_path.exists() else ""

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{shortcut_path}'); "
        f"$s.TargetPath = '{target}'; "
        f"$s.Arguments = '{arguments}'; "
        f"$s.WorkingDirectory = '{workdir}'; "
        f"{icon_clause}"
        "$s.WindowStyle = 1; "
        "$s.Description = 'AETHER // RK-2038 — IBEX'; "
        "$s.Save()"
    )

    res = subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"[ERROR] Failed to create Desktop shortcut: {res.stderr}", file=sys.stderr)
        return 1

    print(f"Created 1-click Desktop shortcut: {shortcut_path}")
    print(f"  Target: {target} {arguments}".strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
