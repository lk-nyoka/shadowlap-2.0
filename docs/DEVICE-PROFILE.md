# Reference device: a robot lawn mower

The flagship case. The vacuum and the brake-by-wire car are secondary profiles that show the same gate with
different numbers; they are not developed products, and nothing here suggests automotive readiness.

**Why a mower.** In September 2024 the UK Office for Product Safety and Standards recalled Honda Miimo robotic
mowers, models HRM1000 to HRM4000 Live (notice 2407-0132). The notice describes a manufacturing defect in the
sensor's mounting shaft: with repeated contact with obstacles over time, the sensor could get stuck, so the
mower might not detect an obstacle, a serious injury risk to people in the working area
([GOV.UK notice](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132)).
A planner that keeps driving on a sensor that still reports, but no longer sees, is exactly the failure
Shadow Lap targets (`mower_range_stuck_safe`). The recall is the motivation; nothing here was tested on a
Honda device or uses its data.

| Part | Assumed in the profile |
|---|---|
| Forward sensor A | time-of-flight, 0-4 m, about 4 mm noise |
| Forward sensor B (shadow) | ultrasonic, 0-3 m, about 8 mm noise, separate data path in the model |
| Cliff / drop sensor | one downward IR sensor looking 0.45 m ahead |
| Speed | wheel odometry |
| Boundary | boundary-wire distance ahead, 0-5 m |
| Drive | rated 0.8 m/s; 0.3 m/s when any sensor is degraded |
| Brakes | at least 1.5 m/s^2 assumed (2.0 in the simulated device), 0.10 s latency |
| Control | 20 Hz |
| Person | an app that can press STOP, acknowledge a handoff, take over and resume |

**Supported hazards:** an obstacle ahead (static, appearing late or approaching), a drop edge ahead, a hard
boundary ahead, a planner ignoring STOP, sensor faults (dropped, frozen, stuck, delayed, noisy,
out-of-range, biased, future-stamped, spiking, drifting), weak brakes once measured.

**Unsupported:** turning and side contact; slopes and wheel slip; the blade itself (no blade-stop timing,
lift or tilt sensing); objects below or above the sensors' beams; both forward sensors failing alike;
the single cliff sensor failing "floor present"; theft and tampering.
