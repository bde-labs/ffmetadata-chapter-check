import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from typing import List, Optional
from .reader import Chapter, Finding, InputError, quote, read
from .timeline import analyze, seconds, show_seconds


@dataclass
class Report:
    name: str
    findings: List[Finding]
    chapters: List[Chapter]


def check_bytes(data: bytes, name: str, limit: Optional[Fraction] = None) -> Report:
    reading = read(data)
    return Report(name, reading.findings + analyze(reading.chapters, limit), reading.chapters)


def render(report: Report) -> str:
    lines = ['%s:%d %s %s: %s' % (report.name, f.line, f.check, f.severity, f.message) for f in report.findings]
    n = len(report.chapters)
    lines.append('%s: %d chapter%s' % (report.name, n, '' if n == 1 else 's'))
    for c in report.chapters:
        def display(v):
            return 'n/a' if v is None or c.timebase[1] == 0 else show_seconds(seconds(c, v)) + ' s'
        title = 'no title' if c.title is None else 'title ' + quote(c.title)
        lines.append('  chapter %d: %s to %s, %s' % (c.index, display(c.start), display(c.end), title))
    lines.append('not checked: whether any player shows these chapters, other FFmpeg versions, embedding into a container')
    return '\n'.join(lines) + '\n'


def main(argv: List[str], stdout, stderr) -> int:
    usage = 'usage: python3 -B -m ffmetadata_chapter_check [--duration SECONDS] FILE...\n'
    files = []
    limit = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == '--duration' and limit is None and i+1 < len(argv):
            i += 1
            v = argv[i]
            if not re.fullmatch(r'[0-9]{1,9}(\.[0-9]{1,6})?', v) or Fraction(v) <= 0:
                stderr.write(usage)
                return 2
            limit = Fraction(v)
        elif arg.startswith('-'):
            stderr.write(usage)
            return 2
        else:
            files.append(arg)
        i += 1
    if not files:
        stderr.write(usage)
        return 2
    rc = 0
    for path in files:
        try:
            with open(path, 'rb') as f:
                data = f.read(1048577)
            report = check_bytes(data, path, limit)
        except OSError:
            stderr.write('error: %s: cannot read the file\n' % path)
            rc = 2
            continue
        except InputError as e:
            stderr.write('error: %s: %s\n' % (path, e))
            rc = 2
            continue
        stdout.write(render(report))
        if rc != 2 and any(f.severity == 'error' for f in report.findings):
            rc = 1
    return rc

def main_cli() -> int:
    return main(sys.argv[1:], sys.stdout, sys.stderr)
