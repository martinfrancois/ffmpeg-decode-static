---
status: accepted
date: 2026-12-07
decision-makers: [martinfrancois]
consulted: [implementing coding agent]
informed: [Future maintainers and agents working on this repository]
---

# Write the notices of the FFmpeg files under other licences from the build

## Context and Problem Statement

Most of FFmpeg is under the LGPL, but not every file. FFmpeg's `LICENSE.md` says that "some other
files" are under MIT, BSD or other permissive terms, without naming them, and names the three files
from libjpeg whose licence asks whoever ships only a program to credit the Independent JPEG Group
in its documentation. Most permissive licences ask that the copyright and permission notice go
with binary copies (BSD) or with all copies (MIT, ISC). The zlib and Boost licences do not ask it
of a program, but their notices do no harm beside the others.

A program that links these libraries contains those files' code, so its documentation needs their
notices. The archives carried only `COPYING.LGPLv2.1` and `LICENSE.md` of FFmpeg.

In FFmpeg 9.0.3, 98 C, assembler, Objective-C and C++ files below `libav*/` and `compat/` hold a
permissive grant that the script knows, alone or for part of the file beside the LGPL, such as `libavformat/imfdec.c`
(BSD), or `libavutil/mathematics.c` (Boost, at line 234). Seven more are under the LGPL but say
they are based on code under the BSD or MIT licence, such as `libavutil/sha.c`. The x86 assembler include
`libavutil/x86/x86inc.asm`, under the ISC licence, goes into every x86 assembler object. Which of
them end up in the libraries depends on the configuration and the architecture, and a new FFmpeg
version can add more.

How do the archives carry the notices, and stay right when FFmpeg changes?

## Decision Drivers

* Every notice that a file in the libraries asks for is in the archive.
* A new FFmpeg version cannot add a file under another licence without the build noticing.
* A file under the GPL in the libraries fails the build, since the libraries must stay LGPL
  ([ADR 0001](0001-decode-only-lgpl-configuration.md)).

## Considered Options

* Write the notices from the files the build compiled
* A notices file kept by hand, and a check that the build compiled no file outside it
* Notices of every permissive file in FFmpeg's source, whether it was compiled or not

## Decision Outcome

Chosen option: "Write the notices from the files the build compiled", because nothing has to be
copied by hand, and it covers what went into the libraries.

`scripts/ffmpeg-notices.py` runs after `make`. FFmpeg's build writes a dependency file next to
each object: GCC, Clang and nasm list the source and every header and assembler include it read,
and FFmpeg's MSVC rule lists the includes, so the script adds the source beside the object. A
listed path that is not a file, or an object that comes from no file of the tree, fails the
build. The script reads each of those files inside the FFmpeg source directory, whole:

* the GPL by name ("General Public License" without "Lesser" or "Library" before it, or "GPL",
  "GPLv2" and the like), the LGPL version 3 or version 2.1 only, or an SPDX identifier other than
  `LGPL-2.1-or-later` and a short list of permissive ones: the build fails. `REVIEWED` in the script lists the files that name the GPL but that a person
  read and found under the LGPL, such as `libavcodec/truemotion1data.h` and the two files whose
  dated notice from patch 0006 names the GPL, with the SHA-256 of the text that was read after
  the patches, so a changed file fails again;
* a permissive grant (MIT, ISC, BSD, zlib, Boost, IJG, or a plain "freely redistributable"), a
  permissive SPDX identifier beside its grant, or a line saying that the file is based on code
  under one of these, alone or beside the LGPL: the file's first comment and each comment with a
  copyright line, a grant or an SPDX line go into `licenses/FFmpeg-NOTICES.txt` under the file's
  path. For a file based on other code, the notice of that code from `notices/` follows, such as
  Aaron D. Gifford's for `libavutil/sha.c`. A comment with a word that may limit a grant, such as
  "noncommercial" or "prohibited", a grant outside a comment, a permissive SPDX identifier without
  its text, or a credit of code without a notice in `notices/`, fails the build;
* other licence wording in the first 120 lines without the LGPL: the build fails, so that a person
  reads it;
* the LGPL, or no licence wording at all: nothing, since `LICENSE.md` puts most files under the
  LGPL.

When one of the notices names the Independent JPEG Group, the file starts with the credit that
libjpeg's licence asks for: "This software is based in part on the work of the Independent JPEG
Group."

### Consequences

* Good, because the notices follow the configuration and the architecture of each target, and a
  new FFmpeg version brings its new files into the list, or fails the build, without a change here.
* Good, because the same check finds a file that names the GPL in the objects, which `config.h`
  cannot ([ADR 0012](0012-keep-gpl-aarch64-code-out-of-the-lgpl-build.md)).
* Bad, because a notices file differs a little between targets, as their objects do.
* Bad, because the script reads every object below the source directory, host tools included,
  and, for MSVC, every source beside an object with a known extension. A stray object or source
  can add a notice or fail the build, but cannot hide one.
* Bad, because the script trusts the wording of the files. A licence stated only in another file,
  or in words none of its patterns know beyond the first 120 lines, is read as LGPL, and a
  restriction in words it does not list passes as permissive. FFmpeg's MSVC rule drops an include
  whose path holds a space, and every line when the compiler's messages are not in English, so
  the script refuses a source tree with a space in a path and a build in which no dependency file
  names a file, and `scripts/msvc-env.cmd` asks for English messages. A file that includes only
  system headers, whose paths hold spaces, still gets an empty list, and only its own notice is
  read.
* Bad, because a file that FFmpeg changes and that names the GPL fails the build until a person
  reads it again.

### Confirmation

`tests/ffmpeg-notices.py` checks the script on small built trees: the dependency files of GCC,
nasm and MSVC with make's escapes, whole notices beside the LGPL, far down a file and with a
copyright line between them, the notice of code a file is based on, the IJG credit, the reviewed
list and its digests of patched files against `patches/*/files`, and each refusal. The smoke test fails when an archive has no
`licenses/FFmpeg-NOTICES.txt`, or when that file lacks the first or the last line of the Boost
grant in the section of `libavutil/mathematics.c` or the IJG credit before the first section, which every build needs. CI builds every target, so the GPL check runs on each of them.

## Pros and Cons of the Options

### A notices file kept by hand

* Good, because a person reads each notice before it ships.
* Bad, because the check needs the same reading of the headers as the generated file, and the
  notices would have to be copied by hand on top.

### Notices of every permissive file in FFmpeg's source

* Good, because it needs no dependency files.
* Bad, because the list would name files that are not in the libraries, and it still would not
  find a GPL file that went into them.
