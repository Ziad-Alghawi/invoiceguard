"""One command for both demo videos: make video  (or: make video SCENES=p3_tax,t08_rules).

Steps: voice (edge-tts), recording (Playwright against the live demo), camera, karaoke subtitles
and joining (ffmpeg). With SCENES only those scenes are recorded again; both videos are then
joined from every clip on disk. `make video-clip CLIP=p2_iban` makes a preview of one scene.
Outputs go to videos/ (ignored by git).
"""

import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VENV = ROOT / "videos" / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(*cmd: str) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> None:
    scenes = os.environ.get("SCENES", "").strip()
    for tool, flag in (("ffmpeg", "-version"), ("node", "--version")):
        if subprocess.run([tool, flag], check=False, capture_output=True).returncode:
            sys.exit(f"{tool} is needed on the PATH")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
        run(
            str(PYTHON),
            "-m",
            "pip",
            "install",
            "-q",
            "-r",
            str(HERE / "requirements.txt"),
        )
    clip = sys.argv[sys.argv.index("--clip") + 1] if "--clip" in sys.argv else ""
    only = ["--only", clip or scenes] if (clip or scenes) else []
    run(str(PYTHON), str(HERE / "tts.py"), *only)
    run("node", str(HERE / "record.mjs"), "all", *only)
    if clip:
        run(str(PYTHON), str(HERE / "assemble.py"), "clip", clip)
        return
    for name in ("pitch", "tour"):
        run(str(PYTHON), str(HERE / "assemble.py"), name)


main()
