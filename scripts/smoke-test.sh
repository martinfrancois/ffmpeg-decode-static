#!/usr/bin/env bash
# Unpacks the archive of one target into an empty directory, builds the Rust
# program in smoke-test/ against it, runs it on samples/ and checks that the
# binary loads no FFmpeg, dav1d or zlib shared library.
#
# Needs Python 3, cargo with the target's Rust toolchain, a C compiler and libclang
# (ffmpeg-sys-next generates its bindings with bindgen at build time). It runs
# on the target's own kind of machine, except for the musl targets, which
# build on a glibc machine with the musl headers installed. On Windows, run it
# through scripts/msvc-env.cmd.
#
# Usage: scripts/smoke-test.sh <target> [archive]
#        (default archive: dist/ffmpeg-decode-static-<target>.tar.xz)
#
# Environment:
#   WORK_DIR   scratch directory (default: build/smoke-<target>)
set -euo pipefail

. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

target=${1:-}
is_known_target "$target" || die "usage: scripts/smoke-test.sh <target> [archive]"
archive=${2:-"$REPO_ROOT/dist/ffmpeg-decode-static-$target.tar.xz"}
[ -f "$archive" ] || die "$archive not found"
triple=$(rust_triple "$target")

work=${WORK_DIR:-"$REPO_ROOT/build/smoke-$target"}
mkdir -p "$work"
# The Rust build is thrown away too: cargo does not notice that a static
# library under FFMPEG_DIR changed, and would test the previous one.
rm -rf "${work:?}/ffmpeg" "${work:?}/target"
mkdir "$work/ffmpeg"
gnu_tar -xf "$archive" -C "$work/ffmpeg"

for entry in BUILD-INFO include lib/pkgconfig licenses/FFmpeg-COPYING.LGPLv2.1 licenses/FFmpeg-NOTICES.txt licenses/dav1d-COPYING licenses/dav1d-NOTICES.txt licenses/zlib-LICENSE; do
    [ -e "$work/ffmpeg/$entry" ] || die "the archive has no $entry"
done
# The lines of the section headed $1 in the notices file $2, up to the
# underline of the next heading.
section() {
    awk -v name="$1" '
        $0 == name { inside = 1; next }
        inside && /^-+$/ && text { exit }
        inside { if (NF) text = 1; print }' "$2"
}
# The lines of the notices file $1 before its first section.
preamble() {
    awk '/^-+$/ { exit } { print }' "$1"
}
# Every build compiles libavutil/mathematics.c, with a Boost grant at line 234,
# and libavcodec/jrevdct.c, under the IJG licence. A notices file without the
# whole grant in the section of mathematics.c, or without the IJG credit before
# the first section, was written wrong. grep reads to the end, so that awk
# never writes into a closed pipe.
notices="$work/ffmpeg/licenses/FFmpeg-NOTICES.txt"
mathematics=$(section libavutil/mathematics.c "$notices")
for line in 'Permission is hereby granted, free of charge, to any person or organization' \
    'DEALINGS IN THE SOFTWARE.'; do
    printf '%s\n' "$mathematics" | grep -F -e "$line" >/dev/null ||
        die "licenses/FFmpeg-NOTICES.txt lacks the line of the Boost grant of libavutil/mathematics.c: $line"
done
preamble "$notices" |
    grep -xF 'This software is based in part on the work of the Independent JPEG Group.' >/dev/null ||
    die "licenses/FFmpeg-NOTICES.txt lacks the Independent JPEG Group credit"
# Most of dav1d's files name Two Orioles, and its x86 assembler include is
# under the ISC licence: the copyright lines before the first section must name
# the one, and the section of the other must hold its copyright line, and the
# first and the last line of the ISC terms. The patterns leave the years open.
dav1d_notices="$work/ffmpeg/licenses/dav1d-NOTICES.txt"
years='[0-9]{4}(-[0-9]{4})?'
preamble "$dav1d_notices" | grep -xE "Copyright © $years, Two Orioles, LLC" >/dev/null ||
    die "licenses/dav1d-NOTICES.txt lacks the copyright line of Two Orioles"
x86inc=$(section src/ext/x86/x86inc.asm "$dav1d_notices")
for line in "Copyright \\(C\\) $years x264 project" \
    'Permission to use, copy, modify, and/or distribute this software for any' \
    'OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE\.'; do
    printf '%s\n' "$x86inc" | grep -xE -e "$line" >/dev/null ||
        die "licenses/dav1d-NOTICES.txt lacks the line of the notice of src/ext/x86/x86inc.asm: $line"
done

verify_patch_directory "$work/ffmpeg/patches"
verify_embedded_patches "$archive"

log "building the smoke test for $target"
# cargo runs in smoke-test/ so that rustup picks up its rust-toolchain.toml.
cd "$REPO_ROOT/smoke-test"
if command -v rustup >/dev/null 2>&1; then
    # Installs the toolchain that rust-toolchain.toml names.
    rustup toolchain install
    rustup target add "$triple"
fi
export FFMPEG_DIR="$work/ffmpeg" CARGO_TARGET_DIR="$work/target"
binary=$work/target/$triple/release/smoke-test
case "$target" in
    *-apple-darwin)
        # Rust's own default for x86_64 is older than the libraries allow,
        # and the linker warns about every object when the two differ.
        export MACOSX_DEPLOYMENT_TARGET=$MACOS_DEPLOYMENT_TARGET
        ;;
    *-pc-windows-msvc*)
        msvc_first_on_path
        # cargo is a Windows program and takes paths with a drive letter.
        FFMPEG_DIR=$(cygpath -m "$FFMPEG_DIR")
        CARGO_TARGET_DIR=$(cygpath -m "$CARGO_TARGET_DIR")
        binary=$binary.exe
        # The program has to use the same C runtime as the libraries.
        case "$target" in
            *-crt-static) export RUSTFLAGS="-C target-feature=+crt-static" ;;
        esac
        ;;
esac
cargo clippy --release --locked --target "$triple" -- --deny warnings
cargo build --release --locked --target "$triple"

"$binary" "$REPO_ROOT/samples"

log "checking shared library dependencies"
case "$target" in
    *-linux-musl)
        # A static executable has no dynamic section at all.
        dynamic=$(readelf --dynamic "$binary")
        if grep -q NEEDED <<<"$dynamic"; then
            printf '%s\n' "$dynamic" >&2
            die "the musl binary is not fully static"
        fi
        dependencies=""
        ;;
    *-linux-gnu) dependencies=$(ldd "$binary") ;;
    # The first line of otool's output is the path of the binary itself.
    *-apple-darwin) dependencies=$(otool -L "$binary" | tail -n +2) ;;
    # Only the DLL names: the dump starts with the path of the binary.
    *-pc-windows-msvc*)
        dependencies=$(dumpbin -nologo -dependents "$(cygpath -m "$binary")" | tr -d '\r' | grep -i '\.dll$')
        ;;
esac
if [ -n "$dependencies" ]; then
    printf '%s\n' "$dependencies"
    if grep -E -i 'libav|libsw|dav1d|libz\.|avcodec|avformat|avutil|avfilter|zlib' <<<"$dependencies"; then
        die "the binary loads a shared library that should be linked statically"
    fi
fi
case "$target" in
    *-crt-static)
        if printf '%s\n' "$dependencies" | grep -E -i 'vcruntime|msvcp|ucrtbase|api-ms-win-crt'; then
            die "the binary loads the C runtime as a DLL, expected the static C runtime"
        fi
        ;;
esac

log "smoke test passed for $target"
