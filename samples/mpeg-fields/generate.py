#!/usr/bin/env python3
"""Generate MPEG-2 streams coded as field pictures, damaged copies and their expected frames.

Every macroblock is flat. An intra macroblock codes one DC value for luma and one for each
chroma plane. A predicted macroblock has no coefficients and zero vectors, so it copies the
macroblock at its own place of a reference field, or averages two. A 16x8 prediction does that
for the upper and the lower half of the macroblock on their own. The expected frames are
therefore computed here from the syntax alone, without a decoder.
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIDTH = HEIGHT = 96
COLUMNS = WIDTH // 16
FIELD_ROWS = HEIGHT // 32
# The value a prediction from a picture before the stream has in FFmpeg: its made-up grey.
GREY = 128

# dct_dc_size_luminance and dct_dc_size_chrominance, ISO/IEC 13818-2 tables B.12 and B.13.
LUMA_SIZE = ["100", "00", "01", "101", "110", "1110", "11110", "111110", "1111110"]
CHROMA_SIZE = ["00", "01", "10", "110", "1110", "11110", "111110", "1111110", "11111110"]
# macroblock_address_increment 1 to 6, table B.1: no row here is longer.
INCREMENT = ["1", "011", "010", "0011", "0010", "00011"]
# The macroblock_stuffing code of MPEG-1, which MPEG-2 has not (6.3.17 and D.9.2).
STUFFING = "00000001111"
# macroblock_type without coefficients in a B picture, table B.4, by (forward, backward).
B_TYPE = {(True, True): "10", (False, True): "010", (True, False): "0010"}


def packed(bits):
    bits += "0" * (-len(bits) % 8)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


def unit(code, bits=""):
    return b"\0\0\1" + bytes([code]) + packed(bits)


def sequence_header():
    # 4:3, 25 frames per second, 4 Mbit/s in units of 400 bit/s, default matrices.
    return unit(0xB3, f"{WIDTH:012b}{HEIGHT:012b}" + "0010" + "0011" + f"{10_000:018b}" + "1"
                + f"{112:010b}" + "000")


def sequence_extension(chroma_422):
    # 4:2:2 profile at main level, or main profile at main level.
    profile_and_level = "10000101" if chroma_422 else "01001000"
    return unit(0xB5, "0001" + profile_and_level + "0" + ("10" if chroma_422 else "01")
                + "0000" + "0" * 12 + "1" + "0" * 8 + "0" + "00" + "00000")


def group_header(pictures, closed):
    return unit(0xB8, "0" + "00000" + "000000" + "1" + f"{pictures // 25:06b}"
                + f"{pictures % 25:06b}" + ("1" if closed else "0") + "0")


def picture_header(reference, kind):
    bits = f"{reference:010b}" + {"I": "001", "P": "010", "B": "011"}[kind] + "1" * 16
    if kind in "PB":
        bits += "0111"
    if kind == "B":
        bits += "0111"
    return unit(0x00, bits + "0")


def picture_coding_extension(kind, structure, top_field_first):
    """`structure` is 1 for a top field, 2 for a bottom field and 3 for a frame."""
    forward = "0001" if kind in "PB" else "1111"
    backward = "0001" if kind == "B" else "1111"
    frame = structure == 3
    return unit(0xB5, "1000" + forward * 2 + backward * 2 + "00" + f"{structure:02b}"
                + ("1" if frame and top_field_first else "0")  # top_field_first
                + ("1" if frame else "0")                      # frame_pred_frame_dct
                + "0" * 8)


class Slice:
    """The macroblocks of one slice, with the DC predictors a decoder keeps."""

    def __init__(self, row, kind, field, chroma_422):
        self.row = row
        self.kind = kind
        self.field = field
        self.chroma_422 = chroma_422
        self.bits = "00010" + "0"  # Quantiser scale code 2, no extra information.
        self.ends = []             # The length of `bits` after each coded macroblock.
        self.pending = 1           # The address increment of the next coded macroblock.
        self.dc = [128, 128, 128]

    def skip(self):
        self.pending += 1
        self.dc = [128, 128, 128]

    def start_macroblock(self):
        self.bits += INCREMENT[self.pending - 1]
        self.pending = 1

    def block(self, plane, value):
        difference = value - self.dc[plane]
        self.dc[plane] = value
        size = abs(difference).bit_length()
        self.bits += (LUMA_SIZE if plane == 0 else CHROMA_SIZE)[size]
        if size:
            code = difference if difference > 0 else difference + (1 << size) - 1
            self.bits += f"{code:0{size}b}"
        self.bits += "10"  # End of block, table B.14.

    def intra(self, values, first_luma=None):
        """An intra macroblock. `first_luma` gives its first luma block another DC value."""
        self.start_macroblock()
        self.bits += "1" if self.kind == "I" else "00011"
        self.block(0, values[0] if first_luma is None else first_luma)
        for _ in range(3):
            self.block(0, values[0])
        for _ in range(2 if self.chroma_422 else 1):
            self.block(1, values[1])
            self.block(2, values[2])
        self.ends.append(len(self.bits))

    def predicted(self, forward=None, backward=None):
        """A macroblock without coefficients. `forward` and `backward` name the parity of the
        reference field, 0 for top and 1 for bottom, or are None for no prediction from there."""
        self.start_macroblock()
        if self.kind == "P":
            self.bits += "001"
        else:
            self.bits += B_TYPE[(forward is not None, backward is not None)]
        if self.field:
            self.bits += "01"  # field_motion_type: field-based prediction.
        for select in (forward, backward):
            if select is not None:
                if self.field:
                    self.bits += str(select)  # motion_vertical_field_select
                self.bits += "11"             # Both motion codes 0.
        self.dc = [128, 128, 128]
        self.ends.append(len(self.bits))

    def predicted_16x8(self, upper, lower):
        """A macroblock of a P field without coefficients whose halves each name the parity of
        their reference field."""
        self.start_macroblock()
        self.bits += "001" + "10"  # field_motion_type: 16x8 motion compensation.
        for select in (upper, lower):
            self.bits += str(select) + "11"
        self.dc = [128, 128, 128]
        self.ends.append(len(self.bits))

    def predicted_dual_prime(self, parity):
        """A macroblock of a P field of that parity without coefficients that averages both
        reference fields."""
        self.start_macroblock()
        self.bits += "001" + "11"  # field_motion_type: dual prime.
        self.bits += "1" + "0"     # Horizontal motion code 0 and dmvector 0.
        # The vector into the field of the other parity gets half a line added for a bottom
        # field and taken away for a top field (ISO/IEC 13818-2, 7.6.3.6). The vertical
        # dmvector, +1 or -1 in table B.11, undoes it, so both vectors are zero.
        self.bits += "1" + ("10" if parity == 0 else "11")
        self.dc = [128, 128, 128]
        self.ends.append(len(self.bits))

    def whole(self):
        return unit(self.row + 1, self.bits)

    def cut_after(self, macroblocks):
        """The slice with only its first coded macroblocks."""
        return unit(self.row + 1, self.bits[:self.ends[macroblocks - 1]])

    def from_macroblock(self, first, column):
        """A slice of the same row that starts at the coded macroblock `first`, which stands in
        `column`. Only the macroblocks it covers matter: no stream with it is decoded whole."""
        rest = self.bits[self.ends[first - 1] + 1:]  # Without that macroblock's increment "1".
        return unit(self.row + 1, "00010" + "0" + INCREMENT[column] + rest)


def content(frame, parity, row, column):
    """The values an intra macroblock codes: other ones for each frame, field and place."""
    return [28 + (frame * 37 + parity * 101 + row * 23 + column * 11 + plane * 59) % 200
            for plane in range(3)]


def flat(values):
    """A decoded macroblock: the values of its upper and of its lower half."""
    return (values, values)


def average(one, two):
    return tuple([(a + b + 1) >> 1 for a, b in zip(upper, lower)]
                 for upper, lower in zip(one, two))


def empty_field(fill=None):
    return [[fill] * COLUMNS for _ in range(FIELD_ROWS)]


class Stream:
    """One stream. `kinds` is a run of I, P and B in the order the frames are shown and ends in
    a P or an I. `structures` says for each frame whether it is coded as two fields (f) or as
    one frame picture (F), and repeats."""

    def __init__(self, kinds="IBBPIBBPI", structures="f", bottom_first=False, chroma_422=False,
                 second_field_of_i="P", skips=False, closed=True, motion="field",
                 own_parity=None, own_parity_skipped=False):
        self.kinds = kinds
        self.structures = structures
        self.first_parity = 1 if bottom_first else 0
        self.chroma_422 = chroma_422
        self.second_field_of_i = second_field_of_i
        self.skips = skips
        self.closed = closed
        # What some macroblocks of a P field use in place of field prediction: "16x8" or
        # "dual-prime".
        self.motion = motion
        # (frame, row, column) of one macroblock in the P field of an I frame that predicts
        # from the field of its own parity, which belongs to the reference frame before.
        self.own_parity = own_parity
        self.own_parity_skipped = own_parity_skipped
        self.decoded = {}
        self.pictures = self.code()

    def coded_order(self):
        """The frames in coded order, and for each I frame the first frame its group shows:
        the B frames coded after it are shown before it."""
        order, held, first_shown = [], [], {}
        for frame, kind in enumerate(self.kinds):
            if kind == "B":
                held.append(frame)
            else:
                order.append(frame)
                if kind == "I":
                    first_shown[frame] = frame - len(held)
                order.extend(held)
                held = []
        return order, first_shown

    def code(self):
        order, first_shown = self.coded_order()
        pictures = []
        past = future = None  # The reference frames before and after a B frame.
        group = 0
        for frame in order:
            kind = self.kinds[frame]
            before = b""
            if kind == "I":
                group = first_shown[frame]
                before = (sequence_header() + sequence_extension(self.chroma_422)
                          + group_header(group, self.closed))
            if kind != "B":
                past, future = future, frame
            fields = [empty_field(), empty_field()]
            parts = []
            if self.structures[frame % len(self.structures)] == "f":
                for position, parity in enumerate((self.first_parity, 1 - self.first_parity)):
                    field_kind = kind
                    if kind == "I" and position == 1:
                        field_kind = self.second_field_of_i
                    headers = (picture_header(frame - group, field_kind)
                               + picture_coding_extension(field_kind, 1 + parity, False))
                    slices = self.field_slices(frame, kind, field_kind, parity, position,
                                               fields, past, future)
                    parts.append({"headers": headers, "slices": slices})
            else:
                headers = (picture_header(frame - group, kind)
                           + picture_coding_extension(kind, 3, self.first_parity == 0))
                parts.append({"headers": headers,
                              "slices": self.frame_slices(frame, kind, fields, past, future)})
            self.decoded[frame] = fields
            pictures.append({"before": before, "parts": parts})
        return pictures

    def reference(self, frame, parity, row, column):
        """What a prediction from that field of a frame reads. A frame the stream does not hold
        reads as grey."""
        if frame is None:
            return flat([GREY] * 3)
        return self.decoded[frame][parity][row][column]

    def field_slices(self, frame, frame_kind, kind, parity, position, fields, past, future):
        slices = []
        for row in range(FIELD_ROWS):
            piece = Slice(row, kind, True, self.chroma_422)
            # How the macroblock before was predicted, for a skipped macroblock of a B field.
            before = None
            for column in range(COLUMNS):
                choice = (frame * 7 + parity * 3 + row * 5 + column) % 4
                if kind == "I" or choice == 0:
                    value = flat(content(frame, parity, row, column))
                    piece.intra(value[0])
                    before = None
                elif kind == "P":
                    value = self.p_field_macroblock(piece, frame, frame_kind, parity, position,
                                                    fields, past, row, column, choice)
                else:
                    if self.skips and before and 0 < column < COLUMNS - 1 and choice == 3:
                        # A skipped macroblock of a B field is predicted as the one before it,
                        # from the fields of its own parity.
                        forward = parity if before[0] is not None else None
                        backward = parity if before[1] is not None else None
                        piece.skip()
                    else:
                        forward = (parity + column) % 2 if choice in (1, 3) else None
                        backward = (parity + column + 1) % 2 if choice in (2, 3) else None
                        piece.predicted(forward=forward, backward=backward)
                    before = (forward, backward)
                    sides = [self.reference(side, select, row, column)
                             for side, select in ((past, forward), (future, backward))
                             if select is not None]
                    value = sides[0] if len(sides) == 1 else average(*sides)
                fields[parity][row][column] = value
            slices.append(piece)
        return slices

    def p_field_macroblock(self, piece, frame, frame_kind, parity, position, fields, past,
                           row, column, choice):
        """Codes one predicted macroblock of a P field and returns what it decodes to."""
        own, other = parity, 1 - parity

        def read(select):
            # A P field predicts from the two fields decoded last. For the second field of a
            # frame these are the first field of its own frame, which has the other parity,
            # and the field of its own parity of the frame before.
            if position == 1 and select != parity:
                return fields[select][row][column]
            return self.reference(past, select, row, column)

        # The parities the upper and the lower half read. Field prediction reads the second
        # for the whole macroblock.
        asked = self.own_parity == (frame, row, column)
        if frame_kind == "I":
            # An I frame predicts from itself alone, but where a test asks.
            upper, lower = (other, own) if asked else (other, other)
        else:
            upper, lower = {1: (own, own), 2: (other, other), 3: (own, other)}[choice]
        if self.motion == "16x8" and (asked or choice == 3):
            piece.predicted_16x8(upper, lower)
            return (read(upper)[0], read(lower)[1])
        if self.motion == "dual-prime" and (asked or (frame_kind == "P" and choice == 3)):
            piece.predicted_dual_prime(parity)
            return average(read(own), read(other))
        skipped = self.skips if frame_kind == "P" else self.own_parity_skipped
        # The first and the last macroblock of a slice cannot be skipped.
        if skipped and lower == own and 0 < column < COLUMNS - 1:
            piece.skip()
        else:
            piece.predicted(forward=lower)
        return read(lower)

    def frame_slices(self, frame, kind, fields, past, future):
        """A frame picture with frame prediction. A macroblock row of it holds 8 lines of each
        field, so both rows over one field macroblock row get the same choice."""
        slices = []
        for frame_row in range(2 * FIELD_ROWS):
            row = frame_row // 2
            piece = Slice(frame_row, kind, False, self.chroma_422)
            for column in range(COLUMNS):
                choice = (frame * 7 + row * 5 + column) % 4
                if kind == "I" or choice == 0:
                    values = content(frame, 0, row, column)
                    piece.intra(values)
                    fields[0][row][column] = fields[1][row][column] = flat(values)
                    continue
                forward = kind == "P" or choice in (1, 3)
                backward = kind == "B" and choice in (2, 3)
                piece.predicted(forward=0 if forward else None,
                                backward=0 if backward else None)
                # Each field of the macroblock predicts from the same field of those frames.
                sides = [side for side, used in ((past, forward), (future, backward)) if used]
                for parity in range(2):
                    read = [self.reference(side, parity, row, column) for side in sides]
                    fields[parity][row][column] = read[0] if len(read) == 1 else average(*read)
            slices.append(piece)
        return slices

    def data(self):
        out = b""
        for picture in self.pictures:
            out += picture["before"]
            for part in picture["parts"]:
                out += part["headers"]
                for piece in part["slices"]:
                    out += piece if isinstance(piece, bytes) else piece.whole()
        return out + b"\0\0\1\xb7"

    def frames(self):
        """The frames in the order shown, each as its luma, Cb and Cr planes."""
        chroma_height = HEIGHT if self.chroma_422 else HEIGHT // 2
        frames = []
        for frame in range(len(self.kinds)):
            fields = self.decoded[frame]
            planes = bytearray()
            for plane, height, width in ((0, HEIGHT, WIDTH), (1, chroma_height, WIDTH // 2),
                                         (2, chroma_height, WIDTH // 2)):
                # The lines of one field that a macroblock and its half cover in this plane.
                lines = height // 2 // FIELD_ROWS
                for line in range(height):
                    row = fields[line % 2][line // 2 // lines]
                    half = line // 2 % lines // (lines // 2)
                    planes += bytes(row[x * COLUMNS // width][half][plane]
                                    for x in range(width))
            frames.append(bytes(planes))
        return frames


def damage(stream, name, picture, field, row):
    """Damages one picture of the stream: `picture` counts in coded order and `field` is 0 for
    the field picture coded first and 1 for the second."""
    slices = stream.pictures[picture]["parts"][field]["slices"]
    piece = slices[row]
    other = (row + 1) % len(slices)
    # The base streams skip no macroblock, so the coded macroblock 2 of a slice stands in
    # column 2, and a second slice from there on decodes the last COLUMNS - 2 again.
    again = piece.from_macroblock(2, 2)
    if name == "no-slices":
        del slices[:]
    elif name == "slice-missing":
        del slices[row]
    elif name == "slice-cut":
        slices[row] = piece.cut_after(2)
    elif name == "slice-twice":
        slices.insert(row, piece)
    elif name == "twice-for-missing":
        # As many macroblocks as a whole field has, with one row never decoded.
        del slices[other]
        slices.insert(slices.index(piece), piece)
    elif name == "overlap":
        slices.insert(row + 1, again)
    elif name == "overlap-for-cut":
        # As many macroblocks as a whole field has: another slice stops that many early.
        slices[other] = slices[other].cut_after(2)
        slices.insert(slices.index(piece) + 1, again)
    elif name == "stuffing":
        # Before the first address increment, after the quantiser scale code and its flag.
        slices[row] = unit(piece.row + 1, piece.bits[:6] + STUFFING + piece.bits[6:])
    elif name == "ends-in-skip":
        # An address increment of 5 after two macroblocks, and no macroblock after it: the
        # last four of the row are skipped.
        slices[row] = unit(piece.row + 1, piece.bits[:piece.ends[1]] + INCREMENT[4])
    elif name == "dc-below-zero":
        # The first macroblock of an I field again, with -1 in its first luma block. The
        # other blocks bring the predictors back, so the rest of the slice stays as it is.
        frame = stream.coded_order()[0][picture]
        parity = (stream.first_parity, 1 - stream.first_parity)[field]
        first = Slice(piece.row, piece.kind, True, stream.chroma_422)
        first.intra(content(frame, parity, row, 0), first_luma=-1)
        slices[row] = unit(piece.row + 1, first.bits + piece.bits[piece.ends[0]:])
    else:
        raise ValueError(name)


def fnv1a64(frames):
    value = 14_695_981_039_346_656_037
    for frame in frames:
        for byte in frame:
            value = ((value ^ byte) * 1_099_511_628_211) & 0xFFFF_FFFF_FFFF_FFFF
    return f"{value:016x}"


WHOLE = {
    "top-first": {},
    "bottom-first": {"bottom_first": True},
    "top-first-422": {"chroma_422": True},
    "bottom-first-422": {"bottom_first": True, "chroma_422": True},
    "first-frame-two-i-fields": {"second_field_of_i": "I"},
    "p-fields": {"kinds": "IPPPIPPPIP"},
    "skipped": {"kinds": "IBBPBBPIBBP", "skips": True},
    "open-group": {"kinds": "IBBPBBIBBPBBI", "closed": False},
    "fields-and-frames": {"structures": "fFfffF"},
    "frame-pictures": {"structures": "F"},
    "16x8": {"motion": "16x8"},
    "dual-prime": {"kinds": "IPPPIPPPIP", "motion": "dual-prime"},
}

# The P field of the I frame that starts the second group predicts one macroblock from the
# field of its own parity, which the frame before holds. ISO/IEC 13818-2 7.6.3.5 forbids
# that: such a field predicts from its I field only. A decoder that does not check it reads
# the frame before.
P_FIELD_OF_I_FRAME = {
    "later-group-own-parity": {"own_parity": (4, 1, 2)},
    "later-group-own-parity-skipped": {"own_parity": (4, 1, 2), "own_parity_skipped": True},
    # The picture coded before that I frame is a frame picture.
    "later-group-own-parity-after-frame-picture": {"own_parity": (4, 1, 2),
                                                   "structures": "ffFff"},
    "later-group-16x8-own-parity": {"own_parity": (4, 1, 2), "motion": "16x8"},
    "later-group-dual-prime": {"kinds": "IPPPIPPPIP", "own_parity": (4, 1, 2),
                               "motion": "dual-prime"},
}

# Name, base stream, kind of damage, picture in coded order, field picture, slice. The base
# streams code frame 0 as an I and a P field, frame 3 as P fields and frame 1 as B fields.
# Coded picture 8 is the last one, so the sequence end code follows its second field.
DAMAGED = [
    ("slice-missing-first-field", "top-first", "slice-missing", 1, 0, 2),
    ("slice-missing-second-field", "top-first", "slice-missing", 2, 1, 1),
    ("slice-missing-last-field", "top-first", "slice-missing", 8, 1, 2),
    ("no-slices-first-field", "top-first", "no-slices", 1, 0, 0),
    ("no-slices-last-field", "top-first", "no-slices", 8, 1, 0),
    ("slice-cut-first-field", "top-first", "slice-cut", 0, 0, 0),
    ("slice-cut-second-field", "bottom-first", "slice-cut", 1, 1, 1),
    ("slice-twice-first-field", "top-first", "slice-twice", 2, 0, 1),
    ("slice-twice-second-field", "top-first", "slice-twice", 0, 1, 2),
    ("twice-for-missing-first-field", "top-first", "twice-for-missing", 1, 0, 0),
    ("twice-for-missing-second-field", "bottom-first", "twice-for-missing", 2, 1, 0),
    ("overlap-first-field", "top-first", "overlap", 0, 0, 1),
    ("overlap-second-field", "top-first", "overlap", 1, 1, 0),
    ("overlap-for-cut-first-field", "top-first", "overlap-for-cut", 2, 0, 2),
    ("overlap-for-cut-second-field", "top-first-422", "overlap-for-cut", 0, 1, 1),
    ("frame-picture-slice-missing", "frame-pictures", "slice-missing", 1, 0, 2),
]

# Macroblock syntax that patch 0004 refuses, in a field picture whose slices cover every
# macroblock once. Coded picture 1 and 5 are P fields and 4 is the I frame of the second group.
FORBIDDEN_SYNTAX = [
    ("stuffing-in-field", "top-first", "stuffing", 1, 0, 1),
    ("dc-below-zero-in-field", "top-first", "dc-below-zero", 4, 0, 0),
    ("field-ends-in-skip", "top-first", "ends-in-skip", 5, 1, 2),
]

# The P field of the stream's first frame predicts one macroblock from the field of its own
# parity. No picture before the stream holds it, so the frames depend on the decoder.
BEFORE_THE_STREAM = {
    "first-frame-own-parity": {"own_parity": (0, 1, 2)},
    "first-frame-own-parity-skipped": {"own_parity": (0, 1, 2), "own_parity_skipped": True},
    "first-frame-own-parity-bottom-first": {"own_parity": (0, 1, 2), "bottom_first": True},
    "first-frame-16x8-own-parity": {"own_parity": (0, 1, 2), "motion": "16x8"},
    "first-frame-dual-prime": {"kinds": "IPPPIPPPIP", "own_parity": (0, 1, 2),
                               "motion": "dual-prime"},
}

# The stream starts in an open group: the two B frames coded after its first I frame are shown
# before it and predict from a frame the stream does not hold. A decoder leaves them out.
LEADING_B_FRAMES = 2
STARTS_IN_OPEN_GROUP = {
    "starts-in-open-group": {},
    "starts-in-open-group-two-i-fields": {"second_field_of_i": "I"},
    "starts-in-open-group-frame-pictures": {"structures": "F"},
}


def main():
    # With a directory as its argument, the frames of each whole stream are also written
    # there as planar files, for a comparison with another decoder.
    expected = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    manifest = {}

    def write(name, stream, entry):
        data = stream.data()
        (ROOT / f"{name}.m2v").write_bytes(data)
        manifest[f"{name}.m2v"] = {"sha256": hashlib.sha256(data).hexdigest(),
                                   "bytes": len(data), **entry}

    for name, options in WHOLE.items():
        stream = Stream(**options)
        frames = stream.frames()
        write(name, stream, {"frames": len(frames), "planes_fnv1a64": fnv1a64(frames)})
        if expected:
            (expected / f"{name}.yuv").write_bytes(b"".join(frames))
    for name, base, kind, picture, field, row in DAMAGED + FORBIDDEN_SYNTAX:
        stream = Stream(**WHOLE[base])
        damage(stream, kind, picture, field, row)
        write(name, stream, {"base": f"{base}.m2v", "damage": kind, "packet": picture,
                             "field": field, "slice": row})
    for name, options in P_FIELD_OF_I_FRAME.items():
        stream = Stream(**options)
        frames = stream.frames()
        packet = stream.coded_order()[0].index(options["own_parity"][0])
        write(name, stream, {"packet": packet, "frames": len(frames),
                             "planes_fnv1a64": fnv1a64(frames)})
        if expected:
            (expected / f"{name}.yuv").write_bytes(b"".join(frames))
    for name, options in BEFORE_THE_STREAM.items():
        stream = Stream(**options)
        frames = stream.frames()
        write(name, stream, {"packet": 0, "frames_with_grey": len(frames),
                             "planes_fnv1a64_with_grey": fnv1a64(frames)})
        if expected:
            (expected / f"{name}.with-grey.yuv").write_bytes(b"".join(frames))
    for name, options in STARTS_IN_OPEN_GROUP.items():
        stream = Stream(kinds="BBIBBPBBP", closed=False, **options)
        with_grey = stream.frames()
        frames = with_grey[LEADING_B_FRAMES:]
        write(name, stream, {"frames": len(frames), "planes_fnv1a64": fnv1a64(frames),
                             "frames_with_grey": len(with_grey),
                             "planes_fnv1a64_with_grey": fnv1a64(with_grey)})
        if expected:
            (expected / f"{name}.yuv").write_bytes(b"".join(frames))
            (expected / f"{name}.with-grey.yuv").write_bytes(b"".join(with_grey))
    (ROOT / "fixtures.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
