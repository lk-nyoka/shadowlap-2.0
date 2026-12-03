# Hardware path

Nothing in this repository has run on hardware yet. This page is the plan, and the files exist to start it.

## 1. A real sensor log in 10 minutes (about R150-R250 of parts)

Arduino Uno + HC-SR04 ultrasonic sensor (`tools/arduino/range_logger/range_logger.ino`):

1. Wire VCC to 5V, GND to GND, TRIG to pin 7, ECHO to pin 6. Upload the sketch.
2. On the computer: `pip install pyserial`, then
   `python tools/capture_log.py COM3 examples/logs/real_bench_hcsr04.csv --seconds 600 --speed 0.3`
   (use your own port name; on macOS or Linux it looks like `/dev/ttyACM0`).
3. During the 10 minutes: move a hand or a box towards the sensor, hold it close, cover the sensor,
   briefly unplug the ECHO wire (a real dropout), point it at soft fabric (weak echoes).
4. Replay: `python -m shadowlap2 replay examples/logs/real_bench_hcsr04.csv --profile bench_range --receipts receipts.jsonl`

The range data is then real: real noise, quantisation, dropouts and stuck readings. The speed column is a
declared constant stand-in (the sensor does not move), and the `bench_range` profile knows that.

## 2. Bench demo of the enforcement boundary (small DC motor, nothing attached)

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
