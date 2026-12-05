import json
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


class InputError(Exception):
    pass


@dataclass
class Finding:
    line: int
    check: str
    severity: str
    message: str


@dataclass
class Chapter:
    index: int
    line: int
    timebase: Tuple[int, int] = (1, 1000000000)
    start: int = 0
    end_raw: Optional[int] = None
    end: Optional[int] = None
    title: Optional[str] = None


@dataclass
class Reading:
    findings: List[Finding] = field(default_factory=list)
    chapters: List[Chapter] = field(default_factory=list)


def quote(data):
    if isinstance(data, bytes):
        data = data.decode('utf-8', 'replace')
    return json.dumps(data, ensure_ascii=False)


def clip(n):
    return max(-(2**63), min(2**63-1, n))


def scan(line, key, count=1):
    pos = 0
    values = []
    parts = [key.encode() + b'='] + ([b'/'] if count == 2 else [])
    for literal in parts:
        for b in literal:
            if pos == len(line):
                return (len(values) or -1), values, b''
            if line[pos] != b:
                return len(values), values, b''
            pos += 1
        while pos < len(line) and line[pos] in b' \t\n\v\f\r':
            pos += 1
        if pos == len(line):
            return (len(values) or -1), values, b''
        m = re.match(rb'[+-]?[0-9]+', line[pos:])
        if not m:
            return len(values), values, b''
        values.append(int(m.group()))
        pos += len(m.group())
    return len(values), values, line[pos:].removesuffix(b'\r')


class Cursor:
    def __init__(self, data):
        self.data, self.pos, self.eof, self.line_no = data, 0, False, 1

    def get(self):
        if self.pos == len(self.data):
            self.eof = True
            return 0
        c = self.data[self.pos]
        self.pos += 1
        if c == 10:
            self.line_no += 1
        return c

    def line(self, chapter=False):
        while True:
            number = self.line_no
            out = bytearray()
            prev = 32
            while True:
                c = self.get()
                if chapter:
                    if c in (0, 10):
                        break
                    if len(out) < 255:
                        out.append(c)
                    if c == 92:
                        c = self.get()
                        if len(out) < 255:
                            out.append(c)
                        if self.eof:
                            break
                else:
                    if c in (0, 10, 13) and prev != 92:
                        if c == 13:
                            nxt = self.get()
                            if nxt != 10 and not self.eof:
                                self.pos -= 1
                        break
                    out.append(c)
                    prev = c
                    if self.eof:
                        break
            line = bytes(out).split(b'\0', 1)[0]
            if self.eof or (line and line[:1] not in (b';', b'#')):
                return line, number, self.eof


def read(data: bytes) -> Reading:
    if not data:
        raise InputError('empty file')
    if len(data) > 1048576:
        raise InputError('larger than 1048576 bytes')
    try:
        data.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError('not UTF-8')
    for i, b in enumerate(data):
        if b == 0:
            raise InputError('NUL byte at offset %d' % i)
        if b == 13 and (i + 1 == len(data) or data[i+1] != 10):
            raise InputError('CR not followed by LF at offset %d' % i)
        if (b < 32 and b not in (9, 10, 13)) or b == 127:
            raise InputError('control byte 0x%02x at offset %d' % (b, i))
    result = Reading()
    def add(line, check, severity, msg):
        result.findings.append(Finding(line, check, severity, msg))
    bad_header = not data.startswith(b';FFMETADATA')
    if bad_header:
        start = 'file starts with a UTF-8 byte order mark' if data.startswith(b'\xef\xbb\xbf') else 'file does not begin with ;FFMETADATA'
        add(1, 'header', 'error', start + ': FFmpeg\'s probe fails ("Invalid data found when processing input") unless -f ffmetadata is forced')
    else:
        version = data.split(b'\n', 1)[0][len(b';FFMETADATA'):].rstrip(b'\r')
        if version != b'1':
            add(1, 'header', 'warning', 'version %s is not 1, the only documented version (FFmpeg 7.1.5 still reads the file)' % quote(version))
        n = data.count(b'\r\n')
        if n:
            add(data[:data.index(b'\r\n')].count(b'\n')+1, 'header', 'info', '%d line(s) end in CR LF: FFmpeg accepts them and drops the CR from tags' % n)
    cursor = Cursor(data)
    where = 'the global tags'
    keys = {}
    current = None
    streams = 0
    leading = set()
    def found(line, number, eof, chapter_line):
        if not line and eof:
            return 'end of file', chapter_line
        if line == b'\r':
            return '"\\r" (a blank line in a CR LF file is not skipped here)', number
        return quote(line), number
    def space(line, number):
        stripped = line.lstrip(b' \t')
        if stripped != line and number not in leading:
            for k in ('TIMEBASE', 'START', 'END'):
                if stripped.startswith(k.encode()+b'='):
                    add(number, 'leading-space', 'warning', 'whitespace before %s=: FFmpeg does not read this line as %s' % (k, k))
                    leading.add(number)
                    break
    def value_findings(key, val, rest, number):
        if rest:
            add(number, 'not-integer', 'warning', '%s: FFmpeg reads the leading integer %s and ignores %s' % (key, val, quote(rest)))
        v = clip(val)
        if v != val:
            add(number, 'overflow', 'error', '%s %s is outside the 64-bit range: FFmpeg uses %s' % (key, val, v))
        if v < 0:
            add(number, 'negative', 'warning', '%s %s is negative: documented as a positive integer (FFmpeg 7.1.5 accepts it)' % (key, v))
        return v
    while not cursor.eof:
        line, number, eof = cursor.line()
        if not line:
            continue
        section = next((x for x in (b'[CHAPTER]', b'[STREAM]') if line.startswith(x)), None)
        if section:
            if len(line) > len(section):
                add(number, 'section-trailing', 'warning', 'text %s after %s: FFmpeg 7.1.5 still opens the section, the development source would not' % (quote(line[len(section):]), section.decode()))
            keys = {}
            if section == b'[STREAM]':
                where = 'stream %d' % streams
                streams += 1
                current = None
                continue
            if len(result.chapters) == 1000:
                raise InputError('more than 1000 chapters')
            current = Chapter(len(result.chapters), number)
            prev = result.chapters[-1] if result.chapters else None
            result.chapters.append(current)
            where = 'chapter %d' % current.index
            line, ln, eof = cursor.line(True)
            count, vals, rest = scan(line, 'TIMEBASE', 2)
            if count == 0:
                add(number, 'no-timebase', 'warning', 'no TIMEBASE: START and END count nanoseconds (1/1000000000 s)')
                space(line, ln)
            else:
                raw = (vals + [1, 1000000000]) if not vals else (vals + [1000000000])
                raw = raw[:2]
                tb = tuple((clip(v)+2**31) % 2**32-2**31 for v in raw)
                current.timebase = tb
                desc, fl = found(line, ln, eof, number)
                if count != 2:
                    add(fl, 'timebase', 'error', 'TIMEBASE needs <num>/<den>, found %s: FFmpeg uses %s/%s' % (desc, *tb))
                else:
                    if rest:
                        add(ln, 'not-integer', 'warning', 'TIMEBASE: FFmpeg reads %s/%s and ignores %s' % (*raw, quote(rest)))
                    if tuple(raw) != tb:
                        add(ln, 'timebase', 'error', 'TIMEBASE %s/%s does not fit in 32 bits: FFmpeg reads it as %s/%s' % (*raw, *tb))
                    elif tb[1] == 0:
                        add(ln, 'timebase', 'error', 'TIMEBASE %s/0 has a zero denominator: times become infinite or not a number' % tb[0])
                    elif tb[0] <= 0 or tb[1] < 0:
                        add(ln, 'timebase', 'error', 'TIMEBASE %s/%s is not positive: times come out as 0 or negative' % tb)
                line, ln, eof = cursor.line(True)
            count, vals, rest = scan(line, 'START')
            if count <= 0:
                space(line, ln)
                desc, fl = found(line, ln, eof, number)
                current.start = prev.end_raw if prev and prev.end_raw is not None else 0
                origin = "the previous chapter's END value %s, in this chapter's time base" % current.start if prev and prev.end_raw is not None else '0'
                add(fl, 'start-missing', 'error', 'expected START=<integer>, found %s: FFmpeg starts this chapter at %s' % (desc, origin))
            else:
                current.start = value_findings('START', vals[0], rest, ln)
                line, ln, eof = cursor.line(True)
            count, vals, rest = scan(line, 'END')
            if count <= 0:
                space(line, ln)
                desc, fl = found(line, ln, eof, number)
                if line.startswith(b'TIMEBASE='):
                    add(fl, 'timebase-late', 'error', 'TIMEBASE after START: FFmpeg reads TIMEBASE only as the first line of a chapter, drops this line and leaves END unset')
                else:
                    add(fl, 'end-missing', 'error', 'expected END=<integer>, found %s: FFmpeg leaves END unset; the table shows the end ffprobe fills in (n/a when a chapter has a time base that is not positive)' % desc)
            else:
                end = value_findings('END', vals[0], rest, ln)
                if end != -(2**63):
                    current.end_raw = current.end = end
                    if end < current.start:
                        add(ln, 'end-before-start', 'error', 'END %s is before START %s: FFmpeg 7.1.5 refuses the whole file ("Chapter end time %s before start %s")' % (end, current.start, end, current.start))
                    elif end == current.start:
                        add(ln, 'zero-length', 'info', 'START and END are both %s: a zero-length chapter' % end)
            continue
        pos = 0
        while pos < len(line) and line[pos] != 61:
            pos += 2 if line[pos] == 92 else 1
        if pos >= len(line):
            if number == 1 and bad_header:
                continue
            if line.lstrip(b' \t').startswith(b'['):
                add(number, 'section-name', 'warning', '%s is not a section header: FFmpeg reads only [CHAPTER] and [STREAM] in upper case, so the lines after it stay in %s' % (quote(line), where))
            else:
                add(number, 'ignored-line', 'warning', "no '=' in %s: FFmpeg ignores this line" % quote(line))
            continue
        def unescape(part):
            return re.sub(rb'\\(.)|\\$', lambda m: m.group(1) or b'', part, flags=re.S).decode('utf-8', 'replace')
        key, val = unescape(line[:pos]), unescape(line[pos+1:])
        folded = key.lower()
        if key in ('TIMEBASE', 'START', 'END'):
            add(number, 'time-tag', 'warning', '%s= here is not in its place after [CHAPTER]: FFmpeg stores it as a tag in %s and it sets no time' % (key, where))
        if folded in keys:
            add(number, 'repeated-key', 'warning', 'key %s is set again in %s (first on line %d): FFmpeg keeps the last value' % (quote(key), where, keys[folded]))
        keys[folded] = number
        if current is not None and folded == 'title':
            current.title = val
    result.findings.sort(key=lambda f: f.line)
    return result
