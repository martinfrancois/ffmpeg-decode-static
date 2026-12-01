---
status: accepted
date: 2026-12-01
decision-makers: [martinfrancois]
consulted: []
informed: [Future maintainers and agents working on this repository]
---

# Report a gap in H.264 frame_num as an error

## Context and Problem Statement

H.264 numbers the reference frames of a stream with `frame_num`. Without
`gaps_in_frame_num_value_allowed_flag`, a picture that is not an IDR picture
carries the `frame_num` of the last reference picture before it, `PrevRefFrameNum`,
or that number plus one modulo `MaxFrameNum` (H.264 7.4.3). Any other number means
that reference frames were lost or never written.

FFmpeg 9.0.2 decodes such a stream without an error. `h264_field_start` in
`libavcodec/h264_slice.c` puts in a stand-in frame for each number it misses and
decodes the following pictures from them. A program that uses the libraries gets
no error, no flag on a frame and no log line above the debug level. The decoded
frames differ from the ones the stream was encoded from, up to the next IDR
picture.

The check FFmpeg has does not answer the question either. It logs "Frame num gap"
at the debug level, and it compares with the picture decoded last,
`h->poc.prev_frame_num`, which FFmpeg sets after every picture, reference or not.
So it misses a reference frame lost after a non-reference picture that carries
the next number, and it fires for a gap the stream allows.
`FF_DECODE_ERROR_MISSING_REFERENCE` in `libavutil/frame.h` reads like the right
flag, but no decoder sets it.

A program can read the slice headers itself, but it then has to hold the
parameter sets the decoder holds, packet by packet. A set the decoder refuses, a
set it finishes from the bytes after it, or set numbers it maps onto others make
the program read `frame_num` with another length than the decoder does. The
decoder knows `PrevRefFrameNum` and the set of each slice already.

## Considered Options

* Log the gap at the error level under `bitstream` or `compliant` error
  recognition, and return InvalidData under `explode`
* Set `decode_error_flags` or side data on the frame
* Return InvalidData under `explode` only
* Make the existing check compare with the last reference picture
* Leave it to the caller

## Decision Outcome

Chosen option: log the gap under `AV_EF_BITSTREAM` or `AV_EF_COMPLIANT`, and
return InvalidData under `AV_EF_EXPLODE`, as patch 0006 of the series.

`H264Context` gets three fields: the `frame_num` of the last reference picture in
decoding order, and the `frame_num` length and the gaps flag of its SPS.
`ff_h264_field_end` sets them after each reference picture, and so does
`ff_h264_update_thread_context` for the next thread with frame threads, both
where FFmpeg already sets `prev_poc_msb` for a reference picture. After memory
management control operation 5, FFmpeg has already set `h->poc.frame_num` to 0
there, which is what H.264 asks for. The thread copy takes the three fields with
the rest of the POC state.

`h264_field_start` compares right after it takes the SPS of the new picture, and
before it changes any state. It logs

    Frame num gap: frame_num 7 after reference frame_num 5

at `AV_LOG_ERROR` when all of these hold:

* the error recognition has `bitstream`, `compliant` or `explode`;
* the picture is not an IDR picture;
* a reference picture came before it;
* neither the SPS of the picture nor the SPS of that reference picture allows
  gaps, and both have the same `frame_num` length;
* the `frame_num` is neither the reference picture's nor the next.

With `explode` the slice then returns InvalidData before the decoder changes
anything, so the packet fails as other strict checks make it fail. Without it the
decoder goes on as before.

The count starts again, with nothing compared, at decoder start, at
`avcodec_flush_buffers`, where FFmpeg reinitialises the context for a new size or
format, and after a reference picture that `skip_frame` leaves out.

Side data or a frame flag reach the caller late. Frames leave the decoder in
display order, up to `has_b_frames` packets after their own, so the caller learns
of the gap after it has taken frames that came after it in decoding order. A frame
that `skip_frame` or an error never lets out carries nothing. Both also need a new
public meaning: a new side data type, or a flag that the rest of FFmpeg would then
set in one decoder only.

`explode` alone would make a program that wants the report take every other
refusal that `explode` brings in H.264. The error log lets such a program keep its
present recognition. The InvalidData under `explode` is there because a strict
decoder that logs an error and goes on with stand-in frames would contradict
itself.

The existing check drives the stand-in frames. Changing what it compares with
changes the frames lenient decoding returns.

### Consequences

* Good, because lenient decoding is unchanged: without `bitstream`, `compliant` or
  `explode`, the patch only keeps three numbers per picture.
* Good, because with `bitstream` or `compliant` only the log line is new. The
  frames are the ones FFmpeg 9.0.2 returns.
* Good, because the check uses the set the decoder holds, so it reads
  `frame_num` with the length the decoder uses.
* Good, because one thread and frame threads give the same lines.
* Bad, because a stream joined at a picture other than an IDR picture, with the
  same SPS, is reported. The numbers jump at the join. Players show such a file,
  with errors after the join where pictures depend on frames that were cut away.
* Bad, because some losses stay unseen: a lost non-reference picture, a loss
  before the first reference picture, a loss right before an IDR picture or a new
  SPS with another length or gaps flag, a stream that allows gaps, and a loss of as
  many reference frames as the stream has numbers, or one fewer.
* Neutral, because a reference picture whose slices FFmpeg refuses does not move
  the count either. The picture after it can then be reported, and its frames are
  missing from the output in any case.
* The patch has to be carried across FFmpeg updates like the other five.

## Confirmation

`samples/h264-frame-num-gaps` holds 21 generated streams. Its generator computes
the frames and the gaps from the syntax, without a decoder.
[Its README](../../samples/h264-frame-num-gaps/README.md) describes them. Eight of
them have a gap.

The smoke test decodes each stream with one thread and with three frame threads,
without error recognition, with `bitstream`, and with
`crccheck+buffer+compliant+explode`, and once more with `skip_frame=nointra`:
128 decodes. Without error recognition and with `bitstream` every stream gives the
generator's frames; with `bitstream` FFmpeg logs exactly the generator's gaps.
With `explode` each stream with a gap returns InvalidData, with one thread at the
packet of its first gap. Against release v9.0.2-5, which has patches 0001 to 0005,
32 decodes fail: the 8 streams with a gap, with `bitstream` and `explode`, with one
and three threads. The others give the same result.

Twelve changes to the patch were each built with the ffmpeg program and run over
the samples in the same modes, eight of them before the last stream was added and
four over all 21. The patch as it stands gives no failing result in either set.
Each change made at least one result fail:
leaving out the thread copy, the modulo, the IDR condition, either gaps flag, the
length condition, the equal-number case, the reset under `skip_frame`, the
InvalidData, or `bitstream` from the condition; letting non-reference pictures
move the count; and comparing without any error recognition.

FFmpeg's 197 H.264 conformance streams of its test suite (`fate-suite/h264-conformance`)
were decoded with one thread, with and without the patch, with no error
recognition, with `crccheck+bitstream+buffer` and with
`crccheck+buffer+compliant+explode`. With `debug=pict` none of them shows
FFmpeg's own "Frame num gap" line. Without error recognition and with
`crccheck+bitstream+buffer`, all 197 give the same frames with and without the
patch. The patch logs its line in one stream only, `FM1_BT_B.h264`. That stream
uses flexible macroblock ordering, which FFmpeg does not decode: without the patch
FFmpeg logs about 2,650 other errors for it, a number that varies from run to run
with the threads of the ffmpeg program, and exits with an error. With `explode`,
`FM1_FT_E.264`, which uses flexible macroblock ordering too and logs 539 errors
without the patch, is refused at a gap from 105 to 107. The other 196 give the
same frames with and without the patch.

## More Information

FFmpeg's main branch had the same code on 2026-11-30, at commit
[f45a79f6](https://github.com/FFmpeg/FFmpeg/tree/f45a79f62997ee2ee23611a121ec67325e8a7395):
the [check that logs at the debug level](https://github.com/FFmpeg/FFmpeg/blob/f45a79f62997ee2ee23611a121ec67325e8a7395/libavcodec/h264_slice.c#L1535-L1611),
the [update after every picture](https://github.com/FFmpeg/FFmpeg/blob/f45a79f62997ee2ee23611a121ec67325e8a7395/libavcodec/h264_picture.c#L198-L205),
and [`FF_DECODE_ERROR_MISSING_REFERENCE`](https://github.com/FFmpeg/FFmpeg/blob/f45a79f62997ee2ee23611a121ec67325e8a7395/libavutil/frame.h#L770-L773),
which no decoder sets. A search of the issue trackers and of the ffmpeg-devel
patches on 2026-12-01 found no change that reports a gap to a caller. A
[patch from 2019](https://ffmpeg.org/pipermail/ffmpeg-devel/2019-June/245295.html)
set `decode_error_flags` for decoding errors in the H.264 decoder, so that a caller
could see concealment. The thread argued over whether the flag should name the
cause or the concealment.

Other decoders keep the reference number apart: Chromium's
[`H264Decoder::HandleFrameNumGap`](https://chromium.googlesource.com/chromium/src/+/main/media/gpu/h264_decoder.cc)
and GStreamer's
[`gst_h264_decoder_handle_frame_num_gap`](https://gitlab.freedesktop.org/gstreamer/gstreamer/-/blob/main/subprojects/gst-plugins-bad/gst-libs/gst/codecs/gsth264decoder.c)
compare with the last reference picture.

* [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264), 7.4.3 for the semantics of
  `frame_num`, and 8.2.5.2 for the decoding process for gaps in `frame_num`.
* FFmpeg 9.0.2 `libavcodec/h264_slice.c`, `h264_picture.c`, `h264dec.c`,
  `h264dec.h` and `h264_refs.c`.
