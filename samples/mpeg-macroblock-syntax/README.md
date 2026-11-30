# MPEG macroblock syntax fixtures

Run `python3 samples/mpeg-macroblock-syntax/generate.py` from the repository root. The generator
writes 47 streams and `fixtures.json`, which holds the size, SHA-256 and bytes of each stream. It
needs no encoder and no downloaded footage.

Each stream holds macroblock syntax that the standards forbid, or is the control of such a
stream and differs from it in the tested syntax only.
[ADR0010](../../docs/adr/0010-reject-forbidden-mpeg-macroblock-syntax.md) names the clauses.

Every stream is 64 pixels wide, 4 macroblocks, at 25 frames a second, with default matrices.
Every picture has one slice for each macroblock row, but for the P picture of
`skip-over-row-end-p.m1v`. The progressive streams have 48 lines. The interlaced ones have 64,
because their rows count in pairs. `.m2v` is MPEG-2 at main profile and main level with a stated
bit rate of 4 Mbit/s, `.m1v` is MPEG-1 with a variable one. Coded order is I, P, B.

## Dual prime

Interlaced frame pictures, with a top and a bottom field of different brightness in each
macroblock. The second macroblock of the second row of the last picture has motion type 3, dual
prime, in the `dual-prime-` streams and frame prediction in the `frame-` streams.

| Stream | Last picture | Strict decoding |
| --- | --- | --- |
| `dual-prime-b-both`, `-forward`, `-backward` | B | refused |
| `frame-b-both`, `-forward`, `-backward` | B | decodes |
| `dual-prime-p` | P | decodes |
| `frame-p` | P | decodes |
| `dual-prime-p-before-b` | P, shown after a B picture | decodes |

`dual-prime-p-before-b` breaks the rule that no B picture lies between a dual-prime picture and
its reference. The patch does not check that rule. ADR0010 says why.

## Skipped macroblocks and stuffing

Progressive, in MPEG-2 and MPEG-1, with the tested syntax in a P picture (`-p`) or a B picture
(`-b`). Every macroblock of that picture has zero vectors and no coefficients.

| Stream | Syntax | Strict decoding |
| --- | --- | --- |
| `skip-inside-row` | The last slice skips two macroblocks between two coded ones | decodes |
| `skip-over-row-end-p.m1v` | One slice for the picture, with a skip over the end of a row | decodes |
| `skip-to-picture-end` | The last slice ends in an address increment of 4, with no macroblock after it | refused |
| `skip-past-picture-end` | The same with an increment of 9, more than the picture has left | refused |
| `stuffing-none` | The picture of the two rows below without the stuffing code | decodes |
| `stuffing-first` | The stuffing code before the first address increment of a slice | refused in MPEG-2, decodes in MPEG-1 |
| `stuffing-later` | The stuffing code before a later address increment | refused in MPEG-2, decodes in MPEG-1 |

## Intra DC values

Two I pictures. The first three luma blocks of the first macroblock carry the tested DC values,
and the fourth brings the predictor back to the level of the control.

| Stream | DC values | Strict decoding |
| --- | --- | --- |
| `dc-edges` | 0, 255, 128 | decodes |
| `dc-minus-one.m2v` | -1 | refused |
| `dc-minus-one.m1v` | -1 | decodes |
| `dc-size-9` | 255, then -1 through a differential of 9 bits | refused |
| `dc-256` | 256, which scales to 2048 | refused, by patch 0002 already |
| `dc-lowest.m1v` | -127, then -256, which scales to -2048 | decodes |
| `dc-below-lowest.m1v` | -127, then -257 | refused, by patch 0002 already |
| `dc-edges-10-bit.m2v` | 0, 1023, 512 at a precision of 10 bits | decodes |
| `dc-minus-one-10-bit.m2v` | -1 at 10 bits | refused |
| `dc-1024-10-bit.m2v` | 1024 at 10 bits | refused, by patch 0002 already |

## What the smoke test expects

The smoke test decodes every stream with one and two slice threads, with and without
`err_detect=explode`. A refused stream must give InvalidData from the packet or frame call under
`explode`. A failure to open or probe the file does not count. Every other decode, and every
decode without `explode`, must give the frame count and the FNV-1a64 hash of the visible luma in
`smoke-test/src/mpeg_macroblock_syntax.rs`.

The hashes come from the `ffmpeg` program of FFmpeg 8.1.3 without any of these patches, with
bitexact flags, the simple IDCT and one thread. It decoded all 47 streams to the same frames
with and without `explode`. To read the values again, run this where `ffmpeg` and libmpeg2's
`mpeg2dec` are on the PATH, for example in Alpine 3.24 with the packages `python3`, `ffmpeg`
and `mpeg2dec`:

```sh
python3 samples/mpeg-macroblock-syntax/measure.py
```

The smoke test built against release `v9.0.2-3`, which has patches 0001 to 0003, fails for the
19 streams this patch refuses and for nothing else.

libmpeg2 0.5.1 decoded the same streams for comparison. Its luma is the same as FFmpeg's in
every frame of every stream but five. In `dual-prime-b-both.m2v` the dual-prime macroblock of the
B picture differs by up to 10 of 255. In the two `dc-256` streams, `dc-below-lowest.m1v` and
`dc-1024-10-bit.m2v` the block with the value outside the range differs by up to 255.
