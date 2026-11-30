//! Regression inputs and independent unmodified-decoder hashes are documented in
//! samples/mpeg-motion/README.md. Only packet/frame decoding errors count as refusal.

use std::path::Path;

use ffmpeg::util::frame::video::Video;
use ffmpeg::{Dictionary, Packet, codec, decoder, format, media};
use ffmpeg_next as ffmpeg;

type DecodeResult = Result<(usize, u64), (&'static str, ffmpeg::Error)>;

/// Where decoding stopped: the step, FFmpeg's error and the index of the video packet in
/// hand, which is the number of packets once the end of the stream was sent.
#[derive(Debug)]
pub(super) struct Failure {
    pub stage: &'static str,
    pub error: ffmpeg::Error,
    pub packet: usize,
}

pub(super) const FNV1A64_START: u64 = 14_695_981_039_346_656_037;

pub(super) fn fnv1a64(hash: u64, bytes: &[u8]) -> u64 {
    bytes.iter().fold(hash, |hash, &byte| {
        (hash ^ u64::from(byte)).wrapping_mul(1_099_511_628_211)
    })
}

pub(super) fn decode(path: &Path) -> DecodeResult {
    decode_with_threads(path, 1)
}

pub(super) fn decode_with_threads(path: &Path, threads: usize) -> DecodeResult {
    decode_with_policy(path, threads, true)
}

pub(super) fn decode_with_policy(path: &Path, threads: usize, strict: bool) -> DecodeResult {
    let mut count = 0;
    let mut hash = FNV1A64_START;
    decode_frames(path, threads, strict, false, |frame| {
        for row in 0..frame.height() as usize {
            let start = row * frame.stride(0);
            hash = fnv1a64(hash, &frame.data(0)[start..start + frame.width() as usize]);
        }
        count += 1;
    })
    .map_err(|failure| (failure.stage, failure.error))?;
    Ok((count, hash))
}

/// Decodes the video stream of a file and hands every frame to `visit` in output order.
/// `vcr2` opens the decoder with the VCR2 codec tag, which the strict checks leave alone.
pub(super) fn decode_frames(
    path: &Path,
    threads: usize,
    strict: bool,
    vcr2: bool,
    visit: impl FnMut(&Video),
) -> Result<(), Failure> {
    let before = |stage| {
        move |error| Failure {
            stage,
            error,
            packet: 0,
        }
    };
    let mut input = format::input(path).map_err(before("open input"))?;
    let stream = input
        .streams()
        .best(media::Type::Video)
        .ok_or(ffmpeg::Error::StreamNotFound)
        .map_err(before("find video"))?;
    let index = stream.index();
    let context = codec::context::Context::from_parameters(stream.parameters())
        .map_err(before("read parameters"))?;
    let mut decoder =
        open_decoder(context, threads, strict, vcr2).map_err(before("open decoder"))?;
    let packets = input
        .packets()
        .filter(|(stream, _)| stream.index() == index)
        .map(|(_, packet)| packet);
    decode_packets(&mut decoder, packets, visit)
}

/// Opens the decoder the context names with the options every MPEG check uses.
pub(super) fn open_decoder(
    mut context: codec::context::Context,
    threads: usize,
    strict: bool,
    vcr2: bool,
) -> Result<decoder::Video, ffmpeg::Error> {
    if vcr2 {
        unsafe { (*context.as_mut_ptr()).codec_tag = u32::from_le_bytes(*b"VCR2") };
    }
    let codec = decoder::find(context.id()).ok_or(ffmpeg::Error::DecoderNotFound)?;
    let mut options = Dictionary::new();
    options.set("idct", "simple");
    options.set("flags", "+bitexact");
    options.set("threads", &threads.to_string());
    options.set("thread_type", "slice");
    options.set(
        "err_detect",
        if strict {
            "+crccheck+buffer+compliant+explode"
        } else {
            "0"
        },
    );
    context
        .decoder()
        .open_as_with(codec, options)
        .and_then(|opened| opened.video())
}

/// Sends the packets to an opened decoder and hands every frame to `visit` in output order.
pub(super) fn decode_packets(
    decoder: &mut decoder::Video,
    packets: impl Iterator<Item = Packet>,
    mut visit: impl FnMut(&Video),
) -> Result<(), Failure> {
    let mut packet = 0;
    let mut drain = |decoder: &mut decoder::Video| -> Result<(), ffmpeg::Error> {
        let mut frame = Video::empty();
        loop {
            match decoder.receive_frame(&mut frame) {
                Ok(()) => visit(&frame),
                Err(ffmpeg::Error::Eof) => return Ok(()),
                Err(ffmpeg::Error::Other { errno }) if errno == ffmpeg::error::EAGAIN => {
                    return Ok(());
                }
                Err(error) => return Err(error),
            }
        }
    };
    let at = |stage, packet| {
        move |error| Failure {
            stage,
            error,
            packet,
        }
    };
    for data in packets {
        decoder
            .send_packet(&data)
            .map_err(at("send packet", packet))?;
        drain(decoder).map_err(at("receive frame", packet))?;
        packet += 1;
    }
    decoder.send_eof().map_err(at("send EOF", packet))?;
    drain(decoder).map_err(at("receive frame", packet))
}

pub fn check(directory: &Path) -> Result<(), String> {
    // The normal twins must decode completely with unchanged visible luma.
    for (file, expected) in [
        ("mpeg1-valid.m1v", 0x2965_2733_3e1e_d1b7),
        ("mpeg2-valid.m2v", 0xf9c7_804f_d81d_24fc),
    ] {
        match decode(&directory.join("mpeg-motion").join(file)) {
            Ok((30, hash)) if hash == expected => {}
            result => {
                return Err(format!(
                    "cannot validate MPEG control \"{file}\": expected 30 frames and luma hash {expected:016x}, got {result:?}"
                ));
            }
        }
    }
    for file in ["mpeg1-invalid.m1v", "mpeg2-invalid.m2v"] {
        match decode(&directory.join("mpeg-motion").join(file)) {
            Err(("send packet" | "receive frame", ffmpeg::Error::InvalidData)) => {}
            result => {
                return Err(format!(
                    "cannot validate MPEG refusal \"{file}\": expected a packet or frame InvalidData error, got {result:?}"
                ));
            }
        }
    }
    Ok(())
}
