#!/usr/bin/env python3
"""check_e2e_console.py — the console check of tunnel_e2e_tb stage B (B8;
kuntur-notes docs/interfaces/companion-console.md §8.10 Testbenches).

tunnel_e2e_tb writes a record (+con_out, default e2e_console.txt), one
item per row, times in ns:

    S t tag flags dl      a SAMPLE's last byte left Kuntur (dl: the adapter's
                          frame_rx locked then, as B7)
    C t dl b0 .. b21      a CONFIG left Kuntur
    T t dl design_id      a STATUS left Kuntur
    I t tag               an injected bit error hit that SAMPLE (t: its end)
    E kind t0 t1          a link event: inj1, inj8 (bit-error frames), cable,
                          kreset, unlock
    W t r v               the host finished WRITE(r, v), r <= 21
    J t                   sweeps are judged (and recorded) from here on
    V t0 tag / X t0 tf    a judged sweep: valid with that tag / the sentinel,
                          first sentinel word at tf (t0: CONVERT(0))
    H t / Z t             the host register change / the end of the tail
    L k treq tgo line     console line k; treq: its snap_req toggle (the
                          tick), tgo: its go (capture complete)

Every line is parsed with companion_console.parse_line(legacy_ok=False)
(the Tunki parser, layout after T5.7). A counter is checked between
consecutive lines j, k: an event counted by the adapter at some time in
[a, b] is surely in the difference if a > go_j and b <= req_k, and may be
if b > req_j and a <= go_k. The difference must lie between the sure and
the possible counts. Near an outage (cable, kreset, unlock, inj8: from
its start to RECOVER after its end) only the lower bound is kept where
the tb cannot know the count (crc, cut, gap, rep, skip); outside them
every bound is exact up to the capture window.

Checks (base = the first line after J):
  - t steps by 1; mode=frames, eye `-`; spi=ok (the host never stops).
  - D10: no counter ever decreases (all lines, across every event).
  - rx: good SAMPLEs, not the injected ones; sure only when not in an
    outage and the adapter was locked.
  - crc: the injected SAMPLEs (each fails its CRC), more only in outages.
  - cut: 0 outside outages.
  - gap: one for the SAMPLE after an inj1 frame; at least one for each
    cable-out and each inj8 (frames were sent and lost); more only in
    outages. (Not required for kreset, whose index may restart where it
    stopped, nor unlock, which may lose no frame.)
  - sent: sentinel sweeps (exact; +1 allowed per link-down onset, which
    may land in the aux words after CONVERT(31) and count that period).
  - rep: adjacent valid sweeps with the same tag.
  - skip: adjacent valid sweeps, tag step d > 1: d - 1 less the injected
    tags between (a lost frame is no entry, so not skipped).
  - down (absolute): one per cable, kreset, unlock, inj8; none at start-up
    (T5.6 Q5) and none for inj1.
  - why: per line, the OR of the causes since the previous capture:
    bits only from the events overlapping that window (cable, kreset: any;
    unlock: 1-3, never the heartbeat; inj8: 2-3; inj1: none) and 0 on a
    quiet window; per event, the lines over it show at least cable and
    kreset 0-2, unlock 1, inj8 2.
  - link=up, lock=1, ph=200/336 when the capture is clear of the events
    that can disturb each (link: all but inj1; lock: start, cable, kreset,
    unlock; ph: as link); ph is 200 or ---/336 otherwise.
  - snap=ok unless TUN_CLK or the PLL was out (wclk stopped) within
    TIMEOUT after the tick.
  - hw (absolute): WRITEs that changed the host's value (or were the
    first to that register), as the tb's own shadow of the host's WRITEs.
  - mm (absolute): `------` until a CONFIG was delivered, then bit j (not
    3, 6) = written and the host's value != the last delivered CONFIG's.
  - design, flags (absolute): `----` / `--` until a STATUS / SAMPLE was
    delivered, then the last one's design_id / header flags.
  - coverage: at least 2 quiet lines after the last event, sent, gap,
    crc, rep or skip, hw and mm moving after base, why with 2+ bits.

Usage:
  python3 check_e2e_console.py [-v] [e2e_console.txt]
  (-v prints each line's events and every bound)
"""

import os
import sys

VERBOSE = "-v" in sys.argv[1:]

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "..",
                                                 "software", "tunki")))
from companion_console import LineError, PH_UNKNOWN, parse_line  # noqa: E402

LAT = 3000.0            # ns: receive latency allowance (the tb's LAT_US)
RECOVER = 3.0e6         # ns: an event's effects end this long after it (the tb's RECOVER_US)
CMD = 5000.0            # ns: a sweep/WRITE is counted this close to its command time
TIMEOUT = 2.0e6         # ns: the tb's console TIMEOUT override
STORED_PHASE = 200
INF = float("inf")

OUTAGE = ("cable", "kreset", "unlock", "inj8")
DOWN_KINDS = OUTAGE
WCLK_STOP = ("start", "cable", "kreset", "unlock")
WHY_ALLOWED = {"start": 0xF, "cable": 0xF, "kreset": 0xF, "unlock": 0xE, "inj8": 0xC, "inj1": 0x0}
WHY_REQUIRED = {"cable": 0x7, "kreset": 0x7, "unlock": 0x2, "inj8": 0x4}
GAP_REQUIRED = ("cable", "inj8")
COUNTERS = ("rx", "crc", "cut", "sent", "rep", "skip", "gap", "down", "hw")


def unescape(s):
    return s.replace("\\r", "\r").replace("\\n", "\n")


class Ev:
    """An event counted by the adapter at some time in [a, b]; weight w;
    sure: may enter a lower bound."""
    __slots__ = ("a", "b", "w", "sure")

    def __init__(self, a, b, w=1, sure=True):
        self.a, self.b, self.w, self.sure = a, b, w, sure


def load(path):
    rec = dict(S=[], C=[], T=[], I=[], E=[], W=[], X=[], V=[], sweeps=[], L=[], J=None, H=None, Z=None)
    with open(path) as f:
        for raw in f:
            raw = raw.rstrip("\n")
            if not raw or raw[0] == "#":
                continue
            p = raw.split(" ")
            k = p[0]
            if k == "S":
                rec["S"].append((float(p[1]), int(p[2]), int(p[3]), int(p[4])))
            elif k == "C":
                rec["C"].append((float(p[1]), int(p[2]), [int(x) for x in p[3:25]]))
            elif k == "T":
                rec["T"].append((float(p[1]), int(p[2]), int(p[3])))
            elif k == "I":
                rec["I"].append((float(p[1]), int(p[2])))
            elif k == "E":
                rec["E"].append((p[1], float(p[2]), float(p[3])))
            elif k == "W":
                rec["W"].append((float(p[1]), int(p[2]), int(p[3])))
            elif k == "V":
                rec["sweeps"].append(("V", float(p[1]), int(p[2])))
            elif k == "X":
                rec["sweeps"].append(("X", float(p[1]), float(p[2])))
            elif k in ("J", "H", "Z"):
                rec[k] = float(p[1])
            elif k == "L":
                rec["L"].append((int(p[1]), float(p[2]), float(p[3]), unescape(" ".join(p[4:]))))
            else:
                raise ValueError(f"unknown record {raw!r}")
    return rec


def main(path):
    rec = load(path)
    fails = 0

    def fail(msg):
        nonlocal fails
        fails += 1
        if fails <= 40:
            print(f"FAIL  {msg}")

    if rec["J"] is None or not rec["L"]:
        print("check_e2e_console: FAIL (no J record or no console lines)")
        return 1
    J = rec["J"]
    events = [("start", 0.0, J)] + rec["E"]
    windows = [(kind, t0, t1 + RECOVER) for kind, t0, t1 in events]
    outages = [(t0, t1) for kind, t0, t1 in windows if kind in OUTAGE]

    def in_outage(a, b):
        return any(a <= o1 and b >= o0 for o0, o1 in outages)

    def overlapping(a, b, kinds):
        return [(k, t0, t1) for k, t0, t1 in windows if k in kinds and a <= t1 and b >= t0]

    # ---------------------------------------------------------------- lines
    lines = []
    for k, treq, tgo, text in rec["L"]:
        try:
            got = parse_line(text, legacy_ok=False)
        except LineError as e:
            fail(f"line {k}: parse_line rejects it ({e}): {text!r}")
            continue
        if tgo < treq:
            fail(f"line {k}: go at {tgo} before its tick at {treq}")
        lines.append((k, treq, tgo, got, text))
    if not lines:
        print("check_e2e_console: FAIL (no line parsed)")
        return 1

    # ---------------------------------------------------------------- events
    inj = rec["I"]

    def injected(t, tag):
        return any(tag == it and abs(t - ti) < 50.0e3 for ti, it in inj)

    S = rec["S"]
    ev = {c: [] for c in ("rx", "crc", "gap", "sent", "rep", "skip")}
    open_hi = {c: False for c in ev}      # counters whose upper bound opens in outages
    for c in ("crc", "gap", "rep", "skip"):
        open_hi[c] = True
    for i, (t, tag, flags, dl) in enumerate(S):
        if injected(t, tag):
            continue
        ev["rx"].append(Ev(t, t + LAT, sure=bool(dl) and not in_outage(t, t + LAT)))
    for t, tag in inj:
        ev["crc"].append(Ev(t, t + LAT))
    for kind, t0, t1 in rec["E"]:
        if kind == "inj1":
            # the SAMPLE after the injected one carries the index step
            nxt = [s for s in S if s[0] > t1 + 1.0]
            if nxt:
                ev["gap"].append(Ev(nxt[0][0], nxt[0][0] + LAT, sure=not in_outage(nxt[0][0], nxt[0][0])))
        elif kind in GAP_REQUIRED:
            ev["gap"].append(Ev(t0, t1 + RECOVER))
    sw = rec["sweeps"]
    for s in sw:
        if s[0] == "X":
            ev["sent"].append(Ev(s[1] - CMD, s[2] + CMD))
    for (k1, t1, g1), (k2, t2, g2) in zip(sw, sw[1:]):
        if k1 != "V" or k2 != "V" or g1 < 0 or g2 < 0:
            continue
        d = (g2 - g1) % 512
        sure = not in_outage(t1, t2)
        if d == 0:
            ev["rep"].append(Ev(t2 - CMD, t2 + CMD, sure=sure))
        elif d > 1:
            lost = sum(1 for ti, it in inj if 0 < (it - g1) % 512 < d and t1 - 2.0e6 <= ti <= t2)
            if d - 1 - lost > 0:
                ev["skip"].append(Ev(t2 - CMD, t2 + CMD, w=d - 1 - lost, sure=sure))
    down_ev = [Ev(t0, t1 + RECOVER) for kind, t0, t1 in rec["E"] if kind in DOWN_KINDS]
    down_onsets = [t0 for kind, t0, t1 in rec["E"] if kind in DOWN_KINDS]

    # hw and mm: the tb's shadow of the host's WRITEs
    written, shadow = [False] * 22, [0] * 22
    hw_ev, sh_steps = [], []            # sh_steps: (t, written copy, shadow copy)
    for t, r, v in rec["W"]:
        if not written[r] or shadow[r] != v:
            written[r], shadow[r] = True, v
            hw_ev.append(Ev(t - CMD, t + CMD))
            sh_steps.append((t, list(written), list(shadow)))
    cfg_steps = [(t, regs) for t, dl, regs in rec["C"] if dl]
    des_steps = [(t, d) for t, dl, d in rec["T"] if dl]
    flg_steps = [(t, f) for t, tag, f, dl in S if dl and not injected(t, tag)]

    def state_at(steps, t, unset):
        v = unset
        for ts, val in steps:
            if ts <= t:
                v = val
            else:
                break
        return v

    def allowed(steps, a, b, unset, lat):
        """Every value the latch may hold at a capture in [a, b]."""
        vals = {state_at(steps, a - lat, unset)}
        vals |= {val for ts, val in steps if a - lat < ts <= b}
        return vals

    def mm_of(t):
        cfg = state_at(cfg_steps, t, None)
        if cfg is None:
            return "------"
        w, s = [False] * 22, [0] * 22
        for ts, ws, ss in sh_steps:
            if ts <= t:
                w, s = ws, ss
            else:
                break
        return sum(1 << j for j in range(22) if j not in (3, 6) and w[j] and s[j] != cfg[j])

    def mm_allowed(a, b):
        ts = [a - LAT - CMD] + [t for t, _ in cfg_steps if a - LAT - CMD < t <= b] + \
             [t for t, _, _ in sh_steps if a - LAT - CMD < t <= b + CMD]
        return {mm_of(t) for t in ts}

    def interval(evs, qj, gj, qk, gk):
        lo = sum(e.w for e in evs if e.sure and e.a > gj and e.b <= qk)
        hi = sum(e.w for e in evs if e.b > qj and e.a <= gk)
        return lo, hi

    def absolute(evs, qk, gk):
        lo = sum(e.w for e in evs if e.sure and e.b <= qk)
        hi = sum(e.w for e in evs if e.a <= gk)
        return lo, hi

    # ---------------------------------------------------------------- per line
    base = next((i for i, (k, q, g, got, _) in enumerate(lines) if q > J), None)
    if base is None:
        fail("no console line after the scan (J)")
        base = len(lines)
    seen = dict(quiet_after=0, why_multi=0, design_set=0, flags_set=0, mm_set=0)
    prev = None
    why_by_line = []
    for i, (k, q, g, got, text) in enumerate(lines):
        tag = f"line {k} (t={got['t']}, tick {q / 1e6:.3f} ms)"
        if got["mode"] != "frames" or got["eye"] is not None:
            fail(f"{tag}: mode/eye {got['mode']}/{got['eye']}, want frames/-")
        if got["spi"] != "ok":
            fail(f"{tag}: spi={got['spi']} with the host streaming")
        for c in COUNTERS + ("why",):
            if got[c] is None:
                fail(f"{tag}: {c} is `-` in the frames build")
        if any(got[c] is None for c in COUNTERS + ("why",)):
            prev = None
            continue
        if prev is not None:
            pk, pq, pg, pgot = prev
            if got["t"] != pgot["t"] + 1:
                fail(f"{tag}: t={got['t']} after t={pgot['t']}")
            for c in COUNTERS:
                if got[c] < pgot[c]:
                    fail(f"{tag}: {c} decreased {pgot[c]} -> {got[c]} (D10)")
            vb = []
            if i > base:
                for c in ("rx", "crc", "gap", "sent", "rep", "skip"):
                    lo, hi = interval(ev[c], pq, pg, q, g)
                    if open_hi[c] and in_outage(pq - LAT, g):
                        hi = INF
                    if c == "sent":
                        hi += sum(1 for t0 in down_onsets if pq - CMD < t0 <= g)
                    d = got[c] - pgot[c]
                    if VERBOSE:
                        vb.append(f"{c} +{d} [{lo}..{'inf' if hi == INF else hi}]")
                    if not lo <= d <= hi:
                        fail(f"{tag}: {c} +{d} since line {pk}, the tb says {lo}..{hi}")
                d = got["cut"] - pgot["cut"]
                if d and not in_outage(pq - LAT, g):
                    fail(f"{tag}: cut +{d} since line {pk}, outside any outage")
        # absolute
        if VERBOSE:
            evs = overlapping((prev[1] if prev else 0.0) - LAT, g, WHY_ALLOWED)
            print(f"  {tag} events {[kd for kd, _, _ in evs]}: " + (", ".join(vb) if prev else "")
                  + f"; down={got['down']} {absolute(down_ev, q, g)} why={got['why']:X}")
        lo, hi = absolute(down_ev, q, g)
        if not lo <= got["down"] <= hi:
            fail(f"{tag}: down={got['down']}, the tb says {lo}..{hi}")
        lo, hi = absolute(hw_ev, q, g)
        if not lo <= got["hw"] <= hi:
            fail(f"{tag}: hw={got['hw']}, the tb says {lo}..{hi}")
        ok = mm_allowed(q, g)
        if got["mm"] not in ok:
            fail(f"{tag}: mm={got['mm'] if isinstance(got['mm'], str) else format(got['mm'], '06X')}, "
                 f"the tb says one of {sorted(v if isinstance(v, str) else format(v, '06X') for v in ok)}")
        ok = allowed(des_steps, q, g, "----", LAT)
        if got["design"] not in ok:
            fail(f"{tag}: design={got['design']}, the tb says one of {ok}")
        ok = allowed(flg_steps, q, g, "--", LAT)
        if got["flags"] not in ok:
            fail(f"{tag}: flags={got['flags']}, the tb says one of {ok}")
        # why: the window since the previous capture
        wa = lines[i - 1][1] if i > 0 else 0.0
        ov = overlapping(wa - LAT, g, WHY_ALLOWED)
        allow = 0
        for kind, _, _ in ov:
            allow |= WHY_ALLOWED[kind]
        if got["why"] & ~allow:
            fail(f"{tag}: why={got['why']:X}, but the events in its window allow only {allow:X} "
                 f"({', '.join(kd for kd, _, _ in ov) or 'none'})")
        why_by_line.append((wa, g, got["why"]))
        if bin(got["why"]).count("1") > 1:
            seen["why_multi"] += 1
        # link, lock, ph, snap at the capture
        dist = overlapping(q - LAT, g, ("start",) + OUTAGE)
        if not dist and got["link"] != "up":
            fail(f"{tag}: link={got['link']} with no event near the capture")
        if not overlapping(q - LAT, g, WCLK_STOP) and got["lock"] != 1:
            fail(f"{tag}: lock={got['lock']} with TUN_CLK and the PLL undisturbed")
        if got["ph"] not in (STORED_PHASE, PH_UNKNOWN):
            fail(f"{tag}: ph={got['ph']}, want {STORED_PHASE} or ---")
        if not dist and got["ph"] != STORED_PHASE:
            fail(f"{tag}: ph={got['ph']} with no event near the capture")
        if got["snap"] != "ok" and not overlapping(q - LAT, q + TIMEOUT, WCLK_STOP):
            fail(f"{tag}: snap={got['snap']} with wclk running")
        if not overlapping(wa - LAT, g, WHY_ALLOWED):
            if got["why"]:
                fail(f"{tag}: why={got['why']:X} on a quiet window")
            if rec["E"] and q > max(t1 for _, _, t1 in windows):
                seen["quiet_after"] += 1
        if got["design"] != "----":
            seen["design_set"] += 1
        if got["flags"] != "--":
            seen["flags_set"] += 1
        if got["mm"] != "------":
            seen["mm_set"] += 1
        prev = (k, q, g, got)

    # why: every event shows its required causes in the lines over it
    for kind, t0, t1 in rec["E"]:
        if kind not in WHY_REQUIRED:
            continue
        acc = 0
        for wa, g, why in why_by_line:
            if wa - LAT <= t1 + RECOVER and g >= t0:
                acc |= why
        if acc & WHY_REQUIRED[kind] != WHY_REQUIRED[kind]:
            fail(f"why over the {kind} event at {t0 / 1e6:.3f} ms: {acc:X}, needs bits {WHY_REQUIRED[kind]:X}")

    # coverage
    gb = lines[base][3] if base < len(lines) else None
    ge = lines[-1][3]
    if seen["quiet_after"] < 2:
        fail(f"coverage: {seen['quiet_after']} quiet lines after the last event, need 2")
    if gb is not None:
        for c in ("sent", "gap", "crc"):
            if ge[c] <= gb[c]:
                fail(f"coverage: {c} did not move after base")
        if ge["rep"] + ge["skip"] <= gb["rep"] + gb["skip"]:
            fail("coverage: neither rep nor skip moved after base")
    if rec["H"] is not None:
        after = [l[3] for l in lines if l[1] > rec["H"] + CMD]
        before = [l[3] for l in lines if l[2] < rec["H"]]
        if not after or not before:
            fail("coverage: no line on both sides of the host register change")
        else:
            if after[-1]["hw"] <= before[-1]["hw"]:
                fail("coverage: hw did not move at the host register change")
            if after[-1]["mm"] == before[-1]["mm"]:
                fail("coverage: mm did not change at the host register change")
    else:
        fail("coverage: no host register change (H)")
    for key in ("why_multi", "design_set", "flags_set", "mm_set"):
        if not seen[key]:
            fail(f"coverage: no line with {key}")

    last = lines[-1][3]
    print(f"      {len(lines)} lines, base line {lines[base][0] if base < len(lines) else '-'}; last: "
          + " ".join(f"{c}={last[c]}" for c in COUNTERS) + f"; {seen}")
    if fails:
        print(f"check_e2e_console: {fails} FAIL")
        return 1
    print(f"check_e2e_console: ALL PASS ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "-v"]
    sys.exit(main(args[0] if args else "e2e_console.txt"))
