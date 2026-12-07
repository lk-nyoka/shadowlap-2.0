# Shadow Lap film revision — QA report

Date: 2026-12-07  
Film source/claims commit: `2fa8831`  
Rendered file: `shadow-lap-film.mp4`  
SHA-256: `8bde1769e251a60c338095683b711680909e824588e3916223c796620fb1ffce`

## Changes in this revision

- Corrected the recall scene: it now attributes the mounting-shaft defect to the 2024 Honda Miimo recall and separates that fact from the 4.00 m simulation. The visual labels the replay “not Honda data” and identifies UK OPSS notice 2407-0132.
- Rebuilt the architecture card with the five documented safety layers; moved the HMAC actuator guard downstream as a separate element.
- Corrected the ablation: the second sensor remains visible and measuring while the shadow check is marked off and its reading marked unused.
- Added the same input CSV and short SHA-256 to both replay runs; retained the recorded 4.00 s stop, 5.05 s collision, 1.05 s margin, and 0.46 m simulated clearance.
- Clarified that 17/17 refers to defined actuator-path test cases in a same-process protocol model, not hardware-isolation testing.
- Reworded evidence as held-out simulated sessions and retained the 3,000-session comparison and 1,354-session mower subset.
- Raised the sensor-status contrast, corrected centered letter-spaced text, enlarged the end-card links, and made them appear earlier.
- Made font selection and ffmpeg lookup work on Windows; set H.264 CRF 16 and BT.709 color tags. Audio remains procedurally generated and has no voiceover.
- Updated the optional narration timing and the claims ledger.

## Export report

- Container: MP4, fast-start: **yes** (`moov` precedes `mdat`)
- Duration: **91.00 s**; resolution: **1920×1080**; frame rate: **30 fps**
- Video: **H.264 High**, `yuv420p`, BT.709, average **235 kb/s** (CRF 16; the low rate reflects the flat line-art frames)
- Audio: **AAC-LC**, stereo, 48 kHz, average **229 kb/s**
- Integrated loudness: **−17.0 LUFS**; true peak: **−1.0 dBFS** (EBU R128 decode measurement)
- File size: **5,397,439 bytes**

## QA performed

- `py_compile` passed for the render, timeline, and audio scripts.
- Decoded the entire final MP4 successfully (**2,730 frames**).
- Inspected encoded frames at 9, 13, 26, 38.5, 40.5, 50, 54, 62, 74, 82, 86, and 90.5 seconds; the contact sheet is alongside this report.
- Verified the source CSV SHA-256 against `examples/logs/mower_range_stuck_safe.csv` and the displayed short hash.
- The repository unit-test suite was not run; this revision changes the film assets and renderer, not the safety gate.

## Repository state to note

The requested checkout is at `39399bf`, seven commits behind remote `main`, and already had an uncommitted `redteam/catalog.py` change. That change was preserved. This film follows current remote source commit `2fa8831`; the older local results file still reports 16 actuator-path cases, while current remote results report 17. Fast-forward the checkout before regenerating or publishing the film with the accompanying repository state.
