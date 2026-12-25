"""Joins the recorded scenes and the voice-over into videos/<name>.mp4 and videos/<name>.srt.

Per scene: the captured frames become a 60 fps clip, the camera track (zoom and pan, eased) is
applied, karaoke subtitles are burned in, and the voice is placed after a short lead-in. Scenes are
joined with soft fades, then the sound is normalised to -16 LUFS and encoded as AAC 192k.

Usage: assemble.py pitch|tour       joins every scene of that video
       assemble.py clip SCENE_ID    one scene on its own (a quick preview)
"""

import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BUILD = ROOT / "videos" / "build"
OUT = ROOT / "videos"

W, H, FPS = 1920, 1080, 30
LEAD = 0.35  # picture before the voice starts
TAIL = 0.5  # picture after the last word
FADE = 0.25  # soft fade in and out of every scene
TITLE_SECONDS = 3.4
WORDS_PER_LINE = 7

FONT_SIZE = 58  # libass font size; the letters are 0.75 of it wide (measured against the browser font)
FONT_SCALE = 0.75
PAD_X, PAD_Y, RADIUS = 38, 20, 30
LINE_Y = round(H * 0.85)  # centre of the subtitle line: 15 % above the bottom
BOX = "&H584A0F&"  # petrol #0F4A58, BGR
BOX_ALPHA = "&H1A&"  # about 90 % opaque
PAPER = "0xF6F4EE"  # scenes fade through paper, not black


def run(*cmd: str) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, check=False, cwd=BUILD, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"{cmd[0]} failed: {result.stderr[-1800:]}")
    return result


def probe(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout.strip())


# ---- camera ---------------------------------------------------------------------------------


def track(keys: list[dict], field: str) -> str:
    """An ffmpeg expression in t for one camera value: eased steps between the keyframes."""
    expr = f"{keys[0][field]:.5f}"
    for a, b in itertools.pairwise(keys):
        if b[field] == a[field]:
            continue
        u = f"clip((t-{a['t']:.4f})/{max(b['t'] - a['t'], 0.001):.4f},0,1)"
        expr += f"+({b[field] - a[field]:.5f})*{u}*{u}*(3-2*{u})"
    return expr


def camera_filter(keys: list[dict]) -> str:
    """Zoom and pan: scale up per frame, then crop the window. The crop uses the scaled size spelled
    out, because a crop that reads the input width only sees the size the graph started with."""
    z, cx, cy = track(keys, "z"), track(keys, "cx"), track(keys, "cy")
    sw, sh = f"2*round({W // 2}*({z}))", f"2*round({H // 2}*({z}))"
    return (
        f"scale=w='{sw}':h='{sh}':eval=frame:flags=lanczos,"
        f"crop={W}:{H}:x='clip(({cx})*({sw})-{W // 2},0,({sw})-{W})':y='clip(({cy})*({sh})-{H // 2},0,({sh})-{H})'"
    )


# ---- subtitles ------------------------------------------------------------------------------


def measure(words: list[str]) -> dict:
    out = subprocess.run(
        ["node", str(HERE / "measure.mjs")],
        input=json.dumps(sorted(set(words + [" "]))),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


def chunks_of(words: list[dict]) -> list[list[dict]]:
    """Groups the words into subtitle lines of about seven words, breaking at sentence ends and commas.
    One or two words left over in a sentence stay on the line instead of flashing by on their own."""
    chunks, line = [], []
    for i, word in enumerate(words):
        line.append(word)
        stop = re.search(r"[.!?]$", word["text"]) or (
            re.search(r"[,:;]$", word["text"]) and len(line) >= 4
        )
        ends_soon = any(re.search(r"[.!?]$", w["text"]) for w in words[i + 1 : i + 3])
        if stop or (len(line) >= WORDS_PER_LINE and not ends_soon):
            chunks.append(line)
            line = []
    if line:
        chunks.append(line)
    return chunks


def ass_stamp(seconds: float) -> str:
    cs = round(max(seconds, 0) * 100)
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def rounded_box(w: float, h: float, r: float) -> str:
    k = 0.5523 * r
    f = lambda *v: " ".join(f"{x:.1f}" for x in v)
    return (
        f"m {f(r, 0)} l {f(w - r, 0)} b {f(w - r + k, 0, w, r - k, w, r)} l {f(w, h - r)} "
        f"b {f(w, h - r + k, w - r + k, h, w - r, h)} l {f(r, h)} b {f(r - k, h, 0, h - r + k, 0, h - r)} "
        f"l {f(0, r)} b {f(0, r - k, r - k, 0, r, 0)}"
    )


ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Segoe UI,{FONT_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""


def karaoke(words: list[dict]) -> str:
    """Word-by-word subtitles in a soft rounded box: white words, the current one bold,
    upcoming ones hidden (they still take their space, so nothing jumps)."""
    sizes = measure([w["text"] for w in words])
    unit = FONT_SIZE / 100 * FONT_SCALE
    space = sizes[" "]["regular"] * unit
    events = []
    chunks = chunks_of(words)
    for ci, chunk in enumerate(chunks):
        widths = [sizes[w["text"]]["regular"] * unit for w in chunk]
        total = sum(widths) + space * (len(chunk) - 1)
        x0 = (W - total) / 2
        box_w, box_h = total + PAD_X * 2, FONT_SIZE + PAD_Y * 2
        start = chunk[0]["start"]
        following = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else None
        end = chunk[-1]["end"] + 0.35
        if following is not None:
            end = min(end, following)
        box = (
            f"{{\\an7\\pos({x0 - PAD_X:.1f},{LINE_Y - box_h / 2:.1f})\\bord0\\shad0\\1c{BOX}\\1a{BOX_ALPHA}"
            f"\\fad(140,140)\\p1}}{rounded_box(box_w, box_h, RADIUS)}{{\\p0}}"
        )
        events.append(
            f"Dialogue: 0,{ass_stamp(start - 0.05)},{ass_stamp(end)},Default,,0,0,0,,{box}\n"
        )
        for k, word in enumerate(chunk):
            until = chunk[k + 1]["start"] if k + 1 < len(chunk) else end
            parts = []
            for j, other in enumerate(chunk):
                text = other["text"] + (" " if j < len(chunk) - 1 else "")
                if j < k:
                    parts.append(f"{{\\b0\\1c&HFFFFFF&\\1a&H00&}}{text}")
                elif j == k:
                    parts.append(f"{{\\b1\\1c&HFFFFFF&\\1a&H00&}}{text}")
                else:
                    parts.append(f"{{\\b0\\1a&HFF&}}{text}")
            line = f"{{\\an4\\pos({x0:.1f},{LINE_Y})}}" + "".join(parts)
            events.append(
                f"Dialogue: 1,{ass_stamp(word['start'] if k else start)},{ass_stamp(until)},Default,,0,0,0,,{line}\n"
            )
    return "".join(events)


def srt_cues(sentences: list[dict]) -> list[tuple[float, float, str]]:
    """Plain subtitles for YouTube: one cue per sentence, split into two-line pieces when long."""
    cues = []
    for sentence in sentences:
        words = sentence["text"].split()
        pieces = [" ".join(words[i : i + 11]) for i in range(0, len(words), 11)]
        total = sum(len(p) for p in pieces)
        start, span = sentence["start"], sentence["end"] - sentence["start"]
        for piece in pieces:
            end = start + span * len(piece) / total
            half = len(piece.split()) // 2 if len(piece) > 42 else 0
            text = (
                piece
                if not half
                else " ".join(piece.split()[:half])
                + "\n"
                + " ".join(piece.split()[half:])
            )
            cues.append((start, end, text))
            start = end
    return cues


def stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


# ---- scenes and joining ---------------------------------------------------------------------


def segment(
    scene_id: str, silent: float | None
) -> tuple[Path, float, list[tuple[float, float, str]]]:
    raw = json.loads((BUILD / "raw" / f"{scene_id}.json").read_text())
    if silent:
        voice_len, words, sentences = 0.0, [], []
    else:
        meta = json.loads(
            (BUILD / "audio" / f"{scene_id}.json").read_text(encoding="utf-8")
        )
        voice_len, words, sentences = meta["duration"], meta["words"], meta["sentences"]
    total = max(raw["duration"], silent or 0, LEAD + voice_len + TAIL)
    shifted = [{**w, "start": w["start"] + LEAD, "end": w["end"] + LEAD} for w in words]
    seg = BUILD / "seg"
    seg.mkdir(exist_ok=True)
    ass = seg / f"{scene_id}.ass"
    ass.write_text(ASS_HEADER + (karaoke(shifted) if shifted else ""), encoding="utf-8")
    video = (
        f"[0:v]fps={FPS},{camera_filter(raw['camera'])},setsar=1,"
        f"tpad=stop_mode=clone:stop_duration={total:.3f},trim=0:{total:.3f},setpts=PTS-STARTPTS,"
        f"subtitles=seg/{scene_id}.ass,fade=t=in:d={FADE}:color={PAPER},fade=t=out:st={total - FADE:.3f}:d={FADE}:color={PAPER}[v]"
    )
    if silent:
        inputs = [
            "-f",
            "lavfi",
            "-t",
            f"{total:.3f}",
            "-i",
            "anullsrc=r=48000:cl=stereo",
        ]
        audio = "[1:a]anull[a]"
    else:
        inputs = ["-i", f"audio/{scene_id}.mp3"]
        delay = round(LEAD * 1000)
        audio = (
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}|{delay},apad,atrim=0:{total:.3f},"
            f"afade=t=in:d=0.04,afade=t=out:st={total - FADE:.3f}:d={FADE}[a]"
        )
    out = seg / f"{scene_id}.mkv"
    run(
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        f"raw/{scene_id}.txt",
        *inputs,
        "-filter_complex",
        f"{video};{audio}",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "14",
        "-tune",
        "animation",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(FPS),
        "-c:a",
        "pcm_s16le",
        "-ar",
        "48000",
        str(out),
    )
    return out, total, srt_cues(sentences)


def loudnorm(source: Path, target: Path) -> None:
    """Two passes: measure, then apply at -16 LUFS (true peak -1.5 dB), AAC 192k."""
    base = "loudnorm=I=-16:TP=-1.5:LRA=11"
    probe_run = run(
        "ffmpeg",
        "-v",
        "info",
        "-i",
        str(source),
        "-vn",
        "-af",
        f"{base}:print_format=json",
        "-f",
        "null",
        "-",
    )
    stats = json.loads(
        re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", probe_run.stderr).group(0)
    )
    measured = (
        f"{base}:measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}"
        f":measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true"
    )
    run(
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(source),
        "-c:v",
        "copy",
        "-af",
        measured,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(target),
    )


def build(name: str, scenes: list[tuple[str, float | None]]) -> None:
    concat, srt, offset = [], [], 0.0
    for scene_id, silent in scenes:
        out, length, cues = segment(scene_id, silent)
        concat.append(f"file '{out.as_posix()}'")
        for start, end, text in cues:
            srt.append(
                f"{len(srt) + 1}\n{stamp(offset + start + LEAD)} --> {stamp(offset + end + LEAD)}\n{text}\n"
            )
        offset += length
        print(f"{scene_id}: {length:.1f}s")
    listing = BUILD / f"{name}.txt"
    listing.write_text("\n".join(concat) + "\n")
    joined = BUILD / f"{name}-joined.mkv"
    run(
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        listing.name,
        "-c",
        "copy",
        str(joined),
    )
    OUT.mkdir(exist_ok=True)
    loudnorm(joined, OUT / f"{name}.mp4")
    (OUT / f"{name}.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"{name}.mp4: {probe(OUT / f'{name}.mp4'):.1f}s")


def thumbnail(name: str) -> None:
    """The YouTube thumbnail: the finished title card at 1280x720."""
    frame = max((BUILD / "raw" / "title").glob("*.png"))
    target = OUT / f"{name}-thumb.jpg"
    run(
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(frame),
        "-vf",
        "scale=1280:720:flags=lanczos",
        "-q:v",
        "2",
        str(target),
    )
    print(f"{target.name}: {target.stat().st_size // 1024} KB")


def main() -> None:
    if sys.argv[1] == "clip":
        build(f"clip-{sys.argv[2]}", [(sys.argv[2], None)])
        return
    narration = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    ids = [("title", TITLE_SECONDS)] + [
        (s["id"], None) for s in narration["videos"][sys.argv[1]]
    ]
    build(sys.argv[1], ids)
    thumbnail(sys.argv[1])


main()
