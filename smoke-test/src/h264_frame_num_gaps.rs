//! Checks for the frame_num gaps that patch 0006 reports.
//! samples/h264-frame-num-gaps/README.md says where the frame counts, hashes and gaps come from.

use std::ffi::{CStr, c_char, c_int, c_void};
use std::mem;
use std::path::Path;
use std::sync::{Mutex, PoisonError};

use ffmpeg::{Dictionary, codec, decoder, ffi, format, media};
use ffmpeg_next as ffmpeg;

use crate::mpeg_motion::{FNV1A64_START, Failure, decode_packets, fnv1a64};

/// File, frames, hash of the luma rows, and each gap a strict decoder reports: the picture,
/// counted from 0 in decoding order, the frame_num found and the one of the last reference
/// picture before it.
type Stream = (&'static str, usize, u64, &'static [(usize, u32, u32)]);

const STREAMS: [Stream; 21] = [
    ("fields-lost.h264", 3, 0x8df2_92c3_e3ad_8e25, &[(4, 3, 1)]),
    ("fields.h264", 3, 0x8df2_92c3_e3ad_8e25, &[]),
    ("gaps-allowed-from-now.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    ("gaps-allowed.h264", 4, 0x1643_e8d8_bac0_9d25, &[]),
    (
        "gaps-no-longer-allowed-lost.h264",
        5,
        0xe670_5d94_c8fc_3125,
        &[(4, 11, 9)],
    ),
    ("gaps-no-longer-allowed.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    ("intra-after-p.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    ("lost-non-reference.h264", 4, 0x1643_e8d8_bac0_9d25, &[]),
    (
        "lost-reference-after-non-reference.h264",
        5,
        0xe670_5d94_c8fc_3125,
        &[(3, 3, 1), (4, 3, 1)],
    ),
    (
        "lost-reference.h264",
        5,
        0xe670_5d94_c8fc_3125,
        &[(3, 4, 2)],
    ),
    ("mmco5-lost.h264", 5, 0xe670_5d94_c8fc_3125, &[(3, 2, 0)]),
    ("mmco5.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    (
        "new-frame-num-length-lost.h264",
        5,
        0xe670_5d94_c8fc_3125,
        &[(4, 22, 20)],
    ),
    ("new-frame-num-length.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    ("second-idr.h264", 7, 0x7dcd_546a_0b2f_b225, &[]),
    (
        "starts-without-idr-lost.h264",
        4,
        0x1643_e8d8_bac0_9d25,
        &[(3, 7, 5)],
    ),
    ("starts-without-idr.h264", 4, 0x1643_e8d8_bac0_9d25, &[]),
    ("whole-non-reference.h264", 6, 0xb4f8_31e6_7515_2e25, &[]),
    ("whole.h264", 5, 0xe670_5d94_c8fc_3125, &[]),
    ("wrap-lost.h264", 18, 0x490b_7a70_b300_a025, &[(16, 1, 15)]),
    ("wrap.h264", 18, 0x490b_7a70_b300_a025, &[]),
];

/// The error detection of each run: none, the check alone, and strict decoding.
const LENIENT: &str = "0";
const BITSTREAM: &str = "+bitstream";
const STRICT: &str = "+crccheck+buffer+compliant+explode";

/// A stream whose P pictures `skip_frame` leaves out, with the I picture after them: the frames
/// and the hash of the IDR and the I picture. The check has no reference picture to count from
/// when the I picture comes, so it reports nothing.
const SKIPPED: Stream = ("intra-after-p.h264", 2, 0x8713_3acc_0866_9025, &[]);

pub fn check(directory: &Path) -> Result<(), String> {
    // SAFETY: the compiler takes the type of the callback's last parameter from the declaration
    // of `av_log_set_callback`, and the callback only locks a mutex. FFmpeg's own callback comes
    // back below, for the other checks.
    unsafe { ffi::av_log_set_callback(Some(callback)) };
    let result = check_streams(&directory.join("h264-frame-num-gaps"));
    // SAFETY: as above, with the callback FFmpeg starts with.
    unsafe { ffi::av_log_set_callback(Some(ffi::av_log_default_callback)) };
    result
}

fn check_streams(directory: &Path) -> Result<(), String> {
    let mut failures = Vec::new();
    for threads in [1, 3] {
        let (file, frames, hash, _) = SKIPPED;
        let decoded = decode(&directory.join(file), threads, STRICT, "nointra");
        if !matches!(&decoded, (Ok(found), lines) if *found == (frames, hash) && lines.is_empty()) {
            failures.push(format!(
                "cannot validate H.264 frame_num gaps \"{file}\" with skip_frame=nointra: \
                 expected {frames} frames with the luma hash {hash:016x} and no error, got \
                 {decoded:?}; threads={threads}"
            ));
        }
    }
    for (file, frames, hash, gaps) in STREAMS {
        let expected_lines: Vec<String> = gaps
            .iter()
            .map(|&(_, found, previous)| {
                format!("Frame num gap: frame_num {found} after reference frame_num {previous}")
            })
            .collect();
        // Frame threads take the state of the picture before from another thread.
        for threads in [1, 3] {
            for detection in [LENIENT, BITSTREAM, STRICT] {
                let (result, lines) = decode(&directory.join(file), threads, detection, "default");
                let refused = detection == STRICT && !gaps.is_empty();
                let decoded_as_expected = match &result {
                    Ok(decoded) => !refused && *decoded == (frames, hash),
                    // With one thread the packet of the first gap's picture fails. Each
                    // picture of these streams is a packet of its own.
                    Err(failure) => {
                        refused
                            && failure.error == ffmpeg::Error::InvalidData
                            && (threads > 1 || failure.packet == gaps[0].0)
                    }
                };
                let logged_as_expected = match detection {
                    LENIENT => lines.is_empty(),
                    BITSTREAM => lines == expected_lines,
                    // Strict decoding stops at the first gap and logs what failed after it.
                    _ => lines.first() == expected_lines.first(),
                };
                if !decoded_as_expected || !logged_as_expected {
                    failures.push(format!(
                        "cannot validate H.264 frame_num gaps \"{file}\": expected {frames} \
                         frames with the luma hash {hash:016x} and the errors \
                         {expected_lines:?}, refused: {refused}; got {result:?} and {lines:?}; \
                         err_detect={detection}; threads={threads}"
                    ));
                }
            }
        }
    }
    if failures.is_empty() {
        Ok(())
    } else {
        Err(failures.join("\n"))
    }
}

/// Decodes a stream with frame threads, the given error detection and `skip_frame`. Gives the
/// frames and the hash of their luma rows, and every line FFmpeg logged at the error level while
/// it decoded.
fn decode(
    path: &Path,
    threads: usize,
    detection: &str,
    skip: &str,
) -> (Result<(usize, u64), Failure>, Vec<String>) {
    let mut count = 0;
    let mut hash = FNV1A64_START;
    let result = (|| {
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
        let codec = decoder::find(context.id())
            .ok_or(ffmpeg::Error::DecoderNotFound)
            .map_err(before("find decoder"))?;
        let mut options = Dictionary::new();
        options.set("threads", &threads.to_string());
        options.set("thread_type", "frame");
        options.set("err_detect", detection);
        options.set("skip_frame", skip);
        let mut decoder = context
            .decoder()
            .open_as_with(codec, options)
            .and_then(|opened| opened.video())
            .map_err(before("open decoder"))?;
        // What the probe of the file logged is not this decoder's.
        take_lines();
        let packets = input
            .packets()
            .filter(|(stream, _)| stream.index() == index)
            .map(|(_, packet)| packet);
        decode_packets(&mut decoder, packets, |frame| {
            for row in 0..frame.height() as usize {
                let start = row * frame.stride(0);
                hash = fnv1a64(hash, &frame.data(0)[start..start + frame.width() as usize]);
            }
            count += 1;
        })
    })();
    (result.map(|()| (count, hash)), take_lines())
}

/// The lines FFmpeg logged at the error level since the last call.
static LINES: Mutex<Vec<String>> = Mutex::new(Vec::new());

fn take_lines() -> Vec<String> {
    mem::take(&mut *LINES.lock().unwrap_or_else(PoisonError::into_inner))
}

/// The type of `av_log_format_line2` with C's `va_list` left open, see [`callback`].
type FormatLine<V> = unsafe extern "C" fn(
    *mut c_void,
    c_int,
    *const c_char,
    V,
    *mut c_char,
    c_int,
    *mut c_int,
) -> c_int;

/// Keeps each line at the error level or worse. `V` is C's `va_list`, whose Rust type differs
/// between platforms; [`check`] fixes it to what the bindings declare.
///
/// # Safety
///
/// FFmpeg must be the caller, with a format string and the arguments it asks for.
unsafe extern "C" fn callback<V>(
    context: *mut c_void,
    level: c_int,
    format: *const c_char,
    arguments: V,
) {
    if level < 0 || (level & 0xff) > ffi::AV_LOG_ERROR {
        return;
    }
    // SAFETY: `av_log_format_line2` takes the same C `va_list` in the fourth place that the
    // callback gets in its last, and both Rust types come from one run of the binding generator.
    let format_line: FormatLine<V> =
        unsafe { mem::transmute(ffi::av_log_format_line2 as *const ()) };
    let mut line = [0 as c_char; 1024];
    // 0 leaves out the "[name @ address]" prefix.
    let mut print_prefix: c_int = 0;
    // SAFETY: the first four arguments are FFmpeg's, `line` is writable for its length, and
    // FFmpeg ends what it writes with a zero byte inside that length.
    let text = unsafe {
        format_line(
            context,
            level,
            format,
            arguments,
            line.as_mut_ptr(),
            line.len() as c_int,
            &raw mut print_prefix,
        );
        CStr::from_ptr(line.as_ptr())
            .to_string_lossy()
            .trim()
            .to_owned()
    };
    LINES
        .lock()
        .unwrap_or_else(PoisonError::into_inner)
        .push(text);
}
