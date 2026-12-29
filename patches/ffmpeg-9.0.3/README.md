# FFmpeg 9.0.3 modifications

The upstream source archive remains unchanged. This series modifies
`libavcodec/mpeg12dec.c` to return an error for invalid MPEG-1/2 motion codes.
All ten motion callers check the status before using the vector. Legal signed motion
vectors keep their existing decoding. The second patch checks MPEG-1/2 coefficients before narrowing and refuses
unsupported simple-IDCT arithmetic under AV_EF_EXPLODE. It preserves the shared
reader behavior of EA TQI and IPU. VCR2 uses the MPEG-2 decoder and is excluded
from all new coefficient and IDCT checks by its codec tag. Full-resolution FF_IDCT_SIMPLE decoding is
checked against the C and x86 arithmetic ranges. Other transform selections are
outside that check. Forbidden escapes are malformed syntax; legal streams needing
saturation or wider intermediates are unsupported, not thereby malformed.
Malformed escape representations return InvalidData; unsupported arithmetic
returns PatchWelcome, preserved through serial and threaded slice decoding.
Accepted blocks retain their existing pixels. Modified files record the date.
The patch is under the same LGPL-2.1-or-later terms as the FFmpeg files it changes;
the complete licence is in the original archive's COPYING.LGPLv2.1.

`series` lists patch SHA-256 digests in application order. `files` lists the
before and after SHA-256 digests of every modified file. Both are checked by
`scripts/apply-patches.sh` in the helper repository. BUILD-INFO identifies that
repository revision and records the patch archive digest and build commands.

To reconstruct the modified source, extract the original ffmpeg-9.0.3.tar.xz,
extract this patch archive into a separate directory, and run the helper's
`scripts/apply-patches.sh SOURCE_DIRECTORY PATCH_DIRECTORY`. It needs GNU patch,
GNU tar, xz, Python 3 and a SHA-256 tool. The helper build applies the same series before
configuration on every target. No encoder, muxer or hardware interface is added.

The third patch rejects zero macroblock quantiser updates in all three MPEG-1/2
read sites under AV_EF_EXPLODE, returning InvalidData. Nonzero scales, lenient
recognition and the VCR2 codec-tag exception retain their existing behavior.
No shared block-reader or slice-header policy changes. ADR0009 in the helper
repository records the normative basis and validation boundaries.

The fourth patch rejects macroblock syntax that the standards forbid and that
FFmpeg 9.0.2 decoded without an error, under AV_EF_EXPLODE and outside the VCR2
codec tag, returning InvalidData: dual-prime prediction outside a P picture
(MPEG-2), a picture whose last macroblocks are skipped, an MPEG-2 intra DC below
zero, an MPEG-1 DC differential longer than 8 bits, and macroblock stuffing in
MPEG-2. Lenient recognition, EA TQI and IPU retain their existing behavior.
ADR0010 in the helper repository records the clauses and the measurements,
made on 9.0.2. FFmpeg 9.0.3 changes none of the code they involve.

The fifth patch makes strict decoding (AV_EF_EXPLODE) usable for MPEG-2 field
pictures. Error concealment counts a slice of a field picture as two macroblock
rows, so its count refused every whole pair of fields and proved nothing about a
field with macroblocks missing. With the patch the decoder follows the macroblocks
of a field picture itself: its slices must decode every macroblock of the field
once, in order, or the packet returns InvalidData. So does a packet that ends
with the header of a field picture and no slice. A P field macroblock predicted
from the grey picture the decoder makes up for a picture before the stream also
returns InvalidData. So does a macroblock in the P field of an I frame that
predicts from the frame before, since such a field may predict from its I field
only (H.262 7.6.3.5). When that made-up picture is the only one before the B
pictures of an open group, strict decoding leaves them out, as it already does
when no picture precedes them. Frame pictures of a whole stream, lenient
recognition and the VCR2 codec-tag exception retain their existing behavior. With
slice threads strict decoding refuses every pair of fields, as before. ADR0011 in
the helper repository records the measurements and the limits.

The sixth patch keeps three AArch64 files under the GPL, version 2 or later,
out of a build without --enable-gpl: libavcodec/aarch64/ac3dsp_init_aarch64.c,
libavcodec/aarch64/ac3dsp_neon.S and libavutil/aarch64/crc.S. FFmpeg 9.0.3
compiles them into AArch64 builds with the AC-3 DSP, NEON and ARMv8 enabled,
as this build has, so its LGPL libraries held GPL code.
With the patch their objects are built only under --enable-gpl, in the way
libavcodec/x86/Makefile already does for its GPL files, and the AC-3 DSP and
the CRC functions use FFmpeg's C code instead. Other architectures do not
change. ADR0012 in the helper repository records the finding.

The seventh patch makes the C code of the 10-bit simple IDCT saturate the output
of its row pass at 16 bits, as the x86 code does. Before, a value a little above
the top of the range wrapped around, and the sample came out as 0 and not as
1023. Only code without x86 assembly decodes differently, such as every AArch64
build. The other variants of the transform have at least about twice the headroom
and are unchanged. ADR0015 in the helper repository records the measurements.

The eighth patch is FFmpeg's own commits d3bc3a73f49 and a50110f5175 of 2026-12-12,
which no release has yet. They update the codec contexts of changed streams when
reading ends. Before, a stream that became H.264 in the last packet of a file
failed an assertion in libavformat/demux.c, which ends the calling program.
Remove the patch with the update to a version that has these commits. ADR0016 in
the helper repository records the decision.
