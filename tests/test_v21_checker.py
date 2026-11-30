"""Synthetic-waveform validation of scripts/v21/ctrl/checker21.py (decision gate A of the control study).
Each test builds a waveform with a known outcome and checks the classification."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "v21", "ctrl"))
import checker21 as K   # noqa: E402

V = 1.0
T = np.arange(0, 4e-9, 1e-12)
TSU, TH = 100e-12, 50e-12
LAUNCH, WEND = 1.0e-9, 1.5e-9


def wave(level0, edges):
    """piecewise-linear waveform: edges = [(t_start, t_end, new_level), ...]"""
    v = np.full_like(T, level0 * V, dtype=float)
    for a, b, lvl in edges:
        cur = np.interp(a, T, v)
        m = (T >= a) & (T <= b)
        v[m] = cur + (lvl * V - cur) * (T[m] - a) / (b - a)
        v[T > b] = lvl * V
    return v


def clock(t_rise, width=0.5e-9, slew=100e-12):
    return wave(0, [(t_rise - slew / 2, t_rise + slew / 2, 1), (t_rise + width - slew / 2, t_rise + width + slew / 2, 0)])


def cap(ck, d, q, prev=0, new=1, **kw):
    return K.check_capture(T, ck, d, q, LAUNCH, WEND, prev, new, TSU, TH, V, **kw)


def test_correct_in_window():
    r = cap(clock(1.3e-9), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, [(1.32e-9, 1.42e-9, 1)]))
    assert r["category"] == "correct_in_window" and not r["glitch"]
    assert abs(r["tc"] - 1.3e-9) < 2e-12


def test_correct_after_window_strobe_after_window():
    # strobe launched inside the window, arrives at 1.7 ns (after the window end 1.5 ns): same event
    r = cap(clock(1.7e-9), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, [(1.75e-9, 1.9e-9, 1)]))
    assert r["category"] == "correct_after_window"
    assert abs(r["tc"] - 1.7e-9) < 2e-12


def test_setup_fail():
    # D rises 50 ps before the clock (t_su = 100 ps); register keeps the old value
    r = cap(clock(1.3e-9), wave(0, [(1.24e-9, 1.26e-9, 1)]), wave(0, []))
    assert r["category"] == "setup_fail" and r["setup_slack"] < 0


def test_hold_fail():
    # D correct long before, changes 10 ps after the clock (t_h = 50 ps); register captures the new (wrong) value
    r = cap(clock(1.3e-9), wave(0, [(0.5e-9, 0.55e-9, 1), (1.30e-9, 1.32e-9, 0)]), wave(0, []))
    assert r["category"] == "hold_fail" and r["hold_slack"] < 0 and r["setup_slack"] > 0


def test_wrong_data():
    # timing met but D carried the wrong value
    r = cap(clock(1.3e-9), wave(0, []), wave(0, []))
    assert r["category"] == "wrong_data"


def test_dependency_fail():
    # producer (e.g. CAR) captured at 1.2 ns, settles at 1.36 ns (correct). Consumer clock at 1.4 ns;
    # consumer D follows the producer at 1.37 ns -> inside t_su -> consumer keeps the old value.
    prod = K.check_capture(T, clock(1.2e-9), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, [(1.25e-9, 1.36e-9, 1)]),
                           LAUNCH, WEND, 0, 1, TSU, TH, V)
    assert prod["category"] == "correct_in_window"
    cons = K.check_capture(T, clock(1.4e-9), wave(0, [(1.36e-9, 1.38e-9, 1)]), wave(0, []),
                           LAUNCH, WEND, 0, 1, TSU, TH, V)
    assert cons["category"] == "setup_fail"
    assert K.check_dependency(cons, [prod], TSU) == "dependency_fail"
    # an unrelated setup failure (producer settled early) is not a dependency failure
    early = K.check_capture(T, clock(1.2e-9), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, [(0.6e-9, 0.7e-9, 1)]),
                            0.5e-9, WEND, 0, 1, TSU, TH, V)
    assert K.check_dependency(cons, [early], TSU) == "setup_fail"


def test_glitch_without_state_change():
    # Q = 1 stays 1, dips to 0.5 V after the clock and recovers before sampling
    r = cap(clock(1.3e-9), wave(1, []), wave(1, [(1.35e-9, 1.37e-9, 0.5), (1.38e-9, 1.40e-9, 1)]), prev=1, new=1)
    assert r["category"] == "correct_in_window" and r["glitch"]


def test_missing_strobe():
    r = cap(np.zeros_like(T), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, []))
    assert r["category"] == "missing_strobe"


def test_next_event_bounds_the_sample():
    # two captures: 1 at 1.3 ns, then 0 at 2.5 ns. The first is sampled before the second clock edge.
    ck = clock(1.3e-9) + clock(2.5e-9)
    d = wave(0, [(0.5e-9, 0.55e-9, 1), (2.0e-9, 2.05e-9, 0)])
    q = wave(0, [(1.32e-9, 1.42e-9, 1), (2.52e-9, 2.62e-9, 0)])
    r = K.check_capture(T, ck, d, q, LAUNCH, WEND, 0, 1, TSU, TH, V, next_launch=2.3e-9)
    assert r["category"] == "correct_in_window" and r["t_sample"] < 2.5e-9
    r2 = K.check_capture(T, ck, d, q, 2.3e-9, 2.8e-9, 1, 0, TSU, TH, V)
    assert r2["category"] == "correct_in_window"


def test_writeback():
    bl, blb = wave(1, []), wave(1, [(1.1e-9, 1.2e-9, 0)])
    res = wave(1, [])
    assert K.check_writeback(T, bl, blb, res, 1.0e-9, 1.8e-9, 1, V)["category"] == "writeback_ok"
    assert K.check_writeback(T, bl, blb, res, 1.0e-9, 1.8e-9, 0, V)["category"] == "writeback_corruption"
    assert K.check_writeback(T, wave(1, []), wave(1, []), res, 1.0e-9, 1.8e-9, None, V)["category"] == "writeback_ok"
    moving = wave(1, [(1.5e-9, 1.55e-9, 0)])
    assert K.check_writeback(T, bl, blb, moving, 1.0e-9, 1.8e-9, 1, V)["category"] == "writeback_source_unstable"


def test_writeback_residual_bitlines_not_a_drive():
    # no precharge (reduced circuit): bl / blb hold levels from an earlier write and do not move -> not driven
    bl, blb, res = wave(0.08, []), wave(1.0, []), wave(1, [])
    assert K.check_writeback(T, bl, blb, res, 1.0e-9, 1.8e-9, None, V)["category"] == "writeback_ok"
    # a real spurious drive: lines move during the window although the column must not be written
    bl2, blb2 = wave(1, []), wave(1, [(1.2e-9, 1.3e-9, 0)])
    assert K.check_writeback(T, bl2, blb2, res, 1.0e-9, 1.8e-9, None, V)["category"] == "writeback_corruption"
    # observed enable takes precedence
    wen = wave(0, [(1.1e-9, 1.15e-9, 1)])
    assert K.check_writeback(T, bl, blb, res, 1.0e-9, 1.8e-9, None, V, wen=wen)["category"] == "writeback_corruption"


def test_pulse_width_fail():
    # timing met, but the clock pulse (120 ps) is narrower than the characterized minimum (290 ps): no capture
    r = cap(clock(1.3e-9, width=120e-12), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, []), w_min=290e-12)
    assert r["category"] == "pulse_width_fail"
    # without w_min the same failure is only 'wrong_data'
    assert cap(clock(1.3e-9, width=120e-12), wave(0, [(0.5e-9, 0.55e-9, 1)]), wave(0, []))["category"] == "wrong_data"
