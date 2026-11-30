# MPEG-2 field picture fixtures

Run `python3 samples/mpeg-fields/generate.py` from the repository root. The
generator writes 44 small streams and `fixtures.json`, which holds each stream's
SHA-256 and size, the frames the generator expects, and for a damaged stream what
was damaged. No encoder or downloaded footage is needed.

## What the streams hold

Every stream is 96x96 at 25 frames per second, interlaced, with default matrices
and quantiser scale code 2. A field has 3 rows of 6 macroblocks and one slice for
each row. Unless the table says otherwise, a frame is coded as two field pictures
and the first frame of a group is an I field followed by a P field.

Every macroblock is flat. An intra macroblock codes one DC value for luma and one
for each chroma plane. A predicted macroblock has no coefficients and zero
vectors, so it copies the macroblock at its own place of a reference field, or
averages two. The generator computes the expected frames from these rules. It uses
no decoder, so the frames are not what some decoder happened to give.
`planes_fnv1a64` in `fixtures.json` is the FNV-1a 64 hash over the luma, Cb and Cr
samples of every frame in output order. Given a directory as its argument, the
generator also writes the frames there as planar files.

| Stream | What it covers |
| --- | --- |
| top-first, bottom-first | both field orders, 4:2:0, I, P and B fields |
| top-first-422, bottom-first-422 | the same in 4:2:2 |
| first-frame-two-i-fields | the first frame of each group as two I fields |
| p-fields | groups of P fields without B fields |
| skipped | skipped macroblocks in P and B fields |
| open-group | groups that are not closed, 13 frames |
| fields-and-frames | field pictures and frame pictures in one stream |
| frame-pictures | frame pictures only, as a control |
| 16x8, dual-prime | P fields with 16x8 and with dual prime prediction |
| starts-in-open-group-two-i-fields, starts-in-open-group-frame-pictures | two B frames before the first I frame, see below |

libmpeg2 0.5.1 and the MPEG reference decoder (mpeg2decode of mpeg2vidcodec v1.2)
gave the generator's frames for 12 of the 14 whole streams, sample for sample.
For the two `starts-in-open-group` streams they give two more frames at the
start, as described below. FFmpeg 9.0.2 with patch 0005 gives the generator's
frames for all 14, with and without strict recognition.

## Damaged streams

Each damaged stream is a whole stream with one field picture changed. `packet` in
`fixtures.json` counts the pictures in coded order from 0, which is also the index
of the packet a decoder has to refuse.

| Damage | What the field holds |
| --- | --- |
| slice-missing | one slice is gone |
| slice-cut | one slice ends after 2 of its 6 macroblocks |
| slice-twice | one slice comes twice |
| twice-for-missing | one slice comes twice and another is gone, so the macroblock count is right |
| overlap | a second slice of the same row decodes the last 4 macroblocks again |
| overlap-for-cut | the same, and another slice ends after 2 macroblocks, so the count is right |
| no-slices | the picture header is there and no slice follows |

Each of the first six kinds is there once for the field coded first and once for
the second, spread over I, P and B fields. `slice-missing-last-field` and
`no-slices-last-field` damage the last field of the stream, where only the
sequence end code follows. `frame-picture-slice-missing` is the frame-picture
control.

In `no-slices-first-field` the parser puts the header without slices and the field
after it into one packet, and a check FFmpeg already had refuses the second
picture header there. The check of patch 0005 answers where the header ends the
packet. That is the case in `no-slices-last-field`, and in both streams when
every picture has a packet of its own.

With `err_detect=explode`, FFmpeg 9.0.2 before patch 0005 returned InvalidData
for the first packet of every stream here that starts with a field picture, whole
or damaged. Without `explode`, FFmpeg decodes 96 of 108 damaged copies of
`top-first` without a log line. The 108 are 6 kinds of damage in 3 pictures, 2
fields and 3 slices each. With the patch and `err_detect=explode` all 108 return
InvalidData and all whole streams decode.

## Forbidden macroblock syntax

Three streams are `top-first` with macroblock syntax that patch 0004 refuses, in a
field picture whose slices still cover every macroblock once.
[ADR 0010](../../docs/adr/0010-reject-forbidden-mpeg-macroblock-syntax.md) names
the clauses.

| Stream | What the field holds |
| --- | --- |
| stuffing-in-field | the stuffing code of MPEG-1 before the first address increment of a slice of a P field |
| dc-below-zero-in-field | an intra DC of -1 in the first luma block of an I field |
| field-ends-in-skip | the last slice of a P field ends in an address increment of 5 after two macroblocks, so the field ends in four skipped macroblocks |

Strict recognition has to refuse each at the packet of its picture. FFmpeg 9.0.2
with patches 0001 to 0003 and 0005, without 0004, decodes all three with
`explode` and no log line. Before patch 0005 the checks of patch 0004 made no
difference for a field picture, because `explode` refused the packet in any case.

The whole streams hold none of this syntax. Dual prime is in P fields only, no
slice starts or ends with a skipped macroblock, the intra DC values lie between
28 and 227, and there is no stuffing.

## The P field of an I frame

H.262 lets the P field of an I frame predict from its I field only (7.6.3.5). It
may hold no skipped macroblock, no dual prime, no macroblock without a motion
vector unless it is intra, and no field prediction from the field of its own
parity. Each of those would read the frame before.

In the five `later-group` streams one macroblock of that P field reads the field
of its own parity, in the I frame that starts the second group. The frame before
exists there. The variants code the macroblock with field prediction, as a
skipped macroblock, with 16x8 prediction and with dual prime. In the fifth the
picture coded before that I frame is a frame picture. Strict recognition
has to refuse them at packet 4, which is that I frame. Lenient decoding gives the
generator's frames, which read the frame before. libmpeg2 0.5.1 and the MPEG
reference decoder give the same frames.

## A picture before the stream

In `first-frame-own-parity` and its variants, the same macroblock stands in the
stream's first frame. The field it reads belongs to a frame before the stream.
FFmpeg makes up a grey picture for it. The variants code the macroblock with
field prediction, as a skipped macroblock, in a bottom field, with 16x8
prediction and with dual prime. Strict recognition has to refuse them at packet 0. Lenient decoding keeps its frames, which equal the generator's frames
with grey 128 in that place (`planes_fnv1a64_with_grey`).

The three `starts-in-open-group` streams begin with an I frame followed by two B
frames that are shown before it and predict from a frame the stream does not hold.
FFmpeg leaves such B frames out when the I frame is a frame picture or two I
fields: 7 frames. When the I frame was an I field and a P field, the made-up grey
picture counted as a picture before, and FFmpeg showed 9 frames. With the patch,
strict recognition gives the 7 frames of the generator for all three. Lenient
decoding still gives 9 for `starts-in-open-group`. libmpeg2 and the MPEG reference
decoder show the two B frames in all three streams, and their last 7 frames equal
the generator's.

## What the smoke test checks

`smoke-test/src/mpeg_fields.rs` decodes with one thread, bitexact flags, the
simple IDCT and either `err_detect=+crccheck+buffer+compliant+explode` or
`err_detect=0`. It hashes all three planes of every frame.

- Every whole stream MUST give the generator's frames with both settings.
- Every damaged stream, every stream with forbidden syntax, every `later-group`
  stream and the five `first-frame` streams that read a picture before the stream
  MUST return InvalidData from packet submission or frame reception at the packet
  in `fixtures.json` with the strict setting. An open or demux error does not
  count.
- With the lenient setting those streams MUST keep the frames they gave before
  the patch. The frame counts and hashes of the damaged ones were measured with
  release v9.0.2-3. They include whatever the frame buffer held where no
  macroblock was decoded, and are pinned only to show that the patch changes
  nothing there.
- With two slice threads, and with the VCR2 codec tag, strict recognition still
  returns InvalidData for the first packet of `top-first`, as before the patch,
  and `frame-pictures` decodes. `first-frame-own-parity` with slice threads is
  refused at packet 0 as well.
- Eight strict decodes skip the demuxer and send every picture in a packet of its
  own, so the two fields of a frame arrive in two packets, and a header without
  slices is a packet too. A whole stream MUST give the generator's frames, and a
  damaged one MUST return InvalidData at the packet of the damaged field.
- One more of that kind sends the picture header of a frame picture alone, after
  four field pictures. That header is no field picture without slices. The packet
  after it MUST be the one refused, because FFmpeg takes a picture coding
  extension only in the packet of its header.
- Two more set `skip_frame` to non-key for the P field of an I frame and the
  first field of the P frame after it. The field that follows is the second P
  field of a P frame and may predict from its own parity. Strict recognition MUST
  give the frames lenient decoding gives.
- Three more flush the decoder before the I field that starts the second group,
  as a seek to it does. `top-first` MUST go on to the same frames with both
  settings, and `later-group-own-parity` MUST still be refused at the P field of
  that I frame.

The frames expected in the `skip_frame` and flush cases are the ones release
v9.0.2-3 gives for the same packets with the lenient setting.

Run against release v9.0.2-3, which has patches 0001 to 0003, 42 of the 109
decodes differ, all of them strict decodes with one thread. The other 67 give the
same result before and after.
[ADR 0011](../../docs/adr/0011-follow-field-picture-macroblocks.md) records the
decision and its limits.
