"""One command for the demo videos: make video  (or: make video SCENES=p4_tax,p5_skonto).

Steps: voice (edge-tts), recording (Playwright against the live demo), camera, karaoke subtitles
and joining (ffmpeg). VIDEOS picks the videos: pitch (default), tour or
pitch,tour. With SCENES only those scenes are recorded again; the videos are then joined from
every clip on disk. `make video-clip CLIP=p3_iban` makes a preview of one scene.
Outputs go to videos/ (ignored by git).
"""

import json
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
    known = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))["videos"]
    videos = os.environ.get("VIDEOS", "").strip() or "pitch"
    if unknown := set(videos.split(",")) - set(known):
        sys.exit(
            f"unknown video: {', '.join(sorted(unknown))} (known: {', '.join(known)})"
        )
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
    if clip:
        videos = ",".join(known)
    ids = {"title"} | {s["id"] for name in videos.split(",") for s in known[name]}
    if missing := {s for s in (clip or scenes).split(",") if s} - ids:
        sys.exit(f"no scene {', '.join(sorted(missing))} in {videos}")
    only = ["--only", clip or scenes] if (clip or scenes) else []
    run(str(PYTHON), str(HERE / "tts.py"), "--videos", videos, *only)
    run("node", str(HERE / "record.mjs"), videos, *only)
    if clip:
        run(str(PYTHON), str(HERE / "assemble.py"), "clip", clip)
        return
    for name in videos.split(","):
        run(str(PYTHON), str(HERE / "assemble.py"), name)


main()
