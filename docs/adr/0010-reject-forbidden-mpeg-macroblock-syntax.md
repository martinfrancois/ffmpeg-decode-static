---
status: accepted
date: 2026-11-30
decision-makers: [martinfrancois]
consulted: []
informed: [Future maintainers and agents working on this repository]
---

# Reject macroblock syntax that the MPEG standards forbid

## Context and Problem Statement

FFmpeg 9.0.2 with patches 0001 to 0003 still decodes five kinds of macroblock syntax that
ISO/IEC 11172-2 (MPEG-1) or ITU-T H.262 (MPEG-2) forbid. Complete streams for each of them give
frames without a packet or frame error under `err_detect=explode`. A program that trusts a
decode without an error then works with pictures the standards do not define.

| Syntax | Clause | What FFmpeg 9.0.2 does with it |
| --- | --- | --- |
| Dual-prime prediction in a B picture | H.262 7.6.1 allows it in P pictures only | Predicts each direction the dual-prime way and averages the two |
| A picture whose last macroblocks are skipped | H.262 6.1.2 and ISO/IEC 11172-2 2.4.1: the last macroblock of a slice is not a skipped one | Takes an address increment that reaches the end of the picture, with no macroblock after it, as skipped macroblocks |
| An intra DC coefficient below zero in MPEG-2 | H.262 7.2.1: the DC lies in 0 to 2^(8 + intra_dc_precision) - 1 | Accepts values down to -2048 after scaling |
| A DC differential of 9 to 11 bits in MPEG-1 | ISO/IEC 11172-2 2.4.2.8 and its tables of DC sizes have the sizes 0 to 8 | Reads the size with MPEG-2's table, which goes on to 11 |
| Macroblock stuffing in MPEG-2 | H.262 6.3.17, note, and D.9.2: the code is not used | Discards the code as in MPEG-1 |

One of them changes pictures between decoders. For a B macroblock predicted in both directions
with dual prime, FFmpeg 8.1.3 and libmpeg2 0.5.1 give other samples: FFmpeg averages four
predictions one after the other, libmpeg2 writes the backward pair over the forward pair. In
the stream `dual-prime-b-both.m2v` the luma of that macroblock differs by up to 10 of 255. For
the other four, and for dual prime in one direction, the two decoders gave the same samples in
every stream of `samples/mpeg-macroblock-syntax` that this patch is the first to refuse. Those
streams are forbidden all the same, and no clause says what a decoder shows for them.

[seizurecheck issue 379](https://github.com/martinfrancois/seizurecheck/issues/379) says why
seizurecheck needs this patch and tracks offering it to FFmpeg.

## Considered Options

* Check the five read sites under the strict policy of patches 0002 and 0003
* Reject only the dual-prime case, the one where two decoders were measured to differ
* Leave the decoder as it is

## Decision Outcome

Chosen option: "Check the five read sites under the strict policy of patches 0002 and 0003".
Each check returns `AVERROR_INVALIDDATA` when `AV_EF_EXPLODE` is set and the codec tag is not
VCR2, through `mpeg12_strict_checks`. Without `AV_EF_EXPLODE` every stream decodes as before.

* `mpeg_decode_mb` refuses motion type 3 when the picture is not a P picture, before it reads
  a vector.
* `mpeg_decode_slice` refuses the end of a picture when the last macroblock it decoded was a
  skipped one. A skip run inside a slice needs a macroblock after it, and zero bits are no
  macroblock, so the end of the picture is the only place where FFmpeg took such a run.
* `mpeg2_decode_block_intra` refuses a DC below zero. Patch 0002 already refuses a DC whose
  scaled value is above 2047, which is the upper end of the range at every precision.
* `ff_mpeg1_decode_block_intra` refuses a differential outside -255 to 255 when its caller
  asks for strict checks. Only the MPEG-1 decoder does. EA TQI and IPU pass 0 and are
  unchanged.
* `mpeg_decode_slice` refuses the stuffing code before the first and before a later address
  increment when the codec is MPEG-2. MPEG-1 keeps it.

Rejecting only the measured case would leave four kinds of stream whose pictures rest on what
one decoder happens to do. Patch 0003 took the same view of a zero quantiser.

Three things stay as they are, each for a stated reason:

* Dual prime in a P picture that B pictures follow. H.262 7.6.1 forbids it, but the
  arithmetic of 7.6.3.6 does not use the distance between the pictures, and both decoders gave
  the same samples for `dual-prime-p-before-b.m2v`. A check would need state across pictures.
* An MPEG-1 intra DC below zero from differentials of 8 bits or fewer. The draft of
  ISO/IEC 11172-2 states no range for it, and both decoders gave the same samples
  (`dc-minus-one.m1v`, `dc-lowest.m1v`). Patch 0002 keeps refusing a scaled value outside
  -2048 to 2047.
* An MPEG-2 slice that runs over the end of its macroblock row. FFmpeg's error concealment
  already reports the next slice start as an error when it decodes on one thread, and this
  patch adds no check of its own for slice threads.

### Consequences

* Good, because a consumer with `explode` gets an error for these streams from the packet and
  frame calls.
* Bad, because a stream from an encoder that breaks one of these rules is refused although
  FFmpeg used to decode it. None was found: see "Confirmation".
* Bad, because the series now has four patches to carry to the next FFmpeg version.

The patch can go when a FFmpeg release refuses these streams by itself under `explode`. A change
of FFmpeg version stops the build until the series is rebased, because `files` holds the hash of
each patched file. A smoke test built without this patch then shows which of the five checks
FFmpeg has. Nobody has reported the five cases to FFmpeg yet:
[issue 15](https://github.com/martinfrancois/ffmpeg-decode-static/issues/15) tracks that.

## Confirmation

`samples/mpeg-macroblock-syntax` holds 47 streams from `generate.py`. Dual prime, skipped
macroblocks and stuffing are there in P and B pictures and in both codecs where they apply,
each next to a control that differs in the tested syntax only. The DC values are in I pictures,
with the edges of the range at 8 and 10 bits as controls. The smoke test decodes each stream
with one and two slice threads, strict and lenient. Strict decoding must return InvalidData for
the forbidden streams. The controls, and every stream decoded leniently, must give the frame
count and luma hash that unpatched FFmpeg 8.1.3 gives.

The streams cover the frame pictures of MPEG-2 and MPEG-1. Dual prime in the B field picture
goes through the same check and has no stream of its own. The VCR2 exception rests on the
predicate that the tests of patch 0003 cover.

## More Information

* [ITU-T H.262 (02/2000)](https://www.itu.int/rec/T-REC-H.262-200002-S/en), sections 6.1.2,
  6.3.17, 7.2.1, 7.6.1, 7.6.3.6 and D.9.2.
* [ISO/IEC 11172-2:1993](https://www.iso.org/standard/22411.html), sections 2.4.1, 2.4.2.7
  and 2.4.2.8. The section numbers and rules were read in the draft international standard of
  1991, not in the published text.
* [ADR 0009](0009-reject-zero-macroblock-quantiser.md) for the strict policy and its predicate.
* FFmpeg 9.0.2 `libavcodec/mpeg12dec.c` and `libavcodec/mpeg12.c`.
