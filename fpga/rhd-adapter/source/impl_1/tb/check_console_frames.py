#!/usr/bin/env python3
"""check_console_frames.py — line checker for console_frames_tb
(companion-console.md §8.10, the frames build).

console_frames_tb decodes con_tx and writes one row per line:

    k t ew es | s0 s1 s2 | w1 .. w6 | c1 .. c6 | line

k = tick number; t = the line's t; ew / es = what snap / spi must be (ok,
stale, any; es "stale" means "idle"), from the time the wclk / sck shadow
copied (3rd edge after the request);
s0..s2 = the supervisor fields "link_down,down_events,why,lock" latched at
the completion clock - 1, + 0, + 1 (C4, H5, H6);
w1..w6 = the wclk inputs at the 1st..6th wclk edge after that second's
snap_req toggle: "rx,crc,cut,gap,stepping,ds0,d0,ds1,d1,fs0,f0,fs1,f1"
(design / flags latch state before and after that edge, C5);
c1..c6 = the sck inputs at the 1st..6th sck edge after the snap_req_s
toggle: "sent,rep,skip,hw,mm,cfg_valid_s". "-" where the clock did not run.

Every line is parsed with companion_console.parse_line(legacy_ok=False)
(the Tunki parser, layout after T5.7) and checked:
  - t; mode=frames; eye `-`; link, down, why, lock one of s0..s2;
  - snap=ok: ew is not stale, and rx, crc, cut, gap, ph, design, flags are
    one wclk edge's values, the 3rd or 4th after the request (the first ok
    record may come from the 3rd..6th: the shadow's reset synchroniser,
    S4); ph `---/336` while stepping and before the first capture, else
    200/336 (C6, option A 2026-11-29); design `----` / flags
    `--` until seen (D15), the latch state before or after that edge;
  - snap=stale: ew is not ok; those fields are the last good wclk record;
  - spi=ok / idle: the same for sent, rep, skip, hw, mm (mm `------` while
    cfg_valid_s = 0, C6) with the sck records;
  - coverage: snap ok and stale, spi ok and idle (also with snap ok), why
    nonzero and why with several bits, design/flags unset and set, mm
    unset and set, ph `---/336` and set, every counter at 4294967295.

Usage:
  python3 check_console_frames.py console_frames_lines.txt
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "..",
                                                 "software", "tunki")))
from companion_console import COUNTER_MAX, LineError, PH_UNKNOWN, parse_line  # noqa: E402

STORED_PHASE = 200


def unescape(s):
    return s.replace("\\r", "\r").replace("\\n", "\n")


def wfields(c, after):
    """The wclk fields a record from candidate c prints (after: latch state
    after the edge)."""
    rx, crc, cut, gap, st, ds0, d0, ds1, d1, fs0, f0, fs1, f1 = c
    ds, d, fs, f = (ds1, d1, fs1, f1) if after else (ds0, d0, fs0, f0)
    return dict(rx=rx, crc=crc, cut=cut, gap=gap, ph=PH_UNKNOWN if st else STORED_PHASE,
                design=d if ds else "----", flags=f if fs else "--")


def sfields(c):
    sent, rep, skip, hw, mm, cv = c
    return dict(sent=sent, rep=rep, skip=skip, hw=hw, mm=mm if cv else "------")


W_ZERO = dict(rx=0, crc=0, cut=0, gap=0, ph=PH_UNKNOWN, design="----", flags="--")
S_ZERO = dict(sent=0, rep=0, skip=0, hw=0, mm="------")


def main(path):
    fails = n = 0
    last_w, last_s = W_ZERO, S_ZERO
    nok_w = nok_s = 0
    seen = {k: 0 for k in ("snap_ok", "snap_stale", "spi_ok", "spi_idle", "spi_idle_snap_ok",
                           "why", "why_multi", "design_unset", "design_set", "flags_unset",
                           "flags_set", "mm_unset", "mm_set", "ph_unset", "ph_set", "sat")}

    def fail(no, msg):
        nonlocal fails
        fails += 1
        if fails <= 25:
            print(f"FAIL  line {no}: {msg}")

    def pick(no, kind, cands, fields_of, got_f, first):
        """The candidate index whose fields equal got_f, preferring 3/4."""
        allowed = (3, 4) if not first else (3, 4, 5, 6)
        match = [i for i, c in enumerate(cands) if c is not None
                 and any(fields_of(c, a) == got_f for a in (0, 1))]
        if not match:
            fail(no, f"{kind}=ok record is no single edge's values (S2): {got_f}")
            return None
        good = [i for i in match if i + 1 in allowed]
        if not good:
            fail(no, f"{kind} record from edge {match[0] + 1} after the request, not {allowed}")
            return match[0]
        return good[0]

    with open(path) as f:
        rows = [r.rstrip("\n") for r in f if r.strip()]
    for no, raw in enumerate(rows, 1):
        n += 1
        parts = raw.split(" | ")
        head, sup, wc, sc, line = parts[0], parts[1], parts[2], parts[3], " | ".join(parts[4:])
        hk = head.rstrip(" |").split()
        k, t, ew, es = int(hk[0]), int(hk[1]), hk[2], hk[3]
        sup = sup.replace("|", " ").split()
        sups = [None if s == "-" else tuple(map(int, s.split(","))) for s in sup]
        wcs = [None if c == "-" else tuple(map(int, c.split(","))) for c in wc.split()]
        scs = [None if c == "-" else tuple(map(int, c.split(","))) for c in sc.split()]
        try:
            got = parse_line(unescape(line), legacy_ok=False)
        except LineError as e:
            fail(no, f"parse_line rejects it ({e}): {line}")
            continue
        if got["t"] != t:
            fail(no, f"t={got['t']}, want {t}")
        if got["mode"] != "frames" or got["eye"] is not None:
            fail(no, f"mode/eye {got['mode']}/{got['eye']}, want frames/- (D14)")
        sg = (1 if got["link"] == "down" else 0, got["down"], got["why"], got["lock"])
        if None in sg:
            fail(no, f"supervisor field `-` in the frames build: {sg}")
        elif not any(s is not None and s == sg for s in sups):
            fail(no, f"link,down,why,lock = {sg}, not latched at the completion (C4): {sups}")
        if got["why"]:
            seen["why"] += 1
            if bin(got["why"]).count("1") > 1:
                seen["why_multi"] += 1

        # wclk record
        gw = {key: got[key] for key in W_ZERO}
        if got["snap"] == "ok":
            seen["snap_ok"] += 1
            if ew == "stale":
                fail(no, "snap=ok, but the wclk shadow was not copied within 10 ms (U9)")
            i = pick(no, "snap", wcs, wfields, gw, nok_w == 0)
            nok_w += 1
            last_w = gw
        else:
            seen["snap_stale"] += 1
            if ew == "ok":
                fail(no, "snap=stale, but the wclk shadow was copied within 10 ms (U8)")
            if gw != last_w:
                fail(no, f"snap=stale fields are not the last good wclk record (U9): {gw} vs {last_w}")
        # sck record
        gs = {key: got[key] for key in S_ZERO}
        if got["spi"] == "ok":
            seen["spi_ok"] += 1
            if es == "stale":
                fail(no, "spi=ok, but the sck shadow was not copied within 10 ms (C2)")
            pick(no, "spi", scs, lambda c, a: sfields(c), gs, nok_s == 0)
            nok_s += 1
            last_s = gs
        else:
            seen["spi_idle"] += 1
            if got["snap"] == "ok":
                seen["spi_idle_snap_ok"] += 1
            if es == "ok":
                fail(no, "spi=idle, but the sck shadow was copied within 10 ms (C2)")
            if gs != last_s:
                fail(no, f"spi=idle fields are not the last good sck record (C2): {gs} vs {last_s}")

        seen["design_unset" if got["design"] == "----" else "design_set"] += 1
        seen["flags_unset" if got["flags"] == "--" else "flags_set"] += 1
        seen["mm_unset" if got["mm"] == "------" else "mm_set"] += 1
        seen["ph_unset" if got["ph"] == PH_UNKNOWN else "ph_set"] += 1
        if all(got[key] == COUNTER_MAX for key in ("t", "rx", "crc", "cut", "sent", "rep",
                                                   "skip", "gap", "down", "hw")):
            seen["sat"] += 1

    if n == 0:
        print("check_console_frames: FAIL (no lines)")
        return 1
    for key, v in seen.items():
        if v == 0:
            fails += 1
            print(f"FAIL  coverage: no line with {key}")
    print(f"      {n} lines: {seen}")
    if fails:
        print(f"check_console_frames: {fails} FAIL")
        return 1
    print(f"check_console_frames: ALL PASS ({n} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "console_frames_lines.txt"))
