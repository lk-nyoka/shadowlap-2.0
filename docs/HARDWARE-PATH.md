# Hardware path

Status of each piece, stated plainly:

| Piece | Status |
|---|---|
| Safety pipeline on simulated and synthetic data | **tested in simulation** |
| Range logger sketch, `capture_log.py`, `log_stats.py`, `bench_range` profile | written; the Python tools are tested on a synthetic file; **no real log captured yet** |
| Arduino actuator guard sketch and `serial_bridge.py` | **written, not tested**: never compiled onto or run on a board |
| A real mower | **not done** |

## 1. A real sensor log: 30-40 minute protocol (about R150-R250 of parts)

Parts: Arduino Uno (or a clone), HC-SR04 ultrasonic sensor, 4 jumper wires, USB cable, a tape measure, a flat
box (cardboard is fine), a cushion or folded towel, masking tape. Nothing moves and nothing is powered beyond
USB.

**Set up (10 minutes).**

1. Wire the sensor: VCC to 5V, GND to GND, TRIG to pin 7, ECHO to pin 6.
2. Open the Arduino IDE (free), open `tools/arduino/range_logger/range_logger.ino`, choose the board and port,
   and upload it. In Tools > Serial Monitor at 115200 baud you should see lines like `12345,503` (milliseconds,
   millimetres). Close the Serial Monitor before the next step, or the port stays busy.
3. In a terminal in the repository folder: `pip install pyserial`. Find the port name: on Windows it is shown
   in the Arduino IDE (for example `COM3`); on macOS or Linux it looks like `/dev/ttyACM0`.
4. Tape the sensor to the edge of a table, pointing along the table top. Put masking-tape marks on the table at
   0.20 m, 0.50 m, 1.00 m, 2.00 m and 3.00 m from the front of the sensor, measured with the tape measure.

**Capture (20-25 minutes).** Every command below appends one labelled step to the same file
`examples/logs/real/bench_session.csv`. Replace `COM3` with your port in every command.

| Step | What to do while it records | Command |
|---|---|---|
| 1 | Box flat-face to the sensor at the 0.20 m mark; do not touch anything | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label static_0.20 --append` |
| 2 | Box at 0.50 m | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label static_0.50 --append` |
| 3 | Box at 1.00 m | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label static_1.00 --append` |
| 4 | Box at 2.00 m | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label static_2.00 --append` |
| 5 | Box at 3.00 m | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label static_3.00 --append` |
| 6 | Cushion or towel at 0.50 m (a soft, weak echo) | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label soft_0.50 --append` |
| 7 | Box at 1.00 m, turned about 45 degrees (an angled surface) | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label angled_1.00 --append` |
| 8 | Sweep a hand slowly from 2 m towards the sensor and away, about once every 5 s | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 90 --label hand_sweeps --append` |
| 9 | Nothing in front for at least 4 m (open space) | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label open_space --append` |
| 10 | Box at 0.50 m; at about 20 s pull the ECHO wire out for about 5 s, then push it back | `python tools/capture_log.py COM3 examples/logs/real/bench_session.csv --seconds 60 --label echo_unplugged --append` |

**Summarise and replay (5 minutes).**

1. `python tools/log_stats.py examples/logs/real/bench_session.csv --write` prints noise, bias against the tape
   measure, dropouts, timing gaps and stuck runs per step, and writes `results/real_log_stats.json`.
2. `python -m shadowlap2 replay examples/logs/real/bench_session.csv --profile bench_range --receipts receipts.jsonl`
   runs the real readings through the pipeline.
3. `python tools/fill_readme.py` puts the measured noise and the log's status into the README and the submission
   pack. Commit `examples/logs/real/bench_session.csv` and `results/real_log_stats.json`. The file contains
   timestamps and distances only: no personal data.

**What this log demonstrates.** The real noise, bias and dropout rate of one cheap ultrasonic sensor, compared
with the configured noise limit (0.06 m for the mower's front sensor); how often readings arrive late; what a
real disconnected wire looks like to the health monitor (step 10); and that the pipeline runs unmodified on real
readings.

**What it does not demonstrate.** It is not a mower and nothing moves: the speed column is a declared constant
stand-in, and the `bench_range` profile knows that. It does not measure braking, motor latency or blade
run-down. It does not show a collision being prevented, and it does not reproduce the recall's stuck-sensor
failure (unplugging a wire is a dropout, not a sensor stuck at "clear"). It is one sensor, one bench, one room.

## 2. Bench demo of the enforcement boundary (small DC motor, nothing attached) — written, not tested

Arduino Uno + TB6612FNG or L298N driver + a small DC motor + a push button
(`tools/arduino/actuator_guard/actuator_guard.ino`, host side `tools/serial_bridge.py`):

- The Uno is the **only** thing wired to the driver. A 10 kΩ pull-down holds the driver's enable pin low
  whenever the Uno is reset, unpowered or hung, so the motor defaults to off.
- The host runs the safety pipeline and sends one signed, numbered authorisation per tick. The Uno accepts
  only valid signatures from the paired session with a higher sequence number, and keeps each one for at
  most `ttl` (100-200 ms). Kill the host script and the motor stops by itself.
- The STOP button latches the motor off in the Uno itself; the host cannot release it while the button is
  pressed.
- The AVR hardware watchdog resets the Uno if its own loop hangs (and the pull-down keeps the motor off).

The sketch has a separate blade output that is low whenever motion is not authorised; on the bench, wire an
LED to it instead of anything that spins.

Demo script: replay `mower_range_stuck_safe.csv` through `serial_bridge.py`; the motor runs, then stops
when the shadow checker disagrees; kill the script mid-run; press STOP while commands keep arriving.
Record it on video. **Do not attach a blade or anything that can cut or pinch.**

## 3. Porting to a real consumer device

| Device class | Where the gate would sit | Realistic latency budget |
|---|---|---|
| Robot mower with open firmware (e.g. OpenMower-style controllers) | between the navigation stack and the motor controller board, on the board's MCU | 20-50 ms control loop |
| Robot vacuum | in the motion-control firmware below the cloud and app layer | 10-20 ms |
| Educational rover / toy | on the motor-driver MCU, as in section 2 | 20 ms |

A real port needs measured braking and latency (`docs/MODEL-ASSUMPTIONS.md`), a worst-case execution-time
analysis on the target CPU, a C or Rust port of the gate (it uses only arithmetic, so it ports easily), and a
key kept out of the planner's reach.
