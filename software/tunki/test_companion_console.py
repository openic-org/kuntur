#!/usr/bin/env python3
"""Checks for companion_console.py against companion-console.md §3, D6, D7,
§8.10 (T5.7: cut, why, spi, flags --), and the layout before T5.7."""

import io
import os
import tempfile

from companion_console import (COUNTER_MAX, LineError, Logger, SWEEPING, checksum,
                               describe_changes, format_line, parse_line, process)


def must_fail(line, why):
    try:
        parse_line(line)
    except LineError:
        return
    raise AssertionError(f"accepted: {why}: {line!r}")


def fix(line):
    """Recompute the checksum of an edited line (keeps the edit, fixes *XX)."""
    body = line[:line.rfind(" *") + 1]
    return f"{body}*{checksum(body):02X}\r\n"


# The §3 example (frames build, T5.7 layout) with its checksum, *26 in the spec.
EX = ("CMP t=1234 link=up lock=1 ph=200/336 eye=- mode=frames rx=37045123 crc=0 "
      "cut=0 sent=12 rep=3 skip=2 gap=0 down=1 why=0 hw=7 mm=000000 design=2101 "
      "flags=05 snap=ok spi=ok ")
assert f"{checksum(EX):02X}" == "26"
EX = f"{EX}*26\r\n"
f = parse_line(EX, legacy_ok=False)
assert f["t"] == 1234 and f["link"] == "up" and f["lock"] == 1
assert f["ph"] == 200 and f["eye"] is None and f["mode"] == "frames"
assert f["rx"] == 37045123 and f["cut"] == 0 and f["why"] == 0 and f["spi"] == "ok"
assert f["mm"] == 0 and f["design"] == 0x2101 and f["flags"] == 5
assert format_line(f) == EX
print("pass  §3 example parses and re-formats byte for byte")

# The layout before T5.7 (18 fields) still parses, cut/why/spi as `-`;
# with legacy_ok=False it is refused; re-formatting gives the new layout.
OLD = ("CMP t=1234 link=up lock=1 ph=218/336 eye=218/156 mode=frames rx=37045123 "
       "crc=0 sent=12 rep=3 skip=2 gap=0 down=1 hw=7 mm=000000 design=2101 "
       "flags=05 snap=ok ")
OLD = f"{OLD}*{checksum(OLD):02X}\r\n"
o = parse_line(OLD)
assert o["cut"] is None and o["why"] is None and o["spi"] is None and o["rx"] == 37045123
try:
    parse_line(OLD, legacy_ok=False)
    raise AssertionError("old layout accepted with legacy_ok=False")
except LineError:
    pass
assert parse_line(format_line(o), legacy_ok=False) == o
print("pass  layout before T5.7: parsed, missing fields `-`; refused when strict")

# Checksum: XOR from C through the space before *.
assert checksum("CMP ") == ord("C") ^ ord("M") ^ ord("P") ^ ord(" ")
must_fail(EX.replace("rx=37045123", "rx=37045124"), "checksum not updated")
must_fail(EX[:-4] + "zz\r\n", "non-hex checksum")
rest = EX[EX.index("link="):EX.rfind(" *") + 1]
lo = next(l for l in (f"CMP t={n} {rest}" for n in range(1, 300))
          if not f"{checksum(l):02X}".isdigit())   # a line whose checksum has a letter
must_fail(f"{lo}*{checksum(lo):02x}\r\n", "lowercase checksum")
assert parse_line(f"{lo}*{checksum(lo):02X}\r\n")
print("pass  checksum: one changed digit is caught")

# D7: \r\n only.
must_fail(EX[:-2] + "\n", "LF only")
must_fail(EX[:-2] + "\r", "CR only")
assert parse_line(EX[:-2]) == f      # already stripped by a reader: accepted
print("pass  D7: \\r\\n line ending")

# D6: the bench build (pattern), fields not built print `-` (§8.10).
today = dict(t=0, link=None, lock=0, ph=0, eye=SWEEPING, mode="pattern", rx=0, crc=0,
             cut=None, sent=None, rep=None, skip=None, gap=None, down=None, why=None,
             hw=None, mm=None, design=None, flags=None, snap="stale", spi=None)
line = format_line(today)
assert "link=- " in line and "eye=---/--- " in line and "flags=- " in line
assert "cut=- " in line and "why=- " in line and "spi=- " in line
assert parse_line(line, legacy_ok=False) == today
print("pass  D6: `-` fields round-trip as None:", line.rstrip())

# Built-but-unset values (§3): mm ------, design ----, flags --, eye 0/0.
g = dict(f, mm="------", design="----", flags="--", eye=(0, 0))
h = parse_line(format_line(g))
assert h["mm"] == "------" and h["design"] == "----" and h["flags"] == "--"
assert h["eye"] == (0, 0)
print("pass  ------ / ---- / -- / 0/0 kept distinct from `-`")

# T5.7 fields: why one hex digit, spi ok|idle, cut a counter.
assert parse_line(fix(EX.replace("why=0", "why=B")))["why"] == 0xB
must_fail(fix(EX.replace("why=0", "why=10")), "why two digits")
must_fail(fix(EX.replace("why=0", "why=G")), "why not hex")
must_fail(fix(EX.replace("spi=ok", "spi=stale")), "spi value")
assert parse_line(fix(EX.replace("spi=ok", "spi=idle")))["spi"] == "idle"
must_fail(fix(EX.replace("cut=0", "cut=01")), "cut leading zero")
must_fail(fix(EX.replace("flags=05", "flags=---")), "flags width")
must_fail(fix(EX.replace("design=2101", "design=2a01")), "lowercase hex (C6)")
must_fail(fix(EX.replace("why=0", "why=b")), "lowercase why")
from companion_console import PH_UNKNOWN  # noqa: E402
u = parse_line(fix(EX.replace("ph=200/336", "ph=---/336")))
assert u["ph"] == PH_UNKNOWN and format_line(u) == fix(EX.replace("ph=200/336", "ph=---/336"))
must_fail(fix(EX.replace("ph=200/336", "ph=-/336")), "ph -/336")
must_fail(fix(EX.replace("ph=200/336", "ph=---/280")), "ph ---/old steps")
must_fail(fix(EX.replace(" cut=0", "")), "17 + 3 fields")
# every field at its widest (268 bytes; no build prints this mix: the
# frames build's longest is 261, §8.10 C7)
big = dict(f, t=COUNTER_MAX, link="down", ph=335, mode="pattern", eye=SWEEPING,
           why=0xF, mm=0x3FFFFF, design=0xFFFF, flags=0xFF, snap="stale", spi="idle",
           **{k: COUNTER_MAX for k in ("rx", "crc", "cut", "sent", "rep", "skip",
                                       "gap", "down", "hw")})
assert len(format_line(big)) == 268, len(format_line(big))
assert parse_line(format_line(big)) == big
print("pass  T5.7 fields: why, spi, cut, flags --; longest line 268 bytes")

# Format errors.
must_fail(fix(EX.replace("link=up lock=1", "lock=1 link=up")), "field order")
must_fail(fix(EX.replace(" hw=7", "")), "missing field")
must_fail(fix(EX.replace("crc=0", "crc=00")), "leading zero")
must_fail(fix(EX.replace("rx=37045123", f"rx={COUNTER_MAX + 1}")), "above 32 bits")
must_fail(fix(EX.replace("ph=200/336", "ph=336/336")), "phase out of range")
must_fail(fix(EX.replace("ph=200/336", "ph=200/280")), "old step count")
must_fail(fix(EX.replace("mm=000000", "mm=00000")), "mm width")
must_fail(fix(EX.replace("snap=ok", "snap=OK")), "snap value")
must_fail(fix(EX.replace("rep=3 ", "rep=3  ")), "double space")
must_fail(fix(EX.replace("CMP ", "CMQ ")), "prefix")
assert parse_line(fix(EX.replace("rx=37045123", f"rx={COUNTER_MAX}")))["rx"] == COUNTER_MAX
print("pass  order, count, leading zeros, 32 bits, ranges, widths, spacing")

# Changes worth printing.
a = parse_line(EX)
b = dict(a, t=1235, crc=2, rx=a["rx"] + 25000)
assert describe_changes(a, b) == ["crc +2 (now 2)"]
assert describe_changes(a, dict(a, t=1235)) == ["rx not moving"]
assert describe_changes(a, dict(b, t=3)) == ["adapter restarted (t 1234 -> 3)"]
m = describe_changes(a, dict(b, crc=0, t=1236, eye=(50, 60)))
assert m[0] == "1 line(s) missing" and "BELOW G5" in m[1], m
assert "ok)" in describe_changes(a, dict(b, crc=0, eye=(50, 84)))[0]
# a stale snapshot repeats old counters: no "rx not moving" from it
assert describe_changes(a, dict(a, t=1235, snap="stale")) == ["snap ok -> stale"]
# T5.7: why names the detectors; down counts; cut; SCLK counters only with spi=ok
c = dict(b, crc=0, t=1235, why=0b0110, down=2, link="down")
m = describe_changes(a, c)
assert m[0] == "link up -> down" and "frame_rx not locked" in m[1] and "pll_lock low" in m[1], m
assert "down +1 (now 2)" in m, m
assert describe_changes(a, dict(b, crc=0, cut=3)) == ["cut +3 (now 3)"]
assert describe_changes(a, dict(b, crc=0, sent=20)) == ["sent +8 (now 20)"]
assert describe_changes(a, dict(b, crc=0, sent=20, spi="idle")) == ["spi ok -> idle"]
assert describe_changes(a, dict(b, crc=0, mm=0x10)) == ["mm 000000 -> 000010"]
assert describe_changes(a, dict(a, t=1235, link="down", why=1)) == [
    "link up -> down", "link down this second (heartbeat)"]
print("pass  changes: crc, rx stall, restart, missing lines, G5 eye, stale, why, down, cut, spi")

# process + CSV: one bad line counted, never logged.
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "c.csv")
    lg = Logger(path)
    out = io.StringIO()
    lines = [EX, EX.replace("rx=3", "rx=4"), format_line(dict(a, t=1235, rx=a["rx"] + 1))]
    good, bad = process(lines, lg, out=out, clock=lambda: 1.0e9)
    lg.close()
    rows = open(path).read().splitlines()
    assert (good, bad) == (2, 1) and len(rows) == 3, (good, bad, rows)
    assert rows[0].startswith("host_time,t,link,") and ",cut," in rows[0] and ",spi" in rows[0]
    assert ",200,-,frames," in rows[1], rows[1]
    assert "bad line" in out.getvalue()
print("pass  process: bad lines counted, not logged; CSV has every field")


# _serial_lines: a silent port, bytes without a line end, recovery.
from companion_console import _serial_lines  # noqa: E402


class FakePort:
    """read() returns the next scripted chunk; each read takes 0.5 s."""
    port = "/dev/fake"

    def __init__(self, chunks, clk):
        self.chunks, self.clk = list(chunks), clk

    def read(self, n):
        self.clk[0] += 0.5
        return self.chunks.pop(0) if self.chunks else b""


def run_port(chunks, seconds):
    clk = [1000.0]
    out = io.StringIO()
    port = FakePort(chunks, clk)
    lines = list(_serial_lines(port, deadline=1000.0 + seconds, out=out,
                               clock=lambda: clk[0]))
    return lines, out.getvalue().splitlines()


# nothing at all for 12 s: reported at 5 s and 10 s, not more often
lines, msgs = run_port([], 12)
assert lines == [] and len(msgs) == 2, msgs
assert all("no bytes for" in m and "/dev/fake" in m for m in msgs)
assert "for 5 s" in msgs[0] and "for 10 s" in msgs[1]

# a good line every second: no message
good = format_line(parse_line(EX)).encode()
lines, msgs = run_port([good, b""] * 10, 10)
assert len(lines) == 10 and msgs == [], msgs

# garbage every second without \n (wrong baud): "no line end", not "no bytes"
lines, msgs = run_port([b"\x80\xfe\x1c", b""] * 12, 12)
assert lines == [] and msgs and all("bytes but no line end" in m for m in msgs), msgs

# silent 6 s, then lines: one "no bytes", one "bytes again", then the line
lines, msgs = run_port([b""] * 12 + [good], 7)
assert len(lines) == 1 and len(msgs) == 2, msgs
assert "no bytes" in msgs[0] and "bytes again after 6 s" in msgs[1]
print("pass  serial reader: silent port, no line end, recovery reported")

print("ALL COMPANION-CONSOLE CHECKS PASSED")
