---
status: accepted
date: 2026-12-07
decision-makers: [martinfrancois]
consulted: [implementing coding agent]
informed: [Future maintainers and agents working on this repository]
---

# Keep FFmpeg's GPL AArch64 code out of the LGPL build

## Context and Problem Statement

FFmpeg 9.0.3 compiles three files into the AArch64 builds of this configuration whose headers put
them under the GNU General Public License, version 2 or later, and not the LGPL:

* `libavcodec/aarch64/ac3dsp_init_aarch64.c` and `libavcodec/aarch64/ac3dsp_neon.S`, NEON code of
  the AC-3 DSP, which the AC-3 decoders and encoders share. `libavcodec/aarch64/Makefile` builds
  them whenever the AC-3 DSP is enabled, the second one when NEON is enabled too. The AC-3
  decoders enable it here.
* `libavutil/aarch64/crc.S`, the CRC-32 and PMULL code behind `av_crc`. `libavutil/aarch64/Makefile`
  builds it whenever ARMv8 is enabled, as on every AArch64 machine, and `libavutil/crc.c` calls
  it.

`configure` reports "LGPL version 2.1 or later" all the same, because it only knows the GPL parts
that `--enable-gpl` switches on. So the AArch64 archives of v9.0.3-1 hold GPL code: for
`aarch64-unknown-linux-musl`, `ar t lib/libavcodec.a` lists `ac3dsp_init_aarch64.o` and
`ac3dsp_neon.o`, and `nm lib/libavutil.a` shows `ff_crc32_aarch64` and `ff_crc_neon_pmull`
defined. A program that links them is no longer only under the LGPL. That breaks the first
driver of [ADR 0001](0001-decode-only-lgpl-configuration.md). On x86_64, `libavcodec/x86/Makefile`
already builds its GPL files only under `--enable-gpl` (`ifdef CONFIG_GPL`).

[seizurecheck issue 499](https://github.com/martinfrancois/seizurecheck/issues/499) says why
seizurecheck needs this patch and tracks offering it to FFmpeg.

How does the AArch64 build leave these files out?

## Decision Drivers

* The libraries stay LGPL-2.1-or-later on every target.
* Decoded pictures stay the same: the change may cost speed, not results.
* As little patching of FFmpeg as possible, in a form FFmpeg could take.

## Considered Options

* Patch FFmpeg to build the three files only under `--enable-gpl`, as it does on x86_64
* Turn off the AC-3 decoders, and the CRC extensions with `--disable-arm-crc --disable-pmull --disable-eor3`
* Leave it, and say that the AArch64 archives are under the GPL

## Decision Outcome

Chosen option: "Patch FFmpeg to build the three files only under `--enable-gpl`", because it is the
only option that keeps the libraries under the LGPL without dropping a decoder. Patch
`0006-keep-gpl-aarch64-code-out-of-lgpl-builds.patch` wraps the three objects in
`ifdef CONFIG_GPL` and calls them in `libavcodec/ac3dsp.c` and `libavutil/crc.c` only when
`CONFIG_GPL` is set. Without it, the AC-3 DSP and `av_crc` use FFmpeg's C code, which every other
architecture without SIMD code uses too.

### Consequences

* Good, because the AArch64 libraries hold no GPL code, and the notices check of
  [ADR 0013](0013-notices-of-the-ffmpeg-files-under-other-licences.md) fails every build that
  compiles a file naming the GPL which no person read.
* Good, because a CRC is the same number whichever code computes it, and the AC-3 DSP only affects
  audio, which no picture depends on.
* Bad, because CRCs lose their NEON code on AArch64. Nobody measured how much slower they get.
  The PNG and FFV1 decoders check CRCs with `av_crc`, and get the same numbers. The five NEON
  functions of the AC-3 DSP serve only the AC-3 encoders in FFmpeg 9.0.3, which this
  configuration leaves out, so decoding loses nothing there.
* Bad, because the patch has to be rebased with each FFmpeg version until FFmpeg relicenses the
  files or builds them under `--enable-gpl` only.

### Confirmation

`scripts/ffmpeg-notices.py` fails the build when a file that names the GPL went into it and no
person read the file, and CI runs it for the three AArch64 targets.

In an AArch64 archive, `nm lib/libavutil.a` shows no `ff_crc32_aarch64` and no
`ff_crc_neon_pmull`, and `ar t lib/libavcodec.a` lists neither `ac3dsp_init_aarch64.o` nor
`ac3dsp_neon.o`.

## Pros and Cons of the Options

### Turn off the AC-3 decoders and the CRC extensions

* Good, because it needs no patch.
* Bad, because AArch64 builds could no longer decode AC-3 and E-AC-3, which x86_64 builds can, so
  the same file would open differently by platform.
* Bad, because `crc.S` is still compiled, empty, and a licence check by source file cannot tell an
  empty object from one with code.

### Leave it, and say that the AArch64 archives are under the GPL

* Good, because nothing changes.
* Bad, because the archives are built for programs under permissive licences, and a GPL part
  would put each such program, as shipped for AArch64, under the GPL.
