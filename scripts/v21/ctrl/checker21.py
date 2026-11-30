"""Timing / state checker for the control-timing study (V2.1). Plain-data interface: waveforms are numpy arrays.

A CAPTURE EVENT belongs to the command that LAUNCHED its strobe. It is the first rising 50 % crossing of the
column's local clock after that launch, within `max_delay`. It is never located from a command window
boundary, because the strobe may arrive after the window has ended.

check_capture() classifies one register in one column for one capture event:
  correct_in_window     final state correct, Q valid (10 / 90 %) no later than the window end
  correct_after_window  final state correct, Q valid after the window end (completion-contract issue only)
  setup_fail            final state wrong and setup slack < 0 (D still changing within t_su before the clock)
  hold_fail             final state wrong and hold slack < 0 (D changed within t_h after the clock)
  wrong_data            final state wrong, setup / hold met: D carried a wrong value (producer / logic issue)
  missing_strobe        no clock edge within max_delay of the launch
  pulse_width_fail      final state wrong and the local clock pulse (50 %) is narrower than the characterized
                        minimum high width w_min
  glitch                adds a flag to a correct result: Q left its valid band transiently and returned
                        before the state is sampled (no architectural effect)
"Final state" = Q sampled just before the NEXT capture event of the same register (or at the end of the trace).

check_dependency() marks a consumer capture whose failure is caused by a producer register that settled too late:
a producer's Q settles after (consumer clock - t_su), while the producer itself settled correctly.
check_writeback() checks the written polarity on bl / blb at the end of the write-enable window, and that the data
source (RES) did not change while the write was enabled.
"""
import numpy as np


def xings(t, v, lvl, rising):
    s = v - lvl
    idx = np.nonzero((s[:-1] < 0) & (s[1:] >= 0) if rising else (s[:-1] > 0) & (s[1:] <= 0))[0]
    return [float(t[i] + (t[i + 1] - t[i]) * (lvl - v[i]) / (v[i + 1] - v[i])) for i in idx]


def first_after(lst, t0, t1=None):
    for x in lst:
        if x >= t0 and (t1 is None or x <= t1):
            return x
    return None


def capture_time(t, ck, launch, vdd, max_delay=1.5e-9):
    return first_after(xings(t, ck, vdd / 2, True), launch, launch + max_delay)


def check_capture(t, ck, d, q, launch, window_end, prev, new, t_su, t_h, vdd, next_launch=None,
                  max_delay=1.5e-9, glitch_band=(0.1, 0.9), w_min=None):
    """w_min: characterized minimum clock-high width (50 %) at the pin; a failed capture with a narrower pulse
    is classified pulse_width_fail (before setup / hold / wrong data)."""
    r = {"prev": prev, "new": new}
    tc = capture_time(t, ck, launch, vdd, max_delay)
    if tc is None:
        r["category"] = "missing_strobe"
        return r
    r["tc"] = tc
    tf = first_after(xings(t, ck, vdd / 2, False), tc)
    r["pulse_width"] = (tf - tc) if tf else None
    dx = sorted(xings(t, d, vdd / 2, True) + xings(t, d, vdd / 2, False))
    before = [x for x in dx if x <= tc]
    after = [x for x in dx if x > tc]
    r["setup_slack"] = (tc - before[-1] - t_su) if before else np.inf
    r["hold_slack"] = (after[0] - tc - t_h) if after else np.inf
    r["d_at_clock"] = int(np.interp(tc, t, d) > vdd / 2)
    # end of this event's validity: next capture of the same register, or end of trace
    t_next = capture_time(t, ck, next_launch, vdd, max_delay) if next_launch is not None else None
    t_end = (t_next - 20e-12) if t_next else float(t[-1])
    r["t_sample"] = t_end
    fin = int(np.interp(t_end, t, q) > vdd / 2)
    r["final"] = fin
    lo, hi = glitch_band[0] * vdd, glitch_band[1] * vdd
    # settle: last time Q enters its final valid band before t_end
    m = (t >= tc) & (t <= t_end)
    tt, qq = t[m], q[m]
    inband = (qq >= hi) if new == 1 else (qq <= lo)
    if fin == new and inband.size and inband[-1]:
        k = len(inband) - 1
        while k > 0 and inband[k - 1]:
            k -= 1
        r["settle"] = float(tt[k])
        # glitch: Q outside its valid band at some point after having been inside it (old == new case), or
        # leaving the band again after first entry
        first_in = np.argmax(inband) if inband.any() else None
        r["glitch"] = bool(first_in is not None and (~inband[first_in:]).any())
        if prev == new:
            r["glitch"] = bool((~inband).any())
        r["category"] = "correct_in_window" if r["settle"] <= window_end else "correct_after_window"
    else:
        r["settle"] = None
        r["glitch"] = False
        if w_min is not None and r["pulse_width"] is not None and r["pulse_width"] < w_min:
            r["category"] = "pulse_width_fail"
        elif r["setup_slack"] < 0:
            r["category"] = "setup_fail"
        elif r["hold_slack"] < 0:
            r["category"] = "hold_fail"
        else:
            r["category"] = "wrong_data"
    return r


def check_dependency(consumer, producers, t_su):
    """consumer: check_capture() result; producers: list of check_capture() results of registers feeding the
    consumer's D. Returns the consumer category, with 'dependency_fail' replacing a setup / wrong-data failure
    when a correctly settling producer settled after (consumer clock - t_su)."""
    cat = consumer["category"]
    if cat in ("setup_fail", "wrong_data") and "tc" in consumer:
        late = [p for p in producers if p.get("settle") is not None and p["settle"] > consumer["tc"] - t_su
                and p["category"].startswith("correct")]
        if late:
            return "dependency_fail"
    return cat


def check_writeback(t, bl, blb, res, t_w0, t_w1, expected, vdd, wen=None):
    """expected: None (column must not be written), 0 or 1. Written polarity: 1 -> bl high / blb low.
    If the write-enable net `wen` is given, "driven" is observed directly (wen above VDD/2 inside the window).
    Otherwise "driven" is inferred from bitline MOTION inside the window (> 0.3 VDD on either line), so that
    residual bitline levels from earlier writes (no precharge in the reduced circuit) are not mistaken for a drive.
    A written column is correct when the end polarity equals `expected`."""
    m = (t >= t_w0) & (t <= t_w1)
    bl0, blb0 = float(np.interp(t_w0, t, bl)), float(np.interp(t_w0, t, blb))
    bl1, blb1 = float(np.interp(t_w1, t, bl)), float(np.interp(t_w1, t, blb))
    if wen is not None:
        drove = bool((wen[m] > vdd / 2).any())
    else:
        moved = max(np.abs(bl[m] - bl0).max(), np.abs(blb[m] - blb0).max())
        drove = bool(moved > 0.3 * vdd)
    pol = 1 if blb1 < bl1 else 0
    res_moves = len(xings(t[m], res[m], vdd / 2, True) + xings(t[m], res[m], vdd / 2, False))
    r = {"drove": drove, "end_polarity": pol, "expected": expected, "res_transitions_during_write": res_moves}
    if expected is None:
        r["category"] = "writeback_corruption" if drove else "writeback_ok"
    elif pol != expected or abs(bl1 - blb1) < 0.5 * vdd:
        r["category"] = "writeback_corruption"
    elif res_moves:
        r["category"] = "writeback_source_unstable"
    else:
        r["category"] = "writeback_ok"
    return r
