"""Render today's "Day N" Short from your real analytics numbers.

Draws a vertical 1080x1920 video with an animated stats dashboard (our own design,
not a screen recording), mixes in an original track and writes out/short.mp4.
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import DATA, ROOT, load_config, read_json, today
from music import make_track

W, H, FPS = 1080, 1920, 30
BG_TOP, BG_BOTTOM = (12, 12, 20), (34, 18, 48)
CARD, CARD_LINE = (24, 24, 34), (60, 60, 80)
ACCENT, GOOD, TEXT, MUTED = (255, 72, 96), (64, 220, 140), (245, 245, 250), (150, 150, 170)

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def font(size):
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


def fmt(n):
    n = float(n)
    for unit, div in (("M", 1e6), ("K", 1e3)):
        if abs(n) >= max(div, 100_000):
            return f"{n / div:.1f}{unit}".replace(".0", "")
    return f"{int(round(n)):,}"


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def centered(draw, y, text, f, fill):
    w = draw.textlength(text, font=f)
    draw.text(((W - w) / 2, y), text, font=f, fill=fill)


def background():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return img


def frame(base, t, total, s, day, cfg):
    img = base.copy()
    d = ImageDraw.Draw(img)

    # Hook at the top (first second pops in).
    pop = ease(t / 0.6)
    size = int(150 * (0.6 + 0.4 * pop))
    centered(d, 120, f"DAY {day}", font(size), ACCENT)
    centered(d, 300, cfg["series_name"].format(day=day).upper().replace(f"DAY {day} ", ""), font(46), TEXT)

    # Dashboard card.
    x0, y0, x1, y1 = 70, 420, W - 70, 1560
    d.rounded_rectangle([x0, y0, x1, y1], radius=40, fill=CARD, outline=CARD_LINE, width=3)
    d.text((x0 + 50, y0 + 40), "Channel analytics", font=font(44), fill=TEXT)
    d.text((x0 + 50, y0 + 100), s.get("channel_title") or "My channel", font=font(34), fill=MUTED)

    grow = ease((t - 0.5) / 2.5)
    d.text((x0 + 50, y0 + 170), "Subscribers", font=font(36), fill=MUTED)
    d.text((x0 + 50, y0 + 215), fmt(s["subscribers"] * grow), font=font(130), fill=TEXT)

    tiles = [
        ("Views (28 days)", s["views_28d"]),
        ("Watch hours", s["watch_hours_28d"]),
        ("New subs (28d)", s["subs_gained_28d"]),
    ]
    tw = (x1 - x0 - 100 - 40) / 3
    for i, (label, val) in enumerate(tiles):
        tx = x0 + 50 + i * (tw + 20)
        d.rounded_rectangle([tx, y0 + 400, tx + tw, y0 + 560], radius=24, fill=(32, 32, 46))
        d.text((tx + 20, y0 + 420), label, font=font(26), fill=MUTED)
        d.text((tx + 20, y0 + 465), fmt(val * grow), font=font(62), fill=GOOD if i == 2 else TEXT)

    # Daily views line chart, drawn left to right.
    cx0, cy0, cx1, cy1 = x0 + 50, y0 + 620, x1 - 50, y1 - 60
    d.text((cx0, cy0), "Views per day", font=font(32), fill=MUTED)
    cy0 += 60
    for g in range(4):
        gy = cy0 + (cy1 - cy0) * g / 3
        d.line([(cx0, gy), (cx1, gy)], fill=(44, 44, 60), width=2)
    vals = s["daily_views"] or [0, 0]
    if len(vals) == 1:
        vals = vals * 2
    top = max(vals) or 1
    pts = [(cx0 + (cx1 - cx0) * i / (len(vals) - 1), cy1 - (cy1 - cy0) * v / top) for i, v in enumerate(vals)]
    shown = ease((t - 1.0) / 4.0)
    n = max(2, int(round(1 + shown * (len(pts) - 1))))
    seg = pts[:n]
    d.polygon(seg + [(seg[-1][0], cy1), (seg[0][0], cy1)], fill=(70, 30, 50))
    d.line(seg, fill=ACCENT, width=8, joint="curve")
    lx, ly = seg[-1]
    d.ellipse([lx - 14, ly - 14, lx + 14, ly + 14], fill=ACCENT)
    d.text((cx1 - 260, cy0 - 50), f"Top day: {fmt(top)}", font=font(30), fill=TEXT)

    # Call to action at the end.
    if t > total - 4:
        a = ease((t - (total - 4)) / 0.6)
        y = 1650 + int(40 * (1 - a))
        centered(d, y, "SUBSCRIBE", font(90), ACCENT)
        centered(d, y + 115, f"to see Day {day + 1}", font(50), TEXT)
    else:
        centered(d, 1660, "Real numbers. No edits.", font(48), MUTED)
    return img


def pick_seconds(cfg):
    ins = read_json(DATA / "reference" / "insights.json", {})
    bucket = ins.get("best_length_bucket_seconds")
    sec = bucket + 2 if bucket is not None else cfg["default_seconds"]  # middle of the best 5-second bucket
    return int(max(cfg["min_seconds"], min(cfg["max_seconds"], sec)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=int, required=True)
    ap.add_argument("--out", default=str(ROOT / "out" / "short.mp4"))
    ap.add_argument("--require-fresh", action="store_true",
                    help="fail unless today's analytics were fetched (used before a real upload)")
    args = ap.parse_args()
    cfg = load_config()
    s = read_json(DATA / "latest.json", None)
    if args.require_fresh and (not s or s.get("date") != today().isoformat()):
        raise SystemExit("No fresh analytics for today, so not rendering a video that claims real numbers.")
    s = s or {
        "channel_title": "My channel", "subscribers": 0, "views_28d": 0, "watch_hours_28d": 0,
        "subs_gained_28d": 0, "daily_views": [0, 0],
    }
    seconds = pick_seconds(cfg)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    base = background()
    with tempfile.TemporaryDirectory() as tmp:
        audio = make_track(seconds, args.day, Path(tmp) / "music.wav")
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", str(audio), "-map", "0:v", "-map", "1:a", "-t", str(seconds),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out),
        ]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(seconds * FPS):
            p.stdin.write(frame(base, i / FPS, seconds, s, args.day, cfg).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise SystemExit("ffmpeg failed")
    # A thumbnail-style still of the finished dashboard, kept in the repo history.
    frame(base, seconds - 0.1, seconds, s, args.day, cfg).save(out.with_suffix(".png"))
    print(f"Rendered Day {args.day}: {seconds}s -> {out}")


if __name__ == "__main__":
    main()
