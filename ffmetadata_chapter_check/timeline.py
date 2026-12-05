from fractions import Fraction
from .reader import Finding

MIN = -(2**63)
MAX = 2**63-1


def show_seconds(value: Fraction) -> str:
    value = Fraction(value)
    n = (abs(value.numerator)*1000000*2 + value.denominator) // (2*value.denominator)
    sign = '-' if value < 0 and n else ''
    whole, frac = divmod(n, 1000000)
    return '%s%d.%s' % (sign, whole, ('%06d' % frac).rstrip('0') or '0')


def rescale(a, source, target):
    if a < 0:
        r = rescale(min(-a, MAX), source, target)
        return MIN if r == MIN else -r
    b = source[0]*target[1]
    c = target[0]*source[1]
    r = (a*b+c//2)//c
    return MIN if r > MAX else r


def seconds(chapter, value):
    return Fraction(value * chapter.timebase[0], chapter.timebase[1])


def analyze(chapters, limit):
    if not chapters:
        return []
    last = chapters[-1]
    d = None
    if last.end_raw is not None and min(last.timebase) > 0:
        d = rescale(last.end_raw, last.timebase, (1, 1000000))
        if d == MIN:
            d = None
    if all(min(c.timebase) > 0 for c in chapters):
        maximum = d if d is not None and 0 < d < MAX else 0
        ordered = sorted(chapters, key=lambda c: (seconds(c, c.start), c.index))
        for i, c in enumerate(ordered):
            if c.end_raw is not None:
                continue
            end = rescale(maximum, (1, 1000000), c.timebase) if maximum else None
            if i+1 < len(ordered):
                nxt = ordered[i+1]
                n = rescale(nxt.start, nxt.timebase, c.timebase)
                if n > c.start and (end is None or n < end):
                    end = n
            if end is None or end == MAX or end < c.start:
                end = c.start
            c.end = end
    findings = []
    placed = []
    def add(c, kind, severity, message):
        findings.append(Finding(c.line, kind, severity, message))
    for c in chapters:
        if min(c.timebase) <= 0 or c.end is None or c.end < c.start:
            continue
        s, e = seconds(c, c.start), seconds(c, c.end)
        if placed:
            p, ps, pe = placed[-1]
            if s < ps:
                add(c, 'unordered', 'warning', 'chapter %d starts at %s s, before chapter %d (%s s)' % (c.index, show_seconds(s), p.index, show_seconds(ps)))
        for p, ps, pe in placed:
            if ps < e and s < pe:
                add(c, 'overlap', 'warning', 'chapter %d (%s to %s s) overlaps chapter %d (%s to %s s): FFmpeg accepts it' % (c.index, show_seconds(s), show_seconds(e), p.index, show_seconds(ps), show_seconds(pe)))
        if placed and s > placed[-1][2]:
            p, ps, pe = placed[-1]
            add(c, 'gap', 'info', 'gap of %s s between chapter %d (ends %s s) and chapter %d (starts %s s)' % (show_seconds(s-pe), p.index, show_seconds(pe), c.index, show_seconds(s)))
        if limit is not None and e > limit:
            add(c, 'past-end', 'warning', 'chapter %d ends at %s s, after --duration %s s' % (c.index, show_seconds(e), show_seconds(limit)))
        placed.append((c, s, e))
    if d is None:
        reason = 'has no END' if last.end_raw is None else 'has a time base that is not positive' if min(last.timebase) <= 0 else 'has an END too large to convert to microseconds'
        message = 'no usable duration: the last chapter listed (chapter %d) %s' % (last.index, reason)
    else:
        duration = Fraction(d, 1000000)
        message = 'duration %s s: FFmpeg sets the file duration to the end of the last chapter listed (chapter %d)' % (show_seconds(duration), last.index)
        if placed:
            p, _, e = max(placed, key=lambda item: item[2])
            if e > duration:
                message += ', although chapter %d ends later at %s s' % (p.index, show_seconds(e))
    add(last, 'duration', 'info', message)
    return findings
