//! Packet/frame checks for macroblock syntax that the standards forbid.
//! samples/mpeg-macroblock-syntax/README.md says where the frame counts and hashes come from.

use std::path::Path;

use crate::mpeg_motion::decode_with_policy;

/// File, frames, hash of the visible luma, and whether strict decoding refuses the stream.
const STREAMS: [(&str, usize, u64, bool); 47] = [
    ("dc-1024-10-bit.m2v", 2, 0xfb55_5b4b_7683_b6a5, true),
    ("dc-256.m1v", 2, 0xfb55_5b4b_7683_b6a5, true),
    ("dc-256.m2v", 2, 0xfb55_5b4b_7683_b6a5, true),
    ("dc-below-lowest.m1v", 2, 0xcdb8_a994_8375_e725, true),
    ("dc-edges-10-bit.m2v", 2, 0x2405_7bac_4388_92e5, false),
    ("dc-edges.m1v", 2, 0x2405_7bac_4388_92e5, false),
    ("dc-edges.m2v", 2, 0x2405_7bac_4388_92e5, false),
    ("dc-lowest.m1v", 2, 0xcdb8_a994_8375_e725, false),
    ("dc-minus-one-10-bit.m2v", 2, 0x3c99_ea25_be94_af25, true),
    ("dc-minus-one.m1v", 2, 0x3c99_ea25_be94_af25, false),
    ("dc-minus-one.m2v", 2, 0x3c99_ea25_be94_af25, true),
    ("dc-size-9.m1v", 2, 0xb0da_54a1_6063_42e5, true),
    ("dc-size-9.m2v", 2, 0xb0da_54a1_6063_42e5, true),
    ("dual-prime-b-backward.m2v", 3, 0x6b26_1d26_e490_beb5, true),
    ("dual-prime-b-both.m2v", 3, 0x019b_93bb_f39e_32a5, true),
    ("dual-prime-b-forward.m2v", 3, 0xc837_f83d_818a_d6a5, true),
    ("dual-prime-p-before-b.m2v", 3, 0x3c93_bc5b_3090_6f85, false),
    ("dual-prime-p.m2v", 2, 0xc97a_c40d_4eda_00a5, false),
    ("frame-b-backward.m2v", 3, 0x37b8_96b5_806a_0325, false),
    ("frame-b-both.m2v", 3, 0x461d_f685_b558_6f25, false),
    ("frame-b-forward.m2v", 3, 0x3b59_cd11_1e95_6125, false),
    ("frame-p.m2v", 2, 0xd1a2_0701_0d36_8b25, false),
    ("skip-inside-row-b.m1v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("skip-inside-row-b.m2v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("skip-inside-row-p.m1v", 2, 0xa31b_ddff_84c4_8325, false),
    ("skip-inside-row-p.m2v", 2, 0xa31b_ddff_84c4_8325, false),
    ("skip-over-row-end-p.m1v", 2, 0xa31b_ddff_84c4_8325, false),
    (
        "skip-past-picture-end-b.m1v",
        3,
        0xe940_6e5e_1fa1_7d25,
        true,
    ),
    (
        "skip-past-picture-end-b.m2v",
        3,
        0xe940_6e5e_1fa1_7d25,
        true,
    ),
    (
        "skip-past-picture-end-p.m1v",
        2,
        0xa31b_ddff_84c4_8325,
        true,
    ),
    (
        "skip-past-picture-end-p.m2v",
        2,
        0xa31b_ddff_84c4_8325,
        true,
    ),
    ("skip-to-picture-end-b.m1v", 3, 0xe940_6e5e_1fa1_7d25, true),
    ("skip-to-picture-end-b.m2v", 3, 0xe940_6e5e_1fa1_7d25, true),
    ("skip-to-picture-end-p.m1v", 2, 0xa31b_ddff_84c4_8325, true),
    ("skip-to-picture-end-p.m2v", 2, 0xa31b_ddff_84c4_8325, true),
    ("stuffing-first-b.m1v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("stuffing-first-b.m2v", 3, 0xe940_6e5e_1fa1_7d25, true),
    ("stuffing-first-p.m1v", 2, 0xa31b_ddff_84c4_8325, false),
    ("stuffing-first-p.m2v", 2, 0xa31b_ddff_84c4_8325, true),
    ("stuffing-later-b.m1v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("stuffing-later-b.m2v", 3, 0xe940_6e5e_1fa1_7d25, true),
    ("stuffing-later-p.m1v", 2, 0xa31b_ddff_84c4_8325, false),
    ("stuffing-later-p.m2v", 2, 0xa31b_ddff_84c4_8325, true),
    ("stuffing-none-b.m1v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("stuffing-none-b.m2v", 3, 0xe940_6e5e_1fa1_7d25, false),
    ("stuffing-none-p.m1v", 2, 0xa31b_ddff_84c4_8325, false),
    ("stuffing-none-p.m2v", 2, 0xa31b_ddff_84c4_8325, false),
];

pub fn check(directory: &Path) -> Result<(), String> {
    let directory = directory.join("mpeg-macroblock-syntax");
    let mut failures = Vec::new();
    for (file, frames, hash, refused) in STREAMS {
        // Two threads split every picture that has a slice for each macroblock row. The P
        // picture of skip-over-row-end-p.m1v is one slice, which one thread decodes.
        for threads in 1..=2 {
            for strict in [true, false] {
                let actual = decode_with_policy(&directory.join(file), threads, strict);
                let matches = match &actual {
                    Err(("send packet" | "receive frame", ffmpeg_next::Error::InvalidData)) => {
                        strict && refused
                    }
                    Ok(decoded) => !(strict && refused) && *decoded == (frames, hash),
                    Err(_) => false,
                };
                if !matches {
                    let expected = if strict && refused {
                        "InvalidData for a packet or frame".to_owned()
                    } else {
                        format!("{frames} frames with the luma hash {hash:016x}")
                    };
                    failures.push(format!(
                        "cannot validate MPEG macroblock syntax \"{file}\": expected {expected}, got {actual:?}; strict={strict}; threads={threads}"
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
