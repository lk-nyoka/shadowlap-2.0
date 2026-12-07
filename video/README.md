# Shadow Lap film

A 91-second demo film, 1920×1080 at 30 fps, rendered entirely from this repository: the replay and evidence
scenes are drawn from the project's real outputs, and the soundtrack is synthesized here with the Python standard
library (no samples, stock audio or downloads).

- Film: `exports/shadow-lap-film.mp4`
- Export: 1920×1080, 30 fps, H.264 High, CRF 16, BT.709, AAC-LC stereo, 48 kHz, fast-start MP4
- Every on-screen fact and its source: `CLAIMS-LEDGER.md`
- Optional voice-over script with timings: `NARRATION.md`

Rebuild it (needs Pillow and ffmpeg; on Windows, the renderer also uses `imageio-ffmpeg` if ffmpeg is not on PATH):

```
python video/scripts/audio.py
python video/scripts/render.py
```

`python video/scripts/render.py --frames 10,40,70` writes single frames to `exports/frames/` for checking a change
before a full render. `data/` holds the captured replay output, the closed-loop simulation trace and headline
numbers; re-capture them after a results change and update `CLAIMS-LEDGER.md`.

What it shows is simulation and synthetic logs, labelled as such on screen. The mower and chair are drawn
illustrations; no real mower, sensor or motor appears. The 2024 recall is cited as context only; no Honda device
or data was used. The actuator guard is a same-process protocol model, not a hardware isolation test.
