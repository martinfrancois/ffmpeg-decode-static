#!/usr/bin/env python3
"""Write small MPEG-1 and MPEG-2 streams with macroblock syntax the standards forbid,
each next to a control that differs in the tested syntax only.

Every stream is 64 pixels wide (4 macroblocks) at 25 frames a second, with one slice for
each macroblock row unless its name says otherwise: 48 lines (3 rows) progressive, and 64
lines (4 rows) interlaced, whose rows count in pairs. Coded order I, P, B. MPEG-2 states a
bit rate of 4 Mbit/s, inside main level, and MPEG-1 a variable one.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIDTH = 4  # macroblocks

# H.262 Table B.1, macroblock_address_increment.
INCREMENT = {1: "1", 2: "011", 3: "010", 4: "0011", 9: "0000110"}
STUFFING = "00000001111"  # ISO/IEC 11172-2 2.4.2.7. MPEG-2 has no such code.
# H.262 Tables B.12 and B.13, dct_dc_size. MPEG-1 has the sizes 0 to 8 only.
DC_LUMA = ["100", "00", "01", "101", "110", "1110", "11110", "111110", "1111110",
           "11111110", "111111110", "111111111"]
DC_CHROMA = ["00", "01", "10", "110", "1110", "11110", "111110", "1111110", "11111110",
             "111111110", "1111111110", "1111111111"]
END_OF_BLOCK = "10"


def packed(bits):
    bits += "0" * (-len(bits) % 8)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


def unit(code, bits):
    body = packed(bits)
    # Such bytes inside a unit would be read as the start of another unit.
    assert b"\0\0\1" not in body and b"\0\0\0" not in body, (code, bits)
    return b"\0\0\1" + bytes([code]) + body


def dc(difference, table):
    size = abs(difference).bit_length()
    if size == 0:
        return table[0]
    value = difference if difference > 0 else difference + (1 << size) - 1
    return table[size] + format(value, f"0{size}b")


class Stream:
    def __init__(self, mpeg2=True, interlaced=False, dc_bits=8):
        self.mpeg2, self.interlaced, self.dc_bits = mpeg2, interlaced, dc_bits
        self.rows = 4 if interlaced else 3
        # The bit rate counts in units of 400 bit/s. All ones is MPEG-1's code for variable.
        bit_rate = format(10000, "018b") if mpeg2 else "1" * 18
        sequence = (format(WIDTH * 16, "012b") + format(self.rows * 16, "012b") + "0001"
                    + "0011" + bit_rate + "1" + format(20, "010b") + "0" + "0" + "0")
        self.data = unit(0xB3, sequence)
        if mpeg2:
            # Main profile at main level, 4:2:0.
            self.data += unit(0xB5, "0001" + "01001000" + ("0" if interlaced else "1") + "01"
                              + "00" + "00" + "0" * 12 + "1" + "0" * 8 + "0" + "00" + "00000")
        # Group header: time code 0 with its marker bit, closed, no broken link.
        self.data += unit(0xB8, "0" + "00000" + "000000" + "1" + "000000" + "000000" + "1" + "0")

    def picture(self, temporal, kind, slices):
        """`slices` is a list of (start code, macroblock bits)."""
        header = format(temporal, "010b") + {"I": "001", "P": "010", "B": "011"}[kind] + "1" * 16
        # MPEG-1 states its vector range here, MPEG-2 the fixed code 7.
        range_code = "111" if self.mpeg2 else "001"
        if kind in "PB":
            header += "0" + range_code
        if kind == "B":
            header += "0" + range_code
        self.data += unit(0, header + "0")
        if self.mpeg2:
            codes = {"I": "1111" * 4, "P": "0001" * 2 + "1111" * 2, "B": "0001" * 4}[kind]
            precision = format(self.dc_bits - 8, "02b")
            if self.interlaced:
                # Top field first; each macroblock chooses field or frame prediction.
                flags = "1" + "0" + "0" + "0" + "0" + "0" + "0" + "0" + "0" + "0"
            else:
                flags = "0" + "1" + "0" + "0" + "0" + "0" + "0" + "1" + "1" + "0"
            self.data += unit(0xB5, "1000" + codes + precision + "11" + flags)
        for code, bits in slices:
            # Quantiser scale code 2, no extra information.
            self.data += unit(code, "00010" + "0" + bits)

    def end(self):
        return self.data + b"\0\0\1\xb7"

    def intra(self, kind, luma, field_dct=False):
        """An intra macroblock whose six blocks hold a DC coefficient only."""
        bits = INCREMENT[1] + {"I": "1", "P": "00011", "B": "00011"}[kind]
        if self.mpeg2 and self.interlaced:
            bits += "1" if field_dct else "0"
        bits += "".join(dc(d, DC_LUMA) + END_OF_BLOCK for d in luma)
        return bits + (dc(0, DC_CHROMA) + END_OF_BLOCK) * 2

    def inter(self, kind, direction="forward", motion="frame", increment=1):
        """A predicted macroblock without coefficients, with zero vectors."""
        if kind == "P":
            bits = INCREMENT[increment] + "001"
        else:
            bits = INCREMENT[increment] + {"both": "10", "backward": "010", "forward": "0010"}[direction]
        if self.mpeg2 and self.interlaced:
            bits += {"frame": "10", "dual": "11"}[motion]
        # Motion codes 0 0. Dual prime adds a zero dmvector after each code.
        vectors = {"frame": "11", "dual": "1010"}[motion]
        return bits + vectors * (2 if direction == "both" else 1)

    def flat(self, kind, levels, field_dct=False):
        """Slices of intra macroblocks. `levels[row][column]` is a luma level, or the levels
        of the top and the bottom field lines with `field_dct`."""
        scale = 1 << (self.dc_bits - 8)
        slices = []
        for row in range(self.rows):
            bits, past = "", 128 * scale
            for column in range(WIDTH):
                if field_dct:
                    top, bottom = (scale * level for level in levels[row][column])
                    bits += self.intra(kind, [top - past, 0, bottom - top, 0], field_dct=True)
                    past = bottom
                else:
                    level = scale * levels[row][column]
                    bits += self.intra(kind, [level - past, 0, 0, 0])
                    past = level
            slices.append((row + 1, bits))
        return slices


FIRST = [[40 + 20 * x + 50 * y for x in range(WIDTH)] for y in range(4)]
SECOND = [[220 - 25 * x - 40 * y for x in range(WIDTH)] for y in range(4)]
FIRST_FIELDS = [[(40 + 20 * x + 50 * y, 90 + 10 * x + 30 * y) for x in range(WIDTH)]
                for y in range(4)]
SECOND_FIELDS = [[(220 - 25 * x - 40 * y, 60 + 35 * x + 20 * y) for x in range(WIDTH)]
                 for y in range(4)]


def dual_prime():
    """frame_motion_type 11 for one macroblock, and the same picture without it."""
    streams = {}
    for direction in ("both", "forward", "backward"):
        for motion in ("dual", "frame"):
            s = Stream(interlaced=True)
            s.picture(0, "I", s.flat("I", FIRST_FIELDS, field_dct=True))
            s.picture(2, "P", s.flat("P", SECOND_FIELDS, field_dct=True))
            s.picture(1, "B", [
                (row + 1, "".join(
                    s.inter("B", direction, motion if (column, row) == (1, 1) else "frame")
                    for column in range(WIDTH)))
                for row in range(s.rows)])
            name = "dual-prime" if motion == "dual" else "frame"
            streams[f"{name}-b-{direction}.m2v"] = s.end()
    for name, motion, b_follows in (("dual-prime-p", "dual", False), ("frame-p", "frame", False),
                                    ("dual-prime-p-before-b", "dual", True)):
        s = Stream(interlaced=True)
        s.picture(0, "I", s.flat("I", FIRST_FIELDS, field_dct=True))
        s.picture(2 if b_follows else 1, "P", [
            (row + 1, "".join(s.inter("P", motion=motion if (column, row) == (1, 1) else "frame")
                              for column in range(WIDTH)))
            for row in range(s.rows)])
        if b_follows:
            s.picture(1, "B", [(row + 1, s.inter("B", "both") * WIDTH) for row in range(s.rows)])
        streams[f"{name}.m2v"] = s.end()
    return streams


def predicted(mpeg2, kind, first_row=None, last_row=None, one_slice=None):
    """An I picture and a P picture, or I, P and a B picture between them. The predicted
    picture is made of macroblocks with zero vectors, but for the rows given."""
    s = Stream(mpeg2=mpeg2)
    plain = s.inter(kind, "forward" if kind == "P" else "both") * WIDTH
    slices = one_slice or [(1, first_row or plain), (2, plain), (3, last_row or plain)]
    s.picture(0, "I", s.flat("I", FIRST))
    if kind == "P":
        s.picture(1, "P", slices)
    else:
        s.picture(2, "P", s.flat("P", SECOND))
        s.picture(1, "B", slices)
    return s.end()


def skips_and_stuffing():
    streams = {}
    for mpeg2, extension in ((True, "m2v"), (False, "m1v")):
        s = Stream(mpeg2=mpeg2)
        for kind in "PB":
            direction = "forward" if kind == "P" else "both"
            block = s.inter(kind, direction)
            k = kind.lower()
            # Two macroblocks skipped inside the last row: allowed.
            streams[f"skip-inside-row-{k}.{extension}"] = predicted(
                mpeg2, kind, last_row=block + s.inter(kind, direction, increment=3))
            # The last slice ends in an address increment that reaches the end of the
            # picture, with no macroblock after it.
            streams[f"skip-to-picture-end-{k}.{extension}"] = predicted(
                mpeg2, kind, last_row=block + INCREMENT[4])
            # The same with an increment longer than the picture has macroblocks left.
            streams[f"skip-past-picture-end-{k}.{extension}"] = predicted(
                mpeg2, kind, last_row=block + INCREMENT[9])
            # Macroblock stuffing before the first and before a later address increment,
            # and the same picture without it.
            streams[f"stuffing-none-{k}.{extension}"] = predicted(mpeg2, kind)
            streams[f"stuffing-first-{k}.{extension}"] = predicted(
                mpeg2, kind, first_row=STUFFING + block * WIDTH)
            streams[f"stuffing-later-{k}.{extension}"] = predicted(
                mpeg2, kind, last_row=block + STUFFING + block * (WIDTH - 1))
        if not mpeg2:
            # MPEG-1 only: one slice for the picture, with a skip over the end of a row.
            block = s.inter("P")
            streams["skip-over-row-end-p.m1v"] = predicted(
                False, "P", one_slice=[(1, block * 3 + s.inter("P", increment=3) + block * 6)])
    return streams


def dc_values():
    streams = {}

    def stream(mpeg2, first, dc_bits=8):
        s = Stream(mpeg2=mpeg2, dc_bits=dc_bits)
        scale = 1 << (dc_bits - 8)
        slices = s.flat("I", FIRST)
        rest = "".join(s.intra("I", [scale * (FIRST[0][x] - FIRST[0][x - 1]), 0, 0, 0])
                       for x in range(1, WIDTH))
        # The fourth block brings the predictor back to the level of the control.
        back = scale * (FIRST[0][0] - 128) - sum(first)
        slices[0] = (1, s.intra("I", list(first) + [back]) + rest)
        s.picture(0, "I", slices)
        s.picture(1, "I", s.flat("I", SECOND))
        return s.end()

    for mpeg2, extension in ((True, "m2v"), (False, "m1v")):
        # The reset value is 128. The DC of the first three blocks is 0, 255 and 128.
        streams[f"dc-edges.{extension}"] = stream(mpeg2, [-128, 255, -127])
        # 128 - 129 = -1. MPEG-2 states the range 0 to 255, MPEG-1 states none.
        streams[f"dc-minus-one.{extension}"] = stream(mpeg2, [-129, 129, 0])
        # 255 - 256 = -1 again, through a differential of 9 bits, which MPEG-1 has no code for.
        streams[f"dc-size-9.{extension}"] = stream(mpeg2, [127, -256, 129])
        # 255 + 1 = 256, which scales to 2048, outside the range of a coefficient.
        streams[f"dc-256.{extension}"] = stream(mpeg2, [127, 1, -128])
    # MPEG-1 only: -127, then -256, which scales to -2048, the lowest coefficient, and -257.
    streams["dc-lowest.m1v"] = stream(False, [-255, -129, 255])
    streams["dc-below-lowest.m1v"] = stream(False, [-255, -130, 255])
    # 10 bits: the reset value is 512. The DC is 0, 1023 and 512, or -1, or 1024.
    streams["dc-edges-10-bit.m2v"] = stream(True, [-512, 1023, -511], dc_bits=10)
    streams["dc-minus-one-10-bit.m2v"] = stream(True, [-513, 513, 0], dc_bits=10)
    streams["dc-1024-10-bit.m2v"] = stream(True, [511, 1, -512], dc_bits=10)
    return streams


def main():
    streams = {**dual_prime(), **skips_and_stuffing(), **dc_values()}
    manifest = {}
    for name in sorted(streams):
        (ROOT / name).write_bytes(streams[name])
        manifest[name] = {"bytes": len(streams[name]),
                          "sha256": hashlib.sha256(streams[name]).hexdigest(),
                          "hex": streams[name].hex()}
    (ROOT / "fixtures.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
