"""Render docs/demo.gif: a terminal-style recording of one real replay run.

    python tools/make_demo_gif.py            (needs Pillow: pip install pillow; only for this script)

The text is the actual output of four real commands, captured at render time (only routine lines
are filtered out). Nothing is typed in by hand: a stop before harm, a receipt check, and the same
stuck-sensor log failing once the shadow checker is switched off.
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUCK = "examples/logs/mower_range_stuck_safe.csv"
CMDS = [
    ["replay", "examples/logs/mower_child_steps_in.mowerlog.jsonl"],
    ["replay", STUCK, "--profile", "robot_mower", "--receipts", "receipts.jsonl"],
    ["verify-receipts", "receipts.jsonl", STUCK, "--profile", "robot_mower"],
    ["replay", STUCK, "--profile", "robot_mower", "--layers-off", "shadow,handoff"],
]
KEEP = ("verdict", "recorded harm", "time margin", "VETO", "HOLD", "receipts", "first intervention", "layers")


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf",
              "/System/Library/Fonts/Menlo.ttc"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def main():
    lines = []
    for c in CMDS:
        out = subprocess.run([sys.executable, "-m", "shadowlap2"] + c, cwd=ROOT, capture_output=True, text=True)
        lines.append("$ python -m shadowlap2 " + " ".join(c))
        body = out.stdout.rstrip().splitlines()
        lines += [l for l in body if any(k in l for k in KEEP) and not l.startswith("wrote")][:8]
        lines.append("")
    try:
        os.remove(os.path.join(ROOT, "receipts.jsonl"))
    except OSError:
        pass
    f = font(15)
    W, lh, pad = 1240, 21, 18
    H = pad * 2 + lh * (len(lines) + 1)
    colors = {"VETO": (255, 120, 120), "HOLD": (255, 190, 90), "GATE_TOO_LATE": (255, 110, 110),
              "STOPPED_BEFORE_HARM": (130, 225, 130), "VERIFIED": (130, 225, 130), "margin": (120, 200, 255)}
    frames, durations = [], []

    def draw(n, cursor=True):
        im = Image.new("RGB", (W, H), (22, 24, 28))
        d = ImageDraw.Draw(im)
        for i, ln in enumerate(lines[:n]):
            col = (225, 225, 225)
            for k, c in colors.items():
                if k in ln:
                    col = c
            if ln.startswith("$"):
                col = (180, 180, 255)
            d.text((pad, pad + i * lh), ln, font=f, fill=col)
        if cursor:
            d.rectangle([pad, pad + n * lh + 4, pad + 9, pad + n * lh + 18], fill=(200, 200, 200))
        return im

    for n in range(1, len(lines) + 1):
        frames.append(draw(n))
        durations.append(1100 if lines[n - 1].startswith("$") else
                         (900 if any(k in lines[n - 1] for k in ("VETO", "HOLD", "margin", "verdict")) else 260))
    frames.append(draw(len(lines), cursor=False))
    durations.append(5000)
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    path = os.path.join(ROOT, "docs", "demo.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"wrote {path} ({len(frames)} frames)")


if __name__ == "__main__":
    main()
