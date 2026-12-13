"""Render today's Short from your real analytics numbers.

The look follows the reference channel's format: a phone-style analytics dashboard
(dark app UI) that scrolls slowly, with a big caption ("Try this audio 😱") in a red box.
Every number on screen comes from data/latest.json, i.e. your own channel.
Writes out/short.mp4 and out/short.png.
"""
import argparse
import datetime as dt
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import DATA, ROOT, load_config, read_json, today
from music import make_track

W, H, FPS = 1080, 1920, 30
BG, TILE, LINE = (15, 15, 15), (39, 39, 39), (62, 62, 62)
TEXT, MUTED, GREEN, RED = (241, 241, 241), (170, 170, 170), (43, 166, 64), (232, 22, 34)

FONTS = {
    "bold": ["/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Bold.ttf",
             "/usr/share/fonts/truetype/roboto/hinted/Roboto-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "medium": ["/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf",
               "/usr/share/fonts/truetype/roboto/hinted/Roboto-Medium.ttf",
               "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "regular": ["/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Regular.ttf",
                "/usr/share/fonts/truetype/roboto/hinted/Roboto-Regular.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
_cache = {}


def font(kind, size):
    key = (kind, size)
    if key not in _cache:
        path = next((p for p in FONTS[kind] if Path(p).exists()), None)
        _cache[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)
    return _cache[key]


def emoji(char, size):
    """Colour emoji as an RGBA image, or None if the emoji font isn't installed."""
    if not Path(EMOJI_FONT).exists():
        return None
    f = ImageFont.truetype(EMOJI_FONT, 109)
    im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), char, font=f, embedded_color=True)
    im = im.crop(im.getbbox())
    return im.resize((int(im.width * size / im.height), size), Image.LANCZOS)


def is_emoji(ch):
    return ord(ch) >= 0x2600 and not (0x3000 <= ord(ch) <= 0xFFEF)


def text_emoji(img, d, xy, text, f, fill):
    """Draw text, swapping emoji characters for colour emoji images."""
    x, y = xy
    size = int(f.size * 1.05)
    buf = ""
    for ch in text + "\0":
        if ch == "\0" or is_emoji(ch):
            if buf:
                d.text((x, y), buf, font=f, fill=fill)
                x += d.textlength(buf, font=f)
                buf = ""
            if ch not in ("\0", "\ufe0f"):
                e = emoji(ch, size)
                if e:
                    img.paste(e, (int(x), int(y)), e)
                    x += e.width + 2
        else:
            buf += ch


def short_num(n, decimals_small=False):
    """YouTube style: 7.8m, 8.9k, 924. None means unknown and is shown as a dash."""
    if n is None:
        return "–"
    n = float(n)
    if abs(n) >= 1e6:
        return f"{n / 1e6:.1f}m".replace(".0m", "m")
    if abs(n) >= 1e4 or (decimals_small and abs(n) >= 1e3):
        return f"{n / 1e3:.1f}k".replace(".0k", "k")
    return f"{int(round(n)):,}"


def up_badge(d, x, y, r, up=True):
    d.ellipse([x, y, x + 2 * r, y + 2 * r], fill=GREEN if up else RED)
    cx, cy = x + r, y + r
    s = r * 0.55
    if up:
        d.polygon([(cx, cy - s), (cx - s * 0.8, cy), (cx + s * 0.8, cy)], fill=BG)
        d.rectangle([cx - s * 0.22, cy - 2, cx + s * 0.22, cy + s], fill=BG)
    else:
        d.polygon([(cx, cy + s), (cx - s * 0.8, cy), (cx + s * 0.8, cy)], fill=BG)
        d.rectangle([cx - s * 0.22, cy - s, cx + s * 0.22, cy + 2], fill=BG)


def trend(cur, prev_block, key):
    """True/False for up/down versus the previous 28 days, None when unknown or flat."""
    if cur is None or not prev_block or prev_block.get(key) is None:
        return None
    if cur > prev_block[key]:
        return True
    if cur < prev_block[key]:
        return False
    return None


def age_text(published_at):
    if not published_at:
        return ""
    t = dt.datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    delta = dt.datetime.now(dt.timezone.utc) - t
    days, hours = delta.days, delta.seconds // 3600
    if days >= 1:
        return f"First {days} day{'s' if days != 1 else ''}, {hours} hour{'s' if hours != 1 else ''}"
    return f"First {hours} hour{'s' if hours != 1 else ''}"


def dashboard(s, thumb=None):
    """The full (tall) dashboard page; frames are crops of it while it scrolls."""
    page = Image.new("RGB", (W, 2700), BG)
    d = ImageDraw.Draw(page)
    x0, x1 = 34, W - 34

    # Header: avatar, channel name, total subscribers.
    av = Image.new("RGB", (200, 200), (40, 110, 200))
    ad = ImageDraw.Draw(av)
    ad.ellipse([62, 40, 138, 116], fill=(30, 170, 220))
    ad.ellipse([30, 125, 170, 265], fill=(30, 170, 220))
    mask = Image.new("L", (200, 200), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, 199, 199], fill=255)
    page.paste(av, (x0, 60), mask)
    name = s.get("channel_title") or "Your channel"
    d.text((x0 + 245, 95), name, font=font("medium", 41), fill=TEXT)
    d.text((x0 + 245, 145), f"{int(s['subscribers']):,}", font=font("bold", 60), fill=TEXT)
    d.text((x0 + 245, 220), "Total subscribers", font=font("regular", 34), fill=MUTED)

    # Channel analytics, last 28 days.
    d.text((x0, 345), "Channel analytics", font=font("bold", 44), fill=TEXT)
    lt = "Last 28 days"
    d.text((x1 - d.textlength(lt, font=font("regular", 30)), 356), lt, font=font("regular", 30), fill=MUTED)
    prev = s.get("prev")
    tiles = [
        ("Views", short_num(s["views_28d"]), trend(s["views_28d"], prev, "views_28d")),
        ("Watch time (hours)", short_num(s["watch_hours_28d"], True), trend(s["watch_hours_28d"], prev, "watch_hours_28d")),
        ("Subscribers", ("+" if (s["subs_gained_28d"] or 0) >= 0 else "") + short_num(s["subs_gained_28d"], True),
         trend(s["subs_gained_28d"], prev, "subs_gained_28d")),
        ("Likes", short_num(s.get("likes_28d", 0), True), trend(s.get("likes_28d", 0), prev, "likes_28d")),
    ]
    tw, th, gap = (x1 - x0 - 24) / 2, 200, 22
    for i, (label, val, up) in enumerate(tiles):
        tx = x0 + (i % 2) * (tw + 24)
        ty = 425 + (i // 2) * (th + gap)
        d.rounded_rectangle([tx, ty, tx + tw, ty + th], radius=28, fill=TILE)
        d.text((tx + 42, ty + 42), label, font=font("regular", 31), fill=(210, 210, 210))
        d.text((tx + 42, ty + 100), val, font=font("bold", 48), fill=TEXT)
        if up is not None:
            vw = d.textlength(val, font=font("bold", 48))
            up_badge(d, tx + 42 + vw + 16, ty + 112, 19, up)

    # Latest published content.
    y = 905
    d.text((x0, y), "Latest published content", font=font("bold", 44), fill=TEXT)
    v = s.get("latest_video")
    cy0 = y + 80
    d.rounded_rectangle([x0, cy0, x1, cy0 + (1110 if v else 200)], radius=28, fill=(28, 28, 28), outline=(48, 48, 48), width=2)
    if v:
        if thumb is not None:
            t = thumb.resize((120, 213), Image.LANCZOS)
            mask = Image.new("L", t.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, t.width - 1, t.height - 1], radius=12, fill=255)
            page.paste(t, (x0 + 80, cy0 + 14), mask)
        else:
            d.rounded_rectangle([x0 + 80, cy0 + 14, x0 + 200, cy0 + 227], radius=12, fill=(60, 60, 70))
        title = v["title"] if len(v["title"]) <= 32 else v["title"][:31] + "…"
        text_emoji(page, d, (x0 + 275, cy0 + 50), title, font("regular", 36), TEXT)
        d.text((x0 + 275, cy0 + 105), age_text(v.get("published_at")), font=font("regular", 33), fill=MUTED)
        d.line([(x0 + 80, cy0 + 250), (x1 - 40, cy0 + 250)], fill=LINE, width=2)
        # stats row: views, likes, comments
        sy = cy0 + 290
        sx = x0 + 80
        for icon, val in (("bars", v["views"]), ("like", v["likes"]), ("comment", v["comments"])):
            if icon == "bars":
                for k, hgt in enumerate((14, 26, 20)):
                    d.rectangle([sx + k * 10, sy + 34 - hgt, sx + k * 10 + 5, sy + 34], fill=TEXT)
                d.line([(sx - 2, sy + 36), (sx + 30, sy + 36)], fill=TEXT, width=3)
            elif icon == "like":
                d.rounded_rectangle([sx, sy + 12, sx + 9, sy + 36], radius=2, outline=TEXT, width=3)
                d.polygon([(sx + 12, sy + 14), (sx + 20, sy), (sx + 26, sy + 2), (sx + 24, sy + 14), (sx + 34, sy + 14),
                           (sx + 30, sy + 36), (sx + 12, sy + 36)], outline=TEXT)
            else:
                d.rounded_rectangle([sx, sy + 2, sx + 34, sy + 28], radius=4, outline=TEXT, width=3)
                d.polygon([(sx + 6, sy + 28), (sx + 6, sy + 38), (sx + 16, sy + 28)], fill=TEXT)
            d.text((sx + 50, sy - 4), short_num(val, True), font=font("regular", 36), fill=TEXT)
            sx += 260
        d.polygon([(x1 - 85, sy + 26), (x1 - 70, sy + 10), (x1 - 55, sy + 26)], outline=TEXT)
        d.line([(x0 + 40, cy0 + 360), (x1 - 40, cy0 + 360)], fill=LINE, width=2)
        rows = [
            ("Ranking by views", f"{v['rank']} of {v['rank_of']}", None, True),
            ("Views", short_num(v["views"], True), True, False),
            ("Average percentage viewed", f"{v['avg_pct_viewed']}%" if v.get("avg_pct_viewed") is not None else "–", True, False),
            ("Likes", short_num(v["likes"], True), True, False),
        ]
        ry = cy0 + 400
        for label, val, badge, chevron in rows:
            d.text((x0 + 40, ry), label, font=font("regular", 35), fill=TEXT)
            right = x1 - 40 - (70 if (badge or chevron) else 0)
            d.text((right - d.textlength(val, font=font("regular", 35)), ry), val, font=font("regular", 35), fill=TEXT)
            if badge and val not in ("0", "–"):
                up_badge(d, x1 - 40 - 46, ry + 2, 21)
            if chevron:
                d.line([(x1 - 70, ry + 6), (x1 - 56, ry + 20), (x1 - 70, ry + 34)], fill=TEXT, width=3)
            ry += 96
        d.line([(x0 + 40, ry - 20), (x1 - 40, ry - 20)], fill=LINE, width=2)
        d.text((x0 + 40, ry + 15), "Comments", font=font("regular", 35), fill=TEXT)
        cv = f"{v['comments']:,}"
        d.text((x1 - 40 - d.textlength(cv, font=font("regular", 35)), ry + 15), cv, font=font("regular", 35), fill=TEXT)
        by = ry + 130
        d.rounded_rectangle([x0 + 40, by, x1 - 40, by + 100], radius=50, fill=(48, 48, 48))
        bt = "Go to video analytics"
        d.text(((W - d.textlength(bt, font=font("medium", 34))) / 2, by + 30), bt, font=font("medium", 34), fill=TEXT)
    else:
        d.text((x0 + 60, cy0 + 60), "No published content yet", font=font("regular", 36), fill=MUTED)
    return page


def caption_layer(text, emo):
    """Red rounded box with white bold text and an emoji, like the reference's caption."""
    f = font("bold", 86)
    tmp = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    tw = tmp.textlength(text, font=f)
    e = emoji(emo, 88) if emo else None
    ew = (e.width + 6) if e else 0
    pad_x, box_h = 26, 128
    layer = Image.new("RGBA", (int(tw + ew + 2 * pad_x), box_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([0, 0, layer.width - 1, box_h - 1], radius=14, fill=RED + (255,))
    d.text((pad_x, 12), text, font=f, fill=(255, 255, 255))
    if e:
        layer.alpha_composite(e, (int(pad_x + tw + 6), (box_h - e.height) // 2))
    return layer


def pick_seconds(cfg):
    if cfg.get("seconds"):
        return int(cfg["seconds"])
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
    s = s or {"channel_title": cfg.get("channel_name"), "subscribers": 0, "views_28d": 0, "watch_hours_28d": 0,
              "subs_gained_28d": 0, "likes_28d": 0, "latest_video": None}

    s["channel_title"] = s.get("channel_title") or cfg.get("channel_name")
    captions = cfg.get("captions") or ["Try this audio"]
    caption = captions[(args.day - 1) % len(captions)]
    cap = caption_layer(caption, cfg.get("caption_emoji", "\U0001F631"))

    # Thumbnail of the latest video: yesterday's render if we have it, else a mini of today's page.
    prev_still = DATA / "renders" / f"day-{args.day - 1}.png"
    thumb = Image.open(prev_still).convert("RGB") if prev_still.exists() else dashboard(s).crop((0, 0, W, H))
    page = dashboard(s, thumb)

    seconds = pick_seconds(cfg)
    scroll_max = 480 if s.get("latest_video") else 120  # px the page scrolls over the video, like a slow thumb scroll
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    def frame(t):
        k = max(0.0, min(1.0, (t - 0.8) / max(1.0, seconds - 2.0)))
        k = k * k * (3 - 2 * k)
        off = int(k * scroll_max)
        im = page.crop((0, off, W, off + H)).convert("RGBA")
        cy = 860 - int(0.2 * off)  # caption sits mid-screen, drifting slightly
        im.alpha_composite(cap, ((W - cap.width) // 2, cy))
        return im.convert("RGB")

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
            p.stdin.write(frame(i / FPS).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise SystemExit("ffmpeg failed")
    frame(0).save(out.with_suffix(".png"))
    print(f"Rendered Day {args.day}: {seconds}s, caption '{caption}' -> {out}")


if __name__ == "__main__":
    main()
