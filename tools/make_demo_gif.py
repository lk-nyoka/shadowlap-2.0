"""Render docs/demo.gif: a terminal-style recording of one real replay run.

    python tools/make_demo_gif.py            (needs Pillow: pip install pillow; only for this script)

The text is the actual output of `python -m shadowlap2 replay` on the bundled
mower log, captured at render time. Nothing is typed in by hand.
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = "examples/logs/mower_child_steps_in.mowerlog.jsonl"
CMD = [sys.executable, "-m", "shadowlap2", "replay", LOG]


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf",
              "/System/Library/Fonts/Menlo.ttc"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def main():
    out = subprocess.run(CMD, cwd=ROOT, capture_output=True, text=True).stdout.rstrip().splitlines()
    lines = ["$ python -m shadowlap2 replay " + LOG] + out
    f = font(15)
    W, lh, pad = 1180, 22, 18
    H = pad * 2 + lh * (len(lines) + 1)
    colors = {"VETO": (255, 120, 120), "HOLD": (255, 190, 90), "CLAMP": (255, 220, 120),
              "APPROVE": (140, 220, 140), "verdict": (120, 200, 255), "margin": (120, 200, 255)}
    frames, durations = [], []

    def draw(n, cursor=True):
        im = Image.new("RGB", (W, H), (22, 24, 28))
        d = ImageDraw.Draw(im)
        for i, ln in enumerate(lines[:n]):
            col = (225, 225, 225)
            for k, c in colors.items():
                if k in ln:
                    col = c
            if i == 0:
                col = (180, 180, 255)
            d.text((pad, pad + i * lh), ln, font=f, fill=col)
        if cursor:
            d.rectangle([pad, pad + n * lh + 4, pad + 9, pad + n * lh + 18], fill=(200, 200, 200))
        return im

    for n in range(1, len(lines) + 1):
        frames.append(draw(n))
        durations.append(900 if n == 1 else (700 if any(k in lines[n - 1] for k in ("VETO", "HOLD", "margin",
                                                                                  "verdict")) else 260))
    frames.append(draw(len(lines), cursor=False))
    durations.append(5000)
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    path = os.path.join(ROOT, "docs", "demo.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"wrote {path} ({len(frames)} frames)")


if __name__ == "__main__":
    main()
