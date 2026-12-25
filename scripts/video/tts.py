"""One audio file per scene with edge-tts, plus word timings for the karaoke subtitles and the cues.

Every sentence is spoken on its own and placed GAP seconds after the previous one, so the pause
between sentences is short and the same everywhere.

Usage: tts.py [--voice NAME] [--videos pitch,tour] [--only ID,ID]
Writes videos/build/audio/<id>.mp3 and <id>.json
({"duration": s, "words": [{text, start, end}], "sentences": [{text, start, end}]}).
"""

import argparse
import asyncio
import hashlib
import json
import re
import subprocess
from pathlib import Path

import edge_tts

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
AUDIO = ROOT / "videos" / "build" / "audio"
GAP = 0.3  # seconds between the last word of a sentence and the first of the next
TICKS = 1e7  # edge-tts reports times in 100 ns


def duration(path: Path) -> float:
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


async def speak_sentence(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    words = []
    # The service sometimes goes silent mid-request: give up after 8 s, the caller tries again.
    communicate = edge_tts.Communicate(
        text, voice, rate=rate, boundary="WordBoundary", receive_timeout=8
    )
    with mp3.open("wb") as out:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                out.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / TICKS
                words.append(
                    {
                        "text": chunk["text"],
                        "start": start,
                        "end": start + chunk["duration"] / TICKS,
                    }
                )
    if not words:
        raise edge_tts.exceptions.NoAudioReceived("no word timings")
    tokens = text.split()
    if len(tokens) == len(
        words
    ):  # the service drops punctuation; the subtitles need it for line breaks
        for word, token in zip(words, tokens):
            word["text"] = token
    return words


async def speak(scene_id: str, text: str, voice: str, rate: str) -> None:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    parts = []
    for i, sentence in enumerate(sentences):
        mp3 = AUDIO / f"{scene_id}_{i}.mp3"
        for attempt in range(4):
            try:
                parts.append((mp3, await speak_sentence(sentence, voice, rate, mp3)))
                break
            except (edge_tts.exceptions.EdgeTTSException, TimeoutError):
                if attempt == 3:
                    raise
                await asyncio.sleep(3 * (attempt + 1))

    words, spans, delays, cursor = [], [], [], 0.0
    for i, (_, sentence_words) in enumerate(parts):
        first = sentence_words[0]["start"]
        shift = max(0.0, cursor - first) if i else 0.0
        delays.append(shift)
        placed = [
            {**w, "start": w["start"] + shift, "end": w["end"] + shift}
            for w in sentence_words
        ]
        words += placed
        spans.append(
            {
                "text": sentences[i],
                "start": placed[0]["start"],
                "end": placed[-1]["end"],
            }
        )
        cursor = placed[-1]["end"] + GAP

    inputs = [arg for mp3, _ in parts for arg in ("-i", str(mp3))]
    delayed = "".join(
        f"[{i}:a]adelay={round(d * 1000)}|{round(d * 1000)}[a{i}];"
        for i, d in enumerate(delays)
    )
    mix = (
        "".join(f"[a{i}]" for i in range(len(parts)))
        + f"amix=inputs={len(parts)}:normalize=0:duration=longest[out]"
    )
    mp3 = AUDIO / f"{scene_id}.mp3"
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            *inputs,
            "-filter_complex",
            delayed + mix,
            "-map",
            "[out]",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(mp3),
        ],
        check=True,
    )
    for part, _ in parts:
        part.unlink()
    total = duration(mp3)
    signature = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()
    (AUDIO / f"{scene_id}.json").write_text(
        json.dumps(
            {
                "duration": total,
                "words": words,
                "sentences": spans,
                "signature": signature,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"{scene_id}: {total:.1f}s, {len(words)} words, {len(spans)} sentences")


def current(scene_id: str, text: str, voice: str, rate: str) -> bool:
    meta = AUDIO / f"{scene_id}.json"
    if not meta.exists():
        return False
    signature = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()
    return json.loads(meta.read_text(encoding="utf-8")).get("signature") == signature


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice")
    parser.add_argument("--videos", default="pitch,tour")
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    data = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    voice = args.voice or data["voice"]
    AUDIO.mkdir(parents=True, exist_ok=True)
    only = {s for s in args.only.split(",") if s}
    for scene in (s for name in args.videos.split(",") for s in data["videos"][name]):
        if only and scene["id"] not in only:
            continue
        if current(scene["id"], scene["text"], voice, data["rate"]):
            continue
        await speak(scene["id"], scene["text"], voice, data["rate"])


asyncio.run(main())
