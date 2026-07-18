"""Build the recruiter walkthrough from verified MerchantShield UI captures.

The output is an animated WebP so the repository does not depend on ffmpeg or a
platform-specific video codec. Every frame is derived from a real Streamlit page
capture stored under ``docs/walkthrough/frames``; only captions and cross-fades
are added.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FRAMES = ROOT / "docs" / "walkthrough" / "frames"
DEFAULT_OUTPUT = ROOT / "docs" / "walkthrough" / "merchantshield-walkthrough.webp"
CANVAS_SIZE = (1280, 720)

PAGE_TITLES = {
    "overview": "Merchant overview",
    "upload-data": "Guided data upload",
    "data-quality": "Validation & data health",
    "profitability": "Return-adjusted profitability",
    "cash-flow": "30-day cash-flow forecast",
    "settlements": "Settlement reconciliation",
    "refund-risk": "Explainable risk review",
    "recommendations": "Actionable recommendations",
    "reports": "Executive reporting",
    "settings": "Responsible controls",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames-dir", type=Path, default=DEFAULT_FRAMES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fps", type=int, default=6)
    parser.add_argument("--hold-seconds", type=float, default=1.05)
    parser.add_argument("--transition-seconds", type=float, default=0.5)
    parser.add_argument("--quality", type=int, default=80)
    return parser.parse_args()


def discover_frames(frames_dir: Path) -> list[Path]:
    paths = sorted([*frames_dir.glob("*.jpg"), *frames_dir.glob("*.png")])
    numbered = [path for path in paths if re.match(r"^\d{2}-", path.name)]
    if len(numbered) < 2:
        raise SystemExit(
            f"Expected at least two numeric JPG/PNG captures in {frames_dir}; "
            "use names such as 01-overview.jpg and 02-upload-data.jpg."
        )
    return numbered


def font(size: int, *, semibold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = (
        ["C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if semibold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    names.extend(
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if semibold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        ]
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def fit_capture(source: Image.Image) -> Image.Image:
    """Resize a capture without distortion or loss of visible UI."""
    source = source.convert("RGB")
    target_w, target_h = CANVAS_SIZE
    scale = min(target_w / source.width, target_h / source.height)
    resized = source.resize(
        (round(source.width * scale), round(source.height * scale)), Image.Resampling.LANCZOS
    )
    canvas = Image.new("RGB", CANVAS_SIZE, color=(3, 31, 61))
    left = (target_w - resized.width) // 2
    top = (target_h - resized.height) // 2
    canvas.paste(resized, (left, top))
    return canvas


def page_slug(path: Path) -> str:
    return re.sub(r"^\d{2}-", "", path.stem)


def title_for(path: Path) -> str:
    slug = page_slug(path)
    return PAGE_TITLES.get(slug, slug.replace("-", " ").title())


def add_page_caption(image: Image.Image, *, index: int, total: int, title: str) -> Image.Image:
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas, "RGBA")
    label_font = font(22, semibold=True)
    counter_font = font(14, semibold=True)
    title_bbox = draw.textbbox((0, 0), title, font=label_font)
    width = title_bbox[2] - title_bbox[0]
    x0, y0 = 322, 22
    draw.rounded_rectangle((x0, y0, x0 + width + 132, y0 + 54), radius=12, fill=(3, 34, 67, 232))
    draw.rounded_rectangle((x0 + 14, y0 + 15, x0 + 50, y0 + 39), radius=8, fill=(12, 157, 136, 255))
    counter = f"{index:02d}"
    counter_bbox = draw.textbbox((0, 0), counter, font=counter_font)
    counter_w = counter_bbox[2] - counter_bbox[0]
    draw.text((x0 + 32 - counter_w / 2, y0 + 17), counter, font=counter_font, fill="white")
    draw.text((x0 + 64, y0 + 12), title, font=label_font, fill="white")
    draw.text(
        (x0 + width + 86, y0 + 19),
        f"/ {total:02d}",
        font=counter_font,
        fill=(179, 197, 213, 255),
    )
    return canvas


def overlay_card(background: Image.Image, *, end: bool = False) -> Image.Image:
    canvas = background.filter(ImageFilter.GaussianBlur(radius=6)).convert("RGBA")
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((0, 0, *CANVAS_SIZE), fill=(2, 25, 50, 218))
    if end:
        eyebrow = "MERCHANTSHIELD"
        headline = "From sales data to cash confidence"
        subhead = "Profitability  •  settlements  •  forecast  •  risk  •  actions"
    else:
        eyebrow = "MERCHANTSHIELD"
        headline = "Merchant finance, made decision-ready"
        subhead = "A guided tour built from the live Streamlit product"

    eyebrow_font = font(18, semibold=True)
    headline_font = font(42, semibold=True)
    subhead_font = font(20)
    left = 108
    draw.rounded_rectangle((left, 236, left + 58, 244), radius=4, fill=(17, 188, 163, 255))
    draw.text((left, 270), eyebrow, font=eyebrow_font, fill=(64, 212, 191, 255))
    draw.text((left, 308), headline, font=headline_font, fill="white")
    draw.text((left, 374), subhead, font=subhead_font, fill=(205, 217, 228, 255))
    draw.text(
        (left, 450),
        "Synthetic Acme Merchants data  •  explainable decision support",
        font=font(15),
        fill=(157, 181, 202, 255),
    )
    return canvas.convert("RGB")


def repeated(frame: Image.Image, count: int) -> list[Image.Image]:
    return [frame.copy() for _ in range(max(1, count))]


def build(args: argparse.Namespace) -> tuple[int, float]:
    if args.fps < 2 or args.fps > 24:
        raise SystemExit("--fps must be between 2 and 24")
    if not 1 <= args.quality <= 100:
        raise SystemExit("--quality must be between 1 and 100")

    paths = discover_frames(args.frames_dir)
    screens = [fit_capture(Image.open(path)) for path in paths]
    labelled = [
        add_page_caption(screen, index=index, total=len(paths), title=title_for(path))
        for index, (path, screen) in enumerate(zip(paths, screens, strict=True), start=1)
    ]

    hold_count = max(1, round(args.hold_seconds * args.fps))
    transition_count = max(1, round(args.transition_seconds * args.fps))
    card_count = max(1, round(1.5 * args.fps))
    frames = repeated(overlay_card(screens[0]), card_count)

    for index, frame in enumerate(labelled):
        frames.extend(repeated(frame, hold_count))
        if index < len(labelled) - 1:
            following = labelled[index + 1]
            for step in range(1, transition_count + 1):
                frames.append(Image.blend(frame, following, step / (transition_count + 1)))

    frames.extend(repeated(overlay_card(screens[0], end=True), card_count))
    duration_ms = round(1000 / args.fps)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        args.output,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        quality=args.quality,
        method=6,
        minimize_size=True,
    )
    seconds = len(frames) * duration_ms / 1000
    return len(frames), seconds


def main() -> None:
    args = parse_args()
    frame_count, seconds = build(args)
    size_mb = args.output.stat().st_size / 1_048_576
    print(
        f"Built {args.output.relative_to(ROOT)}: {frame_count} frames, "
        f"{seconds:.1f}s, {size_mb:.2f} MiB"
    )


if __name__ == "__main__":
    main()
