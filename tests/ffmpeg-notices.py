#!/usr/bin/env python3
"""Check scripts/ffmpeg-notices.py on small built trees in the forms GCC, nasm and MSVC write."""
import hashlib
import importlib.util
import re
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("notices", REPO / "scripts" / "ffmpeg-notices.py")
notices = importlib.util.module_from_spec(SPEC)
sys.dont_write_bytecode = True
SPEC.loader.exec_module(notices)

LGPL = """/*
 * This file is part of FFmpeg.
 *
 * FFmpeg is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 */
int lgpl;
"""
GPL = """/*
 * FFmpeg is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */
"""
ISC_IN_ASM = """;* Copyright (C) 2005 somebody
;*
;* Permission to use, copy, modify, and/or distribute this software for any
;* purpose with or without fee is hereby granted.
"""
BSD = """/*
 * Copyright (c) 2013 somebody
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted.
 */"""
IJG = """/*
 * This file is part of the Independent JPEG Group's software.
 * Permission is hereby granted to use, copy, modify, and distribute this
 * software (or portions thereof) for any purpose, without fee.
 */"""
LGPL_COMMENT = LGPL[: LGPL.index("*/") + 2]
UNKNOWN = """/*
 * Licensed under the Example Public Licence 1.0.
 */
"""


class Tree:
    """A built FFmpeg source directory with objects and their dependency files."""

    def __init__(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "ffmpeg"
        self.root.mkdir()
        self.out = Path(self.temporary.name) / "NOTICES.txt"

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, newline="\n")
        return path

    def object(self, name, depends):
        self.file(name, "")
        if depends is not None:
            self.file(name[: -len(".o")] + ".d", depends)

    def run(self):
        return notices.write_notices(str(self.root), str(self.out))

    def sections(self):
        """The notices file as (path, notice) pairs after its introduction."""
        parts = self.out.read_text().split("\n\n\n")
        pairs = []
        for part in parts[1:]:
            name, rule, notice = part.split("\n", 2)
            self.assert_rule(name, rule)
            pairs.append((name, notice.strip("\n")))
        return parts[0], pairs

    @staticmethod
    def assert_rule(name, rule):
        if rule != "-" * len(name):
            raise AssertionError(f"{name} is not underlined: {rule!r}")


class Notices(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()
        self.addCleanup(self.tree.temporary.cleanup)

    def refusal(self):
        with self.assertRaises(SystemExit) as refusal:
            self.tree.run()
        return str(refusal.exception)

    def test_writes_the_whole_notice_of_an_include_named_by_a_continued_gcc_line(self):
        self.tree.file("libavcodec/a.c", LGPL)
        self.tree.file("libavcodec/jrevdct.c", IJG + "\nint idct;\n")
        self.tree.object("libavcodec/a.o", "libavcodec/a.o: libavcodec/a.c \\\n libavcodec/jrevdct.c\n")
        self.assertEqual(self.tree.run(), "ffmpeg-notices: read 2 files, wrote 1 notices")
        introduction, sections = self.tree.sections()
        self.assertTrue(
            introduction.endswith(
                "\n\nThis software is based in part on the work of the Independent JPEG Group."
            ),
            introduction,
        )
        self.assertEqual(sections, [("libavcodec/jrevdct.c", IJG)])

    def test_writes_the_whole_notice_of_an_asm_include_in_nasm_form(self):
        self.tree.file("libavutil/x86/x86inc.asm", ISC_IN_ASM + "%define x 1\n")
        self.tree.file("libavcodec/x86/b.asm", "; nothing\n")
        self.tree.object(
            "libavcodec/x86/b.o",
            "libavcodec/x86/b.o : libavcodec/x86/b.asm libavutil/x86/x86inc.asm\n",
        )
        self.tree.run()
        introduction, sections = self.tree.sections()
        self.assertEqual(sections, [("libavutil/x86/x86inc.asm", ISC_IN_ASM.rstrip("\n"))])
        self.assertNotIn("Independent JPEG Group", introduction)

    def test_writes_the_header_and_the_permissive_part_of_a_file_also_under_the_lgpl(self):
        self.tree.file("libavcodec/c.c", LGPL + "\n" + BSD + "\n")
        self.tree.object("libavcodec/c.o", "libavcodec/c.o: libavcodec/c.c\n")
        self.tree.run()
        _, sections = self.tree.sections()
        self.assertEqual(sections, [("libavcodec/c.c", LGPL_COMMENT + "\n\n" + BSD)])

    def test_finds_a_grant_far_down_the_file(self):
        grant = "/*\n * Permission is hereby granted, free of charge.\n */"
        self.tree.file("libavutil/far.c", LGPL + "\n" * 300 + grant + "\n")
        self.tree.object("libavutil/far.o", "libavutil/far.o: libavutil/far.c\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavutil/far.c", LGPL_COMMENT + "\n\n" + grant)])

    def test_finds_a_grant_on_the_opening_line_of_a_comment(self):
        grant = "/* Permission is hereby granted, free of charge. */"
        self.tree.file("libavutil/one.c", grant + "\nint x;\n")
        self.tree.object("libavutil/one.o", "libavutil/one.o: libavutil/one.c\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavutil/one.c", grant)])

    def test_keeps_a_copyright_line_in_a_comment_between_the_first_and_the_grant(self):
        first = "/* An example file. */"
        copyright = "// Copyright 2020 Alice"
        grant = "/* Permission is hereby granted, free of charge. */"
        between = "/* Nothing to keep. */"
        self.tree.file("libavutil/three.c", "\n".join([first, between, copyright, grant, "int x;"]))
        self.tree.object("libavutil/three.o", "libavutil/three.o: libavutil/three.c\n")
        self.tree.run()
        self.assertEqual(
            self.tree.sections()[1], [("libavutil/three.c", "\n\n".join([first, copyright, grant]))]
        )

    def test_adds_the_notice_of_the_code_a_file_says_it_is_based_on(self):
        cases = [
            (
                "libavutil/sha.c",
                "based on BSD-licensed SHA-2 code by Aaron D. Gifford",
                "Written by Aaron D. Gifford <me@aarongifford.com>",
                "SUCH DAMAGE.",
            ),
            (
                "libavcodec/dsd.c",
                "Adapted from BSD licensed dsd2pcm code",
                "Copyright 2009, 2011 Sebastian Gesemann. All rights reserved.",
                "or implied, of Sebastian Gesemann.",
            ),
        ]
        for name, credit, _, _ in cases:
            comment = LGPL_COMMENT.replace(" * This file", f" * {credit}\n * This file")
            self.tree.file(name, "\n" * 300 + comment + "\nint code;\n")
            self.tree.object(name[:-2] + ".o", f"{name[:-2]}.o: {name}\n")
        self.tree.run()
        sections = dict(self.tree.sections()[1])
        for name, credit, first, last in cases:
            own, upstream = sections[name].split("\n\n", 1)
            self.assertIn(credit, own)
            self.assertTrue(upstream.startswith(first) and upstream.endswith(last), upstream)

    def test_keeps_the_upstream_notices_unchanged(self):
        # The digests of the texts cut from the upstream files that notices/README.md names.
        self.assertEqual(
            {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in (REPO / "notices").glob("*.txt")
            },
            {
                "dsd2pcm-sebastian-gesemann.txt": "8c00112e1e5e005f88e2cac0a787aaa8c44fa86b68f249ffd11358c489868938",
                "sha2-aaron-gifford.txt": "ca09e5c8542ff7dd7185da2ff1d2cb04a08b3798775bb628aaf458a954ed0da2",
            },
        )

    def test_refuses_a_credit_of_code_whose_notice_it_does_not_have(self):
        self.tree.file("libavutil/late.c", LGPL + "/* based on MIT licensed code by Carol */\n")
        self.tree.object("libavutil/late.o", "libavutil/late.o: libavutil/late.c\n")
        self.assertIn("libavutil/late.c is based on code whose notice is not in notices/", self.refusal())

    def test_writes_one_section_per_file_in_path_order(self):
        self.tree.file("libavutil/b.c", BSD + "\n")
        self.tree.file("libavutil/a.c", ISC_IN_ASM.replace(";*", " *").join(["/*\n", " */"]) + "\n")
        self.tree.object("libavutil/b.o", "libavutil/b.o: libavutil/b.c\n")
        self.tree.object("libavutil/a.o", "libavutil/a.o: libavutil/a.c\n")
        self.assertEqual(self.tree.run(), "ffmpeg-notices: read 2 files, wrote 2 notices")
        self.assertEqual([name for name, _ in self.tree.sections()[1]], ["libavutil/a.c", "libavutil/b.c"])

    def test_refuses_a_grant_outside_a_comment_even_beside_one_inside(self):
        self.tree.file("libavutil/s.c", BSD + '\nconst char *s = "Redistribution and use";\n')
        self.tree.object("libavutil/s.o", "libavutil/s.o: libavutil/s.c\n")
        self.assertIn("libavutil/s.c has a grant outside its comments", self.refusal())

    def test_reads_msvc_lines_with_absolute_paths(self):
        bsd = self.tree.file("libavutil/bsd.h", BSD + "\n")
        self.tree.file("libavutil/d.c", LGPL)
        self.tree.object("libavutil/d.o", f"libavutil/d.o: {bsd.resolve().as_posix()}\n")
        self.tree.run()
        _, sections = self.tree.sections()
        self.assertEqual(sections, [("libavutil/bsd.h", BSD)])

    def test_reads_the_source_beside_an_object_that_msvc_leaves_out(self):
        self.tree.file("libavutil/config.h", "#define X 1\n")
        self.tree.file("libavutil/zero.c", BSD + "\n")
        self.tree.object("libavutil/zero.o", "libavutil/zero.o: libavutil/config.h\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavutil/zero.c", BSD)])

    def test_reads_an_msvc_object_whose_dependency_file_names_only_system_headers(self):
        system = Path(self.tree.temporary.name) / "include" / "stdint.h"
        system.parent.mkdir()
        system.write_text("")
        self.tree.file("libavutil/log2_tab.c", BSD + "\n")
        self.tree.object("libavutil/log2_tab.o", f"libavutil/log2_tab.o: {system.as_posix()}\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavutil/log2_tab.c", BSD)])

    def test_refuses_the_gpl(self):
        self.tree.file("libavutil/aarch64/crc.S", GPL)
        self.tree.object("libavutil/aarch64/crc.o", "libavutil/aarch64/crc.o: libavutil/aarch64/crc.S\n")
        self.assertIn("libavutil/aarch64/crc.S names the GPL", self.refusal())

    def test_refuses_the_gpl_by_its_short_name(self):
        self.tree.file("libavutil/short.c", LGPL + "/* Parts of this file are GPLv2+. */\n")
        self.tree.object("libavutil/short.o", "libavutil/short.o: libavutil/short.c\n")
        self.assertIn("libavutil/short.c names the GPL", self.refusal())

    def test_reads_a_file_that_names_the_gpl_as_reviewed_while_its_text_is_unchanged(self):
        text = LGPL + "/* Based on GPL code whose author allowed the LGPL. */\n"
        self.tree.file("libavutil/allowed.c", text)
        self.tree.object("libavutil/allowed.o", "libavutil/allowed.o: libavutil/allowed.c\n")
        digest = hashlib.sha256(text.encode()).hexdigest()
        with mock.patch.dict(notices.REVIEWED, {"libavutil/allowed.c": (digest, "read")}):
            self.assertEqual(self.tree.run(), "ffmpeg-notices: read 1 files, wrote 0 notices")
            self.tree.file("libavutil/allowed.c", text + "int changed;\n")
            self.assertIn("libavutil/allowed.c changed since a person read it", self.refusal())

    def test_refuses_the_gpl_beside_the_lgpl(self):
        self.tree.file("libavutil/e.c", LGPL + "/* SPDX-License-Identifier: GPL-2.0-only */\n")
        self.tree.object("libavutil/e.o", "libavutil/e.o: libavutil/e.c\n")
        self.assertIn("libavutil/e.c names the GPL", self.refusal())

    def test_writes_the_spdx_line_with_the_grant_and_refuses_one_without(self):
        spdx = "// SPDX-License-Identifier: BSD-2-Clause"
        self.tree.file("libavutil/spdx.c", BSD + "\nint a;\n" + spdx + "\n")
        self.tree.object("libavutil/spdx.o", "libavutil/spdx.o: libavutil/spdx.c\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavutil/spdx.c", BSD + "\n\n" + spdx)])
        self.tree.file("libavutil/bare.c", LGPL + "/* SPDX-License-Identifier: MIT */\n")
        self.tree.object("libavutil/bare.o", "libavutil/bare.o: libavutil/bare.c\n")
        self.assertIn(
            "libavutil/bare.c has a permissive SPDX identifier without the licence text", self.refusal()
        )

    def test_refuses_the_lgpl_2_1_only_in_words(self):
        self.tree.file("libavutil/words.c", "/* GNU Lesser General Public License, version 2.1 only */\n")
        self.tree.object("libavutil/words.o", "libavutil/words.o: libavutil/words.c\n")
        self.assertIn("libavutil/words.c is under the LGPL version 2.1 only", self.refusal())

    def test_refuses_a_source_directory_whose_path_holds_a_space(self):
        spaced = Path(self.tree.temporary.name) / "with space"
        spaced.mkdir()
        with self.assertRaises(SystemExit) as refusal:
            notices.write_notices(str(spaced), str(self.tree.out))
        self.assertIn("holds a space", str(refusal.exception))

    def test_refuses_the_lgpl_2_1_without_later_versions(self):
        self.tree.file("libavutil/only.c", "/* SPDX-License-Identifier: LGPL-2.1-only */\n")
        self.tree.object("libavutil/only.o", "libavutil/only.o: libavutil/only.c\n")
        self.assertIn("libavutil/only.c has the SPDX identifier LGPL-2.1-only", self.refusal())

    def test_writes_a_notice_that_only_asks_to_keep_the_copyright(self):
        sox = """/*
 * Copyright (c) 2000 Somebody.
 * This source code is freely redistributable and may be used for any purpose.
 * This copyright notice must be maintained.
 */"""
        self.tree.file("libavfilter/af_earwax.c", sox + "\n")
        self.tree.object("libavfilter/af_earwax.o", "libavfilter/af_earwax.o: libavfilter/af_earwax.c\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavfilter/af_earwax.c", sox)])

    def test_refuses_an_spdx_identifier_it_does_not_accept(self):
        self.tree.file("libavutil/apache.c", LGPL + "/* SPDX-License-Identifier: Apache-2.0 */\n")
        self.tree.object("libavutil/apache.o", "libavutil/apache.o: libavutil/apache.c\n")
        self.assertIn("libavutil/apache.c has the SPDX identifier Apache-2.0", self.refusal())

    def test_refuses_the_lgpl_version_3(self):
        self.tree.file("libavutil/f.c", LGPL.replace("version 2.1 of", "version 3 of"))
        self.tree.file("libavutil/f3.c", "/* GNU Lesser General Public License, version 3 */\n")
        self.tree.object("libavutil/f.o", "libavutil/f.o: libavutil/f.c libavutil/f3.c\n")
        refusal = self.refusal()
        self.assertIn("libavutil/f.c is under the LGPL version 3", refusal)
        self.assertIn("libavutil/f3.c is under the LGPL version 3", refusal)

    def test_refuses_a_grant_for_noncommercial_use_only(self):
        self.tree.file("libavutil/g.c", "/* Permission is hereby granted for noncommercial use. */\n")
        self.tree.file("libavutil/g2.c", "/* Redistribution and use are prohibited. */\n")
        self.tree.object("libavutil/g.o", "libavutil/g.o: libavutil/g.c libavutil/g2.c\n")
        refusal = self.refusal()
        self.assertIn("libavutil/g.c has a comment that may limit the use of a grant", refusal)
        self.assertIn("libavutil/g2.c has a comment that may limit the use of a grant", refusal)

    def test_refuses_a_restriction_in_another_comment_than_the_grant(self):
        self.tree.file("libavutil/r.c", BSD + "\n/* Research use only. */\n")
        self.tree.object("libavutil/r.o", "libavutil/r.o: libavutil/r.c\n")
        self.assertIn("libavutil/r.c has a comment that may limit the use of a grant", self.refusal())

    def test_refuses_a_licence_it_does_not_know(self):
        self.tree.file("libavformat/h.c", UNKNOWN)
        self.tree.object("libavformat/h.o", "libavformat/h.o: libavformat/h.c\n")
        self.assertIn("libavformat/h.c states a licence", self.refusal())

    def test_refuses_an_object_without_dependency_file(self):
        self.tree.file("libavformat/i.c", LGPL)
        self.tree.object("libavformat/i.o", None)
        self.assertIn("has no dependency file i.d", self.refusal())

    def test_refuses_an_object_that_comes_from_no_file_of_the_tree(self):
        outside = Path(self.tree.temporary.name) / "stdio.h"
        outside.write_text("")
        self.tree.object("libavformat/j.o", f"libavformat/j.o: {outside.as_posix()}\n")
        self.assertIn("libavformat/j.o comes from no file of the source tree", self.refusal())

    def test_reads_the_source_beside_an_object_whose_dependency_file_is_empty(self):
        # MSVC drops stdint.h, whose path holds a space, and aandcttab.c includes nothing else.
        self.tree.file("libavcodec/aandcttab.c", BSD + "\n")
        self.tree.object("libavcodec/aandcttab.o", "")
        self.tree.file("libavcodec/other.c", LGPL)
        self.tree.object("libavcodec/other.o", "libavcodec/other.o: libavcodec/other.c\n")
        self.tree.run()
        self.assertEqual(self.tree.sections()[1], [("libavcodec/aandcttab.c", BSD)])

    def test_refuses_a_build_whose_dependency_files_are_all_empty(self):
        # What MSVC's messages in another language leave of FFmpeg's dependency rule.
        self.tree.file("libavformat/empty.c", LGPL)
        self.tree.object("libavformat/empty.o", "")
        self.assertIn("no dependency file below", self.refusal())

    def test_refuses_a_source_tree_with_a_space_in_a_name(self):
        self.tree.file("libavutil/with space/a.h", "")
        self.tree.file("libavutil/a.c", LGPL)
        self.tree.object("libavutil/a.o", "libavutil/a.o: libavutil/a.c\n")
        self.assertIn("libavutil/with space holds a space in its name", self.refusal())

    def test_refuses_a_dependency_that_is_not_a_file(self):
        self.tree.file("libavformat/n.c", LGPL)
        self.tree.object("libavformat/n.o", "libavformat/n.o: libavformat/n.c libavformat/gone.h\n")
        self.assertIn("libavformat/n.d names libavformat/gone.h, which is not a file", self.refusal())

    def test_refuses_a_tree_without_objects(self):
        self.tree.file("libavformat/k.c", LGPL)
        self.assertIn("no object below", self.refusal())

    def test_takes_a_file_without_licence_as_lgpl_and_ignores_files_outside(self):
        self.tree.file("libavcodec/l.c", '#include "libavutil/l.c"\n')
        outside = Path(self.tree.temporary.name) / "deps" / "zlib.h"
        outside.parent.mkdir()
        outside.write_text(GPL)
        self.tree.object("libavcodec/l.o", f"libavcodec/l.o: libavcodec/l.c {outside.as_posix()}\n")
        self.assertEqual(self.tree.run(), "ffmpeg-notices: read 1 files, wrote 0 notices")
        self.assertEqual(self.tree.sections()[1], [])

    def test_reads_a_path_with_make_escapes(self):
        # The source tree may hold no space, but a system header outside it may.
        self.assertEqual(
            notices.dependency_paths("m.o: m.c /usr/my\\ include/with\\ space\\#$$.h\n"),
            ["m.c", "/usr/my include/with space#$.h"],
        )


class Reviewed(unittest.TestCase):
    def test_pins_the_patched_text_of_each_reviewed_file_the_patches_change(self):
        version = re.search(r"^FFMPEG_VERSION=(\S+)$", (REPO / "versions.env").read_text(), re.M)
        changed = {}
        for line in (REPO / "patches" / f"ffmpeg-{version.group(1)}" / "files").read_text().splitlines():
            _, after, path = line.split(" ", 2)
            changed[path] = after
        patched = {name: digest for name, (digest, _) in notices.REVIEWED.items() if name in changed}
        self.assertEqual(
            patched,
            {"libavcodec/ac3dsp.c": changed["libavcodec/ac3dsp.c"], "libavutil/crc.c": changed["libavutil/crc.c"]},
        )


if __name__ == "__main__":
    unittest.main()
