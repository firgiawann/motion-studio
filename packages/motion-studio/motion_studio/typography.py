"""Kinetic Typography, Word-Timed Caption Chunker & Font Resolver (`assets/fonts/`)."""
from __future__ import annotations

import math
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import find_repo_root

WEAK_WORDS = set(
    "a an the to of in on at and your his her my our their as is are from with for that so but like than into onto by".split()
)


def resolve_bundled_font(preferred: str = "Arimo-Regular.ttf", repo_root: Optional[Path] = None) -> Optional[Path]:
    root = repo_root or find_repo_root()
    candidates = [
        root / "assets" / "fonts" / preferred,
        root / "assets" / "fonts" / "Inter-Bold.otf",
        root / "assets" / "fonts" / "Arimo-Regular.ttf",
        Path("/usr/share/fonts/truetype/croscore/Arimo-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def _split_phrase(ph: List[Dict[str, Any]], max_chars: int) -> List[List[Dict[str, Any]]]:
    n = len(ph)
    txt = lambda part: " ".join(x["w"] for x in part)
    k = max(1, math.ceil(len(txt(ph)) / max_chars))
    if k == 1 or n < 2 * k:
        return [ph] if k == 1 or n < 4 else [ph[: n // 2], ph[n // 2 :]]
    best = None
    for cuts in combinations(range(1, n), k - 1):
        parts = [ph[a:b] for a, b in zip((0,) + cuts, cuts + (n,))]
        score = max(len(txt(p)) for p in parts)
        score += sum(18 for p in parts[:-1] if p[-1]["w"].lower().strip(',."') in WEAK_WORDS)
        score += sum(25 for p in parts if len(p) == 1)
        if best is None or score < best[0]:
            best = (score, parts)
    return best[1] if best else [ph]


def chunk_words(words: Sequence[Dict[str, Any]], max_chars: int = 26) -> List[Dict[str, Any]]:
    """Split word-timed tokens into balanced 2-5 word caption beats without trailing weak words."""
    phrases: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for w in words:
        cur.append(dict(w))
        if str(w["w"]).rstrip("\"'")[-1:] in ",.?!:;":
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    out: List[List[Dict[str, Any]]] = []
    for ph in phrases:
        out.extend(_split_phrase(ph, max_chars))
    beats: List[Dict[str, Any]] = []
    for i, c in enumerate(out):
        end = out[i + 1][0]["start"] if i + 1 < len(out) else c[-1]["end"] + 0.5
        beats.append({"text": " ".join(x["w"] for x in c), "start": c[0]["start"], "end": end})
    return beats


def render_caption_rgba(
    text: str,
    width: int = 1080,
    size: int = 80,
    font_name: str = "Arimo-Regular.ttf",
    repo_root: Optional[Path] = None,
) -> Image.Image:
    fp = resolve_bundled_font(font_name, repo_root=repo_root)
    f = ImageFont.truetype(str(fp), size) if fp else ImageFont.load_default()
    tmp = ImageDraw.Draw(Image.new("L", (1, 1)))
    ws = text.split()
    lines = [text]
    if len(ws) >= 3 and tmp.textlength(text, font=f) > width * 0.5:
        best = min(
            ((max(tmp.textlength(" ".join(ws[:k]), font=f), tmp.textlength(" ".join(ws[k:]), font=f)), [" ".join(ws[:k]), " ".join(ws[k:])]) for k in range(1, len(ws))),
            key=lambda x: x[0],
        )
        lines = best[1]
    lh = int(size * 1.15)
    h = lh * len(lines) + 40
    mask = Image.new("L", (width, h), 0)
    d = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        d.text((width / 2, 20 + i * lh + lh / 2), line, font=f, fill=255, anchor="mm")
    shadow = mask.filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(255, int(v * 1.6)))
    im = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    im.paste((0, 0, 0, 190), (0, 0), shadow)
    im.paste((255, 255, 255, 255), (0, 0), mask)
    return im
