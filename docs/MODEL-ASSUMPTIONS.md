# Model assumptions

The gate is deterministic and uses no learned model. It does use an explicit **physical model**: a
stopping-distance formula and a set of numbers about the device. Every safety result holds only if those
numbers are true for the real device. This page lists them and says which are measured, configured or
simulated. The numbers are for the reference robot mower (`docs/DEVICE-PROFILE.md`).

## The safety contract

Given sensor readings that pass the health checks, a decide-to-brake delay of at most `tau`, braking of at
least `a`, and a margin `m`, the gate allows at most the speed `v` that satisfies:

```latex
v\,(\tau + \Delta t + t_{age}) + \frac{v^2}{2a} \;\le\; d - m - 2\sigma - d_{approach}
```

- `d` = distance to the nearest hazard the sensors can see (obstacle, the edge of the cliff sensor's
  look-ahead, boundary), taking the **lower** of the gate's and the shadow checker's speeds.
- `tau` = latency (decide, command delivery, brakes engage); `Delta t` = one control tick (the decision
  takes effect at the next tick); `t_age` = how old the sensor sample is.
- `sigma` = the sensor's measured noise (robust spread); `d_approach` = how far an approaching object will
  travel while the device stops.

**Worked example (mower, 0.8 m/s).** The 0.33 m figure in earlier documents *includes* the delay:
0.8 x (0.10 + 0.05) = 0.12 m travelled before braking starts, plus 0.8^2 / (2 x 1.5) = 0.21 m braking,
= 0.33 m. The margin of 0.10 m and any noise, sensor age and approach allowance come on top. Every extra
100 ms of delay adds 0.08 m at this speed.

## The assumptions

| Variable | Mower value | Status | What would have to be done for a real device |
|---|---|---|---|
| Control tick `Delta t` | 0.05 s | configured | measure the real loop period under load |
| Latency `tau` (decide to brakes engaged) | 0.10 s | **assumed, not measured** | measure command-to-deceleration on the real drive train |
| Braking `a` | 1.5 m/s^2 (simulated device brakes at 2.0) | **assumed, not measured** | measure on wet grass, on slopes, with a worn tyre; use the worst |
| Sensor age `t_age` | per sample, from timestamps; max 0.2 s healthy, 0.5 s failed | computed per tick | needs a trustworthy clock; future timestamps are rejected |
| Measurement error `sigma` | estimated online from the last 12 samples | computed per tick | validate the noise model against a real sensor log (`tools/capture_log.py`) |
| Margin `m` | 0.10 m (doubled when degraded) | configured | set from the device's own tolerances and the standard it follows |
| Cliff look-ahead | 0.45 m | **assumed** | measure where the real cliff sensor actually points |
| Moving hazards | approach speed = the larger of (a) range change over 0.3 s and (b) a least-squares slope over the newest ~0.15 s (gate only; the shadow checker keeps its own 0.3 s method), each above its own noise floor; only windows where no reading is at the sensor's maximum | computed | an object approaching faster than the profile's `max_object_speed` (mower 4 m/s, vacuum 2.5 m/s, car 22 m/s) is outside the claim; that bound is measured by the object-speed sweep in RESULTS section 3, which shows the first avoidable collision at 4.75 m/s for the mower, about 3.75 for the vacuum and about 30 for the car |
| Start-up and newly visible objects | assumed approaching at `startup_object_speed` (mower and vacuum 1.5 m/s, car 15 m/s) until 0.3 s of history exists, and again whenever an object appears from beyond sensor range | **configured** | a faster object at start-up is outside the claim; the clamp briefly slows the device when an object comes into view |
| Surface, slope, wheel slip | not modelled | **not covered** | covered only via a conservative `a` |
| Motion | forward only (one dimension) | **not covered** | turning and side hazards need a swept-footprint check |
| Gate execution time | p99 below 0.2 ms in Python on a cloud VM | measured here, not on a device | worst-case timing on the target hardware |

## How braking is checked

The brake monitor uses observed speed: while the command has been far below the measured speed for longer
than the latency (a full-braking request), it measures the deceleration achieved from the wheel-speed
sensor. If the median of 8 samples is under 70% of `a`, it replaces `a` with the measured value and hands
control to a person. That is inference from wheel speed during real stops, not a diagnostic test: **it
cannot know the brakes are weak before the first hard stop** (`bbw_wet_road_demand_not_met`). The
plant-mismatch experiment (RESULTS section 9) shows how the catalog behaves when the brakes are weaker
than assumed.

## What "safe" means here

Safe *under these assumptions*, for hazards *the sensors can see*. The gate never claims to stop for an
object no healthy sensor detects (a child below the sensor's beam, a thin wire, an occluded object).
