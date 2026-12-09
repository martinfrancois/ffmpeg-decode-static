---
status: accepted
date: 2026-11-30
decision-makers: [martinfrancois]
consulted: []
informed: [Future maintainers and agents working on this repository]
---

# Follow the macroblocks of MPEG-2 field pictures in strict decoding

## Context and Problem Statement

An MPEG-2 frame can be coded as two field pictures. FFmpeg 9.0.2 decodes them,
but `err_detect=explode` is of no use for them. A program that wants an error for
a damaged picture gets one for every pair of fields, damaged or whole.

The cause is the count that error concealment keeps. `ff_er_frame_start` sets it
to three per macroblock of the frame, and every slice that ends well takes its
macroblocks away again. `decode_chunks` in `mpeg12dec.c` returns InvalidData under
`explode` when the count is not zero after a packet. For a field picture the
decoder numbers the macroblock rows as rows of the frame, so `ff_er_add_slice`
counts a slice of one row as two. The slice that reaches the last row of the frame
sets the count to `INT_MAX`. `er_supported` is false for field pictures, so the
check for a macroblock decoded twice and the concealment itself do not run.

Two things follow, and both were measured with the streams in
`samples/mpeg-fields`:

* With `explode`, the decoder returns InvalidData for the first packet of every
  stream that starts with a pair of fields.
* Without it, a field with a slice missing, cut short or sent twice decodes
  without an error. Of 108 damaged copies of one stream, 96 give no log line.

A second fault shows once the first is gone. Field streams often start with an I
field followed by a P field. That P field may predict from the I field, which has
the other parity. A macroblock that names the field of its own parity reads a
frame before the stream. FFmpeg makes up a grey picture for it and decodes the
macroblock without an error. The exported motion vectors
(`AV_CODEC_EXPORT_DATA_MVS`) cannot show this to a caller, because they carry no
field parity.

The same prediction is forbidden in every group. H.262 lets the P field of an I
frame predict from its I field only (7.6.3.5). FFmpeg decodes a macroblock there
that reads the frame before without a message. A program that takes an I frame as
a place where nothing before it is read cannot see this either.

The made-up picture has a third effect. FFmpeg leaves out the B pictures of an
open group when no picture precedes them. After an I field and a P field the grey
picture counts as one, so the B pictures before the next reference frame are
decoded from grey and shown. Such a stream gives 9 frames where the same stream
with two I fields or with frame pictures gives 7.

[seizurecheck issue 380](https://github.com/martinfrancois/seizurecheck/issues/380) says why
seizurecheck needs this patch and tracks offering it to FFmpeg.

## Considered Options

* Correct the count inside `error_resilience.c`
* Map the rows of a field onto the status table of error concealment
* Follow the macroblocks of a field picture in `mpeg12dec.c`
* Check the slices again in every program that uses the libraries

## Decision Outcome

Chosen option: follow the macroblocks in `mpeg12dec.c`, as patch 0005 of the
series. It has three parts, all behind the existing `mpeg12_strict_checks`
predicate, so they apply with `AV_EF_EXPLODE` and without the VCR2 codec tag.

1. For a field picture the decoder keeps the number of the next macroblock it
   expects, counted along the rows of that field. Every slice has to start there,
   and the field has to end with all its macroblocks decoded. The decoder checks
   this after each slice, when the next field starts in the same packet, and at
   the end of the packet. A field picture whose header ends the packet without a
   slice is a fault too. A fault returns InvalidData. The count of error
   concealment is set to zero for such a picture, since it says nothing about it.
2. A macroblock of a P field that reads the made-up picture returns InvalidData.
   A first field reads it for both parities. A second field reads it for its own
   parity only, with field, 16x8 or dual prime prediction, coded or skipped. The
   same test refuses a macroblock in the P field of an I frame that reads the
   frame before, also where that frame exists. The decoder takes the type of the
   first field from its picture header, so a field it was told to skip counts.
3. The B pictures of an open group are also left out when the only picture before
   them is the made-up one.

`error_resilience.c` is shared with H.264, MPEG-4 and other decoders, and its
count is also what triggers concealment. A change there needs tests for all of
them and belongs upstream. Mapping field rows onto the status table would make
the count come out right for a whole field, but the table has no check that the
slices follow each other. A slice sent twice could then make up for a missing
one. A second parser in every program would repeat what the decoder already
knows at the slice boundary.

### Consequences

* Good, because a whole stream of field pictures decodes under `explode` to the
  frames it gives without it, and a field with macroblocks missing or decoded
  twice returns InvalidData for its packet.
* Good, because it works when a caller sends one field per packet. The check
  runs for each field, not for each frame.
* Good, because frame pictures, B fields of a whole stream, lenient decoding and
  VCR2 keep their behavior.
* Bad, because part 1 does not run with slice threads. A decoder opened with
  slice threads still returns InvalidData for every pair of fields under
  `explode`, as before. Programs that want strict field decoding open the decoder
  with one thread. Parts 2 and 3 do not look at the thread count. With slice
  threads part 2 answers inside a packet that `explode` refuses anyway.
* Bad, because part 3 is not limited to field pictures. Under `explode` it
  leaves out the B pictures of an open group wherever the made-up picture is the
  last one before them, for example after a first P picture that was decoded
  because of `AV_CODEC_FLAG2_SHOW_ALL`. Before, FFmpeg showed them predicted from
  grey.
* Neutral, because strict decoding now asks of a field picture what the count
  already asks of a frame picture, that the slices cover every macroblock. H.262
  allows gaps between slices in its general slice structure (6.1.2.1). The
  profiles it defines use the restricted structure (6.1.2.2), which has none.
* Good, because under `explode` an I frame coded as an I field and a P field
  reads nothing before it. libmpeg2 and the MPEG reference decoder decode such a
  prediction, as lenient FFmpeg does, so a stream that breaks the rule decodes
  elsewhere and fails here.
* Neutral, because two faults stay with the caller. FFmpeg accepts two fields of
  the same parity as a frame, and a second field with another temporal reference.
  A program has to read the picture headers to refuse those. They come up when a
  field picture is lost or sent twice with no flush after it. Part 2 takes the
  pairs as FFmpeg makes them, so it then compares a field with a first field that
  is not its own.
* Neutral, because `skip_top` and `skip_bottom` still make `explode` fail. The
  rows they skip count as missing for a field picture, as they already do for a
  frame picture.
* The patch has to be carried across FFmpeg updates like the other four.

## Confirmation

`samples/mpeg-fields` holds 44 generated streams. Its generator computes the
expected frames from the syntax, without a decoder.
[Its README](../../samples/mpeg-fields/README.md) describes them.

* 14 whole streams cover both field orders, 4:2:0 and 4:2:2, I, P and B fields,
  skipped macroblocks, 16x8 and dual prime prediction, open groups, field and
  frame pictures in one stream, and frame pictures alone. With the patch and
  `explode` they decode to the generator's frames. libmpeg2 0.5.1 and the MPEG
  reference decoder give the same frames for 12 of them, sample for sample. For
  the two that start in an open group they show two more frames at the start.
* 16 damaged streams lose a slice or all of them, have one cut short, sent twice
  or overlapped, in the first or the second field. Two of the kinds keep the
  macroblock count of the field right. With `explode` each returns InvalidData at
  its packet. In a sweep over 6 kinds of damage, 3 pictures, 2 fields and 3
  slices, all 108 copies return InvalidData.
* 5 streams predict the P field of the first frame from the made-up picture and
  return InvalidData at packet 0.
* 5 streams hold the same macroblocks in the I frame that starts the second
  group, where the frame before exists. In one of them a frame picture is coded
  just before that I frame. With `explode` they return InvalidData at
  the packet of that frame. Without it they decode to the generator's frames, as
  they do in libmpeg2 and the MPEG reference decoder.
* 3 streams start in an open group. With `explode` all give the 7 frames of the
  generator.
* 3 streams carry syntax that
  [patch 0004](0010-reject-forbidden-mpeg-macroblock-syntax.md) forbids, inside a
  field picture whose slices cover every macroblock once: macroblock stuffing,
  an intra DC below zero and a field that ends in skipped macroblocks. With
  `explode` each returns InvalidData at its packet. A build with this patch and
  without patch 0004 decodes all three. Before this patch those checks made no
  difference for field pictures, because `explode` refused their packets in any
  case. The 14 whole streams hold none of that syntax.

The smoke test runs 109 decodes of these streams on every target, 14 of them
without the parser. Of those, 13 send one picture in each packet. Three of the
13 flush the decoder in the middle of the stream, and two tell it to skip two
fields with `skip_frame`. The fourteenth sends a picture header in a packet of
its own. Against release v9.0.2-3, which has patches 0001
to 0003, 42 of them differ, all strict decodes with one thread. The 67 others are
the same before and after. They are the 48 lenient decodes, the 5 strict ones
with slice threads or VCR2, and 14 strict decodes with one thread that the
release already answers the same way: frame pictures, and streams whose first
frame it refuses in any case.

Streams of an encoder were measured once and are not in the repository. The MPEG
reference encoder (mpeg2vidcodec v1.2) wrote 7 streams of field pictures: I
fields with P fields, P and B fields, both field orders, 4:2:0 and 4:2:2, 24
frames of 352x288 each. With the patch and `explode` they decode bit for bit as
FFmpeg 8.1.3 does without `explode`. The mean absolute difference of a frame is
at most 0.011 of 255 against the MPEG reference decoder and at most 0.041 against
libmpeg2 0.5.1. The samples `sony-ct3.bs`, `t.mpg` and `hhi_burst_422_short.bits`
of FFmpeg's test suite decode with the patch and `explode` without a decoder
error, to the same bytes as without `explode`.

No stream at hand breaks the rule for the P field of an I frame. A count in the
decoder found 10,869 macroblocks that are not intra in such fields: 6,076 in
`sony-ct3.bs`, `t.mpg` and `mpeg2_field_encoding.ts` of FFmpeg's test suite,
4,751 in the seven streams of the MPEG reference encoder and 42 in two written
test streams. None reads the field of its own parity, and all use field or 16x8
prediction. The reference encoder's motion estimation leaves the other choices
out for these fields. The 23 samples of FFmpeg's test suite with MPEG-1 or
MPEG-2 video and the reference encoder streams were decoded with `explode`
before and after this check was added. None logs its message, and every sample
that decoded without an error before still does.

## More Information

FFmpeg's main branch had the same code on 2026-11-30, at commit
[f45a79f6](https://github.com/FFmpeg/FFmpeg/tree/f45a79f62997ee2ee23611a121ec67325e8a7395).
`libavcodec/error_resilience.c` there is identical to the file in 9.0.2, and
[`decode_chunks`](https://github.com/FFmpeg/FFmpeg/blob/f45a79f62997ee2ee23611a121ec67325e8a7395/libavcodec/mpeg12dec.c#L2275)
has the same check of the count.

Upstream tried once to let error concealment handle field pictures. Commit
[f7abe92b](https://github.com/FFmpeg/FFmpeg/commit/f7abe92bd7939b6aeeb2393fe141033e733305d4)
removed the field check from `er_supported` in March 2023, with the note that the
change "on its own is almost certainly not correct". Commit
[fa618f5f](https://github.com/FFmpeg/FFmpeg/commit/fa618f5f492f94d19dd8d32bcea084523fb4e2d8)
reverted it a month later, because the fuzzer found an out of array write in the
MPEG-2 decoder. That is one more reason to leave `error_resilience.c` alone here.

A search of [trac.ffmpeg.org](https://trac.ffmpeg.org/) and of the issues on
[code.ffmpeg.org](https://code.ffmpeg.org/FFmpeg/FFmpeg/issues) on 2026-11-30
found no report about `explode` and field pictures.
[Ticket 6677](https://trac.ffmpeg.org/ticket/6677) describes the made-up picture
from another side: for a stream of field pictures, FFmpeg puts a dummy frame in
at the first key field. In this repository, a comment on
[issue 9](https://github.com/martinfrancois/ffmpeg-decode-static/issues/9)
reported the InvalidData for a whole pair of fields.

* [ITU-T H.262 (02/2000)](https://www.itu.int/rec/T-REC-H.262-200002-S/en),
  sections 6.1.2.1 and 6.1.2.2 for slices and their order, 7.6.2 for the
  reference fields of a P field, 7.6.3.5 for the P field of an I frame and
  7.6.3.6 for dual prime.
* FFmpeg 9.0.2 `libavcodec/mpeg12dec.c`, `error_resilience.c`, `mpegvideo_dec.c`
  and `mpegutils.c`.
