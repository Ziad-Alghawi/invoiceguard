"""Scan-like PDFs (P3c): a generated invoice rendered to a grey image, turned a little, with
noise and blur, and saved as a PDF that holds only that image, so there is no text layer.

`invoiceguard-eval scans` writes them to `datasets/scans`. They are committed and not part of
the up-to-date test of the other generated files: the rasteriser's pixels can differ between
platforms, and the recorded model replies are keyed by the file's hash.
"""

import io
import random
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pypdfium2
from PIL import Image, ImageFilter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from invoiceguard_evals.datasets import truth_json
from invoiceguard_evals.render import HEIGHT, WIDTH, render
from invoiceguard_evals.sources import PACKAGE_DIR
from invoiceguard_evals.specs import Font, InvoiceSpec, Layout, for_order, truth

SCANS_DIR = PACKAGE_DIR / "datasets" / "scans"
DPI = 130
# How far a sheet lies askew on the glass, in degrees.
MIN_TURN, MAX_TURN = 0.4, 2.0
# Share of random grey mixed into the page.
NOISE = 0.07
BLUR_RADIUS = 0.5
JPEG_QUALITY = 55
LOOKS: tuple[tuple[Layout, Font], ...] = (
    ("classic", "Helvetica"),
    ("band", "Times-Roman"),
    ("compact", "Courier"),
    ("classic", "Times-Roman"),
)
COUNT = 16
# The seed's orders; the cases cycle through them.
ORDERS = 10


def specs() -> tuple[InvoiceSpec, ...]:
    found = []
    for n in range(COUNT):
        layout, font = LOOKS[n % len(LOOKS)]
        spec = for_order(
            f"s{n + 1:02d}_scan",
            f"PO-2026-{n % ORDERS + 1:04d}",
            f"SC-2026-{n + 1:04d}",
            date(2026, 10, n + 1),
        )
        found.append(replace(spec, layout=layout, font=font))
    return tuple(found)


def _degrade(page: Image.Image, rng: random.Random) -> Image.Image:
    turn = rng.uniform(MIN_TURN, MAX_TURN) * rng.choice((-1, 1))
    page = page.rotate(turn, resample=Image.Resampling.BICUBIC, fillcolor=255)
    noise = Image.frombytes("L", page.size, rng.randbytes(page.width * page.height))
    return Image.blend(page, noise, NOISE).filter(ImageFilter.GaussianBlur(BLUR_RADIUS))


def scan(pdf: bytes, seed: str) -> bytes:
    """The PDF as a scanner would deliver it: one JPEG per page and nothing else."""
    rng = random.Random(seed)
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(WIDTH, HEIGHT), invariant=1)
    document = pypdfium2.PdfDocument(pdf)
    try:
        for page in document:
            image = page.render(scale=DPI / 72, grayscale=True).to_pil().convert("L")
            jpeg = io.BytesIO()
            _degrade(image, rng).save(jpeg, "JPEG", quality=JPEG_QUALITY)
            jpeg.seek(0)
            canvas.drawImage(ImageReader(jpeg), 0, 0, WIDTH, HEIGHT)
            canvas.showPage()
    finally:
        document.close()
    canvas.save()
    return buffer.getvalue()


def write_scans(directory: Path = SCANS_DIR) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    for spec in specs():
        (directory / f"{spec.case_id}.pdf").write_bytes(scan(render(spec), spec.case_id))
        (directory / f"{spec.case_id}.truth.json").write_bytes(truth_json(truth(spec)))
    return COUNT


def scan_files(directory: Path = SCANS_DIR) -> Iterator[tuple[InvoiceSpec, bytes]]:
    for spec in specs():
        yield spec, (directory / f"{spec.case_id}.pdf").read_bytes()
