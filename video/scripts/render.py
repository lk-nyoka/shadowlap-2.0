"""Render the Shadow Lap film: eight scenes drawn frame by frame from the project's real outputs.

    python video/scripts/audio.py                       # original soundtrack first
    python video/scripts/render.py --frames 3,40,70     # look at single frames (PNG) before a full render
    python video/scripts/render.py                      # full film -> video/exports/shadow-lap-film.mp4

Needs Pillow and ffmpeg. Every number on screen is listed with its source in video/CLAIMS-LEDGER.md.
"""
import json
import math
import os
import shutil
import subprocess
import sys
from multiprocessing import Pool

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from timeline import DURATION, FPS, H, SCENES, W, sim_to_film  # noqa: E402

VID = os.path.dirname(HERE)
DATA = os.path.join(VID, "data")
EXPORTS = os.path.join(VID, "exports")
TMP = os.path.join(EXPORTS, "scenes")

# palette (from the production brief)
OBSIDIAN = (7, 11, 16)
NAVY = (16, 27, 41)
STEEL = (83, 100, 118)
MUTED = (140, 156, 172)
ICE = (237, 244, 248)
CYAN = (84, 221, 245)
AMBER = (255, 184, 77)
RED = (255, 82, 99)
GREEN = (85, 221, 165)

if os.name == "nt":
    FD = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    FONT_FILES = {"display": "segoeui.ttf", "displayb": "segoeuib.ttf", "light": "segoeuil.ttf",
                  "body": "segoeui.ttf", "medium": "segoeuib.ttf", "mono": "consola.ttf",
                  "monob": "consolab.ttf"}
else:
    FD = "/usr/share/fonts/opentype/inter/"
    FONT_FILES = {"display": "InterDisplay-SemiBold.otf", "displayb": "InterDisplay-Bold.otf",
                  "light": "InterDisplay-Light.otf", "body": "Inter-Regular.otf", "medium": "Inter-Medium.otf",
                  "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                  "monob": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"}


def ffmpeg_path():
    available = shutil.which("ffmpeg")
    if available:
        return available
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return "ffmpeg"


FFMPEG = ffmpeg_path()
_f = {}


def font(kind, size):
    key = (kind, size)
    if key not in _f:
        name = FONT_FILES[kind]
        path = name if os.path.isabs(name) else os.path.join(FD, name)
        _f[key] = ImageFont.truetype(path, size)
    return _f[key]


TRACE = json.load(open(os.path.join(DATA, "sim_trace.json")))
CLAIMS = json.load(open(os.path.join(DATA, "claims.json")))


# ---------------------------------------------------------------- helpers
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ramp(t, t0, dur=0.6):
    return ease((t - t0) / dur)


def fade_window(t, t0, t1, fin=0.5, fout=0.5):
    return clamp(min((t - t0) / fin if fin else 1, (t1 - t) / fout if fout else 1))


def col(c, a):
    return (c[0], c[1], c[2], int(255 * clamp(a)))


_bg = None


def background():
    global _bg
    if _bg is None:
        img = Image.new("RGB", (W, H), OBSIDIAN)
        px = img.load()
        cx, cy = W * 0.62, H * 0.38
        for y in range(0, H, 2):
            for x in range(0, W, 2):
                d = math.hypot((x - cx) / W, (y - cy) / H)
                k = clamp(1 - d * 1.6) ** 2 * 0.55
                c = tuple(int(OBSIDIAN[i] + (NAVY[i] - OBSIDIAN[i]) * k) for i in range(3))
                for dx in (0, 1):
                    for dy in (0, 1):
                        if x + dx < W and y + dy < H:
                            px[x + dx, y + dy] = c
        _bg = img
    return _bg


class Frame:
    def __init__(self):
        self.base = background().copy().convert("RGBA")
        self.layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.layer)

    def text(self, xy, s, kind, size, color, a=1.0, anchor="la", spacing=0, rise=0.0):
        if a <= 0.003:
            return
        x, y = xy
        f = font(kind, size)
        if spacing:
            total = sum(f.getlength(ch) for ch in s) + spacing * max(0, len(s) - 1)
            if anchor[0] == "m":
                x -= total / 2
            elif anchor[0] == "r":
                x -= total
            glyph_anchor = "l" + anchor[1:]
            for ch in s:
                self.d.text((x, y + rise), ch, font=f, fill=col(color, a), anchor=glyph_anchor)
                x += f.getlength(ch) + spacing
        else:
            self.d.text((x, y + rise), s, font=f, fill=col(color, a), anchor=anchor)

    def width(self, s, kind, size, spacing=0):
        return font(kind, size).getlength(s) + spacing * len(s)

    def line(self, pts, color, a=1.0, w=2):
        if a > 0.003:
            self.d.line(pts, fill=col(color, a), width=w)

    def rect(self, box, color=None, a=1.0, outline=None, oa=1.0, w=2, r=0):
        if r:
            self.d.rounded_rectangle(box, radius=r, fill=col(color, a) if color else None,
                                     outline=col(outline, oa) if outline else None, width=w)
        else:
            self.d.rectangle(box, fill=col(color, a) if color else None,
                             outline=col(outline, oa) if outline else None, width=w)

    def dashed(self, p0, p1, color, a, w=2, dash=14, gap=10):
        x0, y0 = p0
        x1, y1 = p1
        L = math.hypot(x1 - x0, y1 - y0)
        if L == 0:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        s = 0.0
        while s < L:
            e = min(L, s + dash)
            self.line([(x0 + ux * s, y0 + uy * s), (x0 + ux * e, y0 + uy * e)], color, a, w)
            s += dash + gap

    def done(self, fade=1.0):
        out = Image.alpha_composite(self.base, self.layer).convert("RGB")
        if fade < 0.999:
            out = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), out, clamp(fade))
        return out


def label(fr, t, s, a=1.0):
    fr.text((96, 70), s, "mono", 20, MUTED, a, spacing=3)


def path_len(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def partial(pts, p):
    """The first fraction p of a polyline."""
    if p >= 1:
        return pts
    L = path_len(pts) * clamp(p)
    out = [pts[0]]
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg >= L:
            k = L / seg if seg else 0
            out.append((x0 + (x1 - x0) * k, y0 + (y1 - y0) * k))
            return out
        out.append((x1, y1))
        L -= seg
    return out


MOWER_GROUND = 130     # y of the ground in mower units
MOWER_NOSE = (392, 70)  # where the sensor beams start, in mower units


def mower_shape(ox, oy, s):
    """Side profile of a generic robot mower (an illustration, no real product): a low dome, a big rear wheel,
    a small front wheel and a sensor nose. Units: about 400 wide, ground at y=130."""
    dome = [(20 + 340 * u, 92 - 80 * (math.sin(math.pi * u) ** 0.55)) for u in [i / 40 for i in range(41)]]
    body = dome + [(360, 92), (20, 92)]
    sensor = [(352, 58), (392, 58), (392, 82), (356, 82)]
    pts = lambda P: [(ox + x * s, oy + y * s) for x, y in P]
    wheels = [(ox + 92 * s, oy + 92 * s, 38 * s), (ox + 318 * s, oy + 108 * s, 22 * s)]
    return pts(body), pts(sensor), wheels


def draw_mower(fr, ox, oy, s, color, a, p=1.0, w=3):
    body, sensor, wheels = mower_shape(ox, oy, s)
    fr.line(partial(body, p), color, a, w)
    if p > 0.6:
        q = clamp((p - 0.6) / 0.4)
        fr.line(partial(sensor, q), color, a, w)
        for cx, cy, r in wheels:
            fr.d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * q, fill=col(color, a), width=w)
            if q > 0.9:
                fr.d.ellipse((cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3), outline=col(color, a), width=2)


def draw_chair(fr, x, ground, s, color, a, w=3):
    """A garden chair seen side-on; x is its front edge (the side the mower meets)."""
    p = lambda X, Y: (x + X * s, ground - Y * s)
    fr.line([p(0, 0), p(0, 62)], color, a, w)              # front leg
    fr.line([p(70, 0), p(70, 62)], color, a, w)            # back leg
    fr.line([p(-4, 62), p(74, 62)], color, a, w + 1)       # seat
    fr.line([p(70, 62), p(78, 150)], color, a, w)          # backrest post
    fr.line([p(72, 100), p(77, 100)], color, a, w)


# ---------------------------------------------------------------- scenes
def s_opening(t):
    fr = Frame()
    lt = t
    p = ease(lt / 3.2)
    draw_mower(fr, 680, 300, 1.4, CYAN, 0.9 * fade_window(lt, 0, 7, 0.4, 0.8), p)
    sweep = clamp((lt - 0.4) / 2.6)
    if 0 < sweep < 1:
        x = 560 + 900 * sweep
        fr.line([(x, 330), (x - 120, 560)], ICE, 0.10 * math.sin(math.pi * sweep))
    fr.line([(420, 482), (1500, 482)], STEEL, 0.5 * ramp(lt, 0.3, 1.5), 1)
    a = ramp(lt, 3.0, 0.9) * fade_window(lt, 0, 7, 0.1, 0.8)
    fr.text((W / 2, 700), "A decision is not permission to move.", "display", 76, ICE, a, anchor="ma", rise=12 * (1 - a))
    label(fr, t, "SHADOW LAP 2.0", ramp(lt, 1.0, 1.0) * fade_window(lt, 0, 7, 0.1, 0.8))
    return fr.done(clamp(lt / 0.8))


def s_problem(t):
    fr = Frame()
    lt = t - 7.0
    fw = fade_window(lt, 0, 10, 0.4, 0.6)
    label(fr, t, "THE PROBLEM", fw)
    fr.text((150, 250), "2024 · HONDA MIIMO RECALL · UK OPSS", "mono", 24, MUTED,
            ramp(lt, 0.2) * fw, spacing=2)
    fr.text((150, 310), "A sensor's mounting shaft", "display", 57, ICE, ramp(lt, 0.6) * fw)
    fr.text((150, 386), "could stick after repeated", "display", 57, ICE, ramp(lt, 1.35) * fw)
    fr.text((150, 462), "contact with obstacles, so it", "display", 51, ICE, ramp(lt, 2.1) * fw)
    fr.text((150, 530), "might not detect them.", "display", 51, AMBER, ramp(lt, 2.8) * fw)
    # Separate the documented recall defect from our illustrative simulation.
    ca = ramp(lt, 3.4) * fw
    x0, y0 = 1180, 270
    fr.rect((x0, y0, x0 + 560, y0 + 270), NAVY, 0.9 * ca, outline=STEEL, oa=0.6 * ca, w=1, r=14)
    fr.text((x0 + 34, y0 + 24), "OUR SIMULATION · NOT HONDA DATA", "mono", 19, CYAN, ca, spacing=1)
    fr.text((x0 + 34, y0 + 66), "RANGE SENSOR A", "mono", 20, MUTED, ca, spacing=2)
    fr.text((x0 + 34, y0 + 108), "4.00 m", "monob", 64, ICE, ca)
    fr.text((x0 + 34, y0 + 196), "STUCK · STILL REPORTING CLEAR", "mono", 20, AMBER, ca, spacing=1)
    fr.text((150, 620), "UK OPSS · recall notice 2407-0132 · GOV.UK", "mono", 20, MUTED,
            ramp(lt, 4.4) * fw)
    return fr.done()


def s_architecture(t):
    fr = Frame()
    lt = t - 17.0
    fw = fade_window(lt, 0, 12, 0.4, 0.6)
    label(fr, t, "HOW IT WORKS · EVERY 50 MS", fw)
    fr.text((W / 2, 150), "The planner proposes. Shadow Lap checks.", "display", 60, ICE, ramp(lt, 0.2) * fw, anchor="ma")
    y = 330
    a1 = ramp(lt, 0.5) * fw
    fr.rect((90, y + 150, 350, y + 290), NAVY, 0.9 * a1, outline=STEEL, oa=a1, w=2, r=12)
    fr.text((220, y + 195), "UNTRUSTED", "monob", 25, ICE, a1, anchor="ma")
    fr.text((220, y + 235), "PLANNER", "monob", 28, ICE, a1, anchor="ma")
    fr.text((220, y + 270), "code · policy · LLM", "body", 18, MUTED, a1, anchor="ma")
    a2 = ramp(lt, 1.1) * fw
    fr.rect((400, y, 1095, y + 430), NAVY, 0.95 * a2, outline=CYAN, oa=0.9 * a2, w=2, r=16)
    fr.text((747, y + 18), "FIVE SAFETY LAYERS · SHADOW LAP", "monob", 22, CYAN, a2, anchor="ma", spacing=2)
    layers = ("Sensor health monitor", "Stopping-distance boundary gate", "Independent shadow checker",
              "Handoff supervisor", "Human STOP latch")
    for i, name in enumerate(layers):
        a = ramp(lt, 1.4 + 1.15 * i, 0.5) * fw
        yy = y + 65 + i * 68
        fr.rect((425, yy, 1070, yy + 54), (12, 20, 31), a, outline=STEEL, oa=0.5 * a, w=1, r=8)
        fr.text((450, yy + 14), f"0{i + 1}", "mono", 21, CYAN, a)
        fr.text((505, yy + 11), name, "medium", 25, ICE, a)
    ag = ramp(lt, 7.0, 0.8) * fw
    fr.rect((1160, y + 135, 1515, y + 300), NAVY, 0.9 * ag, outline=AMBER, oa=0.8 * ag, w=2, r=12)
    fr.text((1337, y + 153), "ACTUATOR GUARD", "monob", 21, AMBER, ag, anchor="ma")
    fr.text((1337, y + 197), "HMAC-authenticated", "body", 19, ICE, ag, anchor="ma")
    fr.text((1337, y + 229), "sequence · expiry · watchdog", "body", 17, MUTED, ag, anchor="ma")
    fr.text((1337, y + 258), "hard speed cap", "body", 18, MUTED, ag, anchor="ma")
    am = ramp(lt, 7.6, 0.8) * fw
    fr.rect((1580, y + 150, 1840, y + 290), NAVY, 0.9 * am, outline=STEEL, oa=am, w=2, r=12)
    fr.text((1710, y + 195), "MOTOR +", "monob", 25, ICE, am, anchor="ma")
    fr.text((1710, y + 235), "BLADE", "monob", 25, ICE, am, anchor="ma")
    pa = ramp(lt, 1.0, 1.4)
    fr.line(partial([(350, y + 220), (400, y + 220)], pa), CYAN, fw, 3)
    fr.line(partial([(1095, y + 220), (1160, y + 220)], ramp(lt, 6.8, 0.6)), CYAN, fw, 3)
    fr.line(partial([(1515, y + 220), (1580, y + 220)], ramp(lt, 7.4, 0.6)), CYAN, fw, 3)
    fr.text((W / 2, 840), "APPROVE  ·  CLAMP  ·  VETO", "monob", 27, ICE,
            ramp(lt, 8.0) * fw, anchor="ma", spacing=3)
    fr.text((W / 2, 900), "Deterministic. No learned model in the safety path.", "body", 27, MUTED,
            ramp(lt, 8.6) * fw, anchor="ma")
    return fr.done()


GROUND = 720          # pixel y of the ground line in the replay scene
M_X0 = 330            # pixel x of the mower's front at sim x = 0
PX_PER_M = 270.0
WORLD_RIGHT = 1250    # beams are clipped here, clear of the telemetry panel


def sim_row(key, t_sim):
    rows = TRACE[key]["rows"]
    i = int(clamp(t_sim / 0.05, 0, len(rows) - 1))
    return rows[i]


def draw_scene_world(fr, row, a, stuck, shadow_enabled, stop_t=None, crashed=False):
    t_sim, x, v, out, ra, rb, verdict, mode = row
    fr.line([(80, GROUND), (WORLD_RIGHT, GROUND)], STEEL, 0.6 * a, 1)
    chair_x = M_X0 + 3.0 * PX_PER_M
    draw_chair(fr, chair_x, GROUND, 1.5, RED if crashed else ICE, a)
    s = 0.85
    front = M_X0 + x * PX_PER_M
    ox = front - MOWER_NOSE[0] * s
    oy = GROUND - MOWER_GROUND * s
    draw_mower(fr, ox, oy, s, CYAN, a)
    sy = oy + MOWER_NOSE[1] * s
    # beams
    if ra is not None:
        end = min(WORLD_RIGHT, front + ra * PX_PER_M)
        if stuck:
            fr.dashed((front, sy - 8), (end, sy - 8), AMBER, 0.9 * a, 2)
        else:
            fr.line([(front, sy - 8), (end, sy - 8)], ICE, 0.35 * a, 2)
    if rb is not None:
        b_color = CYAN if shadow_enabled else MUTED
        fr.line([(front, sy + 8), (min(WORLD_RIGHT, front + rb * PX_PER_M), sy + 8)], b_color, 0.9 * a, 3)
    # readouts in a fixed legend above the scene
    ly = GROUND - 330
    if ra is not None:
        fr.text((96, ly), "SENSOR A", "mono", 20, MUTED, a, spacing=2)
        fr.text((96, ly + 32), f"{ra:.2f} m", "monob", 40, AMBER if stuck else ICE, a)
        if stuck:
            fr.text((96, ly + 86), "CLEAR · STUCK", "mono", 20, AMBER, a, spacing=1)
    if rb is not None:
        b_label = "SENSOR B · SHADOW CHECK" if shadow_enabled else "SENSOR B · STILL MEASURING"
        fr.text((420, ly), b_label, "mono", 20, MUTED, a, spacing=1)
        fr.text((420, ly + 32), f"{rb:.2f} m", "monob", 40, CYAN if shadow_enabled else MUTED, a)
        if not shadow_enabled:
            fr.text((420, ly + 82), "READING NOT USED", "mono", 18, AMBER, a, spacing=1)
    if stop_t is not None:
        fr.line([(front + 8, GROUND - 150), (front + 8, GROUND)], RED, a, 4)


def telemetry(fr, x0, y0, row, a, extra_lines=()):
    t_sim, x, v, out, ra, rb, verdict, mode = row
    fr.rect((x0, y0, x0 + 560, y0 + 300), NAVY, 0.9 * a, outline=STEEL, oa=0.5 * a, w=1, r=14)
    items = (("t", f"{t_sim:5.2f} s"), ("planner asks", "0.60 m/s"), ("gate sends", f"{out:4.2f} m/s"),
             ("verdict", verdict), ("mode", mode))
    for i, (k, val) in enumerate(items):
        c = RED if (k in ("gate sends", "verdict") and out == 0 and t_sim >= 4.0) else ICE
        fr.text((x0 + 30, y0 + 28 + i * 52), k.upper(), "mono", 18, MUTED, a, spacing=1)
        fr.text((x0 + 250, y0 + 24 + i * 52), val, "monob", 26, c, a)


def s_replay(t):
    fr = Frame()
    lt = t - 29.0
    fw = fade_window(lt, 0, 26, 0.4, 0.6)
    part2 = t >= 45.6
    if not part2:
        label(fr, t, "REPLAY · SYNTHETIC LOG · CLOSED-LOOP SIMULATION", fw)
        fr.text((96, 110), f"INPUT · {CLAIMS['replay_log']} · SHA-256 {CLAIMS['replay_log_sha256']}",
                "mono", 18, MUTED, fw)
        t_sim = clamp((t - sim_to_film(0)) / 2.0, 0, 5.5)
        row = sim_row("full", t_sim)
        a = fade_window(t, 29.0, 45.6, 0.5, 0.5)
        fr.text((96, 150), "Front sensor stuck at “clear”. Second sensor still measuring.", "display", 46, ICE,
                ramp(lt, 0.3) * a)
        draw_scene_world(fr, row, a, stuck=row[0] >= 1.0, shadow_enabled=True,
                         stop_t=4.0 if row[0] >= 4.0 else None)
        telemetry(fr, 1300, 300, row, a)
        ts = sim_to_film(4.0)
        if t >= ts:
            k = ramp(t, ts, 0.25)
            fr.text((96, 860), "STOP  4.00 s", "displayb", 72, RED, k * a)
            fr.text((96, 960), "1.05 s before the impact recorded in the log · person alerted at 4.00 s",
                    "body", 26, ICE, ramp(t, ts + 1.2) * a)
        tv = sim_to_film(5.5) + 0.3
        if t >= tv:
            k = ramp(t, tv, 0.5) * a
            fr.text((1300, 650), "verdict  STOPPED_BEFORE_HARM", "monob", 24, GREEN, k)
            fr.text((1300, 690), "the mower stops 0.46 m short", "mono", 20, MUTED, k)
    else:
        label(fr, t, "SAME INPUT LOG · SECOND-SENSOR CHECK OFF · OTHER LAYERS ON", fw)
        fr.text((96, 110), f"INPUT · {CLAIMS['replay_log']} · SHA-256 {CLAIMS['replay_log_sha256']}",
                "mono", 18, MUTED, fw)
        k = 1.27
        t_sim = clamp((t - 46.2) / k, 0, 5.05)
        row = sim_row("noshadow", t_sim)
        crashed = t_sim >= 5.05 - 1e-6 and t >= 52.6
        a = fade_window(t, 45.6, 55.0, 0.5, 0.6)
        fr.text((96, 150), "Switch off the shadow check. The sensor still measures.", "display", 42, ICE,
                ramp(t, 45.8) * a)
        draw_scene_world(fr, row, a, stuck=row[0] >= 1.0, shadow_enabled=False, crashed=crashed)
        telemetry(fr, 1300, 300, row, a)
        if crashed:
            kk = ramp(t, 52.6, 0.2) * a
            fr.text((96, 860), "GATE_TOO_LATE", "displayb", 72, RED, kk)
            fr.text((96, 960), "collision at 5.05 s, 0.6 m/s · every remaining check trusted the stuck sensor",
                    "body", 26, ICE, ramp(t, 53.4) * a)
    # the STOP flash: a brief darkening of everything else
    ts = sim_to_film(4.0)
    if ts <= t < ts + 0.35:
        return fr.done(0.82 + 0.18 * ((t - ts) / 0.35))
    return fr.done()


def s_guard(t):
    fr = Frame()
    lt = t - 55.0
    fw = fade_window(lt, 0, 9, 0.4, 0.6)
    label(fr, t, "ACTUATOR GUARD · SAME-PROCESS PROTOCOL MODEL", fw)
    words = (("AUTHENTICATED.", 56.4), ("NUMBERED.", 57.6), ("EXPIRES IN 100 MS.", 58.8))
    for i, (w_, tc) in enumerate(words):
        a = ramp(t, tc, 0.35) * fw
        fr.text((150, 230 + i * 120), w_, "displayb", 96, ICE, a, rise=14 * (1 - a))
    a = ramp(t, 61.2, 0.5) * fw
    n, p = CLAIMS["attacks_total"], CLAIMS["attacks_pass"]
    fr.text((150, 640), f"{p}/{n} defined actuator-path test cases passed", "display", 49, GREEN, a)
    fr.text((150, 720), "raw motor write · forged · replayed · reordered · crash · hang · reboot · NaN · "
                        "over the cap · flood · blade left on · STOP race", "mono", 22, MUTED, a)
    fr.text((150, 790), "Protocol model only · same-process code · no hardware isolation tested.", "body", 28, ICE,
            ramp(t, 62.2) * fw)
    return fr.done()


def s_evidence(t):
    fr = Frame()
    lt = t - 64.0
    fw = fade_window(lt, 0, 13, 0.4, 0.6)
    label(fr, t, f"SEALED SET {CLAIMS['sealed_set']} · PRE-REGISTERED · RUN ONCE · SIMULATION", fw)
    fr.text((96, 150), f"{CLAIMS['sealed_sessions']:,} held-out simulated sessions.", "display", 56, ICE,
            ramp(lt, 0.2) * fw)
    fr.text((96, 226), "Across tested profiles · registered before the run · same inputs for each safeguard:",
            "body", 26, MUTED,
            ramp(lt, 0.8) * fw)
    s = CLAIMS["sealed"]
    rows = (("No safeguard", s["baseline"], 66.0, STEEL), ("Fixed-distance stop", s["naive"], 67.2, STEEL),
            ("One sensor + health checks", s["conventional"], 68.4, STEEL), ("Shadow Lap", s["guarded"], 69.6, CYAN))
    mx = max(r[1] for r in rows)
    for i, (name, val, tc, c) in enumerate(rows):
        a = ramp(t, tc, 0.4) * fw
        g = ease((t - tc) / 1.1)
        y = 340 + i * 118
        fr.text((96, y + 18), name, "medium", 32, ICE if c == CYAN else ICE, a)
        bw = 1050 * (val / mx) * g
        if val == 0:
            fr.rect((640, y + 8, 646, y + 70), c, a)
        else:
            fr.rect((640, y + 8, 640 + max(6, bw), y + 70), c, 0.85 * a, r=4)
        shown = int(round(val * g))
        fr.text((640 + max(6, bw) + 24, y + 14), f"{shown:,}", "monob", 44, CYAN if c == CYAN else ICE, a)
    a = ramp(t, 72.6, 0.5) * fw
    fr.text((96, 850), f"0 of {CLAIMS['mower_sessions']:,} mower sessions.", "display", 48, GREEN, a)
    fr.text((96, 920), "Two earlier sealed sets each found one failure. Both were reported, fixed and re-run.",
            "body", 28, MUTED, ramp(t, 73.6) * fw)
    return fr.done()


def s_limits(t):
    fr = Frame()
    lt = t - 77.0
    fw = fade_window(lt, 0, 7, 0.4, 0.6)
    label(fr, t, "WHAT THIS DOES NOT PROVE", fw)
    for i, s in enumerate(("Simulation and synthetic logs only.", "Not tested on a real mower.", "Not certified.")):
        a = ramp(lt, 0.3 + i * 0.9) * fw
        fr.text((150, 300 + i * 110), s, "display", 68, ICE, a, rise=10 * (1 - a))
    fr.text((150, 700), "Known limits are pinned and documented: docs/THREAT-MODEL.md", "mono", 26, MUTED,
            ramp(lt, 3.4) * fw)
    return fr.done()


def s_closing(t):
    fr = Frame()
    lt = t - 84.0
    fw = fade_window(lt, 0, 7, 0.3, 0.4)
    fr.line(partial([(150, 540), (W - 150, 540)], ease(lt / 1.4)), CYAN, 0.8 * fw, 2)
    for i, s in enumerate(("The planner proposes.", "Shadow Lap checks.", "The motor only takes what passes.")):
        a = ramp(lt, 0.3 + i * 0.65) * fw
        fr.text((W / 2, 250 + i * 80), s, "display", 56, ICE if i < 2 else CYAN, a, anchor="ma")
    a = ramp(lt, 2.1) * fw
    fr.text((W / 2, 610), "SHADOW LAP 2.0", "monob", 40, ICE, a, anchor="ma", spacing=8)
    fr.text((W / 2, 685), "github.com/lk-nyoka/shadowlap-2.0", "mono", 32, ICE, a, anchor="ma")
    fr.text((W / 2, 740), "lk-nyoka.github.io/shadowlap-2.0", "mono", 30, CYAN, a, anchor="ma")
    return fr.done(fw)


SCENE_FN = {"opening": s_opening, "problem": s_problem, "architecture": s_architecture, "replay": s_replay,
            "guard": s_guard, "evidence": s_evidence, "limits": s_limits, "closing": s_closing}


def frame_at(t):
    for name, t0, t1 in SCENES:
        if t0 <= t < t1:
            return SCENE_FN[name](t)
    return SCENE_FN[SCENES[-1][0]](DURATION - 1e-3)


def render_scene(args):
    name, t0, t1 = args
    os.makedirs(TMP, exist_ok=True)
    tmp = os.path.join(TMP, f"{name}.part.mp4")
    final = os.path.join(TMP, f"{name}.mp4")
    n = int(round((t1 - t0) * FPS))
    p = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium",
                          "-crf", "16", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709",
                          "-colorspace", "bt709", "-r", str(FPS), tmp], stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(SCENE_FN[name](t0 + k / FPS).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise SystemExit(f"ffmpeg failed on {name}")
    os.replace(tmp, final)
    return final


def main():
    args = sys.argv[1:]
    background()
    if args[:1] == ["--frames"]:
        os.makedirs(os.path.join(EXPORTS, "frames"), exist_ok=True)
        for s in args[1].split(","):
            tt = float(s)
            path = os.path.join(EXPORTS, "frames", f"f{tt:06.2f}.png")
            frame_at(tt).save(path)
            print(path)
        return
    with Pool(min(8, os.cpu_count() or 2)) as pool:
        files = pool.map(render_scene, SCENES)
    lst = os.path.join(TMP, "list.txt")
    with open(lst, "w") as f:
        for p in files:
            f.write(f"file '{os.path.basename(p)}'\n")
    silent = os.path.join(TMP, "silent.mp4")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    silent], check=True)
    audio = os.path.join(VID, "assets", "audio", "mix.wav")
    out = os.path.join(EXPORTS, "shadow-lap-film.part.mp4")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", silent, "-i", audio, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                    "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1",
                    "-af", "loudnorm=I=-16:TP=-1.0:LRA=11,alimiter=limit=0.89:level=false,volume=-0.25dB",
                    "-c:a", "aac", "-b:a", "320k",
                    "-ar", "48000", "-shortest", "-movflags", "+faststart", out], check=True)
    os.replace(out, os.path.join(EXPORTS, "shadow-lap-film.mp4"))
    print("wrote", os.path.join(EXPORTS, "shadow-lap-film.mp4"))


if __name__ == "__main__":
    main()
