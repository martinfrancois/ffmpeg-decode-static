# ffmpeg-decode-static

Decode-only, LGPL, static FFmpeg builds for linking into Rust programs.

The scripts here build FFmpeg 9.0 as static libraries that can read and decode video, and nothing
else: no encoders, no muxers, no network, no hardware acceleration. A Rust program links them
through the [`ffmpeg-next`](https://crates.io/crates/ffmpeg-next) crate and ships as one binary
with no FFmpeg installed next to it. GitHub Actions builds every target on its own kind of machine
and runs a Rust test program against the result. A release is published only when every target
passed.

The builds are made for [seizurecheck](https://github.com/martinfrancois/seizurecheck), a
command-line tool that gives a video file a pass or a fail against each published photosensitive
epilepsy standard.

## Download

Each [release](https://github.com/martinfrancois/ffmpeg-decode-static/releases) has one archive
per target, the three upstream source archives, the FFmpeg patch archive and `checksums.txt`. A
release is named `v<FFmpeg version>-<build number>`, for example `v9.0.2-1`. The build number goes
up when the same FFmpeg version is built again, for example after a dav1d update.

`checksums.txt` holds a SHA-256 and a SHA3-256 digest of every other file of the release. Check
your downloads in the directory you saved them to:

```sh
cksum --check --ignore-missing checksums.txt       # GNU coreutils 9.8 or newer, both digests
sha256sum --check --ignore-missing checksums.txt   # any version, the SHA-256 lines
```

`sha256sum` warns about the SHA3-256 lines, which it cannot read. Without GNU coreutils, compute
the SHA-256 of your file with `shasum -a 256 <file>` on macOS or `Get-FileHash <file>` in
PowerShell, and compare it with the file's `SHA256` line in `checksums.txt`. PowerShell prints
the same digits in upper case.

The checksums show that a file is whole. Releases after `v9.0.3-3` also carry an attestation, which
shows that this repository's workflow published the file for that tag:

```sh
gh attestation verify <file> --repo martinfrancois/ffmpeg-decode-static \
    --signer-workflow martinfrancois/ffmpeg-decode-static/.github/workflows/build.yml \
    --source-ref refs/tags/<tag>
```

## What an archive holds

Each target has one archive, `ffmpeg-decode-static-<target>.tar.xz`:

```
BUILD-INFO          versions, source URLs and checksums, compiler, exact build commands
include/            FFmpeg headers (libavcodec, libavfilter, libavformat, libavutil)
lib/                libavcodec.a, libavfilter.a, libavformat.a, libavutil.a
                    (avcodec.lib and so on in the Windows archives)
lib/pkgconfig/      pkg-config files that point at the directory they are in
licenses/           licence texts of FFmpeg, dav1d and zlib,
                    and FFmpeg-NOTICES.txt and dav1d-NOTICES.txt
patches/            the patches applied to FFmpeg, with the steps to apply them
```

`libavcodec.a` (`avcodec.lib` on Windows) also holds dav1d and zlib, so those four libraries are
everything a program links ([why](docs/adr/0004-dav1d-and-zlib-inside-libavcodec.md)). Do not
link a second copy of dav1d or zlib into the same program.

## Targets

| Target | Built in | The libraries need |
| --- | --- | --- |
| `x86_64-unknown-linux-gnu` | AlmaLinux 8, GCC 14 | glibc 2.28 or newer |
| `aarch64-unknown-linux-gnu` | AlmaLinux 8, GCC 14 | glibc 2.28 or newer |
| `x86_64-unknown-linux-musl` | Alpine, GCC | musl, for a fully static binary |
| `aarch64-unknown-linux-musl` | Alpine, GCC | musl, for a fully static binary |
| `aarch64-apple-darwin` | macOS 15, Apple clang | macOS 11.0 or newer |
| `x86_64-apple-darwin` | macOS 15, Apple clang, nasm | macOS 11.0 or newer |
| `x86_64-pc-windows-msvc` | Windows Server 2022, MSVC 19.44, nasm | the C runtime DLL (`/MD`), which is Rust's default |
| `x86_64-pc-windows-msvc-crt-static` | Windows Server 2022, MSVC 19.44, nasm | the static C runtime (`/MT`), for `-C target-feature=+crt-static` |

The reasons are in [docs/adr/0002-targets.md](docs/adr/0002-targets.md),
[docs/adr/0003-glibc-2-28-baseline.md](docs/adr/0003-glibc-2-28-baseline.md) and
[docs/adr/0006-windows-builds-with-msvc-under-msys2.md](docs/adr/0006-windows-builds-with-msvc-under-msys2.md). `versions.env` pins
the exact container images and the oldest macOS.

## What is in the build

| Part | State | Reason |
| --- | --- | --- |
| Decoders, demuxers, parsers, bitstream filters | all of FFmpeg's own | any file FFmpeg can read should decode |
| AV1 | through dav1d | FFmpeg's own AV1 decoder needs hardware acceleration |
| zlib | built in | PNG, APNG and compressed Matroska and MOV headers need it |
| Protocols | `file` and `pipe` | input is a local file or a stream on stdin |
| Filters | `bwdif`, `yadif`, `format`, plus the buffer source and sink | enough to deinterlace |
| Encoders, muxers, devices, network, hardware acceleration | off | not needed to decode |
| libswscale, libswresample, libavdevice | not built | `ffmpeg-next` builds without them |
| iconv, bzip2, lzma and every other system library | off | the result must not depend on what the build machine has |
| The `ffmpeg`, `ffprobe` and `ffplay` programs | not built | this is a library build |
| GPL and nonfree parts | off | the libraries stay LGPL-2.1-or-later |
| FFmpeg's GPL AArch64 code for AC-3 and CRC | patched out | it would put the AArch64 libraries under the GPL ([why](docs/adr/0012-keep-gpl-aarch64-code-out-of-the-lgpl-build.md)) |

The build fails if FFmpeg reports any licence other than "LGPL version 2.1 or later", if a file
that names the GPL went into the libraries without a person having read it, if an encoder,
muxer, device or hardware accelerator gets enabled, or if one of the formats below goes missing.
[docs/adr/0001-decode-only-lgpl-configuration.md](docs/adr/0001-decode-only-lgpl-configuration.md)
has the details.

CI decodes a sample of each of these on every target and compares frame count, size, pixel format,
per-frame timestamps, colour tags and a SHA-256 of the pixels with values from an independent
decoder:

| Codec | Container | Notes |
| --- | --- | --- |
| H.264 | MP4, Matroska | 8 bit, B-frames, one file with a variable frame rate |
| HEVC | Matroska | 10 bit, BT.2020 with PQ |
| AV1 | MP4 | |
| VP9, VP8 | WebM | |
| ProRes | MOV | 10 bit 4:2:2 |
| FFV1 | Matroska | 12 bit |
| MPEG-2 | MPEG-TS | interlaced, also run through `bwdif` and `yadif` |
| MPEG-4 Part 2, Motion JPEG | AVI | |
| DNxHR | MXF | 8 bit, and 10 bit with white next to black ([why](docs/adr/0015-saturate-the-row-pass-of-the-10-bit-idct.md)) |
| GIF, APNG, animated WebP | their own | |

FFmpeg decodes animated WebP since version 9.0, so it works here.

## Use it from Rust

1. Download the archive for your target ([above](#download)) and unpack it into an empty
   directory.
2. Depend on `ffmpeg-next` with the `static` feature and without its default features, which would
   ask for libraries that are not in the archive:

   ```toml
   [dependencies]
   ffmpeg-next = { version = "=9.1.0", default-features = false, features = ["codec", "filter", "format", "static"] }
   ```

3. Build with `FFMPEG_DIR` set to the directory you unpacked into:

   ```sh
   FFMPEG_DIR=/path/to/unpacked cargo build --release
   ```

   On Windows, in PowerShell, with a path that starts with the drive letter:

   ```powershell
   $env:FFMPEG_DIR = "C:/path/to/unpacked"
   cargo build --release
   ```

`ffmpeg-sys-next` generates its bindings at build time, so the build machine needs libclang and a
C compiler. On Windows, libclang comes with LLVM. Set `LIBCLANG_PATH` to the directory that holds
`libclang.dll` if the build does not find it. FFmpeg itself does not need to be installed.
[smoke-test/](smoke-test) is a complete program that works this way.

Things to know:

- `ffmpeg-next` versions follow FFmpeg's. Use a crate version that supports the FFmpeg version in
  `versions.env`.
- cargo does not notice when the libraries under `FFMPEG_DIR` change. Run
  `cargo clean -p ffmpeg-sys-next` after you replace them.
- For a `*-linux-musl` target built on a glibc machine, bindgen needs the musl headers. On Debian
  and Ubuntu that is the `musl-tools` package. The resulting binary is fully static.
- For a `*-linux-gnu` target, the libraries need glibc 2.28, but the glibc your own binary needs is
  set by the machine you link on. To run on old distributions, link on one.
- For a `*-apple-darwin` target, set `MACOSX_DEPLOYMENT_TARGET=11.0` or newer when you build your
  program. Rust's default for x86_64 is older, and the linker then warns that every object was
  built for a newer macOS.
- On macOS, `ffmpeg-sys-next` links a fixed list of Apple frameworks and the system's libiconv for
  a static build, whether or not the libraries use them. On aarch64 the linker prints one warning
  about QTKit, a framework that has no arm64 version.
- On Windows, take the archive that fits your C runtime. Rust links the C runtime DLL unless you
  build with `-C target-feature=+crt-static`, and then you need the `-crt-static` archive. Both
  are for the Rust target `x86_64-pc-windows-msvc`.
- On Windows, link `bcrypt` yourself. The libraries use it for random numbers, and
  `ffmpeg-sys-next` does not name it. One declaration anywhere in your program does it:

  ```rust
  #[cfg(windows)]
  #[link(name = "bcrypt")]
  unsafe extern "C" {}
  ```

- On Windows, link with Visual Studio 2022 version 17.14 or newer. The libraries come from MSVC
  19.44, and an older linker may not read them.

## Licence and source code

The scripts in this repository are under the [MIT licence](LICENSE).

The libraries they produce are a different matter. FFmpeg is licensed under the GNU Lesser General
Public License, version 2.1 or later. dav1d is under the BSD 2-Clause licence and zlib under the
zlib licence. Every archive carries the three licence texts in `licenses/`.

Some FFmpeg files that go into the libraries are under the MIT, ISC, BSD, zlib, Boost or
Independent JPEG Group licence, alone or for part of the file, and most of those licences ask that
their notice go with every copy of a program built from them. `licenses/FFmpeg-NOTICES.txt` holds
the notice of each of these files, of the files based on code under one of them with that code's
notice from [`notices/`](notices/README.md), and the Independent JPEG Group credit. The build writes it from the files it compiled, and fails if a file
that names the GPL went into the libraries, unless a person read it and found it under the LGPL
([why](docs/adr/0013-notices-of-the-ffmpeg-files-under-other-licences.md)).

dav1d's files name more copyright holders than `licenses/dav1d-COPYING`, and two of them are under
the ISC licence. `licenses/dav1d-NOTICES.txt` holds the copyright lines of the source files of
dav1d's `src/` and `include/` under the BSD 2-Clause licence and the notice of each of them under
the ISC licence, whether or not the build compiled the file. The build writes it, and fails on a dav1d file under other terms
([why](docs/adr/0014-notices-of-dav1ds-files.md)). Ship both notices files with your program, as you
ship the licence texts.

If you ship a program that links these libraries, the LGPL asks you to let your users replace the
FFmpeg part. Three things make that possible:

- Every release carries the source archives of FFmpeg, dav1d and zlib that its libraries were
  built from, unchanged from upstream, plus the checksum-pinned FFmpeg patch archive.
  Each library archive also includes the patch series and reconstruction instructions in `patches/`.
- `BUILD-INFO` in every archive names the upstream URL and SHA-256 of each source archive and the
  full configure command of each library. It also records the patch archive digest and
  application command. Modified source files carry a dated notice.
- The build scripts are in this repository, and `BUILD-INFO` names the revision that ran.

This describes how the archives are put together. It is not legal advice.

## Reproducible archives

Two CI builds of one commit gave byte-identical archives for all four Linux targets and both
macOS targets. The Windows archives differ from build to build: MSVC writes the build time into
every object, and the full path of the source file on the build machine into many of them
([issue 4](https://github.com/martinfrancois/ffmpeg-decode-static/issues/4)).

The build is set up for it on Linux and macOS: the archive entries are sorted and carry the
commit's time, and the libraries hold no build time, user name or path of the build machine. The
macOS libraries do record the numeric user and group id of the account that built them, which is
501 and 20 on GitHub's runners. The sources and the container images are pinned by checksum. The
compiler and the other build tools are not: the Linux builds install them from the distribution's
package repository, the macOS builds use the Xcode of the runner image, the Intel macOS build
installs Homebrew's current nasm, and the Windows builds use the Visual Studio and MSYS2 of the
runner image, so an update there can change the bytes. `BUILD-INFO` records the compiler and nasm
versions that ran.

## Build it yourself

Source packaging and archive verification need Python 3 on every platform. Linux builds need
podman or docker, on a machine whose architecture matches the target.

```sh
scripts/fetch-sources.sh
scripts/build-linux.sh x86_64-unknown-linux-gnu
scripts/smoke-test.sh x86_64-unknown-linux-gnu
```

The macOS targets build on a Mac with Xcode's command line tools, GNU tar, GNU patch, xz and
pkg-config, plus nasm on an Intel Mac. [Homebrew](https://brew.sh/) provides these tools; GNU
patch is named `gpatch`.

```sh
scripts/fetch-sources.sh
scripts/build.sh aarch64-apple-darwin
scripts/smoke-test.sh aarch64-apple-darwin
```

The Windows targets build on Windows with Visual Studio 2022 and its C++ tools, Python 3, and
[MSYS2](https://www.msys2.org/) in `C:\msys64` with the packages `make`, `diffutils`, `patch`, `nasm` and
`pkgconf`. From a command prompt in the repository:

```bat
scripts\msvc-env.cmd fetch-sources.sh
scripts\msvc-env.cmd build.sh x86_64-pc-windows-msvc
scripts\msvc-env.cmd smoke-test.sh x86_64-pc-windows-msvc
```

The archive lands in `dist/`. [AGENTS.md](AGENTS.md) lists every command, including how to update
a pinned version.

## Maintained MPEG corrections

The FFmpeg 9.0.3 patch series rejects invalid motion VLCs in MPEG-1 and MPEG-2
before using the returned vector. With `err_detect=explode`, the decoder returns
InvalidData instead of producing a predicted picture from the invalid code.
Valid signed vectors retain the upstream arithmetic.

Under `err_detect=explode`, the series also refuses forbidden coefficient escapes
and inverse-quantized coefficients outside [-2048, 2047]. With full-resolution
`idct=simple`, it refuses blocks whose row, column or rounding arithmetic exceeds
the supported integer range. Accepted blocks retain their upstream pixels.
Legal MPEG streams that need saturation or wider transform intermediates return
PatchWelcome. Malformed escape syntax returns InvalidData. Consumers can distinguish
unsupported decoding from damage through the packet/frame API. Other IDCT choices and low-resolution transforms are outside the
transform check. [ADR 0008](docs/adr/0008-refuse-unsafe-mpeg-coefficient-arithmetic.md)
records the alternatives, exact scope and regression controls.

The series also makes `err_detect=explode` usable for MPEG-2 streams coded as field
pictures. Before, the decoder returned InvalidData for every pair of fields and
noticed no field with macroblocks missing. Now the slices of a field picture have
to decode every macroblock of the field once, in order, and whole streams decode.
A P field that predicts from a picture before the stream returns InvalidData, and
the B pictures of an open group that would predict from it are left out. The P
field of an I frame that predicts from the frame before returns InvalidData too. This
holds for one decoding thread. With slice threads `explode` still refuses every
pair of fields.
[ADR 0011](docs/adr/0011-follow-field-picture-macroblocks.md) records the
measurements and the limits.

One more patch is about the licence, not MPEG: FFmpeg 9.0.3 compiles three files under the GPL
into the AArch64 builds, and the series builds them only under `--enable-gpl`, so the AArch64
libraries use FFmpeg's C code for AC-3 DSP and CRCs instead
([ADR 0012](docs/adr/0012-keep-gpl-aarch64-code-out-of-the-lgpl-build.md)).

Another patch makes FFmpeg's C code for 10-bit DNxHD and DNxHR saturate as its x86 code does.
Without it, white next to black can decode as black on AArch64
([ADR 0015](docs/adr/0015-saturate-the-row-pass-of-the-10-bit-idct.md)).

One patch is a fix from FFmpeg's development branch that no release has yet. Without it, a transport
stream that turns its video into H.264 in its last packet ends the program that reads it
([ADR 0016](docs/adr/0016-update-codec-contexts-at-the-end-of-a-file.md)).

`versions.env` pins the reproducible patch archive digest. `scripts/package-patches.sh`
creates it with fixed timestamps, ownership and file order. `scripts/apply-patches.sh`
checks that digest, every patch digest, the source version, and before/after hashes
of changed files. A failed check stops the build. On an FFmpeg update, rebase and
review the series and its file hashes before updating the archive digest.
[ADR 0007](docs/adr/0007-verified-mpeg-motion-code-patch.md) records the maintenance
and distribution decision. The smoke test exercises the built libraries on all targets.
