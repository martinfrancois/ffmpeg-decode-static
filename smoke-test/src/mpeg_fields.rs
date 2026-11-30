//! Packet/frame checks for MPEG-2 streams coded as field pictures. The streams, the frames
//! their generator expects and the origin of every value here are described in
//! samples/mpeg-fields/README.md.

use std::path::Path;

use ffmpeg::ffi::{AVDiscard, avcodec_flush_buffers};
use ffmpeg::util::frame::video::Video;
use ffmpeg::{Packet, codec, decoder};
use ffmpeg_next as ffmpeg;

use crate::mpeg_motion::{
    FNV1A64_START, Failure, decode_frames, decode_packets, fnv1a64, open_decoder,
};

/// The number of frames decoded and the FNV-1a 64 of the visible samples of all their
/// planes, or the index of the packet the decoder refused and its error.
type Outcome = Result<(usize, u64), (usize, ffmpeg::Error)>;

/// Whole streams: file, frames and hash from the generator. Strict and lenient recognition
/// both have to decode them to these frames.
const WHOLE: [(&str, usize, u64); 14] = [
    ("top-first.m2v", 9, 0xc8bc_14bb_1f10_a025),
    ("bottom-first.m2v", 9, 0x3a38_5c0d_2b53_8025),
    ("top-first-422.m2v", 9, 0xb174_58ed_f446_1925),
    ("bottom-first-422.m2v", 9, 0x7b7d_a356_4426_8625),
    ("first-frame-two-i-fields.m2v", 9, 0xaee8_3c85_aab2_db25),
    ("p-fields.m2v", 10, 0x9127_2a76_78cf_2625),
    ("skipped.m2v", 11, 0xa0d6_f6cc_a490_d8a5),
    ("open-group.m2v", 13, 0x7b72_df2f_96fa_5825),
    ("fields-and-frames.m2v", 9, 0x5c18_dcfe_fbdc_7da5),
    ("frame-pictures.m2v", 9, 0x9345_f2e2_3600_8d25),
    ("16x8.m2v", 9, 0x2929_ba58_2905_cda5),
    ("dual-prime.m2v", 10, 0x846b_48d4_9d46_efa5),
    (
        "starts-in-open-group-two-i-fields.m2v",
        7,
        0xc1cc_f760_09bb_3da5,
    ),
    (
        "starts-in-open-group-frame-pictures.m2v",
        7,
        0x21ca_bb72_6852_df25,
    ),
];

/// Streams strict recognition has to refuse: file, index of the refused packet, then the
/// frames and hash of lenient decoding. For the streams whose P field of an I frame predicts
/// from the frame before, the lenient values come from the generator, which puts grey where
/// the stream holds no such frame. For the damaged streams they were measured before patch
/// 0005.
const REFUSED: [(&str, usize, usize, u64); 29] = [
    ("later-group-own-parity.m2v", 4, 9, 0x078e_fc05_f9f2_e2a5),
    (
        "later-group-own-parity-after-frame-picture.m2v",
        4,
        9,
        0xc3ae_7a16_2e7a_56a5,
    ),
    (
        "later-group-own-parity-skipped.m2v",
        4,
        9,
        0x078e_fc05_f9f2_e2a5,
    ),
    (
        "later-group-16x8-own-parity.m2v",
        4,
        9,
        0x7094_b22a_fd4a_34e5,
    ),
    ("later-group-dual-prime.m2v", 4, 10, 0x3ef0_524e_464a_6ba5),
    ("slice-missing-first-field.m2v", 1, 9, 0x3c56_ce6e_a0d9_0a65),
    (
        "slice-missing-second-field.m2v",
        2,
        9,
        0xaf19_e590_25a4_5925,
    ),
    ("slice-missing-last-field.m2v", 8, 9, 0xff99_a535_ad14_a425),
    ("no-slices-first-field.m2v", 1, 6, 0x0085_24a0_79ea_4665),
    ("no-slices-last-field.m2v", 8, 8, 0x2173_7f0a_83f4_24a5),
    ("stuffing-in-field.m2v", 1, 9, 0xc8bc_14bb_1f10_a025),
    ("dc-below-zero-in-field.m2v", 4, 9, 0x2be1_8e24_48ec_ea25),
    ("field-ends-in-skip.m2v", 5, 9, 0xeba4_4b03_2cd3_0825),
    ("slice-cut-first-field.m2v", 0, 9, 0x46ee_adaf_be26_4225),
    ("slice-cut-second-field.m2v", 1, 9, 0x3da9_b136_8ed3_9965),
    ("slice-twice-first-field.m2v", 2, 9, 0xc8bc_14bb_1f10_a025),
    ("slice-twice-second-field.m2v", 0, 9, 0xc8bc_14bb_1f10_a025),
    (
        "twice-for-missing-first-field.m2v",
        1,
        9,
        0x7805_4377_bc0f_6765,
    ),
    (
        "twice-for-missing-second-field.m2v",
        2,
        9,
        0xe6a1_4504_c3ad_76a5,
    ),
    ("overlap-first-field.m2v", 0, 9, 0xa979_d9a3_c977_fe25),
    ("overlap-second-field.m2v", 1, 9, 0xc8bc_14bb_1f10_a025),
    (
        "overlap-for-cut-first-field.m2v",
        2,
        9,
        0x2dae_a30b_dee3_21a5,
    ),
    (
        "overlap-for-cut-second-field.m2v",
        0,
        9,
        0x7cd0_b4e0_a7cd_d125,
    ),
    (
        "frame-picture-slice-missing.m2v",
        1,
        9,
        0x269b_503c_d2fb_0c45,
    ),
    ("first-frame-own-parity.m2v", 0, 9, 0x10a0_5f33_4fca_8ca5),
    (
        "first-frame-own-parity-skipped.m2v",
        0,
        9,
        0x10a0_5f33_4fca_8ca5,
    ),
    (
        "first-frame-own-parity-bottom-first.m2v",
        0,
        9,
        0x7587_c3c1_04b5_f825,
    ),
    (
        "first-frame-16x8-own-parity.m2v",
        0,
        9,
        0xc713_74b4_7a4f_d9e5,
    ),
    ("first-frame-dual-prime.m2v", 0, 10, 0x4c08_69a0_016b_efa5),
];

/// How a stream is decoded.
#[derive(Clone, Copy, Debug)]
struct Run {
    threads: usize,
    strict: bool,
    /// Open the decoder with the VCR2 codec tag.
    vcr2: bool,
    packets: Packets,
}

/// How the stream reaches the decoder.
#[derive(Clone, Copy, Debug)]
enum Packets {
    /// Through FFmpeg's demuxer and parser, one frame in each packet.
    Parser,
    /// Every picture in a packet of its own, so the two fields of a frame arrive in two
    /// packets, with no demuxer or parser in between.
    Pictures,
    /// As `Pictures`, with the header of that picture in a packet before its picture coding
    /// extension.
    HeaderAlone(usize),
    /// As `Pictures`, with `skip_frame` set to non-key for the packets from the first of
    /// these to the last.
    SkipNonKey(usize, usize),
    /// As `Pictures`, with the decoder flushed before that packet, as after a seek.
    FlushBefore(usize),
}

const STRICT: Run = Run {
    threads: 1,
    strict: true,
    vcr2: false,
    packets: Packets::Parser,
};

const LENIENT: Run = Run {
    strict: false,
    ..STRICT
};

const fn refused(packet: usize) -> Outcome {
    Err((packet, ffmpeg::Error::InvalidData))
}

fn describe(outcome: &Outcome) -> String {
    match outcome {
        Ok((frames, hash)) => format!("{frames} frames with hash {hash:016x}"),
        Err((packet, error)) => format!("{error:?} at packet {packet}"),
    }
}

/// Splits an elementary stream before the headers of each picture.
fn pictures(stream: &[u8]) -> Vec<&[u8]> {
    let mut pieces = Vec::new();
    let mut start = 0;
    let mut picture_seen = false;
    for at in 0..stream.len().saturating_sub(3) {
        if stream[at..at + 3] != [0, 0, 1] {
            continue;
        }
        let code = stream[at + 3];
        // A picture, sequence or group header ends the piece that holds a picture.
        if picture_seen && matches!(code, 0x00 | 0xb3 | 0xb8) {
            pieces.push(&stream[start..at]);
            start = at;
            picture_seen = false;
        }
        picture_seen |= code == 0x00;
    }
    pieces.push(&stream[start..]);
    pieces
}

fn decode_picture_packets(path: &Path, run: Run, visit: impl FnMut(&Video)) -> Result<(), Failure> {
    let before = |stage, error| Failure {
        stage,
        error,
        packet: 0,
    };
    let stream = std::fs::read(path).map_err(|error| {
        let errno = error.raw_os_error().unwrap_or(0);
        before("read file", ffmpeg::Error::Other { errno })
    })?;
    let codec = decoder::find(codec::Id::MPEG2VIDEO)
        .ok_or_else(|| before("find decoder", ffmpeg::Error::DecoderNotFound))?;
    let context = codec::context::Context::new_with_codec(codec);
    let mut decoder = open_decoder(context, run.threads, run.strict, run.vcr2)
        .map_err(|error| before("open decoder", error))?;
    let mut pieces = pictures(&stream);
    if let Packets::HeaderAlone(picture) = run.packets {
        let piece = *pieces
            .get(picture)
            .ok_or_else(|| before("find picture", ffmpeg::Error::InvalidData))?;
        let extension = piece
            .windows(4)
            .position(|code| code == [0, 0, 1, 0xb5])
            .ok_or_else(|| before("find extension", ffmpeg::Error::InvalidData))?;
        pieces.splice(
            picture..=picture,
            [&piece[..extension], &piece[extension..]],
        );
    }
    // SAFETY: the context outlives the packets, and the decoder is idle while the closure
    // below sets `skip_frame` or flushes it, between two packets.
    let context = unsafe { decoder.as_mut_ptr() };
    let packets = pieces.into_iter().enumerate().map(|(index, piece)| {
        let skip = matches!(run.packets, Packets::SkipNonKey(first, last) if (first..=last).contains(&index));
        let discard = if skip {
            AVDiscard::AVDISCARD_NONKEY
        } else {
            AVDiscard::AVDISCARD_DEFAULT
        };
        unsafe { (*context).skip_frame = discard };
        if matches!(run.packets, Packets::FlushBefore(packet) if packet == index) {
            unsafe { avcodec_flush_buffers(context) };
        }
        Packet::copy(piece)
    });
    decode_packets(&mut decoder, packets, visit)
}

fn decode(path: &Path, run: Run) -> Result<Outcome, Failure> {
    let mut frames = 0;
    let mut hash = FNV1A64_START;
    let visit = |frame: &Video| {
        for plane in 0..frame.planes() {
            let width = frame.plane_width(plane) as usize;
            for row in 0..frame.plane_height(plane) as usize {
                let start = row * frame.stride(plane);
                hash = fnv1a64(hash, &frame.data(plane)[start..start + width]);
            }
        }
        frames += 1;
    };
    let decoded = match run.packets {
        Packets::Parser => decode_frames(path, run.threads, run.strict, run.vcr2, visit),
        _ => decode_picture_packets(path, run, visit),
    };
    match decoded {
        Ok(()) => Ok(Ok((frames, hash))),
        Err(Failure {
            stage: "send packet" | "receive frame",
            error,
            packet,
        }) => Ok(Err((packet, error))),
        Err(failure) => Err(failure),
    }
}

pub fn check(directory: &Path) -> Result<(), String> {
    let directory = directory.join("mpeg-fields");
    let top_first = Ok((9, 0xc8bc_14bb_1f10_a025));
    let frame_pictures = Ok((9, 0x9345_f2e2_3600_8d25));
    // File, how it is decoded, expected outcome.
    let mut cases = Vec::new();
    for (file, frames, hash) in WHOLE {
        cases.push((file, STRICT, Ok((frames, hash))));
        cases.push((file, LENIENT, Ok((frames, hash))));
    }
    for (file, packet, frames, hash) in REFUSED {
        cases.push((file, STRICT, refused(packet)));
        cases.push((file, LENIENT, Ok((frames, hash))));
    }
    // The two B frames before the first I frame predict from a picture before the stream.
    // Strict recognition leaves them out. Lenient decoding keeps showing them when the
    // first frame is an I field and a P field, predicted from grey.
    let open_group = "starts-in-open-group.m2v";
    let without_b_frames = Ok((7, 0x8246_2b48_0fab_bc25));
    cases.push((open_group, STRICT, without_b_frames));
    cases.push((open_group, LENIENT, Ok((9, 0xa5d4_ee45_2186_5fe5))));
    // Slice threads and the VCR2 codec tag keep their behavior: strict recognition still
    // refuses a whole pair of fields there, and frame pictures decode. The decoder swaps the
    // chroma planes for VCR2, so those two hashes are the ones measured before patch 0005.
    let slice_threads = Run {
        threads: 2,
        ..STRICT
    };
    cases.push(("top-first.m2v", slice_threads, refused(0)));
    cases.push(("first-frame-own-parity.m2v", slice_threads, refused(0)));
    cases.push(("frame-pictures.m2v", slice_threads, frame_pictures));
    let lenient_slice_threads = Run {
        threads: 2,
        ..LENIENT
    };
    cases.push(("top-first.m2v", lenient_slice_threads, top_first));
    let vcr2 = Run {
        vcr2: true,
        ..STRICT
    };
    cases.push(("top-first.m2v", vcr2, refused(0)));
    cases.push(("frame-pictures.m2v", vcr2, Ok((9, 0xeb0c_bb38_cded_1025))));
    let lenient_vcr2 = Run {
        vcr2: true,
        ..LENIENT
    };
    cases.push((
        "top-first.m2v",
        lenient_vcr2,
        Ok((9, 0xf228_2134_a701_8925)),
    ));
    // One field in each packet: the check runs for each field, so the packet of the damaged
    // field is the one refused. The stream has 9 frames in 18 packets.
    let field_packets = Run {
        packets: Packets::Pictures,
        ..STRICT
    };
    cases.push(("top-first.m2v", field_packets, top_first));
    cases.push(("slice-missing-first-field.m2v", field_packets, refused(2)));
    cases.push(("slice-missing-last-field.m2v", field_packets, refused(17)));
    cases.push(("no-slices-first-field.m2v", field_packets, refused(2)));
    cases.push(("no-slices-last-field.m2v", field_packets, refused(17)));
    cases.push(("slice-twice-second-field.m2v", field_packets, refused(1)));
    cases.push(("first-frame-own-parity.m2v", field_packets, refused(1)));
    cases.push((open_group, field_packets, without_b_frames));
    // Packet 4 of this stream is a frame picture after four field pictures. Its header
    // alone is not a field picture without slices. The packet after it is the one refused,
    // because FFmpeg takes a picture coding extension only in the packet of its header.
    let header_alone = Run {
        packets: Packets::HeaderAlone(4),
        ..STRICT
    };
    cases.push(("fields-and-frames.m2v", header_alone, refused(5)));
    // Packet 8 is an I field. With its P field and the first field of the next frame
    // skipped, packet 11 is the second P field of a P frame, which may predict from its own
    // parity. Strict recognition has to decode what lenient decoding gives.
    let skipped_fields = Run {
        packets: Packets::SkipNonKey(9, 10),
        ..STRICT
    };
    let after_skipped_fields = Ok((8, 0x0e7e_9b4d_cc2f_b7a5));
    cases.push(("top-first.m2v", skipped_fields, after_skipped_fields));
    let lenient_skipped_fields = Run {
        strict: false,
        ..skipped_fields
    };
    cases.push((
        "top-first.m2v",
        lenient_skipped_fields,
        after_skipped_fields,
    ));
    // A flush before packet 8, the I field that starts the second group, as after a seek
    // to it. The whole stream goes on as lenient decoding does. The P field of that I frame
    // still must not read the frame before, which the decoder no longer holds.
    let after_seek = Run {
        packets: Packets::FlushBefore(8),
        ..STRICT
    };
    let frames_after_seek = Ok((8, 0x5a0a_9858_0e27_7825));
    cases.push(("top-first.m2v", after_seek, frames_after_seek));
    let lenient_after_seek = Run {
        strict: false,
        ..after_seek
    };
    cases.push(("top-first.m2v", lenient_after_seek, frames_after_seek));
    cases.push(("later-group-own-parity.m2v", after_seek, refused(9)));

    let mut failures = Vec::new();
    for (file, run, expected) in cases {
        let actual = decode(&directory.join(file), run);
        if !matches!(&actual, Ok(outcome) if *outcome == expected) {
            let expected = describe(&expected);
            let actual = actual.map_or_else(|failure| format!("{failure:?}"), |o| describe(&o));
            failures.push(format!(
                "cannot validate MPEG field pictures \"{file}\": expected {expected}, got {actual}; {run:?}"
            ));
        }
    }
    if failures.is_empty() {
        Ok(())
    } else {
        Err(failures.join("\n"))
    }
}
