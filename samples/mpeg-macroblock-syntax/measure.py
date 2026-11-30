#!/usr/bin/env python3
"""Print what an `ffmpeg` and an `mpeg2dec` program on the PATH decode each stream to.

For every stream next to this file: the frame count and the FNV-1a64 hash of the visible luma
from `ffmpeg` with `err_detect=explode` and without it, the frame count from libmpeg2's
`mpeg2dec`, and the largest luma difference between the two decoders in each frame. A decoder
that fails or writes to its error output is named after the table, and the exit code is 1.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAILURES = []


def run(command, path, quiet):
    """The output of a decoder. A failure is kept for the end, and so is anything a decoder
    that is `quiet` on success writes to its error output."""
    result = subprocess.run(command, capture_output=True, check=False)
    diagnostic = result.stderr.decode(errors="replace").strip()
    if result.returncode != 0 or (quiet and diagnostic):
        FAILURES.append(f"{path.name}: {command[0]} exit {result.returncode}: {diagnostic}")
    return result.stdout


def fnv1a64(frames):
    value = 14695981039346656037
    for frame in frames:
        for byte in frame:
            value = ((value ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f"{value:016x}"


def ffmpeg(path, width, height, strict):
    """The luma of every frame. One thread, bitexact flags and the simple IDCT."""
    policy = "+crccheck+buffer+compliant+explode" if strict else "0"
    output = run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-flags", "+bitexact",
                  "-idct", "simple", "-err_detect", policy, "-i", str(path),
                  "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], path, quiet=True)
    size = width * height * 3 // 2
    return [output[start:start + width * height]
            for start in range(0, len(output) - size + 1, size)]


def mpeg2dec(path, width, height):
    """The luma of every frame, cut out of the PGM pictures that hold all three planes."""
    # mpeg2dec prints its name and a frame count to its error output on every run.
    data = run(["mpeg2dec", "-o", "pgmpipe", str(path)], path, quiet=False)
    frames = []
    while data.startswith(b"P5\n"):
        _, size, _, rest = data.split(b"\n", 3)
        columns, rows = map(int, size.split())
        frames.append(b"".join(rest[y * columns:y * columns + width] for y in range(height)))
        data = rest[columns * rows:]
    return frames


def main():
    print("| Stream | ffmpeg, explode | ffmpeg, lenient | mpeg2dec | Largest luma difference |")
    print("| --- | --- | --- | --- | --- |")
    for path in sorted(list(ROOT.glob("*.m1v")) + list(ROOT.glob("*.m2v"))):
        header = path.read_bytes()[4:7]
        width, height = header[0] << 4 | header[1] >> 4, (header[1] & 15) << 8 | header[2]
        strict = ffmpeg(path, width, height, True)
        lenient = ffmpeg(path, width, height, False)
        other = mpeg2dec(path, width, height)
        differences = " ".join(str(max(abs(a - b) for a, b in zip(ours, theirs)))
                               for ours, theirs in zip(strict, other))
        print(f"| {path.name} | {len(strict)} {fnv1a64(strict)} | {len(lenient)} "
              f"{fnv1a64(lenient)} | {len(other)} | {differences} |")
    if FAILURES:
        sys.exit("\n".join(FAILURES))


if __name__ == "__main__":
    main()
