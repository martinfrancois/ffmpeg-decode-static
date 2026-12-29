---
status: accepted
date: 2026-12-29
decision-makers: [martinfrancois]
consulted: [implementing coding agent]
informed: [Future maintainers and agents working on this repository]
---

# Update codec contexts at the end of a file

## Context and Problem Statement

A demuxer can change the codec of a stream while it reads. FFmpeg then has to update the codec
context of the stream before it uses it again. FFmpeg 9.0.3 can miss that update when reading ends,
and then flushes the parser with the context of the old codec. If the new codec is H.264, an
assertion in `has_decode_delay_been_guessed()` in `libavformat/demux.c` fails and ends the whole
program, so a caller gets no error to handle.

An MPEG transport stream of 3 KB is enough: its last packet is a program map table that turns MPEG-2
video into H.264.

FFmpeg fixed this on its development branch on 2026-12-12, in commits d3bc3a73f49 and a50110f5175
([pull request 26523](https://code.ffmpeg.org/FFmpeg/FFmpeg/pulls/26523)). On 2026-12-29 no release
and no release branch has the fix. FFmpeg 9.1 has the fault too.

## Considered Options

* Carry the two upstream commits as a patch
* Wait for a release that has them
* Build FFmpeg without assertions

## Decision Outcome

Chosen option: "Carry the two upstream commits as a patch", because it removes the crash now and
with the code FFmpeg itself chose. `0008-update-codec-contexts-at-the-end-of-a-file.patch` is the
two commits with a line in each comment that says where it comes from.

`av_assert0` can't be turned off by a configure option, and without it FFmpeg would go on and use the
context of another codec.

### Consequences

* Good, because such a file can no longer end the program that reads it.
* Bad, because the patch has to be carried until FFmpeg releases the fix.

### When the patch goes

With the update to an FFmpeg version that has the two commits. `scripts/apply-patches.sh` stops that
build: the hash of `libavformat/demux.c` in `files` no longer fits. Remove the patch then and keep the
smoke test.

## Confirmation

The smoke test reads `samples/mpegts-codec-change/mpeg2-then-h264.ts` on every target. Without the
patch the test program aborts there.
