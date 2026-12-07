#!/usr/bin/env python3
"""Write the notices of dav1d's files that its COPYING does not hold.

Usage: dav1d-notices.py <dav1d source directory> <output file>

dav1d's objects go into libavcodec.a. Its COPYING holds the BSD 2-Clause terms with one copyright
line, but its files name more holders, and a few are under the ISC licence. The script reads every
C, header and assembler file of src/ and include/, whether or not this build compiled it, and
writes the copyright lines of the files under COPYING's terms once each, then the comments of each
file under the ISC licence that state its copyright or licence. It fails for a file under other
terms, with words that may limit a grant, or with licence wording it cannot place, and for a
COPYING under other terms, so that a person reads it (docs/adr/0014-notices-of-dav1ds-files.md).
"""

import re
import sys
from pathlib import Path

DIRECTORIES = ("src", "include")
# The files of src/ and include/ that a dav1d build compiles or includes, by their suffixes.
SOURCES = (".c", ".h", ".S", ".asm", ".inc", ".h.in")
# The other files there: meson's build files, and the resource of the shared library on Windows,
# which a static build does not compile.
NOT_SOURCES = ("meson.build", "dav1d.rc.in")
BSD_START = "Redistribution and use in source and binary forms"
# The BSD 2-Clause terms, as dav1d's COPYING and files state them. COPYING must hold them too, so
# that a change of dav1d's licence fails here instead of passing as the BSD 2-Clause licence.
BSD_TERMS = (
    "Redistribution and use in source and binary forms, with or without modification, are "
    "permitted provided that the following conditions are met: 1. Redistributions of source "
    "code must retain the above copyright notice, this list of conditions and the following "
    "disclaimer. 2. Redistributions in binary form must reproduce the above copyright notice, "
    "this list of conditions and the following disclaimer in the documentation and/or other "
    "materials provided with the distribution. THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT "
    'HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT '
    "NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR "
    "PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE "
    "FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES "
    "(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF "
    "USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF "
    "LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR "
    "OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE "
    "POSSIBILITY OF SUCH DAMAGE."
)
ISC_TERMS = (
    "Permission to use, copy, modify, and/or distribute this software for any purpose with or "
    "without fee is hereby granted, provided that the above copyright notice and this permission "
    'notice appear in all copies. THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL '
    "WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY "
    "AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR "
    "CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, "
    "WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN "
    "CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."
)
ISC_START = "Permission to use, copy, modify, and/or distribute this software"
# mingw-w64's getopt.h asks for no notice.
PUBLIC_DOMAIN = "This file has no copyright assigned and is placed in the Public Domain."
# Names of licences other than the ISC licence, and the opening words of grants, which no comment
# of an ISC file may hold beside its ISC terms. Other files may name BSD systems in their comments.
OTHER_LICENCES_WORDS = (
    r"general public|\bl?gpl|\bmit\b|\bbsd\b|apache|mozilla|\bmpl\b|creative commons|"
    r"public domain|copyleft|hereby granted|redistribution and use"
)
OTHER_LICENCES = re.compile(OTHER_LICENCES_WORDS, re.IGNORECASE)
# Wording of a licence or a copyright: the names above, but BSD, and more.
LICENCE_WORDS = re.compile(
    OTHER_LICENCES_WORDS.replace(r"\bbsd\b|", "")
    + r"|copyright|\(c\) *\d|©|licen[cs]|spdx|permission|redistribut|all rights reserved",
    re.IGNORECASE,
)
# An SPDX line, and the one identifier an ISC file may give.
SPDX = re.compile(r"SPDX-License-Identifier:\s*(\S.*?)\s*$", re.IGNORECASE | re.MULTILINE)
SPDX_ISC = "ISC"
# A copyright line: the word, an optional sign, a year or a span of years, and a holder.
COPYRIGHT_LINE = re.compile(
    r"copyright\s*(?:©|\(c\))?\s*\d{4}(?:\s*-\s*\d{4})?,?\s+\S", re.IGNORECASE
)
# Limits on use, which the script looks for anywhere in a file. dav1d's code comments use the
# other words of LIMITS ("only for", "except", "unless") for other things.
USE_LIMITS_WORDS = r"non-?commercial|prohibit|not permitted|military|\bnot for\b[^.\n]*\buse\b"
USE_LIMITS = re.compile(USE_LIMITS_WORDS, re.IGNORECASE)
# Words that may limit a grant, which the script looks for in a notice outside its terms.
LIMITS = re.compile(
    USE_LIMITS_WORDS + r"|not for|may not|must not|shall not|without (?:the )?(?:prior )?"
    r"(?:written )?permission|only (?:for|with|in|if)|except|provided that|unless",
    re.IGNORECASE,
)
# A /* */ block, or a run of // or ; lines.
COMMENT = re.compile(
    r"/\*.*?\*/|(?:^[ \t]*//[^\n]*\n)+|(?:^[ \t]*;[^\n]*\n)+", re.DOTALL | re.MULTILINE
)


def fail(message):
    raise SystemExit(f"dav1d-notices: {message}")


def flat(text):
    return re.sub(r"\s+", " ", text).strip()


def words(phrase):
    """A pattern for a phrase that may wrap anywhere between its words."""
    return re.compile(r"\s+".join(map(re.escape, phrase.split())))


def comment_lines(comment):
    """The text of a comment without its markers, with runs of blank lines folded into one."""
    lines = []
    for line in comment.splitlines():
        line = re.sub(r"^\s*(?:/\*+|\*+/|\*+|;\**|//)", "", line)
        line = re.sub(r"\s*\*+/\s*$", "", line)
        if line.startswith(" "):
            line = line[1:]
        line = line.rstrip()
        # Lines of stars or semicolons only frame the comment.
        if re.fullmatch(r"[*;/]*", line):
            line = ""
        if line or (lines and lines[-1]):
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def check_copying(root):
    copying = root / "COPYING"
    if not copying.is_file():
        fail(f"{copying} is missing")
    text = copying.read_text(encoding="utf-8")
    start = words(BSD_START).search(text)
    if not start or flat(text[start.start() :]) != BSD_TERMS:
        fail(f"{copying} does not end with the BSD 2-Clause terms")
    if not copyright_statements(text[: start.start()]):
        fail(f"{copying} has text other than copyright lines before the BSD 2-Clause terms")


def copyright_statements(header):
    """The copyright statements of the text before the BSD terms, a wrapped one joined into one,
    or None when that text holds anything else."""
    statements, wrapping = [], False
    for line in (line.strip() for line in header.splitlines()):
        if not line or line == "All rights reserved.":
            wrapping = False
            continue
        start = COPYRIGHT_LINE.match(line)
        rest = line[start.end() - 1 :] if start else line
        if LICENCE_WORDS.search(rest) or LIMITS.search(rest):
            return None
        if start:
            statements.append(line)
            wrapping = True
        elif wrapping:
            # A holder that wraps onto the next line of the same paragraph.
            statements[-1] += " " + line
        else:
            return None
    return statements


def refuse_limits(name, comments, terms):
    """Fails when the comments hold, outside the terms, words that may limit them."""
    if any(LIMITS.search(flat(comment).replace(terms, "")) for comment in comments):
        fail(f"{name} has words that may limit its licence")


def read_file(path, name):
    """("bsd", copyright statements), ("isc", notice) or ("none", None) for a file that asks for
    no notice. Fails for anything else."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        fail(f"{name} is not UTF-8: {error}")
    # A run of ; or // lines ends with a line end, which the last line of a file may lack.
    if not text.endswith("\n"):
        text += "\n"
    comments = [comment_lines(match.group()) for match in COMMENT.finditer(text)]
    code = COMMENT.sub("", text)
    if LICENCE_WORDS.search(code):
        fail(f"{name} has licence wording outside its comments")
    if USE_LIMITS.search(flat(text)) or USE_LIMITS.search(flat(" ".join(comments))):
        fail(f"{name} has words that may limit its licence")
    first, others = (comments[0], comments[1:]) if comments else ("", [])
    stated = [comment for comment in others if LICENCE_WORDS.search(comment)]
    if ISC_START in flat(first):
        if ISC_TERMS not in flat(first):
            fail(f"{name} has terms other than those of the ISC licence")
        if any(OTHER_LICENCES.search(flat(c).replace(ISC_TERMS, "")) for c in comments) or any(
            identifier != SPDX_ISC for identifier in SPDX.findall(text)
        ):
            fail(f"{name} names another licence beside its ISC notice")
        refuse_limits(name, [first] + stated, ISC_TERMS)
        return "isc", "\n\n".join([first] + stated)
    if stated:
        fail(f"{name} states a licence or copyright after its first comment")
    start = words(BSD_START).search(first)
    if start:
        if flat(first[start.start() :]) != BSD_TERMS:
            fail(f"{name} has terms other than those of COPYING")
        statements = copyright_statements(first[: start.start()])
        if not statements:
            fail(f"{name} has text other than copyright lines before COPYING's terms")
        return "bsd", statements
    if PUBLIC_DOMAIN in flat(first):
        if LICENCE_WORDS.search(flat(first).replace(PUBLIC_DOMAIN, "")):
            fail(f"{name} has licence wording beside its public domain dedication")
        refuse_limits(name, [first], PUBLIC_DOMAIN)
        return "none", None
    if LICENCE_WORDS.search(first):
        fail(f"{name} states a licence this script does not know")
    return "none", None


def source_files(root):
    files = []
    for directory in DIRECTORIES:
        if not (root / directory).is_dir():
            fail(f"{root / directory} is missing")
        found = []
        # Sorted by the path as written in the output, the same on every system.
        paths = sorted((root / directory).rglob("*"), key=lambda path: path.as_posix())
        for path in paths:
            if not path.is_file() or path.name in NOT_SOURCES:
                continue
            if not path.name.endswith(SOURCES):
                name = path.relative_to(root).as_posix()
                fail(f"{name} is a kind of file this script does not know")
            found.append(path)
        if not found:
            fail(f"{root / directory} holds no source file")
        files += found
    return files


def write_notices(source, out):
    root = Path(source)
    check_copying(root)
    copyrights, sections, read = set(), [], 0
    for path in source_files(root):
        read += 1
        name = path.relative_to(root).as_posix()
        kind, value = read_file(path, name)
        if kind == "bsd":
            copyrights.update(value)
        elif kind == "isc":
            sections.append((name, value))
    if not copyrights:
        fail(f"no file below {root} holds a copyright line under COPYING's terms")
    parts = [
        "These notices cover the C, header and assembler files of dav1d's src/ and include/,\n"
        "whether or not this build compiled them. First come the copyright lines of the files\n"
        "under the BSD 2-Clause terms of dav1d-COPYING, then each file under the ISC licence with\n"
        "its notice. The other files there ask for no notice: they are in the public domain or\n"
        "state no licence.",
        "\n".join(sorted(copyrights)),
    ]
    parts += [f"{name}\n{'-' * len(name)}\n\n{notice}" for name, notice in sections]
    with open(out, "w", encoding="utf-8", newline="\n") as notices:
        notices.write("\n\n".join(parts) + "\n")
    return (
        f"dav1d-notices: read {read} files, wrote {len(copyrights)} copyright lines "
        f"and {len(sections)} notices"
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        fail("usage: dav1d-notices.py <dav1d source directory> <output file>")
    print(write_notices(sys.argv[1], sys.argv[2]))
