# Oracle design: how "harm" is judged, and how independent that judgement is

## What the oracle sees

`shadowlap2/oracle.py` receives the scenario's ground truth and the device's true trajectory:

| Sees | Does not see |
|---|---|
| true position and speed every tick | sensor readings |
| where each hazard really is (and when it appears, how it moves) | the gate's limits, verdicts, reasons or mode |
| the device's real braking and latency in the simulator | which layers were on |
| when a person pressed and released STOP | the shadow checker's opinion |
| sensor *ranges* (how far a sensor can physically see), for the "unavoidable" test | anything the gate computed |

## Two kinds of independence

- **Decision independence: yes.** The oracle never uses the gate's output. A test in
  `tests/test_core.py` fails if the oracle's source imports the gate, health, shadow, handoff or pipeline
  modules.
- **Implementation independence: partial.** The oracle integrates the true trajectory itself and
  computes its own best-case braking. It does not call the gate's stopping-distance function. But it
  **does** share with the gate: the author, the simulator (the oracle judges the simulator's truth, so a
  simulator bug would mislead both), and the profile's tick, latency and sensor ranges (read to reproduce
  the simulator's physics).

## Evidence that it catches a wrong gate

The mutation test (RESULTS section 5) plants 12 bugs, wrong numbers and wrong code, and counts extra harm
the oracle reports. Most are caught. The survivors are listed and explained. Two of the oracle's own bugs
were found during development and are in RESULTS section 14 (avoidability for boundaries, and perceivability
for fast objects).

## What would make it stronger

- An outside person re-implementing the oracle from this page alone, then diffing verdicts.
- A second simulator with different imperfections (wheel slip, slopes, quantised actuators).
- Ground truth from a real device (a bench rig with a measured stop, `docs/HARDWARE-PATH.md`).
