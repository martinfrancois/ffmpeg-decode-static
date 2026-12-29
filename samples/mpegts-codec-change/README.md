# Codec change in a transport stream

`mpeg2-then-h264.ts` is generated, not third-party footage. Its last packet turns its MPEG-2 video
into H.264, and nothing follows. FFmpeg 9.0.3 and 9.1 fail an assertion on it
([ADR 0016](../../docs/adr/0016-update-codec-contexts-at-the-end-of-a-file.md)).

Run `python3 samples/mpegts-codec-change/generate.py` to write it again.
