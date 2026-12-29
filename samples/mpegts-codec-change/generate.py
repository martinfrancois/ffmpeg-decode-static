#!/usr/bin/env python3
"""Write an MPEG transport stream whose last packet changes the codec of its video stream."""
from pathlib import Path

VIDEO, PROGRAM_MAP = 0x100, 0x1000
MPEG2_VIDEO, H264 = 0x02, 0x1B


def crc32(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            crc = (crc << 1 ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xFFFFFFFF
    return crc.to_bytes(4, "big")


def packet(pid, counter, payload):
    header = bytes([0x47, 0x40 | pid >> 8, pid & 0xFF, 0x10 | counter])
    return (header + payload).ljust(188, b"\xff")


def section(table, identifier, version, body):
    length = 5 + len(body) + 4
    data = bytes([table, 0xB0 | length >> 8, length & 0xFF]) + identifier.to_bytes(2, "big")
    data += bytes([0xC1 | version << 1, 0, 0]) + body
    return b"\0" + data + crc32(data)


def program_map(version, codec):
    pid = bytes([0xE0 | VIDEO >> 8, VIDEO & 0xFF])
    return section(2, 1, version, pid + b"\xf0\0" + bytes([codec]) + pid + b"\xf0\0")


association = section(0, 1, 0, b"\0\x01" + bytes([0xE0 | PROGRAM_MAP >> 8, PROGRAM_MAP & 0xFF]))
# A PES packet with a time stamp of 0 that fills its transport packet, with the start of an MPEG-2
# sequence and picture. It states its length, so FFmpeg has read all of it before the last packet.
# FFmpeg's parser still holds the picture when the file ends, because no other picture follows.
video = b"\0\0\x01\xb3\x02\x00\x10\x13\xff\xff\xe0\x18" + b"\0\0\x01\0\0\x0f\xff\xf8"
video = (b"\x80\x80\x05\x21\0\x01\0\x01" + video).ljust(178, b"\xff")
video = b"\0\0\x01\xe0" + len(video).to_bytes(2, "big") + video

# Null packets, so that FFmpeg recognises a transport stream.
stream = b"".join([packet(0x1FFF, 0, b"")] * 12 + [
    packet(0, 0, association),
    packet(PROGRAM_MAP, 0, program_map(0, MPEG2_VIDEO)),
    packet(VIDEO, 0, video),
    packet(PROGRAM_MAP, 1, program_map(1, H264)),
])
Path(__file__).with_name("mpeg2-then-h264.ts").write_bytes(stream)
