---
status: accepted
date: 2026-12-07
decision-makers: [martinfrancois]
consulted: [implementing coding agent]
informed: [Future maintainers and agents working on this repository]
---

# Write the notices of dav1d's files from its whole source

## Context and Problem Statement

dav1d's objects go into `libavcodec.a` ([ADR 0004](0004-dav1d-and-zlib-inside-libavcodec.md)).
The archives carried only dav1d's `COPYING`, with the BSD 2-Clause terms and one copyright line,
"VideoLAN and dav1d authors". In dav1d 1.5.4, the C, header and assembler files of `src/` and
`include/` hold 70 distinct copyright lines under those terms, with holders such as Two Orioles,
Martin Storsjo and Janne Grunau. The BSD 2-Clause licence asks that a binary copy reproduce "the
above copyright notice", which is each file's own. Two files are under the ISC licence, which asks
that its notice appear in all copies: `src/ext/x86/x86inc.asm`, from x264, goes into every x86
assembler object, and `src/loongarch/loongson_asm.S` into the LoongArch ones. mingw-w64's
`include/compat/getopt.h` is in the public domain, and a few headers state no licence.

How do the archives carry these notices, and stay right when dav1d changes?

## Decision Drivers

* Every notice that a dav1d file in the libraries asks for is in the archive.
* A new dav1d version cannot add a file under another licence, or a new holder, without the build
  noticing.
* The same check works on every target, MSVC included.

## Considered Options

* Write the notices from every source file of dav1d's `src/` and `include/`
* Write the notices from the files the build compiled, read from `ninja -t deps`
* A notices file kept by hand

## Decision Outcome

Chosen option: "Write the notices from every source file of dav1d's `src/` and `include/`",
because in dav1d 1.5.4 those files are under the BSD 2-Clause or the ISC licence or ask for no
notice, so the notice of a file that this build did not compile costs a line and hides nothing.

`scripts/dav1d-notices.py` runs after the build. It reads each C, header and assembler file of
`src/` and `include/`, and the header template `include/vcs_version.h.in`. It skips meson's
`meson.build` files and `src/dav1d.rc.in`, the resource of the shared library on Windows, and fails
on a file of any other kind. Then, by the first comment of the file:

* the BSD 2-Clause terms of `COPYING`, word for word, to the end of the comment, after nothing but
  copyright lines (the word, an optional sign and a year, then a holder without licence wording)
  and "All rights reserved.": each
  copyright line goes into `licenses/dav1d-NOTICES.txt` once, with a holder that wraps onto the
  next line of its paragraph joined into one;
* the ISC terms, word for word: the comment, and every later comment of the file with licence or
  copyright wording, go into the file under the file's path, unless one of its comments names
  another licence or holds another grant, or the file gives an SPDX identifier other than
  `ISC`;
* mingw-w64's sentence "This file has no copyright assigned and is placed in the Public Domain."
  with no other licence wording or limit: nothing;
* no licence or copyright wording: nothing.

The build fails, so that a person reads the file, for anything else: other terms, a first comment
with licence wording that none of the above covers, words that may limit a grant (such as
"noncommercial", "prohibited" or "only for") outside the terms of a notice, a limit on use (such
as "noncommercial" or "not for military use") anywhere in the file, licence wording in a later
comment of a file under the BSD terms, licence wording outside comments, or a file that is not
UTF-8. The script holds the BSD 2-Clause terms itself, so it also fails when `COPYING` does not
end with them, or holds more than copyright lines before them, as when dav1d changes its licence.
It fails when `src/` or `include/` is missing or holds no source file, and when no file holds a
copyright line. `tools/`, `tests/` and `examples/` are not read, since the build turns them off.

### Consequences

* Good, because nothing is copied by hand, and a new dav1d version brings its new holders into
  the file, or fails the build, without a change here.
* Good, because the file is the same on every target and needs no dependency files.
* Bad, because the file names holders of files that a target did not compile, such as the
  LoongArch and RISC-V code on x86.
* Bad, because the script trusts the wording of the files: a licence stated only in another file
  is not read, and a limit in words the script does not list passes. Outside a notice, it looks
  only for the limits on use above: dav1d's code comments use words such as "only for" and
  "unless" for other things ("We only use 14 pixels"), so a limit in those words in a comment of
  its own, without licence wording, passes. A banner comment before the licence fails the build
  even when the licence is one the script knows.

### Confirmation

`tests/dav1d-notices.py` checks the script on small source trees, comparing the whole output:
copyright lines from several files, a wrapped line, a lowercase "copyright", Windows line ends, a
tree whose path holds a space, a semicolon comment on the last line of a file, an assembler and a
C file under the ISC licence in one tree, and the files that ask for no notice. It checks each
refusal with its message, among them the BSD 3-Clause terms in both `COPYING` and a file. The
smoke test fails when an archive has no `licenses/dav1d-NOTICES.txt`, when the copyright lines
lack a line of Two Orioles, or when the section of `src/ext/x86/x86inc.asm` lacks the x264
copyright line or the first or last line of the ISC terms. Its patterns leave the years open.

## Pros and Cons of the Options

### Write the notices from the files the build compiled

* Good, because the file would name only the holders of the code in the libraries.
* Bad, because it needs ninja's dependency log of each target, and nobody here has checked how
  complete that log is for the MSVC builds. With dav1d's files under two permissive licences, the
  narrower list gains nothing a person could act on.

### A notices file kept by hand

* Good, because a person reads each notice before it ships.
* Bad, because every dav1d update would need the file compared by hand, and a missed holder would
  ship without a check.
