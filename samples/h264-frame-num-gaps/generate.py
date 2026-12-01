#!/usr/bin/env python3
"""Write small H.264 streams whose frame numbers have a gap, or lack one, in each way that
matters to the frame_num check of patch 0006, without an encoder.

Every picture is one I_PCM macroblock, so its samples stand in the stream as they are shown
and the frames a decoder returns follow from the stream alone. A frame picture is 16 by 16
pixels; a field picture is 16 by 16 too, and a pair of them makes a frame of 16 by 32. Main
profile, CAVLC, picture order count type 0, one reference frame, deblocking off. Decoding
order is display order.

`fixtures.json` holds for each stream its size, SHA-256 and bytes, how many frames it gives,
the FNV-1a hash of their luma rows as the smoke test computes it, and each frame_num gap a
strict decoder reports: the picture, counted from 0 in decoding order, the frame_num found
and the frame_num of the last reference picture before it. For a stream of frame pictures it
also holds the frames and the hash a decoder gives that skips every picture but the I and IDR
pictures.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN_PROFILE = 77
LEVEL = 30
POC_LSB_BITS = 8
FNV_START = 14695981039346656037
FNV_PRIME = 1099511628211


class Bits:
    def __init__(self):
        self.bits = []

    def u(self, value, count):
        self.bits += [(value >> shift) & 1 for shift in range(count - 1, -1, -1)]
        return self

    def ue(self, value):
        width = (value + 1).bit_length()
        return self.u(0, width - 1).u(value + 1, width)

    def se(self, value):
        return self.ue(2 * value - 1 if value > 0 else -2 * value)

    def align(self):
        return self.u(0, -len(self.bits) % 8)

    def raw(self, data):
        assert len(self.bits) % 8 == 0
        for byte in data:
            self.u(byte, 8)
        return self

    def rbsp(self):
        self.u(1, 1).align()
        return bytes(int("".join(map(str, self.bits[i:i + 8])), 2)
                     for i in range(0, len(self.bits), 8))


def nal(header, payload):
    """A unit with its start code, with emulation prevention bytes put in."""
    out = bytearray()
    zeros = 0
    for byte in payload:
        if zeros >= 2 and byte <= 3:
            out.append(3)
            zeros = 0
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return b"\0\0\0\1" + bytes([header]) + bytes(out)


def sps(frame_num_bits, gaps_allowed, fields):
    bits = Bits().u(MAIN_PROFILE, 8).u(0, 8).u(LEVEL, 8).ue(0)
    bits.ue(frame_num_bits - 4).ue(0).ue(POC_LSB_BITS - 4).ue(1).u(int(gaps_allowed), 1)
    bits.ue(0).ue(0).u(0 if fields else 1, 1)
    if fields:
        bits.u(0, 1)  # mb_adaptive_frame_field_flag
    bits.u(1, 1).u(0, 1).u(0, 1)  # direct_8x8_inference, no cropping, no VUI
    return nal(0x67, bits.rbsp())


def pps():
    bits = Bits().ue(0).ue(0).u(0, 1).u(0, 1).ue(0).ue(0).ue(0).u(0, 1).u(0, 2)
    bits.se(0).se(0).se(0).u(1, 1).u(0, 1).u(0, 1)
    return nal(0x68, bits.rbsp())


class Picture:
    """One picture: `kind` is "idr", "i" or "p", `reference` whether others depend on it,
    `field` None for a frame or "top" / "bottom"."""

    def __init__(self, kind, frame_num, reference=True, field=None, mmco5=False):
        self.kind, self.frame_num, self.reference = kind, frame_num, reference
        self.field, self.mmco5 = field, mmco5


def slice_unit(picture, frame_num_bits, fields, poc_lsb, luma):
    idr = picture.kind == "idr"
    bits = Bits().ue(0).ue(5 if picture.kind == "p" else 7).ue(0)
    bits.u(picture.frame_num, frame_num_bits)
    if fields:
        bits.u(1, 1).u(int(picture.field == "bottom"), 1)
    if idr:
        bits.ue(0)
    bits.u(poc_lsb % (1 << POC_LSB_BITS), POC_LSB_BITS)
    if picture.kind == "p":
        bits.u(0, 1).u(0, 1)  # no num_ref_idx override, no list modification
    if picture.reference:
        if idr:
            bits.u(0, 1).u(0, 1)
        elif picture.mmco5:
            bits.u(1, 1).ue(5).ue(0)
        else:
            bits.u(0, 1)
    bits.se(0).ue(1)  # slice_qp_delta, deblocking off
    if picture.kind == "p":
        bits.ue(0).ue(30)  # no skipped macroblock, I_PCM
    else:
        bits.ue(25)  # I_PCM
    bits.align().raw(bytes([luma]) * 256 + bytes([128]) * 128)
    header = (0x60 if picture.reference else 0) | (5 if idr else 1)
    return nal(header, bits.rbsp())


def luma_of(index):
    return 20 + (index * 23) % 200


def fnv(hash_value, data):
    for byte in data:
        hash_value = ((hash_value ^ byte) * FNV_PRIME) % (1 << 64)
    return hash_value


def stream(name, pictures, frame_num_bits=4, gaps_allowed=False, fields=False):
    """`pictures` holds Picture objects and, where the stream sends new parameter sets,
    tuples ("sps", frame_num_bits, gaps_allowed)."""
    data = bytearray(sps(frame_num_bits, gaps_allowed, fields) + pps())
    bits, gaps = frame_num_bits, gaps_allowed
    items = []
    lumas = []
    intra_lumas = []
    poc = 0
    count = 0
    expected = []
    previous = None
    for item in pictures:
        if isinstance(item, tuple):
            _, new_bits, new_gaps = item
            data += sps(new_bits, new_gaps, fields) + pps()
            bits, gaps = new_bits, new_gaps
            continue
        picture = item
        if picture.kind == "idr":
            poc = 0
        luma = luma_of(count)
        data += slice_unit(picture, bits, fields, poc, luma)
        if picture.kind != "idr" and previous is not None and not gaps \
                and previous[1] == bits and not previous[2] \
                and picture.frame_num not in (previous[0], (previous[0] + 1) % (1 << bits)):
            expected.append([count, picture.frame_num, previous[0]])
        if picture.reference:
            previous = (0 if picture.mmco5 else picture.frame_num, bits, gaps)
        lumas.append(luma)
        if picture.kind != "p":
            intra_lumas.append(luma)
        count += 1
        poc = 2 if picture.mmco5 else poc + (1 if fields else 2)
    # The frames a decoder returns, in display order: one per frame picture, one per pair of
    # fields with the top field's rows first.
    if fields:
        hash_value = FNV_START
        for top, bottom in zip(lumas[0::2], lumas[1::2]):
            for _ in range(16):
                hash_value = fnv(hash_value, bytes([top]) * 16)
                hash_value = fnv(hash_value, bytes([bottom]) * 16)
        shown = (len(lumas) // 2, hash_value)
        intra_only = None
    else:
        shown = frames_of(lumas)
        intra_only = frames_of(intra_lumas)
    (ROOT / name).write_bytes(bytes(data))
    return name, bytes(data), shown, intra_only, expected


def frames_of(lumas):
    """How many frames of 16 by 16 a decoder returns for these pictures, and the hash."""
    hash_value = FNV_START
    for luma in lumas:
        for _ in range(16):
            hash_value = fnv(hash_value, bytes([luma]) * 16)
    return len(lumas), hash_value


def P(frame_num, reference=True, **options):
    return Picture("p", frame_num, reference, **options)


def main():
    idr = Picture("idr", 0)
    made = [
        # Every picture others depend on.
        stream("whole.h264", [idr, P(1), P(2), P(3), P(4)]),
        stream("lost-reference.h264", [idr, P(1), P(2), P(4), P(5)]),
        # Pictures nothing depends on carry the next number and do not move the count.
        stream("whole-non-reference.h264",
               [idr, P(1), P(2, False), P(2), P(3, False), P(3)]),
        # The reference picture 2 is lost after a picture nothing depends on, which carries 2
        # too: the next picture is one more than the picture before, but two more than the
        # last reference picture.
        stream("lost-reference-after-non-reference.h264",
               [idr, P(1), P(2, False), P(3, False), P(3)]),
        # A lost picture that nothing depends on leaves no gap.
        stream("lost-non-reference.h264", [idr, P(1), P(2), P(3)]),
        # A recording that starts without an IDR picture, with a picture nothing depends on.
        stream("starts-without-idr.h264",
               [Picture("i", 3, False), Picture("i", 4), P(5), P(6)]),
        stream("starts-without-idr-lost.h264",
               [Picture("i", 3, False), Picture("i", 4), P(5), P(7)]),
        # The stream allows gaps.
        stream("gaps-allowed.h264", [idr, P(1), P(3), P(4)], gaps_allowed=True),
        # Memory management control operation 5 makes the next number 1.
        stream("mmco5.h264", [idr, P(1), P(2, mmco5=True), P(1), P(2)]),
        stream("mmco5-lost.h264", [idr, P(1), P(2, mmco5=True), P(2), P(3)]),
        # An IDR picture starts the count again.
        stream("second-idr.h264", [idr, P(1), P(2), P(3), idr, P(1), P(2)]),
        # A decoder that skips the P pictures has no reference picture to count from when the
        # next I picture comes.
        stream("intra-after-p.h264", [idr, P(1), P(2), Picture("i", 3), P(4)]),
        # The numbers wrap around after 15.
        stream("wrap.h264", [idr] + [P(n % 16) for n in range(1, 18)]),
        stream("wrap-lost.h264", [idr] + [P(n % 16) for n in list(range(1, 16)) + [17, 18]]),
        # A new SPS with 5-bit numbers outside an IDR picture: the count starts again.
        stream("new-frame-num-length.h264",
               [idr, P(1), P(2), ("sps", 5, False), P(20), P(21)]),
        stream("new-frame-num-length-lost.h264",
               [idr, P(1), P(2), ("sps", 5, False), P(20), P(22)]),
        # A new SPS that allows gaps, outside an IDR picture: nothing is compared after it.
        stream("gaps-allowed-from-now.h264",
               [idr, P(1), P(2), ("sps", 4, True), P(5), P(9)]),
        # A new SPS that no longer allows gaps, outside an IDR picture: the count starts again.
        stream("gaps-no-longer-allowed.h264",
               [idr, P(1), P(5), ("sps", 4, False), P(9), P(10)], gaps_allowed=True),
        stream("gaps-no-longer-allowed-lost.h264",
               [idr, P(1), P(5), ("sps", 4, False), P(9), P(11)], gaps_allowed=True),
        # Field pictures: the second field of a frame carries the number of the first.
        stream("fields.h264",
               [Picture("idr", 0, field="top"), Picture("i", 0, field="bottom"),
                P(1, field="top"), P(1, field="bottom"),
                P(2, field="top"), P(2, field="bottom")], fields=True),
        stream("fields-lost.h264",
               [Picture("idr", 0, field="top"), Picture("i", 0, field="bottom"),
                P(1, field="top"), P(1, field="bottom"),
                P(3, field="top"), P(3, field="bottom")], fields=True),
    ]
    manifest = {}
    for name, data, (frames, hash_value), intra_only, expected in made:
        manifest[name] = {
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "frames": frames,
            "luma_fnv1a64": f"{hash_value:016x}",
            "gaps": expected,
            "hex": data.hex(),
        }
        if intra_only:
            manifest[name]["intra_only"] = {
                "frames": intra_only[0],
                "luma_fnv1a64": f"{intra_only[1]:016x}",
            }
    (ROOT / "fixtures.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
