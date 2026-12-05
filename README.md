# ffmetadata-chapter-check

Check an FFmpeg ffmetadata chapter file and print the chapter table in seconds.

[![Checks](https://github.com/bde-labs/ffmetadata-chapter-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/ffmetadata-chapter-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a chapter file on your machine.
uvx --from git+https://github.com/bde-labs/ffmetadata-chapter-check ffmetadata-chapter-check path/to/chapters.txt

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/ffmetadata-chapter-check
ffmetadata-chapter-check --duration 4 path/to/chapters.txt

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/ffmetadata-chapter-check.git && cd ffmetadata-chapter-check
python3 -B -m ffmetadata_chapter_check samples/valid.txt
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, `samples/valid.txt` exits 0:

```
samples/valid.txt:10 duration info: duration 120.0 s: FFmpeg sets the file duration to the end of the last chapter listed (chapter 1)
samples/valid.txt: 2 chapters
  chapter 0: 0.0 s to 60.0 s, title "Q1"
  chapter 1: 60.0 s to 120.0 s, title "Q2"
not checked: whether any player shows these chapters, other FFmpeg versions, embedding into a container
```

`--duration SECONDS` is optional. The value is digits, optionally a point and up to 6 decimals, and more than 0. Exit 0 when no finding is an error, 1 when any finding is an error, and 2 for a usage error or a file that cannot be checked.

An offline checker for FFmpeg "ffmetadata" chapter files: the text file you pass to
`ffmpeg -i video.mp4 -i chapters.txt -map_metadata 1`. It reads the file the way
FFmpeg 7.1.5 reads it, prints each problem, and prints the chapter table in seconds.

Engineering demo on made-up files. FFmpeg's behaviour was measured on version 7.1.5
and may differ in other versions. The tool never runs FFmpeg, never reads a video and
never writes a file. It uses only the Python 3.9+ standard library.

## Run

    python3 -B -m ffmetadata_chapter_check [--duration SECONDS] FILE...

`--duration` is the video length in seconds (digits, optionally a point and up to 6
decimals, more than 0). Exit 0 when no finding is an error, 1 when any finding is an
error, 2 for a usage error or a file that cannot be checked.

## Rules (restated from the FFmpeg documentation and the 7.1.5 demuxer)

- FFmpeg's probe needs the first bytes to be `;FFMETADATA`. Version 1 is the only
  documented version.
- Lines that start with `;` or `#`, and empty lines, are skipped.
- `[CHAPTER]` and `[STREAM]` (upper case) open a section. Other lines are `key=value`
  tags; `\` escapes the next character.
- After `[CHAPTER]`, the next lines are read by position: an optional
  `TIMEBASE=num/den`, then `START=n`, then `END=n`. A line in the wrong place is
  dropped or becomes a tag. In a CR LF file a blank line here is not skipped.
- The default time base is 1/1000000000 (nanoseconds).
- END before START makes FFmpeg refuse the whole file. An unset END is filled by
  ffprobe from the next chapter's start, or the chapter's own start.
- A TIMEBASE number that does not fit in 32 bits wraps; START and END are clipped
  to 64 bits.
- The file duration is the end of the last chapter listed.

## Output

One line per finding, `<file>:<line> <check> <severity>: <message>`, then the chapter
table and a footer. Checks: `header`, `start-missing`, `end-missing`,
`timebase-late`, `leading-space`, `section-name`, `section-trailing`, `repeated-key`,
`time-tag`, `ignored-line`, `end-before-start`, `zero-length`, `timebase`,
`no-timebase`, `not-integer`, `negative`, `overflow`, `overlap`, `unordered`, `gap`,
`duration`, `past-end`.

## Limits

Input must be UTF-8, at most 1048576 bytes and 1000 chapters, with no NUL byte, no
control byte other than tab, LF and CR, and no CR without LF. Chapters whose time
base is not positive, and chapters whose END is before START, are left out of the
timeline checks. When any chapter's time base is not positive, an unset END is
shown as n/a. The duration line says "no usable duration" where FFmpeg's value is
not a real time. Times are exact fractions, shown rounded half away from zero to 6
decimals.

## Not covered

Whether any player shows the chapters, other FFmpeg versions, embedding into a
container, `[STREAM]` content and other chapter formats.

## Source

FFmpeg documentation, "Metadata" in ffmpeg-formats:
https://ffmpeg.org/ffmpeg-formats.html#Metadata-1. The example in
`samples/doc-example.txt` is the example from that page, with the chapter title's
digit changed to the letter A.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/ffmetadata-chapter-check/issues) or start a [discussion](https://github.com/bde-labs/ffmetadata-chapter-check/discussions). Run `bash check` from the repository root to verify all tests offline.
