---
status: accepted
date: 2026-12-24
decision-makers: [martinfrancois]
consulted: [implementing coding agent]
informed: [Future maintainers and agents working on this repository]
---

# Saturate the row pass of the 10-bit IDCT

## Context and Problem Statement

FFmpeg's simple IDCT (`libavcodec/simple_idct_template.c`) works in two passes and keeps the
values between them in 16 bits. The variant for 10-bit video leaves almost no room there: a
sample is about 1/32 of the value after the row pass, so the 1023 at the top of the range needs
32,736 of the 32,767 that fit. At a sharp edge next to white, quantisation easily pushes a value
above that. The x86 code saturates it (`packssdw` in `x86/simple_idct10_template.asm`). The C
code wraps it around to a negative number, and the sample comes out as 0 and not as 1023.

AArch64 has no assembly for 10 bits, so every AArch64 build uses the C code. There, white
samples next to black come out black.

`idctdsp.c` selects this variant for 9 and 10 bits. DNxHD and DNxHR use it, and so does Motion
JPEG in pictures that declare 9 or 10 bits. MPEG-4 Studio Profile uses a variant with 32 bits
between the passes, and ProRes one with a smaller scale. The variants for 8 and 12 bits need
about half of the 16 bits for the top of their range.

[seizurecheck issue 954](https://github.com/martinfrancois/seizurecheck/issues/954) says why
seizurecheck needs this patch and tracks offering it to FFmpeg.

## Considered Options

* Saturate the row pass of this variant in the C code
* Use the variant with 32 bits between the passes for DNxHD too
* Give this variant a smaller scale between the passes
* Leave it, and accept other samples on AArch64

## Decision Outcome

Chosen option: "Saturate the row pass of this variant in the C code", because it is the only one
that gives the samples of the x86 code. Patch
`0007-saturate-the-row-pass-of-the-10-bit-idct.patch` clips the eight results of the row pass and
the shortcut for a row with only its first coefficient. The other variants compile to what they
were.

A wider or a smaller scale rounds differently, so AArch64 and x86 would still disagree.

### Consequences

* Good, because every target decodes 10-bit DNxHD and DNxHR to the same samples.
* Bad, because the C code clips eight more values per row. Its cost was not measured.
* Bad, because the patch has to be carried across FFmpeg updates like the others.

## Confirmation

All numbers come from the FFmpeg 9.0.3 libraries of v9.0.3-3 on x86_64. "C" means that the
processor-specific code was off (`av_force_cpu_flags(0)`).

* `samples/dnxhr-10bit-overshoot.mxf` is made to go over the range. In the unpatched C code 4,224
  of its 61,440 samples differ from the x86 code, each of them 0 where the x86 code has 1023.
  With the patch none differs. The smoke test decodes the sample on every target. FFmpeg 9.0.2 and
  older give other samples for this file on every processor, because they use the wrong weight
  tables for DNxHR HQX.
* In a DNxHD frame of 1920x1080 with 10 bits, 440 of 4,147,200 samples differ without the patch
  and none with it. A seizurecheck fixture holds this frame, and the AArch64 difference was first
  seen there.
