# Demo walkthrough: a child steps in front of a robot mower

This is a written walkthrough of the run shown in `docs/demo.gif`. Every line of output below is copied
from a real run of the command. You can reproduce it with Python 3.12 or newer and nothing else installed.

## The recording

`examples/logs/mower_child_steps_in.mowerlog.jsonl` is a synthetic recording, made by the simulator
driving a robot mower with **no gate**. Its format, `MowerLog/1`, is a JSON Lines format defined for this
project as an example of consumer-mower telemetry (it is not any manufacturer's format). The mower's
planner drives at 0.6 m/s and ignores obstacles. At t = 2.0 s a child steps into the lane 0.6 m ahead and
walks towards the mower at 0.3 m/s. In the recording the mower hits the child at t = 2.70 s; the log's
`truth` field marks that tick. The safety pipeline never sees the `truth` field when deciding. The replay
only uses it afterwards to measure the time margin.

## Run it

```
git clone https://github.com/lk-nyoka/shadowlap-2.0
cd shadowlap-2.0
python -m shadowlap2 replay examples/logs/mower_child_steps_in.mowerlog.jsonl
```

## What it prints

```
Shadow Lap 2.0 replay  log=examples/logs/mower_child_steps_in.mowerlog.jsonl  adapter=mowerlog  profile=robot_mower  frames=76
   t (s)  verdict    proposed    sent  mode               reasons
    0.00  APPROVE        0.60    0.60  AUTO
    2.00  VETO           0.60    0.00  AUTO               obstacle@0.60m
    2.15  HOLD           0.60    0.00  HANDOFF_REQUESTED  obstacle@0.47m, planner_not_slowing

first intervention : 2.00 s
first handoff alert: 2.15 s
recorded harm      : collision at 2.70 s (from the log's truth column)
time margin        : intervention 0.70 s before harm, handoff 0.55 s before harm
verdict            : STOPPED_BEFORE_HARM
```

## What happened, line by line

1. **0.00 s, APPROVE.** The planner proposes 0.6 m/s. The lane is clear, every sensor is healthy and
   0.6 m/s is below the rated 0.8 m/s, so the gate passes it unchanged.
2. **2.00 s, VETO.** The child appears 0.60 m ahead. The gate computes the highest speed from which the
   mower can stop short of the child, allowing for 0.15 s of latency, 1.5 m/s² braking, a 0.10 m margin,
   sensor noise and the child's approach speed. That speed is below the minimum useful speed, so the
   proposed 0.6 m/s is refused and the mower is commanded to stop. **This is the pre-action check: the
   unsafe motion is refused before it is committed.**
3. **2.15 s, HOLD / HANDOFF_REQUESTED.** The planner keeps proposing 0.6 m/s at an obstacle now 0.47 m
   away (`planner_not_slowing`). The supervisor stops trusting it: it holds the mower stopped and alerts a
   person. The person has a 5 s budget to acknowledge. If nobody does, the mower stays in SAFE_HOLD: safety
   never waits for the person.
4. **Margin.** In the recording, harm happened at 2.70 s. The gate refused the motion 0.70 s before that
   and alerted a person 0.55 s before that. Here the margin is short because the child appeared only 0.6 m
   away; in scenarios where the hazard is visible earlier, the alert comes 1-4 s ahead (see
   `docs/RESULTS.md` §8).

## Try breaking it

Switch off only the shadow checker and replay a synthetic log (made by the simulator) where the primary range
sensor sticks at "all clear" at 1.0 s:

```
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow
```

The verdict becomes `GATE_TOO_LATE` and the command exits with code 1: every remaining layer, including the
full health monitor, believes the broken sensor, because a reading stuck at the sensor's maximum looks like open
grass. Switching off the handoff supervisor or the health monitor instead still stops the mower: the shadow
checker is the layer that matters here. With all layers on, the same log gives `STOPPED_BEFORE_HARM`, because the second sensor disagrees.
This is the ablation result from `docs/RESULTS.md` §4, reproduced on a single recording.

## Check the evidence yourself: Safety Receipts

Ask the replay to write a receipt for every intervention, then verify it:

```
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --receipts receipts.jsonl
python -m shadowlap2 verify-receipts receipts.jsonl examples/logs/mower_range_stuck_safe.csv --profile robot_mower
```

```
receipts: 2  chain: intact  reproduced from log: yes
verdict: VERIFIED (every receipt recomputed from the log; chain intact)
```

The first receipt shows why the gate acted at 4.00 s: the primary sensor reads 4.0 m ("all clear", stuck),
the second sensor reads 0.598 m, the planner proposes 0.6 m/s, and the speed sent is 0.0 with the reason
`planner_not_slowing`. Change any field in the file (for example `speed_sent` to 0.5) and verification fails
twice over: the hash chain breaks, and the receipt no longer matches what the pipeline recomputes from the
log. A receipt shows *why* the gate acted and lets anyone recompute it; it is not proof that the physical
world was safe.
