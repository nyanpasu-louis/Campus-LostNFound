"""Use the project's windowed Python even when .pyw is associated with system Python."""

import ctypes
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    os.chdir(ROOT)
    if sys.argv[1:] == ["--notice"]:
        ctypes.windll.user32.MessageBoxW(
            None,
            "首次启动需要联网安装 PySide6。点击确定后请稍候，安装完成将自动打开启动界面。",
            "校园寻物通",
            64,
        )
        return 0
    if sys.argv[1:] == ["--qt"]:
        from app.ui.launcher import run

        return run()

    env = dict(os.environ, CAMPUS_LAUNCH_NO_PAUSE="1", PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "start.bat", "--prepare-qt"],
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise RuntimeError(result.stdout[-1600:])
    pythonw = result.stdout.strip().splitlines()[-1]
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    env["PYTHONNOUSERSITE"] = "1"
    subprocess.Popen(
        [pythonw, str(Path(__file__).resolve()), "--qt"],
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "校园寻物通 · 启动失败", 0x10)
        raise SystemExit(1) from exc
