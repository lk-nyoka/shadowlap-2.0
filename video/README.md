# Shadow Lap film

A 91-second demo film, 1920×1080 at 30 fps, rendered entirely from this repository: the replay and evidence
scenes are drawn from the project's real outputs, and the soundtrack is synthesized here with the Python standard
library (no samples, stock audio or downloads).

- Film: `exports/shadow-lap-film.mp4`
- Every on-screen fact and its source: `CLAIMS-LEDGER.md`
- Optional voice-over script with timings: `NARRATION.md`

Rebuild it (needs Pillow and ffmpeg):

```
python video/scripts/audio.py
python video/scripts/render.py
```

`python video/scripts/render.py --frames 10,40,70` writes single frames to `exports/frames/` for checking a change
before a full render (about a minute). `data/` holds the captured replay output, the closed-loop simulation trace
and the headline numbers; re-capture them after a results change and update `CLAIMS-LEDGER.md`.

What it shows is simulation and synthetic logs, labelled as such on screen. The mower and chair are drawn
illustrations; no real mower, sensor or motor appears.
