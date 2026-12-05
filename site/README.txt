SHADOW LAP 2.0 — LANDING PAGE
==============================

Files
-----
index.html    Landing page markup and inline Three.js scene code
styles.css    Responsive visual system and page styling
three.json    Scene configuration consumed by the Three.js hero
assets/       Project gallery images used by the page
LICENSE       MIT licence from the linked Shadow Lap repository

Preview
-------
The hero imports Three.js r187 from jsDelivr and loads three.json with fetch(), so
serve this folder over HTTP (opening index.html directly as file:// will prevent
the JSON fetch in most browsers). With Python installed, open a terminal here and run:

    python -m http.server 8000

Then visit http://localhost:8000 . An internet connection is needed for the
Three.js module and Google Fonts. If WebGL or the module is unavailable, the page
keeps its content and falls back to a static scene background.

About the 3D data
-----------------
three.json is a small project-specific scene manifest, not a serialized
THREE.Object3D export. The inline module reads the primitive descriptions and
builds the illustrative mower, obstacle, sensor rays and stop line. It is a
conceptual graphic, not a calibrated robot or sensor simulation.

Content and visual references
-----------------------------
Current numbers and wording were checked against the public project README and
docs/RESULTS.md on 2026-12-05. Project gallery assets are included from the
MIT-licensed repository:
https://github.com/lk-nyoka/shadowlap-2.0

The original visual direction uses warm technical-editorial layouts and precise
schematic detail. Research references:
- Robotics editorial / terrain-diagram treatment: https://dribbble.com/shots/27753329-Construction-Robotics-Landing-Page-Design-FORGE-Robotics
- Industrial safety colour and direct information hierarchy: https://www.kraftapp.ai/templates/industrial/plumbline-safety
- Three.js (r187): https://threejs.org/

Those references informed the design direction; this page's layout and 3D scene
are original work. The site does not claim real-hardware validation or safety
certification. Please re-check live project results before publishing updated
claims.
