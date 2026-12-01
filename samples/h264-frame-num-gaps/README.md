# H.264 frame_num gap fixtures

Run `python3 samples/h264-frame-num-gaps/generate.py` from the repository root. The
generator writes 21 small H.264 streams and `fixtures.json`, which holds each stream's
SHA-256, size and bytes, the frames a decoder returns, and each frame_num gap that
patch 0006 reports. No encoder or downloaded footage is needed.

## What the streams hold

Every picture is one I_PCM macroblock, so its samples stand in the stream as a
decoder shows them. A frame picture is 16x16. A field picture is 16x16 too, and a
pair of fields makes a frame of 16x32. The streams use the Main profile, CAVLC,
picture order count type 0, one reference frame and no deblocking. Pictures are
shown in the order they are decoded.

The generator computes the frames from these rules and uses no decoder.
`luma_fnv1a64` in `fixtures.json` is the FNV-1a 64 hash over the luma rows of every
frame. A stream of frame pictures also has `intra_only`, the frames of a decoder
that skips every P picture (`skip_frame=nointra`).

A gap in `fixtures.json` is the picture, counted from 0 in decoding order, the
frame_num found and the frame_num of the last reference picture before it. The
generator finds gaps by H.264 7.4.3: without `gaps_in_frame_num_value_allowed_flag`,
a picture that is not IDR carries the frame_num of the last reference picture, or
that number plus one modulo `MaxFrameNum`. The count starts at the first reference
picture and again after a new SPS with another frame_num length or another
`gaps_in_frame_num_value_allowed_flag`. Memory management control operation 5 sets
the number to count from to 0.

Each stream with `-lost` in its name has the frame_num a stream carries after a
reference picture got lost. The other streams have no gap.

| Stream | What it covers |
| --- | --- |
| whole, lost-reference | P pictures that are all reference pictures |
| whole-non-reference | non-reference pictures, which carry the next frame_num and do not move the count |
| lost-reference-after-non-reference | a reference picture lost after a non-reference picture with its frame_num; the next pictures are one more than the picture before, and two more than the last reference picture |
| lost-non-reference | a lost non-reference picture, which is no gap |
| starts-without-idr, starts-without-idr-lost | a stream that starts with a non-reference I picture, then a reference I picture |
| gaps-allowed | an SPS that allows gaps |
| mmco5, mmco5-lost | operation 5, after which the next picture carries frame_num 1 |
| second-idr | an IDR picture in the middle, which carries frame_num 0 |
| intra-after-p | an I picture after P pictures, for `skip_frame` |
| wrap, wrap-lost | frame_num going from 15 to 0 |
| new-frame-num-length, new-frame-num-length-lost | an SPS with 5-bit frame_num instead of 4 bits before a P picture |
| gaps-allowed-from-now | an SPS that allows gaps before a P picture, after one that does not |
| gaps-no-longer-allowed, gaps-no-longer-allowed-lost | the other way round |
| fields, fields-lost | field pictures, where both fields of a frame carry one frame_num |

H.264 allows a new SPS with other values only at an IDR picture. The streams that
change it before a P picture stand for a recording cut and joined there.

Release v9.0.2-5, FFmpeg 9.0.2 with patches 0001 to 0005, decodes all 21 streams
to the generator's frames without error recognition, with one thread and with
frame threads. With patch 0006 the same holds without error recognition, and with
`+bitstream`, where FFmpeg logs one line for each gap. With `+explode` the decoder
returns InvalidData at the first gap, with one thread for the packet of that gap,
and decodes every stream without a gap as before.
