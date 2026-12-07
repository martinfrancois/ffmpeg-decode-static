# Notices of code that FFmpeg files are based on

Some FFmpeg files are under the LGPL but say they are based on code under a permissive licence,
without quoting that licence. `scripts/ffmpeg-notices.py` adds the notice from this directory to
the section of each such file in `licenses/FFmpeg-NOTICES.txt`, and fails the build for a credit
it has no notice for (`ORIGINS` in the script).

| File | Credited in | Taken from |
| --- | --- | --- |
| `sha2-aaron-gifford.txt` | `libavutil/sha.c`, `libavutil/sha512.c` | the header of `common/lib/libc/hash/sha2/sha2.c` in NetBSD (revision 1.27), which carries Aaron D. Gifford's SHA-2 code |
| `dsd2pcm-sebastian-gesemann.txt` | `libavcodec/dsd.c`, `dsd.h`, `dsddec.c` | the header of `dsd2pcm.c` in the export of code.google.com/p/dsd2pcm on GitHub, `mistepien/dsd2pcm` |
