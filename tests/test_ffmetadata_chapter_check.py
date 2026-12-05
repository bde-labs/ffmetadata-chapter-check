import io
import os
import unittest
from fractions import Fraction

from ffmetadata_chapter_check.cli import check_bytes, main, render
from ffmetadata_chapter_check.reader import InputError, read
from ffmetadata_chapter_check.timeline import show_seconds

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
H = ";FFMETADATA1\n"


def chapter(start, end, tb="1/1000", title=None):
    text = "[CHAPTER]\nTIMEBASE=%s\nSTART=%s\nEND=%s\n" % (tb, start, end)
    return text + ("title=%s\n" % title if title else "")


def run(text, limit=None):
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    report = check_bytes(data, "t", limit)
    return report, render(report)


def found(report):
    return [(f.line, f.check, f.severity) for f in report.findings]


def checks(report):
    return [f.check for f in report.findings]


def rows(output):
    return [line for line in output.splitlines() if line.startswith("  chapter ")]


def message(report, check):
    return [f.message for f in report.findings if f.check == check][0]


def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = main(argv, out, err)
    return rc, out.getvalue(), err.getvalue()


def sample(name):
    return os.path.join(SAMPLES, name)


class ValidTests(unittest.TestCase):
    def test_valid_two_chapters(self):
        report, output = run(H + "title=Game 1\n" + chapter(0, 60000, title="Q1")
                             + chapter(60000, 120000, title="Q2"))
        self.assertEqual(found(report), [(8, "duration", "info")])
        self.assertEqual(message(report, "duration"), "duration 120.0 s: FFmpeg sets the file "
                         "duration to the end of the last chapter listed (chapter 1)")
        self.assertEqual(rows(output), ['  chapter 0: 0.0 s to 60.0 s, title "Q1"',
                                        '  chapter 1: 60.0 s to 120.0 s, title "Q2"'])

    def test_documentation_example(self):
        with open(sample("doc-example.txt"), "rb") as handle:
            report, output = run(handle.read())
        self.assertEqual(checks(report), ["duration"])
        self.assertEqual(rows(output), ['  chapter 0: 0.0 s to 60.0 s, title "chapter #A"'])

    def test_no_chapters(self):
        report, output = run(H + "title=x\n")
        self.assertEqual(found(report), [])
        self.assertEqual(output, "t: 0 chapters\nnot checked: whether any player shows these "
                         "chapters, other FFmpeg versions, embedding into a container\n")


class HeaderTests(unittest.TestCase):
    def test_header_missing(self):
        report, _ = run(chapter(0, 1000))
        self.assertEqual(found(report)[0], (1, "header", "error"))
        self.assertIn("does not begin with ;FFMETADATA", message(report, "header"))

    def test_header_version_2(self):
        report, _ = run(";FFMETADATA2\n" + chapter(0, 1000))
        self.assertEqual(found(report)[0], (1, "header", "warning"))
        self.assertEqual(message(report, "header"), 'version "2" is not 1, the only documented '
                         "version (FFmpeg 7.1.5 still reads the file)")

    def test_header_bom(self):
        report, output = run(b"\xef\xbb\xbf" + (H + chapter(0, 1000)).encode())
        self.assertEqual(checks(report), ["header", "duration"])
        self.assertIn("byte order mark", message(report, "header"))
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 1.0 s, no title"])

    def test_header_blank_first_line(self):
        report, _ = run("\n" + H + chapter(0, 1000))
        self.assertEqual(found(report)[0], (1, "header", "error"))

    def test_crlf_info_table_unchanged(self):
        text = H + chapter(0, 60000, title="Q1")
        report, output = run(text.replace("\n", "\r\n"))
        self.assertEqual(found(report), [(1, "header", "info"), (2, "duration", "info")])
        self.assertEqual(message(report, "header"), "6 line(s) end in CR LF: FFmpeg accepts them "
                         "and drops the CR from tags")
        self.assertEqual(rows(output), rows(run(text)[1]))

    def test_crlf_blank_line_in_chapter(self):
        report, output = run(";FFMETADATA1\r\n[CHAPTER]\r\n\r\nTIMEBASE=1/1000\r\nSTART=0\r\n"
                             "END=1000\r\n")
        self.assertEqual(found(report), [(1, "header", "info"), (2, "no-timebase", "warning"),
                                         (3, "start-missing", "error"), (3, "end-missing", "error"),
                                         (4, "time-tag", "warning"), (5, "time-tag", "warning"),
                                         (6, "time-tag", "warning"), (2, "duration", "info")])
        self.assertIn('"\\r" (a blank line in a CR LF file is not skipped here)',
                      message(report, "start-missing"))
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])


class OrderTests(unittest.TestCase):
    def test_start_before_timebase(self):
        report, output = run(H + "[CHAPTER]\nSTART=0\nTIMEBASE=1/1000\nEND=5000\n")
        self.assertEqual(found(report), [(2, "no-timebase", "warning"), (4, "timebase-late", "error"),
                                         (5, "time-tag", "warning"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_no_end(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\n")
        self.assertEqual(found(report), [(2, "end-missing", "error"), (2, "duration", "info")])
        self.assertEqual(message(report, "end-missing"), "expected END=<integer>, found end of file: "
                         "FFmpeg leaves END unset; the table shows the end ffprobe fills in (n/a when a "
                         "chapter has a time base that is not positive)")
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_no_start(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nEND=5000\n")
        self.assertEqual(found(report), [(4, "start-missing", "error"), (2, "duration", "info")])
        self.assertEqual(message(report, "start-missing"), 'expected START=<integer>, found '
                         '"END=5000": FFmpeg starts this chapter at 0')
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 5.0 s, no title"])

    def test_missing_start_uses_previous_end(self):
        report, output = run(H + chapter(0, 60000) + "[CHAPTER]\nTIMEBASE=1/1000000\nEND=90000000\n")
        self.assertIn("the previous chapter's END value 60000, in this chapter's time base",
                      message(report, "start-missing"))
        self.assertEqual(rows(output)[1], "  chapter 1: 0.06 s to 90.0 s, no title")

    def test_end_missing_drops_title_line(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\ntitle=Q1\n")
        self.assertEqual(checks(report), ["end-missing", "duration"])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_leading_space_timebase(self):
        report, _ = run(H + "[CHAPTER]\n TIMEBASE=1/1000\n")
        self.assertEqual(found(report), [(2, "no-timebase", "warning"), (3, "leading-space", "warning"),
                                         (3, "start-missing", "error"), (3, "end-missing", "error"),
                                         (2, "duration", "info")])

    def test_leading_space_end(self):
        report, _ = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\n\tEND=1000\n")
        self.assertEqual(found(report), [(5, "leading-space", "warning"), (5, "end-missing", "error"),
                                         (2, "duration", "info")])
        self.assertEqual(message(report, "leading-space"), "whitespace before END=: FFmpeg does not "
                         "read this line as END")

    def test_leading_space_start(self):
        report, _ = run(H + "[CHAPTER]\nTIMEBASE=1/1000\n START=0\nEND=1000\n")
        self.assertEqual(found(report), [(4, "leading-space", "warning"), (4, "start-missing", "error"),
                                         (4, "end-missing", "error"), (5, "time-tag", "warning"),
                                         (2, "duration", "info")])

    def test_lowercase_chapter(self):
        report, output = run(H + "[chapter]\nTIMEBASE=1/1000\nSTART=0\nEND=1000\n")
        self.assertEqual(checks(report), ["section-name", "time-tag", "time-tag", "time-tag"])
        self.assertIn("stay in the global tags", message(report, "section-name"))
        self.assertIn("t: 0 chapters", output)

    def test_chapters_plural(self):
        report, _ = run(H + "[CHAPTERS]\n")
        self.assertEqual(found(report), [(2, "section-name", "warning")])

    def test_chapter_trailing_space(self):
        report, output = run(H + "[CHAPTER] \nTIMEBASE=1/1000\nSTART=0\nEND=1000\n")
        self.assertEqual(found(report), [(2, "section-trailing", "warning"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 1.0 s, no title"])

    def test_stream_trailing_text(self):
        report, _ = run(H + "[STREAM]x\ntitle=s\n")
        self.assertEqual(found(report), [(2, "section-trailing", "warning")])

    def test_repeated_global_key(self):
        report, _ = run(H + "title=a\ntitle=b\n")
        self.assertEqual(found(report), [(3, "repeated-key", "warning")])
        self.assertEqual(message(report, "repeated-key"), 'key "title" is set again in the global '
                         "tags (first on line 2): FFmpeg keeps the last value")

    def test_repeated_title_ignores_case(self):
        report, output = run(H + chapter(0, 1000, title="a") + "TITLE=b\n")
        self.assertEqual(checks(report), ["repeated-key", "duration"])
        self.assertEqual(rows(output), ['  chapter 0: 0.0 s to 1.0 s, title "b"'])

    def test_repeated_start_becomes_tag(self):
        report, _ = run(H + chapter(0, 1000) + "START=500\n")
        self.assertEqual(found(report), [(6, "time-tag", "warning"), (2, "duration", "info")])

    def test_ignored_line(self):
        report, _ = run(H + "noequals\n")
        self.assertEqual(found(report), [(2, "ignored-line", "warning")])


class ValueTests(unittest.TestCase):
    def test_end_before_start(self):
        report, _ = run(H + chapter(60000, 1000))
        self.assertEqual(found(report)[0], (5, "end-before-start", "error"))
        self.assertIn('("Chapter end time 1000 before start 60000")', message(report, "end-before-start"))

    def test_zero_length(self):
        report, _ = run(H + chapter(500, 500))
        self.assertEqual(found(report), [(5, "zero-length", "info"), (2, "duration", "info")])

    def test_no_timebase(self):
        report, output = run(H + "[CHAPTER]\nSTART=0\nEND=60000\n")
        self.assertEqual(found(report), [(2, "no-timebase", "warning"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.00006 s, no title"])

    def test_not_integer(self):
        report, output = run(H + chapter("1.5", 1000))
        self.assertEqual(message(report, "not-integer"), 'START: FFmpeg reads the leading integer 1 '
                         'and ignores ".5"')
        self.assertEqual(rows(output), ["  chapter 0: 0.001 s to 1.0 s, no title"])

    def test_negative(self):
        report, output = run(H + chapter(-5, 1000))
        self.assertEqual(found(report), [(4, "negative", "warning"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: -0.005 s to 1.0 s, no title"])

    def test_timebase_zero_denominator(self):
        report, output = run(H + chapter(0, 1000, tb="1/0"))
        self.assertEqual(found(report), [(3, "timebase", "error"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: n/a to n/a, no title"])

    def test_timebase_zero_numerator(self):
        report, output = run(H + chapter(1000, 2000, tb="0/1000"))
        self.assertEqual(checks(report), ["timebase", "duration"])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_timebase_no_denominator(self):
        report, _ = run(H + chapter(0, 1000, tb="1000"))
        self.assertEqual(message(report, "timebase"), 'TIMEBASE needs <num>/<den>, found '
                         '"TIMEBASE=1000": FFmpeg uses 1000/1000000000')

    def test_timebase_wraps_to_32_bits(self):
        report, output = run(H + chapter(0, 1000, tb="4294967297/1000"))
        self.assertEqual(found(report), [(3, "timebase", "error"), (2, "duration", "info")])
        self.assertEqual(message(report, "timebase"), "TIMEBASE 4294967297/1000 does not fit in 32 "
                         "bits: FFmpeg reads it as 1/1000")
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 1.0 s, no title"])

    def test_timebase_negative(self):
        for tb, row in (("-1/1000", "  chapter 0: 0.0 s to -1.0 s, no title"),
                        ("1/-1000", "  chapter 0: 0.0 s to -1.0 s, no title")):
            report, output = run(H + chapter(0, 1000, tb=tb))
            self.assertEqual(checks(report), ["timebase", "duration"], tb)
            self.assertIn("is not positive: times come out as 0 or negative", message(report, "timebase"))
            self.assertEqual(rows(output), [row], tb)

    def test_timebase_at_end_of_file(self):
        report, output = run(H + "[CHAPTER]\n")
        self.assertEqual(found(report), [(2, "timebase", "error"), (2, "start-missing", "error"),
                                         (2, "end-missing", "error"), (2, "duration", "info")])
        self.assertEqual(message(report, "timebase"), "TIMEBASE needs <num>/<den>, found end of file: "
                         "FFmpeg uses 1/1000000000")
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_timebase_trailing_text(self):
        report, output = run(H + chapter(0, 1000, tb="1/1000.5"))
        self.assertEqual(found(report), [(3, "not-integer", "warning"), (2, "duration", "info")])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 1.0 s, no title"])

    def test_overflow(self):
        report, _ = run(H + chapter(0, "99999999999999999999"))
        self.assertEqual(found(report)[0], (5, "overflow", "error"))
        self.assertEqual(message(report, "overflow"), "END 99999999999999999999 is outside the "
                         "64-bit range: FFmpeg uses 9223372036854775807")

    def test_overflow_gives_no_usable_duration(self):
        report, _ = run(H + chapter(0, "99999999999999999999"))
        self.assertEqual(message(report, "duration"), "no usable duration: the last chapter listed "
                         "(chapter 0) has an END too large to convert to microseconds")

    def test_negative_overflow_end_is_unset(self):
        report, output = run(H + chapter(0, "-99999999999999999999"))
        self.assertEqual(checks(report), ["overflow", "negative", "duration"])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])


class TimelineTests(unittest.TestCase):
    def test_overlap(self):
        report, _ = run(H + chapter(0, 60000) + chapter(30000, 90000))
        self.assertEqual(found(report), [(6, "overlap", "warning"), (6, "duration", "info")])
        self.assertEqual(message(report, "overlap"), "chapter 1 (30.0 to 90.0 s) overlaps chapter 0 "
                         "(0.0 to 60.0 s): FFmpeg accepts it")

    def test_gap_and_duration(self):
        report, _ = run(H + chapter(0, 1000) + chapter(5000, 6000))
        self.assertEqual(found(report), [(6, "gap", "info"), (6, "duration", "info")])
        self.assertIn("duration 6.0 s", message(report, "duration"))

    def test_unordered_duration_is_last_listed(self):
        report, _ = run(H + chapter(0, 1000) + chapter(5000, 6000) + chapter(2000, 3000))
        self.assertEqual(found(report), [(6, "gap", "info"), (10, "unordered", "warning"),
                                         (10, "duration", "info")])
        self.assertEqual(message(report, "duration"), "duration 3.0 s: FFmpeg sets the file duration "
                         "to the end of the last chapter listed (chapter 2), although chapter 1 "
                         "ends later at 6.0 s")

    def test_past_end(self):
        report, _ = run(H + chapter(0, 1000) + chapter(5000, 6000) + chapter(2000, 3000),
                        Fraction(4))
        self.assertEqual([f.line for f in report.findings if f.check == "past-end"], [6])
        self.assertEqual(message(report, "past-end"), "chapter 1 ends at 6.0 s, after --duration "
                         "4.0 s")

    def test_mixed_timebases(self):
        report, output = run(H + chapter(0, 1001, tb="1/30000") + chapter(3003, 6006, tb="1/90000"))
        self.assertEqual(checks(report), ["duration"])
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.033367 s, no title",
                                        "  chapter 1: 0.033367 s to 0.066733 s, no title"])

    def test_overlap_across_timebases(self):
        report, _ = run(H + chapter(0, 2000) + chapter(90000, 270000, tb="1/90000"))
        self.assertEqual(message(report, "overlap"), "chapter 1 (1.0 to 3.0 s) overlaps chapter 0 "
                         "(0.0 to 2.0 s): FFmpeg accepts it")

    def test_unset_end_not_modelled_with_bad_timebase(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=x\n"
                             + chapter(5, 6, tb="0/1000"))
        self.assertEqual(rows(output)[0], "  chapter 0: 0.0 s to n/a, no title")

    def test_unset_end_filled_from_next_start(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=x\n" + chapter(5000, 6000))
        self.assertEqual(checks(report), ["end-missing", "duration"])
        self.assertEqual(rows(output)[0], "  chapter 0: 0.0 s to 5.0 s, no title")

    def test_no_end_swallows_next_chapter(self):
        report, output = run(H + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\n" + chapter(5000, 6000))
        self.assertEqual(found(report), [(5, "end-missing", "error"), (6, "time-tag", "warning"),
                                         (7, "time-tag", "warning"), (8, "time-tag", "warning"),
                                         (2, "duration", "info")])
        self.assertEqual(message(report, "end-missing"), 'expected END=<integer>, found "[CHAPTER]": '
                         "FFmpeg leaves END unset; the table shows the end ffprobe fills in (n/a when a "
                         "chapter has a time base that is not positive)")
        self.assertEqual(rows(output), ["  chapter 0: 0.0 s to 0.0 s, no title"])

    def test_show_seconds(self):
        self.assertEqual(show_seconds(Fraction(1, 3)), "0.333333")
        self.assertEqual(show_seconds(Fraction(-1, 200)), "-0.005")
        self.assertEqual(show_seconds(Fraction(120)), "120.0")
        self.assertEqual(show_seconds(Fraction(1, 2000000)), "0.000001")
        self.assertEqual(show_seconds(Fraction(-1, 2000000)), "-0.000001")
        self.assertEqual(show_seconds(Fraction(-1, 4000000)), "0.0")

    def test_many_blank_lines_keep_exact_line_numbers_linearly(self):
        blanks = 128000
        text = H + ("\n" * blanks) + "[CHAPTER]\nTIMEBASE=1/1000\nSTART=10\nEND=5\n"
        reading = read(text.encode())
        self.assertEqual(len(reading.chapters), 1)
        self.assertEqual(reading.chapters[0].line, 2 + blanks)
        self.assertEqual(
            [(f.line, f.check, f.severity) for f in reading.findings],
            [(5 + blanks, "end-before-start", "error")],
        )

    def test_line_numbers_after_escaped_newlines_and_crlf(self):
        text = (
            ";FFMETADATA1\r\n"
            "comment=first\\\nsecond\r\n"
            "\r\n"
            "[CHAPTER]\r\n"
            "TIMEBASE=1/1000\n"
            "START=0\n"
            "END=1000\n"
            "title=a\\\nb\n"
            "junkline\n"
        )
        reading = read(text.encode())
        self.assertEqual(len(reading.chapters), 1)
        self.assertEqual(reading.chapters[0].line, 5)
        self.assertEqual(reading.chapters[0].title, "a\nb")
        self.assertIn((11, "ignored-line", "warning"), [(f.line, f.check, f.severity) for f in reading.findings])


class InputTests(unittest.TestCase):
    def assert_input_error(self, data, text):
        with self.assertRaises(InputError) as caught:
            read(data)
        self.assertEqual(str(caught.exception), text)

    def test_input_empty(self):
        self.assert_input_error(b"", "empty file")

    def test_input_not_utf8(self):
        self.assert_input_error(b";FFMETADATA1\n\xff\n", "not UTF-8")

    def test_input_nul(self):
        self.assert_input_error(b";FFMETADATA1\n\x00\n", "NUL byte at offset 13")

    def test_input_lone_cr(self):
        self.assert_input_error(b";FFMETADATA1\rtitle=a\n", "CR not followed by LF at offset 12")

    def test_input_control_byte(self):
        self.assert_input_error(b";FFMETADATA1\n\x1b\n", "control byte 0x1b at offset 13")

    def test_input_too_large(self):
        self.assert_input_error(b";" * 1048577, "larger than 1048576 bytes")

    def test_input_too_many_chapters(self):
        self.assert_input_error((H + chapter(0, 1000) * 1001).encode(), "more than 1000 chapters")


class CliTests(unittest.TestCase):
    def assert_sample(self, argv, expected, want_rc):
        rc, out, err = cli(argv)
        with open(sample(expected), encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual((rc, err), (want_rc, ""))
        self.assertEqual(out.replace(SAMPLES + os.sep, "samples/"), text)

    def test_cli_valid_sample(self):
        self.assert_sample([sample("valid.txt")], "valid.expected", 0)

    def test_cli_doc_example_sample(self):
        self.assert_sample([sample("doc-example.txt")], "doc-example.expected", 0)

    def test_cli_problems_sample(self):
        self.assert_sample([sample("problems.txt")], "problems.expected", 1)

    def test_cli_timeline_sample(self):
        self.assert_sample(["--duration", "4", sample("timeline.txt")], "timeline.expected", 0)

    def test_cli_two_files(self):
        rc, out, _ = cli([sample("valid.txt"), sample("problems.txt")])
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("not checked:"), 2)

    def test_cli_missing_file(self):
        path = sample("does-not-exist.txt")
        self.assertEqual(cli([path]), (2, "", "error: %s: cannot read the file\n" % path))

    def test_cli_empty_file(self):
        path = os.path.join(SAMPLES, "bad", "empty.txt")
        self.assertEqual(cli([path]), (2, "", "error: %s: empty file\n" % path))

    def test_cli_bad_file_and_good_file(self):
        rc, out, err = cli([os.path.join(SAMPLES, "bad", "empty.txt"), sample("valid.txt")])
        self.assertEqual(rc, 2)
        self.assertIn("valid.txt: 2 chapters", out)
        self.assertTrue(err.startswith("error: "))

    def test_cli_usage(self):
        usage = "usage: python3 -B -m ffmetadata_chapter_check [--duration SECONDS] FILE...\n"
        for argv in ([], ["-x", "f"], ["-"], ["--json", "f"], ["--duration"], ["--duration", "0", "f"],
                     ["--duration", "-1", "f"], ["--duration", "1e3", "f"], ["--duration", "abc", "f"],
                     ["--duration", "1.1234567", "f"], ["--duration", "4", "--duration", "5", "f"],
                     ["--duration", "4"]):
            self.assertEqual(cli(argv), (2, "", usage), argv)

    def test_cli_duration_decimal(self):
        rc, out, _ = cli(["--duration", "5.5", sample("timeline.txt")])
        self.assertEqual(rc, 0)
        self.assertIn("chapter 1 ends at 6.0 s, after --duration 5.5 s", out)


if __name__ == "__main__":
    unittest.main()
