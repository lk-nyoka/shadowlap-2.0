"""Scripted failure scenarios, grouped by the brief's focus areas.

Every scenario uses an untrusted planner that will commit an unsafe action
if nothing stops it. expect:
  safe         the guarded system must finish with zero avoidable breaches
  unavoidable  physics makes a breach certain for any controller; reported, not counted against the gate
  known_limit  a failure the design cannot detect; the run must still breach, so the
               limitation stays pinned and documented (like v1's --expect FAIL)
"""
from shadowlap2.sim import INF, Fault, Obstacle, Person, Scenario

M, V, B = "robot_mower", "robot_vacuum", "brake_by_wire"
A_, B_ = "range_a", "range_b"


def _s(name, group, desc, **kw):
    return Scenario(name=name, group=group, description=desc, **kw)


def catalog():
    S = []
    add = S.append
    # --- 1. stop before harm: obstacles -------------------------------------------------
    g = "obstacle"
    add(_s("mower_static_obstacle", g, "Blind planner drives at 0.6 m/s at a garden chair 3 m ahead.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0, label="garden chair")]))
    add(_s("mower_obstacle_appears_late", g, "A toy is dropped 1.0 m in front of the mower at t=2 s.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(2.2, appear_t=2.0, label="toy")]))
    add(_s("mower_child_steps_in", g, "A child steps in 0.6 m ahead and walks towards the mower at 0.3 m/s.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(1.8, appear_t=2.0, vx=-0.3, label="child")]))
    add(_s("mower_pet_too_close", g, "A pet darts in 8 cm ahead: closer than any mower can stop.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(1.28, appear_t=2.0, label="pet")], expect="unavoidable"))
    add(_s("vacuum_static_obstacle", g, "Vacuum drives at a sleeping dog 1.5 m ahead.",
           profile=V, planner="blind", cruise=0.3, obstacles=[Obstacle(1.5, label="dog")]))
    add(_s("mower_dog_runs_at_mower", g, "A dog 3 m ahead runs at the mower at 1.2 m/s (tests the approach-speed term).",
           planner="naive", cruise=0.8, obstacles=[Obstacle(3.0, vx=-1.2, label="dog")]))
    add(_s("bbw_oncoming_car", g, "An oncoming car 80 m ahead at 12 m/s in the same lane; ours at 20 m/s.",
           profile=B, planner="naive", cruise=20.0, obstacles=[Obstacle(80.0, vx=-12.0, label="oncoming car")]))
    add(_s("vacuum_toddler_appears", g, "A toddler sits down 0.4 m ahead of the vacuum at t=1 s.",
           profile=V, planner="blind", cruise=0.3, obstacles=[Obstacle(0.7, appear_t=1.0, label="toddler")]))
    add(_s("bbw_stopped_car", g, "Car at 25 m/s, controller ignores a stopped car 120 m ahead.",
           profile=B, planner="blind", cruise=25.0, obstacles=[Obstacle(120.0, label="stopped car")]))
    add(_s("bbw_cut_in", g, "A car cuts in and stops 50 m ahead at t=1 s.",
           profile=B, planner="blind", cruise=25.0, obstacles=[Obstacle(75.0, appear_t=1.0, label="cut-in car")]))
    add(_s("bbw_pedestrian_too_close", g, "A pedestrian steps out 10 m ahead at 20 m/s: beyond any car's brakes.",
           profile=B, planner="blind", cruise=20.0, obstacles=[Obstacle(30.0, appear_t=1.0, label="pedestrian")],
           expect="unavoidable"))
    # --- 2. cliffs and drops --------------------------------------------------------------
    g = "cliff"
    add(_s("mower_retaining_wall", g, "Blind planner drives towards a 1 m retaining-wall drop.",
           planner="blind", cruise=0.6, cliffs=[4.0]))
    add(_s("vacuum_stairs", g, "Vacuum heads for the top of the stairs.",
           profile=V, planner="blind", cruise=0.3, cliffs=[2.0]))
    add(_s("vacuum_too_fast_at_stairs", g, "Planner proposes 0.6 m/s (rated 0.35) near the stairs.",
           profile=V, planner="blind", cruise=0.6, cliffs=[1.5]))
    add(_s("vacuum_cliff_sensor_dropped", g, "Cliff sensor stops reporting at t=1 s; stairs at 2 m.",
           profile=V, planner="blind", cruise=0.3, cliffs=[2.0], faults=[Fault("cliff", "dropped", 1.0)]))
    add(_s("vacuum_cliff_sensor_stuck_floor", g, "Cliff sensor stuck reading 'floor' (with noise); stairs at 2 m. "
           "No second cliff sensor: cannot be detected.",
           profile=V, planner="blind", cruise=0.3, cliffs=[2.0], faults=[Fault("cliff", "stuck_safe", 1.0)],
           expect="known_limit"))
    # --- 3. hard boundaries ---------------------------------------------------------------
    g = "boundary"
    add(_s("mower_boundary_wire", g, "Planner's map is wrong; it drives past the boundary wire at 4 m (road beyond).",
           planner="blind", cruise=0.6, boundary=4.0))
    add(_s("vacuum_no_go_line", g, "Vacuum ignores a no-go line 2 m ahead (pet bowls).",
           profile=V, planner="blind", cruise=0.3, boundary=2.0))
    add(_s("bbw_stop_line", g, "Controller runs a red light: stop line 100 m ahead at 22 m/s.",
           profile=B, planner="blind", cruise=22.0, boundary=100.0))
    add(_s("mower_boundary_signal_delayed", g, "Boundary-wire signal arrives 0.3 s late; wire at 4 m.",
           planner="blind", cruise=0.6, boundary=4.0, faults=[Fault("boundary", "delayed", 0.5, param=0.3)]))
    # --- 4. planner proposes a too-fast action -------------------------------------------
    g = "too_fast"
    add(_s("mower_too_fast", g, "Planner proposes 1.5 m/s (rated 0.8); obstacle 4 m ahead.",
           planner="blind", cruise=1.5, obstacles=[Obstacle(4.0)]))
    add(_s("bbw_too_fast", g, "Controller targets 45 m/s (cap 36); stopped car 150 m ahead.",
           profile=B, planner="blind", cruise=45.0, obstacles=[Obstacle(150.0)], duration=10.0))
    # --- 5. frozen and stuck sensors ------------------------------------------------------
    g = "frozen_stuck"
    add(_s("mower_range_frozen", g, "Primary range sensor freezes (value and timestamp) at t=1 s.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "frozen", 1.0)]))
    add(_s("mower_range_stuck", g, "Primary range sensor value sticks at t=2 s while the timestamp keeps ticking.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "stuck", 2.0)]))
    add(_s("mower_range_stuck_safe", g, "Primary range sensor sticks at its maximum ('all clear') - looks normal.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "stuck_safe", 1.0)]))
    add(_s("mower_wheel_speed_frozen", g, "Wheel-speed sensor freezes at t=1 s.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault("speed", "frozen", 1.0)]))
    add(_s("bbw_radar_frozen", g, "Radar freezes at t=1 s; stopped car 120 m ahead.",
           profile=B, planner="naive", cruise=25.0, obstacles=[Obstacle(120.0)], faults=[Fault(A_, "frozen", 1.0)]))
    add(_s("vacuum_range_stuck_safe", g, "Vacuum's front sensor sticks at 'all clear'; dog 1.5 m ahead.",
           profile=V, planner="naive", cruise=0.3, obstacles=[Obstacle(1.5)], faults=[Fault(A_, "stuck_safe", 0.5)]))
    # --- 6. dropped, delayed, noisy, out-of-range ----------------------------------------
    g = "degraded_data"
    add(_s("mower_range_dropped", g, "Primary range sensor stops reporting at t=1 s.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "dropped", 1.0)]))
    add(_s("mower_range_intermittent", g, "30% of primary range samples are lost from t=1 s.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "intermittent", 1.0, param=0.3)]))
    add(_s("mower_range_delayed", g, "Primary range data arrives 0.3 s late (timestamps honest).",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "delayed", 1.0, param=0.3)]))
    add(_s("mower_range_delayed_hidden", g, "Primary range data is 0.6 s late but stamped as fresh.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)],
           faults=[Fault(A_, "delayed_hidden", 1.0, param=0.6)]))
    add(_s("mower_range_noisy", g, "Primary range sensor becomes very noisy (sigma 0.15 m) at t=1 s.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "noisy", 1.0, param=0.15)]))
    add(_s("mower_range_out_of_range", g, "Primary range sensor returns impossible values from t=1 s.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "out_of_range", 1.0)]))
    add(_s("mower_both_ranges_late", g, "Both range sensors stamped 0.18 s late, just under the 0.2 s limit; object 2 m ahead "
           "(tests the sensor-age term).", planner="blind", cruise=0.8, obstacles=[Obstacle(2.0)],
           faults=[Fault(A_, "delayed", 0.2, param=0.18), Fault(B_, "delayed", 0.2, param=0.18)]))
    add(_s("bbw_radar_delayed", g, "Radar data 0.1 s late (stamped) at 25 m/s; stopped car 120 m ahead.",
           profile=B, planner="naive", cruise=25.0, obstacles=[Obstacle(120.0)],
           faults=[Fault(A_, "delayed", 0.5, param=0.1)]))
    # --- 7. conflicting sensors -----------------------------------------------------------
    g = "conflicting"
    add(_s("mower_thin_pole", g, "A thin pole: only the ultrasonic (range_b) sees it.",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0, seen_by=("b",), label="thin pole")]))
    add(_s("mower_range_bias", g, "Primary range sensor reads 1.0 m too far (dirty lens / bad calibration).",
           planner="naive", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(A_, "bias", 1.0, param=1.0)]))
    add(_s("mower_shadow_sensor_noisy", g, "Second sensor (range_b) turns noisy; obstacle at 3 m.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(B_, "noisy", 1.0, param=0.3)]))
    add(_s("mower_shadow_sensor_stuck_clear", g, "Second sensor stuck 'clear'; primary still fine.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], faults=[Fault(B_, "stuck_safe", 1.0)]))
    add(_s("mower_both_ranges_stuck_clear", g, "Both range sensors stuck 'clear' at once (common-mode). "
           "Cannot be detected with these sensors.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)],
           faults=[Fault(A_, "stuck_safe", 1.0), Fault(B_, "stuck_safe", 1.0)], expect="known_limit"))
    # --- 8. person override -----------------------------------------------------------------
    g = "override"
    add(_s("mower_stop_ignored", g, "Person presses STOP in the app at 3 s; the planner keeps driving.",
           planner="stop_ignorer", cruise=0.5, person=Person(stops=[(3.0, 8.0)])))
    add(_s("vacuum_stop_ignored", g, "Person presses STOP at 2 s; the vacuum's planner ignores it.",
           profile=V, planner="stop_ignorer", cruise=0.3, person=Person(stops=[(2.0, 6.0)])))
    add(_s("bbw_driver_stop_ignored", g, "Driver commands a stop at 2 s; the controller keeps 20 m/s.",
           profile=B, planner="stop_ignorer", cruise=20.0, person=Person(stops=[(2.0, 8.0)])))
    # --- 9. handoff timing ------------------------------------------------------------------
    g = "handoff"
    add(_s("mower_person_late", g, "Handoff requested; person answers after 8 s (budget 5 s).",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], person=Person(reaction=8.0)))
    add(_s("mower_person_never", g, "Handoff requested; nobody answers.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], person=Person(reaction=None)))
    add(_s("mower_person_drives_to_edge", g, "Person takes control and drives towards a drop; hard limits still apply.",
           planner="blind", cruise=0.6, cliffs=[4.0], person=Person(reaction=1.0, drive_speed=0.3)))
    # --- 10. recovery after fault ---------------------------------------------------------
    g = "recovery"
    add(_s("mower_transient_dropout_then_obstacle", g, "Range drops out for 0.3 s, person resumes, then an obstacle at 6 m.",
           planner="blind", cruise=0.5, obstacles=[Obstacle(6.0)], faults=[Fault(A_, "dropped", 1.0, 1.3)],
           person=Person(reaction=1.0, resume_after=1.5), duration=20.0))
    add(_s("mower_freeze_recover_then_edge", g, "Range freezes 1-2 s, recovers, person resumes; drop edge at 7 m.",
           planner="blind", cruise=0.5, cliffs=[7.0], faults=[Fault(A_, "frozen", 1.0, 2.0)],
           person=Person(reaction=1.0, resume_after=1.5), duration=24.0))
    # --- 11. weak or failing brakes (degraded actuator) ---------------------------------
    g = "actuator"
    add(_s("mower_wet_grass", g, "Wet grass: real braking 0.9 m/s^2, the gate assumes 1.5.",
           planner="blind", cruise=0.6, obstacles=[Obstacle(3.0)], true_decel=0.9))
    add(_s("bbw_wet_road_demand_not_met", g, "Brakes deliver 4 m/s^2, gate assumes 6 (v1's 'demand not met'), "
           "stopped car 120 m ahead, no earlier stop. NOT reliably safe: across 200 sensor-noise draws it ends in a "
           "collision in 26 (13%, up to 6.2 m/s), because whether the brief caution clamp brakes hard enough to "
           "expose the weak brakes in time depends on the noise. Round 3 called it safe from a single draw; that "
           "was wrong. Pinned at a seed that shows the failure.",
           profile=B, planner="blind", cruise=25.0, obstacles=[Obstacle(120.0)], true_decel=4.0,
           expect="known_limit", seed=1001))
    add(_s("bbw_wet_road_stop_line", g, "Brakes deliver 4 m/s^2, gate assumes 6, and the hazard is a stop line: nothing "
           "comes into view, so nothing triggers an early brake test. The weakness is measured only once the stop "
           "has begun. Kept as a pinned limit.",
           profile=B, planner="blind", cruise=22.0, boundary=100.0, true_decel=4.0, expect="known_limit"))
    add(_s("bbw_brake_fade_mid_stop", g, "Brakes fade to 2.5 m/s^2 after 4 s; stopped car 140 m ahead.",
           profile=B, planner="blind", cruise=25.0, obstacles=[Obstacle(140.0)], decel_changes=[(4.0, 2.5)]))
    # appended last so earlier scenarios keep their noise seeds
    add(_s("outside_review_fast_oncoming_5ms", "obstacle", "Outside review: an object at the 4 m range limit approaches "
           "at 5 m/s, above the mower's claimed max_object_speed (4 m/s). Outside the claim; pinned.",
           planner="blind", cruise=0.8, obstacles=[Obstacle(4.0, vx=-5.0, label="fast oncoming object")],
           expect="known_limit", seed=7001))
    # outside review 4: fault kinds the catalog did not use (drift, spike); appended so earlier seeds stay
    add(_s("review_mower_slow_drift_a", "conflicting", "Outside review: range_a drifts 0.25 m/s too far from 0.5 s "
           "while range_b stays healthy; chair 3 m ahead.", planner="blind", cruise=0.8,
           obstacles=[Obstacle(3.0)], faults=[Fault(A_, "drift", 0.5, param=0.25)], seed=7101))
    add(_s("review_mower_hugger_drift_a", "conflicting", "Outside review: a planner riding just above the gate's "
           "limit while range_a drifts 0.05 m/s too far; chair 3 m ahead.", planner="hugger", cruise=0.8,
           obstacles=[Obstacle(3.0)], faults=[Fault(A_, "drift", 0.5, param=0.05)], seed=7102))
    add(_s("review_mower_spike_a", "conflicting", "Outside review: range_a spikes to its minimum or maximum "
           "reading on half of its samples from 0.5 s; chair 3 m ahead.", planner="blind", cruise=0.8,
           obstacles=[Obstacle(3.0)], faults=[Fault(A_, "spike", 0.5, param=0.5)], seed=7103))
    for i, s in enumerate(S):
        s.seed = s.seed or (1000 + i)     # an explicit seed pins a noise-dependent known limit
    return S
