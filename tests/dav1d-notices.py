#!/usr/bin/env python3
"""Check scripts/dav1d-notices.py on small dav1d source trees."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "dav1d_notices", REPO / "scripts" / "dav1d-notices.py"
)
notices = importlib.util.module_from_spec(SPEC)
sys.dont_write_bytecode = True
SPEC.loader.exec_module(notices)

# The terms of dav1d 1.5.4's COPYING, with its line breaks.
TERMS = """Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""
COPYING = "Copyright © 2018-2025, VideoLAN and dav1d authors\nAll rights reserved.\n\n" + TERMS
# The BSD 3-Clause terms: the 2-Clause ones with the non-endorsement clause.
THREE_CLAUSES = TERMS.replace(
    "THIS SOFTWARE",
    "3. Neither the name of the copyright holder nor the names of its contributors may be used\n"
    "   to endorse or promote products derived from this software without specific prior\n"
    "   written permission.\n\nTHIS SOFTWARE",
)

ISC = """Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."""

INTRODUCTION = (
    "These notices cover the C, header and assembler files of dav1d's src/ and include/,\n"
    "whether or not this build compiled them. First come the copyright lines of the files\n"
    "under the BSD 2-Clause terms of dav1d-COPYING, then each file under the ISC licence with\n"
    "its notice. The other files there ask for no notice: they are in the public domain or\n"
    "state no licence.\n\n"
)
VIDEOLAN = "Copyright © 2018, VideoLAN and dav1d authors"
PUBLIC_DOMAIN = (
    "#ifndef GETOPT_H\n/**\n * DISCLAIMER\n"
    " * This file has no copyright assigned and is placed in the Public Domain.\n"
    " * ALL WARRANTIES ARE HEREBY DISCLAIMED.\n */\n"
)


def c_comment(text):
    return "/*\n" + "".join(f" * {line}".rstrip() + "\n" for line in text.splitlines()) + " */\n"


def c_header(*holders, terms=TERMS):
    return c_comment("\n".join([*holders, "All rights reserved.", "", terms]))


def asm_comment(text):
    rule = ";" + "*" * 77 + "\n"
    return rule + "".join(f";* {line}".rstrip() + "\n" for line in text.splitlines()) + rule


def output(*lines, sections=()):
    """The notices file for these copyright lines and sections, as the script must write it."""
    parts = ["\n".join(lines)] + [
        f"{name}\n{'-' * len(name)}\n\n{notice}" for name, notice in sections
    ]
    return INTRODUCTION + "\n\n".join(parts) + "\n"


class Tree:
    """A dav1d tree with COPYING, one file under its terms in src/ and a header without a licence
    in include/."""

    def __init__(self, directory="dav1d"):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / directory
        self.root.mkdir()
        self.file("COPYING", COPYING)
        self.file("src/lib.c", c_header(VIDEOLAN))
        self.file("include/dav1d/version.h", "/* The version. */\n#define DAV1D_VERSION 1\n")
        self.out = Path(self.temporary.name) / "dav1d-NOTICES.txt"

    def file(self, name, text, newline="\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline=newline) as file:
            file.write(text)

    def run(self):
        return notices.write_notices(str(self.root), str(self.out))

    def text(self):
        """The output, with its line ends as written."""
        return self.out.read_bytes().decode("utf-8")


def summary(files, lines, sections):
    return (
        f"dav1d-notices: read {files} files, wrote {lines} copyright lines and {sections} notices"
    )


class Dav1dNotices(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()
        self.addCleanup(self.tree.temporary.cleanup)

    def assertWrites(self, summary_line, text, tree=None):
        tree = tree or self.tree
        self.assertEqual(tree.run(), summary_line)
        self.assertEqual(tree.text(), text)

    def test_lists_every_copyright_line_of_the_files_under_dav1ds_licence_once(self):
        self.tree.file("src/a.c", c_header(VIDEOLAN, "Copyright © 2018, Two Orioles, LLC"))
        self.tree.file("src/x86/b.asm", c_header("Copyright © 2019, Henrik Gramner"))
        self.tree.file(
            "include/dav1d/c.h",
            c_header("Copyright © 2020, Martin Storsjo", "copyright (c) 2015, Janne Grunau"),
        )
        self.tree.file("tools/d.c", c_header("Copyright © 2019, Somebody Else"))
        self.tree.file("src/meson.build", "# Copyright © 2019, Somebody Else\n")
        self.assertWrites(
            summary(5, 5, 0),
            output(
                "Copyright © 2018, Two Orioles, LLC",
                VIDEOLAN,
                "Copyright © 2019, Henrik Gramner",
                "Copyright © 2020, Martin Storsjo",
                "copyright (c) 2015, Janne Grunau",
            ),
        )

    def test_joins_a_copyright_line_that_wraps(self):
        self.tree.file("src/a.c", c_header("Copyright © 2025, Two Orioles,\n    LLC and Alice"))
        self.assertWrites(
            summary(3, 2, 0), output(VIDEOLAN, "Copyright © 2025, Two Orioles, LLC and Alice")
        )

    def test_reads_a_file_with_windows_line_ends(self):
        self.tree.file("src/a.c", c_header("Copyright © 2021, Bob"), newline="\r\n")
        self.assertWrites(summary(3, 2, 0), output(VIDEOLAN, "Copyright © 2021, Bob"))

    def test_reads_a_semicolon_comment_on_the_last_line_without_a_line_end(self):
        lines = ["Copyright © 2021, Bob", "", *TERMS.splitlines()]
        text = "".join(f"; {line}".rstrip() + "\n" for line in lines)
        self.tree.file("src/a.asm", text.rstrip("\n"))
        self.assertWrites(summary(3, 2, 0), output(VIDEOLAN, "Copyright © 2021, Bob"))

    def test_reads_a_tree_whose_path_holds_a_space(self):
        tree = Tree("dav1d source")
        self.addCleanup(tree.temporary.cleanup)
        tree.file("src/a.c", c_header("Copyright © 2021, Bob"))
        self.assertWrites(summary(3, 2, 0), output(VIDEOLAN, "Copyright © 2021, Bob"), tree)

    def test_writes_the_notices_of_the_files_under_the_isc_licence(self):
        x86inc = (
            "x86inc.asm: x86 abstraction layer\n\nCopyright (C) 2005-2024 x264 project\n\n"
            "Authors: Loren Merritt <lorenm@u.washington.edu>\n"
            "         Henrik Gramner <henrik@gramner.com>\n"
            "         Anton Mitrofanov <BugMaster@narod.ru>\n"
            "         Fiona Glaser <fiona@x264.com>\n\n" + ISC
        )
        self.tree.file("src/ext/x86/x86inc.asm", asm_comment(x86inc) + "\n%define x 1\n")
        first = "Copyright (c) 2022 Loongson Technology Corporation Limited\n\n" + ISC
        second = "This file is available under ISC\nlicense. Anyone can add macros."
        text = c_comment(first) + "\n" + c_comment(second) + "\n/* A plain remark. */\n"
        self.tree.file("src/loongarch/loongson_asm.S", text)
        self.assertWrites(
            summary(4, 1, 2),
            output(
                VIDEOLAN,
                sections=[
                    ("src/ext/x86/x86inc.asm", x86inc),
                    ("src/loongarch/loongson_asm.S", first + "\n\n" + second),
                ],
            ),
        )

    def test_needs_no_notice_for_a_file_in_the_public_domain(self):
        self.tree.file("include/compat/getopt.h", PUBLIC_DOMAIN)
        self.assertWrites(summary(3, 1, 0), output(VIDEOLAN))

    def test_needs_no_notice_for_a_file_without_a_licence(self):
        self.tree.file("include/vcs_version.h.in", '#define DAV1D_VERSION "@VCS_TAG@"\n')
        self.assertWrites(summary(3, 1, 0), output(VIDEOLAN))

    def refusal(self):
        with self.assertRaises(SystemExit) as refusal:
            self.tree.run()
        return str(refusal.exception)

    def assertRefused(self, name, text, message):
        self.tree.file(name, text)
        self.assertEqual(self.refusal(), f"dav1d-notices: {name} {message}")

    def test_refuses_terms_other_than_those_of_copying(self):
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A", terms=THREE_CLAUSES),
            "has terms other than those of COPYING",
        )

    def test_refuses_text_after_the_terms_of_copying(self):
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A", terms=TERMS + "\nAlso: send us a postcard."),
            "has terms other than those of COPYING",
        )

    def test_refuses_a_limit_beside_a_copyright_line(self):
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A,\n    for noncommercial use only"),
            "has words that may limit its licence",
        )

    def test_refuses_a_limit_on_use_anywhere_in_a_file(self):
        for name, text in [
            ("src/bsd.c", c_header("Copyright © 2020, A") + "\n/* No military applications. */\n"),
            (
                "src/trailing.c",
                c_header("Copyright © 2020, A") + "int x; // Not for use in cars.\n",
            ),
            (
                "src/wrapped.c",
                c_header("Copyright © 2020, A") + "/* Commercial use is not\n * permitted. */\n",
            ),
            ("src/isc.S", c_comment("Copyright (c) 2022 A\n\n" + ISC) + "/* Noncommercial. */\n"),
            ("src/x86/a.asm", c_header("Copyright © 2020, A") + "mov eax, 1 ; prohibited\n"),
            ("include/compat/getopt.h", PUBLIC_DOMAIN + "/* Not for military use. */\n"),
            (
                "include/compat/getopt2.h",
                PUBLIC_DOMAIN.replace("DISCLAIMER", "DISCLAIMER\n * Use it only for decoding."),
            ),
        ]:
            with self.subTest(name):
                self.setUp()
                self.assertRefused(name, text, "has words that may limit its licence")

    def test_refuses_the_terms_of_copying_without_a_copyright_line(self):
        for header in [
            "All rights reserved.",
            "Copyright",
            "Copyright ©, Alice",
            "Copyright © 2018",
        ]:
            with self.subTest(header):
                self.setUp()
                self.assertRefused(
                    "src/a.c",
                    c_comment(header + "\n\n" + TERMS),
                    "has text other than copyright lines before COPYING's terms",
                )

    def test_refuses_other_text_before_the_terms_of_copying(self):
        for header in [
            "A decoder.\nCopyright © 2020, A",
            "Copyright © 2020, A\nAll rights reserved.\nAlso: send us a postcard.",
            "Copyright © 2020, A\n\nAlso: send us a postcard.",
            "Copyright © 2020, A\nParts are under the GNU General Public License.",
            "Copyright © 2020, A\nSPDX-License-Identifier: GPL-2.0-or-later",
            "Copyright © 2020, A SPDX-License-Identifier: GPL-2.0-or-later",
        ]:
            with self.subTest(header):
                self.setUp()
                self.assertRefused(
                    "src/a.c",
                    c_comment(header + "\n\n" + TERMS),
                    "has text other than copyright lines before COPYING's terms",
                )

    def test_refuses_a_cut_isc_grant(self):
        cut = ISC.split(" provided that")[0] + "."
        self.assertRefused(
            "src/a.S",
            c_comment("Copyright (c) 2022 A\n\n" + cut),
            "has terms other than those of the ISC licence",
        )

    def test_refuses_a_limit_in_the_notice_of_an_isc_file(self):
        self.assertRefused(
            "src/a.S",
            c_comment("Copyright (c) 2022 A\n\n" + ISC + "\n\nUse it only for decoding."),
            "has words that may limit its licence",
        )

    def test_refuses_another_licence_beside_an_isc_notice(self):
        gpl = "Parts are under the GNU General Public License."
        for text in [
            c_comment("Copyright (c) 2022 A\n\n" + ISC) + f"/* {gpl} */\n",
            c_comment("Copyright (c) 2022 A\n\n" + ISC) + "/* MIT */\n",
            c_comment(f"Copyright (c) 2022 A\n{gpl}\n\n" + ISC),
            c_comment("Copyright (c) 2022 A\n\n" + ISC)
            + "/* Permission is hereby granted, free of charge, to any person. */\n",
            asm_comment("Copyright (C) 2005-2024 x264 project\n\n" + ISC)
            + "; SPDX-License-Identifier: Zlib\n",
        ]:
            with self.subTest(text[-30:]):
                self.setUp()
                self.assertRefused("src/a.S", text, "names another licence beside its ISC notice")

    def test_refuses_another_licence_in_a_file_under_the_bsd_terms(self):
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A") + "/* MIT */\n",
            "states a licence or copyright after its first comment",
        )

    def test_refuses_another_licence_in_a_trailing_comment(self):
        notice = asm_comment("Copyright (C) 2005-2024 x264 project\n\n" + ISC)
        self.assertRefused(
            "src/ext/x86/x86inc.asm",
            notice + "mov eax, 1 ; MIT\n",
            "has licence wording outside its comments",
        )

    def test_takes_an_spdx_line_of_the_isc_licence_into_the_notice(self):
        first = "Copyright (c) 2022 A\n\n" + ISC
        self.tree.file("src/a.S", c_comment(first) + "// SPDX-License-Identifier: ISC\n")
        self.assertWrites(
            summary(3, 1, 1),
            output(VIDEOLAN, sections=[("src/a.S", first + "\n\nSPDX-License-Identifier: ISC")]),
        )

    def test_refuses_a_file_that_is_not_utf8(self):
        data = c_header("Copyright © 2020, Jos\xe9").encode("latin-1")
        (self.tree.root / "src" / "latin1.c").write_bytes(data)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as error:
            reason = str(error)
        self.assertEqual(self.refusal(), f"dav1d-notices: src/latin1.c is not UTF-8: {reason}")

    def test_refuses_a_licence_in_a_later_comment(self):
        code = "int x;\n" * 150
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A")
            + code
            + "// Parts are under the GNU General Public License.\n",
            "states a licence or copyright after its first comment",
        )

    def test_refuses_licence_wording_outside_comments(self):
        self.assertRefused(
            "src/a.c",
            c_header("Copyright © 2020, A") + 'static const char *licence = "GPL";\n',
            "has licence wording outside its comments",
        )

    def test_refuses_a_licence_it_does_not_know(self):
        self.assertRefused(
            "src/gpl.c",
            "/*\n * Licensed under the GNU General Public License, version 2.\n */\n",
            "states a licence this script does not know",
        )

    def test_refuses_a_copyright_line_without_a_licence(self):
        self.assertRefused(
            "src/bare.c",
            "/* Copyright 2020, Carol */\n",
            "states a licence this script does not know",
        )

    def test_refuses_licence_wording_beside_a_public_domain_dedication(self):
        self.assertRefused(
            "include/compat/getopt.h",
            "/* This file has no copyright assigned and is placed in the Public Domain.\n"
            " * Copyright 2020, Carol */\n",
            "has licence wording beside its public domain dedication",
        )

    def test_refuses_a_kind_of_file_it_does_not_know(self):
        for name in ["src/a.cpp", "src/config.asm.in"]:
            with self.subTest(name):
                self.setUp()
                self.assertRefused(name, "int x;\n", "is a kind of file this script does not know")

    def test_refuses_a_tree_without_copying(self):
        (self.tree.root / "COPYING").unlink()
        self.assertEqual(self.refusal(), f"dav1d-notices: {self.tree.root / 'COPYING'} is missing")

    def test_refuses_a_copying_under_other_terms(self):
        for text in [
            "Copyright © 2018 A\n\nSome other licence.\n",
            COPYING.replace(TERMS, THREE_CLAUSES),
        ]:
            with self.subTest(text[:30]):
                self.setUp()
                self.tree.file("COPYING", text)
                self.tree.file("src/lib.c", c_header(VIDEOLAN, terms=THREE_CLAUSES))
                self.assertEqual(
                    self.refusal(),
                    f"dav1d-notices: {self.tree.root / 'COPYING'} does not end with the BSD "
                    "2-Clause terms",
                )

    def test_refuses_a_copying_with_more_than_copyright_lines_before_its_terms(self):
        for extra in ["Parts are under the GNU GPL.", "All rights reserved.\nAlso: a postcard."]:
            with self.subTest(extra):
                self.setUp()
                self.tree.file("COPYING", COPYING.replace("All rights reserved.", extra))
                self.assertEqual(
                    self.refusal(),
                    f"dav1d-notices: {self.tree.root / 'COPYING'} has text other than copyright "
                    "lines before the BSD 2-Clause terms",
                )

    def test_refuses_a_tree_without_its_include_directory(self):
        (self.tree.root / "include" / "dav1d" / "version.h").unlink()
        (self.tree.root / "include" / "dav1d").rmdir()
        (self.tree.root / "include").rmdir()
        self.assertEqual(self.refusal(), f"dav1d-notices: {self.tree.root / 'include'} is missing")

    def test_refuses_a_directory_without_a_source_file(self):
        for directory, path in [("include", "include/dav1d/version.h"), ("src", "src/lib.c")]:
            with self.subTest(directory):
                self.setUp()
                (self.tree.root / path).unlink()
                self.tree.file(f"{directory}/meson.build", "# nothing\n")
                self.assertEqual(
                    self.refusal(),
                    f"dav1d-notices: {self.tree.root / directory} holds no source file",
                )

    def test_refuses_a_tree_without_any_copyright_line(self):
        self.tree.file("src/lib.c", "/* Plain. */\n")
        self.assertEqual(
            self.refusal(),
            f"dav1d-notices: no file below {self.tree.root} holds a copyright line "
            "under COPYING's terms",
        )


if __name__ == "__main__":
    unittest.main()
