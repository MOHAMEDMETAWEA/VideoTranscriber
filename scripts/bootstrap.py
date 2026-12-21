#!/usr/bin/env python3
"""First-run setup for VideoTranscriber.

Run by run_app.bat / run_app.sh with whatever Python is already on the machine.
It creates .venv next to the project, installs requirements.txt into it, checks
that the important imports actually work, and builds the studio interface when
npm is available. Nothing here needs third-party packages: it must be able to
run on a bare Python install, because that is the situation it exists for.

Exit codes: 0 = ready, 1 = setup failed (message already printed).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
IS_WIN = os.name == "nt"
VENV_PY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
REQUIRED_IMPORTS = ["fastapi", "uvicorn", "sse_starlette", "faster_whisper", "ctranslate2"]

AR = {
    "title": "تهيئة VideoTranscriber لأول مرة — ده بياخد شوية دقايق، سيب الشاشة مفتوحة.",
    "venv": "بعمل بيئة بايثون خاصة بالمشروع (.venv)...",
    "install": "بنزّل المكتبات المطلوبة... ده أطول جزء.",
    "verify": "بتأكد إن المكتبات اشتغلت...",
    "npm": "ببني واجهة الاستوديو (npm)...",
    "npm_missing": "npm مش موجود، فالواجهة مش هتبني. سطر الأوامر شغال عادي.",
    "done": "خلصنا. بشغّل الاستوديو...",
    "fail": "التهيئة وقفت. الرسالة فوق بتقول السبب.",
}
EN = {
    "title": "Setting up VideoTranscriber for the first time - this takes a few minutes, leave this window open.",
    "venv": "Creating the project's own Python environment (.venv)...",
    "install": "Installing the required packages... this is the slow part.",
    "verify": "Checking that the packages actually import...",
    "npm": "Building the studio interface (npm)...",
    "npm_missing": "npm was not found, so the interface will not be built. The command line still works.",
    "done": "Ready. Starting the studio...",
    "fail": "Setup stopped. The message above says why.",
}


def say(key: str) -> None:
    print("  " + AR[key], flush=True)
    print("  " + EN[key], flush=True)


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", **kwargs)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    print("=" * 64)
    say("title")
    print("=" * 64)

    # 1. Virtual environment -------------------------------------------------
    if not VENV_PY.exists():
        say("venv")
        try:
            venv.EnvBuilder(with_pip=True, clear=False).create(VENV)
        except Exception as exc:
            print(f"\n  Could not create the virtual environment: {exc}")
            print("  Could not create the virtual environment. Install Python 3.10+ from python.org and try again.")
            return 1
    if not VENV_PY.exists():
        print(f"\n  Expected Python at {VENV_PY} but it is not there.")
        return 1

    # 2. Packages ------------------------------------------------------------
    say("install")
    pip = [str(VENV_PY), "-m", "pip", "install", "--disable-pip-version-check",
           "--no-input", "-r", str(ROOT / "requirements.txt")]
    proc = subprocess.run(pip, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print("\n  pip failed. The full output is above; the last lines are usually the reason.")
        print("  pip failed. Read the message above; if it mentions a network error, check the connection and run again.")
        return 1

    # 3. Prove the imports work ---------------------------------------------
    say("verify")
    check = run([str(VENV_PY), "-c",
                 "import " + ", ".join(REQUIRED_IMPORTS) + "; print('ok')"])
    if check.returncode != 0:
        print("\n  The packages installed but do not import:")
        print(check.stderr.strip()[-1200:])
        return 1

    # 4. Studio interface ----------------------------------------------------
    dist_index = ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.exists():
        npm = shutil.which("npm")
        if not npm:
            say("npm_missing")
        else:
            say("npm")
            for args in (["install", "--no-audit", "--no-fund"], ["run", "build"]):
                p = subprocess.run([npm, *args], cwd=str(ROOT / "frontend"),
                                   text=True, encoding="utf-8", errors="replace")
                if p.returncode != 0:
                    print("\n  Building the interface failed; the command line still works.")
                    break

    say("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
