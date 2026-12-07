#!/usr/bin/env python3
"""Write the notices that FFmpeg files under other licences than the LGPL ask for.

Usage: ffmpeg-notices.py <built FFmpeg source directory> <notices file>

Run it after `make` in the source directory. It reads the dependency file that FFmpeg's build
writes next to each object, and the source beside the object, so it sees the files that went into
the objects. Each of those files inside the source directory is sorted by the licence it states:

- the GPL by name, the LGPL version 3, an SPDX identifier outside SPDX_LGPL and SPDX_PERMISSIVE,
  a comment with a word that may limit a grant, or other licence wording without the LGPL in its
  first lines: the
  script fails, because the libraries must stay under the LGPL version 2.1 or later
  (docs/adr/0001-decode-only-lgpl-configuration.md) and a person has to read the rest. REVIEWED
  lists the files that name the GPL but that a person read and found under the LGPL;
- a permissive grant (MIT, ISC, BSD, zlib, Boost, IJG or a plain "freely redistributable"), a
  permissive SPDX identifier, or a line saying that the file is based on code under one of these,
  alone or beside the LGPL: its first comment and every comment with a copyright line, a grant or
  an SPDX line go into the notices file;
- the LGPL version 2.1 or later, or no licence at all (FFmpeg's LICENSE.md puts most files under
  the LGPL): nothing to write.

docs/adr/0013-notices-of-the-ffmpeg-files-under-other-licences.md has the reasons.
"""
import hashlib
import os
import re
import sys
from pathlib import Path

# The first lines of a file, where a file without the LGPL has to state its licence.
HEADER_LINES = 120

# The words between parts of a phrase: spaces, line ends and the comment markers of a new line.
GAP = r"[\s*;#/]+"
LGPL = re.compile(rf"(Lesser|Library){GAP}General{GAP}Public|\bLGPL\b")
# Any "General Public License"; the word before it tells the GPL from the LGPL.
GPL = re.compile(rf"(\w+){GAP}General{GAP}Public{GAP}License")
# "GPL", "GPLv2+", "AGPL-3.0" and the like, but not "LGPL" or "CONFIG_GPL".
GPL_NAME = re.compile(r"(?<![\w-])A?GPL(?![\w])|(?<![\w-])A?GPL(v?\d|-\d)")
# A version 3 within the sentence that names the LGPL: a period ends the sentence, and the
# "2.1" of FFmpeg's own notice holds one.
LGPL_VERSION_3 = re.compile(
    rf"Lesser{GAP}General{GAP}Public{GAP}License[^.]{{0,200}}?version{GAP}3\b|\bLGPL-?v?3"
)
# "version 2.1 only": the libraries must allow later versions.
LGPL_ONLY = re.compile(rf"version{GAP}2\.1{GAP}only|LGPL-?v?2\.1{GAP}only", re.IGNORECASE)
SPDX = re.compile(r"SPDX-License-Identifier:\s*([^\n*]+)")
SPDX_LGPL = {"LGPL-2.1-or-later", "LGPL-2.1+"}
SPDX_PERMISSIVE = {"MIT", "ISC", "BSD-2-Clause", "BSD-3-Clause", "Zlib", "BSL-1.0", "IJG"}
PERMISSIVE = re.compile(
    rf"Permission{GAP}is{GAP}hereby{GAP}granted"
    rf"|Permission{GAP}to{GAP}use,{GAP}copy"
    rf"|Permission{GAP}is{GAP}granted{GAP}to{GAP}anyone"
    rf"|Redistribution{GAP}and{GAP}use"
    rf"|freely{GAP}redistributable",
    re.IGNORECASE,
)
# A grant with one of these words may not allow every use, so a person has to read it.
RESTRICTED = re.compile(
    rf"non-?commercial|research{GAP}(use|purposes)|for{GAP}research|prohibit"
    rf"|personal{GAP}use|not{GAP}permitted|evaluation{GAP}(only|purposes)",
    re.IGNORECASE,
)
# A file under the LGPL that says it is based on code under a permissive licence, without
# quoting the grant: its credit and copyright lines go into the notices file.
PERMISSIVE_ORIGIN = re.compile(r"\b(BSD|MIT|ISC|Boost|zlib)\b[- ]*licen[cs]ed", re.IGNORECASE)
COPYRIGHT = re.compile(r"\bcopyright\b", re.IGNORECASE)
# Words that show a file states some licence, so that one this script does not know fails
# instead of passing as "no licence".
ANY_LICENCE = re.compile(r"licen[cs]e|permission|copyleft|SPDX", re.IGNORECASE)
IJG = re.compile(r"Independent\s+JPEG\s+Group")

# Files that name the GPL but that FFmpeg distributes under the LGPL, read by a person. The
# SHA-256 pins the text that was read, after the patches: a new FFmpeg version or patch that
# changes the file fails the build until someone reads it again.
REVIEWED = {
    "libavcodec/truemotion1data.h": (
        "b822093549f66a4079ab879ee326fe6c1794d53a5740ca44a66db49e097039ef",
        "says the tables of a GPL program are redistributed under the LGPL",
    ),
    # Patch 0006's dated notices name the GPL of the AArch64 code they keep out.
    "libavcodec/ac3dsp.c": (
        "8d35f4a4ea1d086c648bfbe57cca23b566a5439c30d2012abd123ce4be0bb02d",
        "names the GPL only in the notice of patch 0006",
    ),
    "libavutil/crc.c": (
        "3ef3bb32202b7fc958ab6e9b11a504bad7d28051076af49da5c0f765461d08d0",
        "names the GPL only in the notice of patch 0006",
    ),
    "libavcodec/ppc/idctdsp.c": (
        "3a233897ff21aa5b4b47276fe9b16c7969cc03996a08e94d0e655ce51d4043bb",
        "says the author of the GPL code it is based on allowed its release under the LGPL",
    ),
}

# The notices of the code that FFmpeg files say they are based on, which the files credit but do
# not quote: a word of the credit, and the file in notices/ with that code's notice. A credit
# without an entry fails the build. notices/README.md says where each notice comes from.
NOTICES = Path(__file__).resolve().parents[1] / "notices"
ORIGINS = {
    "Aaron D. Gifford": "sha2-aaron-gifford.txt",
    "dsd2pcm": "dsd2pcm-sebastian-gesemann.txt",
}

# The extensions of the files an object is compiled from. MSVC's dependency lines leave the
# source out, so each one beside the object counts.
SOURCE_EXTENSIONS = (".c", ".S", ".asm", ".m", ".cpp")


def fail(message):
    raise SystemExit(f"ffmpeg-notices: {message}")


def dependency_paths(text):
    """The paths a make dependency file names, in the forms GCC, Clang, nasm and FFmpeg's MSVC
    rule write: "object: path path \\" with continued lines, or one "object: path" line per
    path. A backslash before a space or a #, and a doubled $, are make's escapes."""
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    paths = []
    for line in text.splitlines():
        # A Windows path starts with a drive letter and a colon, so split at ": " only.
        _, separator, rest = line.partition(": ")
        if not separator:
            continue
        for word in re.split(r"(?<!\\)\s+", rest.strip()):
            if word:
                paths.append(word.replace("\\ ", " ").replace("\\#", "#").replace("$$", "$"))
    return paths


def inputs(source):
    """Every file inside `source` that went into an object of the build."""
    root = Path(os.path.realpath(source))
    # FFmpeg's MSVC rule drops every include path that holds a space, and would hide its notice.
    if " " in str(root):
        fail(f"the path of the source directory, {root}, holds a space")
    for directory, names, files in os.walk(root):
        for name in names + files:
            if " " in name:
                fail(f"{Path(directory, name).relative_to(root)} holds a space in its name")
    inside = os.path.normcase(str(root)) + os.sep

    def relative(path):
        """The path of an existing `path` below the root, or None for one outside it."""
        real = os.path.realpath(path)
        # Outside: a system header, or dav1d or zlib, whose licences are in licenses/.
        # normcase: MSVC may spell the drive and the directories in another case.
        if not os.path.normcase(real).startswith(inside):
            return None
        return Path(real[len(inside) :]).as_posix()

    found = set()
    objects = 0
    listing = 0
    for obj in sorted(root.rglob("*.o")):
        objects += 1
        depends = obj.with_suffix(".d")
        if not depends.is_file():
            fail(f"{obj.relative_to(root)} has no dependency file {depends.name}")
        listed = dependency_paths(depends.read_text(encoding="utf-8", errors="replace"))
        listing += bool(listed)
        named = set()
        for name in listed:
            path = Path(name)
            if not path.is_absolute():
                path = root / path
            # The build has just read every file it lists, so a missing one means a path this
            # script read wrong, and a notice it might miss.
            if not path.is_file():
                fail(f"{depends.relative_to(root)} names {name}, which is not a file")
            named.add(relative(path))
        named |= {
            relative(source)
            for source in (obj.with_suffix(ext) for ext in SOURCE_EXTENSIONS)
            if source.is_file()
        }
        named.discard(None)
        # Each object comes from a file of the tree: GCC, Clang and nasm list it, and MSVC's
        # source lies beside the object. None means a build this script does not understand.
        if not named:
            fail(f"{obj.relative_to(root)} comes from no file of the source tree")
        found |= named
    if objects == 0:
        fail(f"no object below {root}; run it after make")
    # FFmpeg's MSVC rule keeps only the English "including file" lines, which
    # scripts/msvc-env.cmd asks for, and drops paths with a space, such as the system headers. So
    # one file that includes only those has an empty list, but a build whose lists are all empty
    # had its messages in another language.
    if listing == 0:
        fail(f"no dependency file below {root} names a file")
    return root, sorted(found)


def comments(text, suffix):
    """Every comment of a file as (start, end, text), in order: /* */ blocks and runs of //
    lines, or of ; lines in nasm files."""
    marker = ";" if suffix == ".asm" else "//"
    patterns = [rf"(?m)^[ \t]*{re.escape(marker)}.*(?:\n[ \t]*{re.escape(marker)}.*)*"]
    if marker == "//":
        patterns.append(r"(?s)/\*.*?\*/")
    found = [
        (match.start(), match.end(), match.group())
        for pattern in patterns
        for match in re.finditer(pattern, text)
    ]
    return sorted(found)


def spdx_identifiers(text):
    """Every licence identifier of the file's SPDX lines."""
    return [
        identifier
        for match in SPDX.finditer(text)
        for identifier in re.split(r"[\s()]+|\b(?:OR|AND|WITH)\b", match.group(1))
        if identifier
    ]


def classify(path, name):
    """("lgpl", []), ("permissive", comments) or ("refused", reason) for one file."""
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    header = "\n".join(text.split("\n")[:HEADER_LINES])
    reviewed = REVIEWED.get(name)
    if reviewed and hashlib.sha256(data).hexdigest() != reviewed[0]:
        return "refused", "changed since a person read it; read it again and update REVIEWED"
    if not reviewed and (
        any(match.group(1) not in ("Lesser", "Library") for match in GPL.finditer(text))
        or GPL_NAME.search(text)
    ):
        return "refused", "names the GPL"
    if LGPL_VERSION_3.search(text):
        return "refused", "is under the LGPL version 3"
    if LGPL_ONLY.search(text):
        return "refused", "is under the LGPL version 2.1 only"
    identifiers = spdx_identifiers(text)
    for identifier in identifiers:
        if identifier not in SPDX_LGPL | SPDX_PERMISSIVE:
            return "refused", f"has the SPDX identifier {identifier}"
    grants = [match.start() for match in PERMISSIVE.finditer(text)]
    origin = PERMISSIVE_ORIGIN.search(text)
    if SPDX_PERMISSIVE & set(identifiers) and not grants:
        return "refused", "has a permissive SPDX identifier without the licence text"
    if grants or origin:
        spans = comments(text, path.suffix)
        for grant in grants:
            if not any(start <= grant < end for start, end, _ in spans):
                return "refused", "has a grant outside its comments"
        if any(RESTRICTED.search(comment) for _, _, comment in spans):
            return "refused", "has a comment that may limit the use of a grant"
        notices = [
            comment
            for index, (_, _, comment) in enumerate(spans)
            if index == 0
            or PERMISSIVE.search(comment)
            or PERMISSIVE_ORIGIN.search(comment)
            or SPDX.search(comment)
            or COPYRIGHT.search(comment)
        ]
        if origin:
            credited = [notice for word, notice in ORIGINS.items() if word in text]
            if not credited:
                return "refused", "is based on code whose notice is not in notices/"
            notices += [(NOTICES / notice).read_text(encoding="utf-8").rstrip("\n") for notice in credited]
        return "permissive", notices
    if LGPL.search(header) or not ANY_LICENCE.search(header):
        return "lgpl", []
    return "refused", "states a licence this script does not know"


def write_notices(source, notices_file):
    """Reads the build in `source`, writes `notices_file` and returns what it did, or fails."""
    root, names = inputs(source)
    notices = []
    refused = []
    ijg = False
    for name in names:
        kind, detail = classify(root / name, name)
        if kind == "refused":
            refused.append(f"  {name} {detail}")
        elif kind == "permissive":
            notices.append((name, "\n\n".join(detail)))
            ijg = ijg or any(IJG.search(comment) for comment in detail)
    if refused:
        fail(
            "these files went into the libraries, which must stay under the LGPL:\n"
            + "\n".join(refused)
        )
    with open(notices_file, "w", encoding="utf-8", newline="\n") as out:
        out.write(
            "Notices of the FFmpeg files under other licences\n"
            "================================================\n\n"
            "Most of FFmpeg is under the GNU Lesser General Public License, version 2.1 or\n"
            "later (FFmpeg-COPYING.LGPLv2.1). Each file below went into the build of these\n"
            "libraries with a permissive licence for all or part of it, or says it is based\n"
            "on code under one. Most of these licences ask that the notice go with copies of\n"
            "a program built from them. scripts/ffmpeg-notices.py wrote this list from the\n"
            "build: the first comment of each file and every comment of it with a copyright\n"
            "line, a grant or an SPDX line.\n"
        )
        if ijg:
            out.write(
                "\nThis software is based in part on the work of the Independent JPEG Group.\n"
            )
        for name, comment in notices:
            out.write(f"\n\n{name}\n{'-' * len(name)}\n\n{comment}\n")
    return f"ffmpeg-notices: read {len(names)} files, wrote {len(notices)} notices"


def main():
    if len(sys.argv) != 3:
        fail("usage: ffmpeg-notices.py <built FFmpeg source directory> <notices file>")
    print(write_notices(sys.argv[1], sys.argv[2]))


if __name__ == "__main__":
    main()
