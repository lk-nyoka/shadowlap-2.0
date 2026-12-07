"""One timeline for picture and sound, so every sound cue lands on the frame it belongs to.

Times are seconds from the start of the film. render.py draws the scenes; audio.py builds the sound from CUES.
"""
FPS = 30
W, H = 1920, 1080

# (name, start, end)
SCENES = [
    ("opening", 0.0, 7.0),
    ("problem", 7.0, 17.0),
    ("architecture", 17.0, 29.0),
    ("replay", 29.0, 55.0),
    ("guard", 55.0, 64.0),
    ("evidence", 64.0, 77.0),
    ("limits", 77.0, 84.0),
    ("closing", 84.0, 91.0),
]
DURATION = SCENES[-1][2]

# replay scene: the simulated 5.5 s are shown at half speed, starting 1.5 s into the scene
REPLAY_SIM_START = 29.0 + 1.5
REPLAY_SLOWDOWN = 2.0


def sim_to_film(t_sim):
    return REPLAY_SIM_START + t_sim * REPLAY_SLOWDOWN


# sound cues: (time, kind)
CUES = [
    (0.6, "swell"),
    (7.2, "scan"),
    (11.5, "degrade"),
    *[(18.4 + 1.15 * i, "lock") for i in range(5)],
    (sim_to_film(0.0), "scan"),
    (sim_to_film(1.0), "degrade"),
    (sim_to_film(4.0), "stop"),            # the defining moment: impact, then silence
    (46.2, "scan"),                         # the same log without the second sensor
    (52.6, "fail"),
    (56.4, "lock"), (57.6, "lock"), (58.8, "lock"),
    (61.2, "chime"),
    (66.0, "tick"), (67.2, "tick"), (68.4, "tick"), (69.6, "tick"),
    (72.6, "chime"),
    (84.6, "close"),
]
SILENCE_AFTER_STOP = (sim_to_film(4.0), sim_to_film(4.0) + 1.6)   # the music drops out here
