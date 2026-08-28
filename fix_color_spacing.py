#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pypdf>=4", "pdfplumber>=0.11"]
# ///
"""
fix_color_spacing.py — close the extra gap that slide exporters insert
wherever a line of text changes colour mid-sentence.

Google Slides (and some HTML-to-PDF pipelines) draw each coloured run as a
separate text object and position the next run a little too far to the right,
so "produce  new markets." ends up with a visible double space. This script
finds those boundaries and shifts the following runs left so the gap is
exactly the one space glyph that is already drawn — then re-anchors the line
so its alignment (left / centre / right) is unchanged.

Nothing else is touched: fonts, glyphs, images, vector art, links and page
objects are all left exactly as exported.

Usage
-----
    python fix_color_spacing.py deck.pdf                  # -> deck_fixed.pdf
    python fix_color_spacing.py deck.pdf -o out.pdf
    python fix_color_spacing.py deck.pdf --dry-run        # report only
    python fix_color_spacing.py deck.pdf --min-gap 0.3 --max-gap 60

Requires: uv run fix_color_spacing.py deck.pdf   (or: pip install pypdf pdfplumber)
"""

import argparse
import collections
import logging
import sys

import pdfplumber
import pypdf
from pypdf.generic import DecodedStreamObject, NameObject

# --------------------------------------------------------------------------
# Content-stream tokenizer / mini-interpreter
# --------------------------------------------------------------------------

DELIM = b' \t\r\n\x00\x0c()<>[]{}/%'
WS = b' \t\r\n\x00\x0c'


def tokenize(data):
    """Return [(kind, bytes, start, end)] for a PDF content stream."""
    toks, i, n = [], 0, len(data)
    while i < n:
        ch = data[i]
        if ch in WS:
            i += 1
            continue
        if ch == 0x25:  # % comment
            j = data.find(b'\n', i)
            i = n if j < 0 else j + 1
            continue
        if ch == 0x28:  # ( literal string
            depth, j = 1, i + 1
            while j < n:
                c = data[j]
                if c == 0x5C:      # backslash escape
                    j += 2
                    continue
                if c == 0x28:
                    depth += 1
                elif c == 0x29:
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
            toks.append(('str', data[i:j], i, j))
            i = j
            continue
        if ch == 0x3C and i + 1 < n and data[i + 1] != 0x3C:  # <hex string>
            j = data.find(b'>', i) + 1
            toks.append(('hex', data[i:j], i, j))
            i = j
            continue
        if data[i:i + 2] in (b'<<', b'>>'):
            toks.append(('op', data[i:i + 2], i, i + 2))
            i += 2
            continue
        if ch in b'[]{}':
            toks.append(('op', data[i:i + 1], i, i + 1))
            i += 1
            continue
        j = i
        while j < n and data[j] not in DELIM:
            j += 1
        if j == i:
            j = i + 1
        toks.append(('op', data[i:j], i, j))
        i = j
    return toks


def isnum(t):
    if t[0] != 'op':
        return False
    try:
        float(t[1])
        return True
    except ValueError:
        return False


def matmul(m, c):
    a, b, cc, d, e, f = m
    A, B, C, D, E, F = c
    return [a * A + b * C, a * B + b * D,
            cc * A + d * C, cc * B + d * D,
            e * A + f * C + E, e * B + f * D + F]


class Block:
    """One BT..ET text object: colour, font size, text matrix, device x/y."""
    __slots__ = ('color', 'ctm', 'size', 'tm', 'tm_idx', 'x', 'y', 'has_text')


def parse_page(page):
    """Return (tokens, text blocks, filled rectangles in device space)."""
    data = page.get_contents().get_data()
    toks = tokenize(data)

    ctm, color = [1, 0, 0, 1, 0, 0], (0.0, 0.0, 0.0)
    stack, blocks, rects, path = [], [], [], []
    cur, pending = None, []

    for idx, t in enumerate(toks):
        if (isnum(t) or t[0] in ('str', 'hex')
                or (t[0] == 'op' and (t[1] in (b'[', b']') or t[1].startswith(b'/')))):
            pending.append(idx)
            continue

        op = t[1]
        nums = [float(toks[i][1]) for i in pending if isnum(toks[i])]

        if op == b'q':
            stack.append((list(ctm), color))
        elif op == b'Q':
            if stack:
                ctm, color = stack.pop()
                ctm = list(ctm)
        elif op == b'cm' and len(nums) >= 6:
            ctm = matmul(nums[-6:], ctm)
        elif op == b'rg' and len(nums) >= 3:
            color = tuple(nums[-3:])
        elif op == b'g' and len(nums) >= 1:
            color = (nums[-1],) * 3
        elif op == b'm' and len(nums) >= 2:
            path = [(nums[-2], nums[-1])]
        elif op == b'l' and len(nums) >= 2:
            path.append((nums[-2], nums[-1]))
        elif op in (b'f', b'F', b'f*'):
            if len(path) >= 4:
                xs = [p[0] for p in path]
                ys = [p[1] for p in path]
                x0 = ctm[0] * min(xs) + ctm[4]
                x1 = ctm[0] * max(xs) + ctm[4]
                y0 = ctm[3] * min(ys) + ctm[5]
                y1 = ctm[3] * max(ys) + ctm[5]
                rects.append((min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)))
            path = []
        elif op == b'BT':
            cur = Block()
            cur.color, cur.ctm = color, list(ctm)
            cur.size, cur.tm, cur.tm_idx, cur.has_text = None, None, None, False
        elif op == b'Tf' and cur is not None and nums:
            cur.size = nums[-1]
        elif op == b'Tm' and cur is not None and len(nums) >= 6:
            cur.tm = nums[-6:]
            cur.tm_idx = [i for i in pending if isnum(toks[i])][-6:]
        elif op in (b'Tj', b'TJ', b"'", b'"') and cur is not None:
            if any(toks[i][0] in ('str', 'hex') for i in pending):
                cur.has_text = True
        elif op == b'ET' and cur is not None:
            if cur.tm and cur.has_text:
                m = matmul([1, 0, 0, 1, cur.tm[4], cur.tm[5]], cur.ctm)
                cur.x, cur.y = m[4], m[5]
                blocks.append(cur)
            cur = None
        pending = []

    return toks, blocks, rects


# --------------------------------------------------------------------------
# Matching text objects to rendered glyphs, and computing the shifts
# --------------------------------------------------------------------------

def norm_color(c):
    v = c if isinstance(c, (list, tuple)) else (c, c, c)
    return tuple(round(float(x), 4) for x in v)


# Empirical offset from the text-matrix origin to pdfplumber's `top`,
# as a fraction of the font size. Only used to disambiguate which line a
# text object belongs to, so it does not need to be exact.
BASELINE_RATIO = 0.74


def plan_page(page, ppage, min_gap, max_gap, align_margin):
    """Work out how far each text object on this page must move."""
    height = float(page.mediabox.height)
    toks, blocks, rects = parse_page(page)

    lines = collections.defaultdict(list)
    for c in ppage.chars:
        lines[round(c['top'], 1)].append(c)
    for k in lines:
        lines[k].sort(key=lambda c: c['x0'])

    # Attach every text object to the glyph run it produced.
    by_line = collections.defaultdict(list)
    for b in blocks:
        est_top = (height - b.y) - BASELINE_RATIO * (b.size or 0) * abs(b.ctm[0])
        best = None
        for top, cs in lines.items():
            if abs(top - est_top) > 4:
                continue
            for i, c in enumerate(cs):
                if abs(c['x0'] - b.x) < 0.15 and norm_color(c['non_stroking_color']) == norm_color(b.color):
                    key = (abs(top - est_top), abs(c['x0'] - b.x))
                    if best is None or key < best[0]:
                        best = (key, top, i)
        if best:
            by_line[best[1]].append((best[2], b))

    edits, notes = [], []
    for top, items in sorted(by_line.items()):
        items.sort(key=lambda t: t[0])
        cs = lines[top]

        seen, ordered = set(), []
        for i, b in items:
            if i not in seen:
                seen.add(i)
                ordered.append((i, b))
        if len(ordered) < 2:
            continue

        segs = []
        for n, (i, b) in enumerate(ordered):
            end = ordered[n + 1][0] if n + 1 < len(ordered) else len(cs)
            segs.append((b, i, end))

        # Bail out on this line if the run/glyph mapping looks unreliable.
        if not all(norm_color(c['non_stroking_color']) == norm_color(b.color)
                   for b, i, e in segs for c in cs[i:e]):
            notes.append((top, None, 'skipped: could not map runs to glyphs', 0.0))
            continue

        shifts, acc = [0.0] * len(segs), 0.0
        for n in range(len(segs) - 1):
            b, i, e = segs[n]
            b2, i2, e2 = segs[n + 1]
            gap = cs[i2]['x0'] - cs[e - 1]['x1']
            if norm_color(b.color) != norm_color(b2.color) and min_gap < gap < max_gap:
                acc += gap
            shifts[n + 1] = acc
        if acc == 0:
            continue

        # Keep the line's alignment: find the tightest enclosing text box.
        x0, x1 = cs[0]['x0'], cs[-1]['x1']
        box = None
        for r in rects:
            if r[0] <= x0 + 1 and r[1] >= x1 - 1 and (r[1] - r[0]) > (x1 - x0) + 2:
                if box is None or (r[1] - r[0]) < (box[1] - box[0]):
                    box = r
        base, align = 0.0, 'left'
        if box:
            left, right = x0 - box[0], box[1] - x1
            if right < align_margin <= left:
                base, align = acc, 'right'
            elif left >= align_margin and right >= align_margin:
                base, align = acc / 2.0, 'center'

        text = ''.join(c['text'] for c in cs)
        notes.append((top, align, text, acc))
        for n, (b, i, e) in enumerate(segs):
            delta = base - shifts[n]
            if abs(delta) >= 0.01:
                edits.append((b, delta))

    return toks, edits, notes


def apply_edits(page, toks, edits):
    """Rewrite the Tm x-operand of each shifted text object."""
    data = page.get_contents().get_data()
    ops = []
    for b, delta in edits:
        tok = toks[b.tm_idx[4]]
        ops.append((tok[2], tok[3], b.tm[4] + delta / abs(b.ctm[0])))
    for start, end, value in sorted(ops, reverse=True):
        data = data[:start] + f'{value:.5f}'.encode() + data[end:]
    return data


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description='Close the extra gap slide exporters leave at colour changes.')
    ap.add_argument('input', help='exported PDF')
    ap.add_argument('-o', '--output', help='output PDF (default: <input>_fixed.pdf)')
    ap.add_argument('--min-gap', type=float, default=0.5,
                    help='ignore gaps smaller than this, in points (default 0.5)')
    ap.add_argument('--max-gap', type=float, default=40.0,
                    help='ignore gaps larger than this — they are probably real '
                         'layout, e.g. separate columns (default 40)')
    ap.add_argument('--align-margin', type=float, default=15.0,
                    help='a line whose margin to its text box is under this many '
                         'points counts as anchored to that edge (default 15)')
    ap.add_argument('--dry-run', action='store_true', help='report without writing')
    ap.add_argument('-q', '--quiet', action='store_true')
    args = ap.parse_args()
    logging.getLogger('pypdf').setLevel(logging.ERROR)  # hide harmless xref chatter

    out = args.output or args.input.rsplit('.', 1)[0] + '_fixed.pdf'

    reader = pypdf.PdfReader(args.input)
    writer = None if args.dry_run else pypdf.PdfWriter(clone_from=args.input)
    fixed = 0

    with pdfplumber.open(args.input) as plumb:
        for pi, page in enumerate(reader.pages):
            toks, edits, notes = plan_page(
                page, plumb.pages[pi], args.min_gap, args.max_gap, args.align_margin)

            if not args.quiet:
                for top, align, text, acc in notes:
                    if align is None:
                        print(f'  page {pi + 1}: {text}', file=sys.stderr)
                    else:
                        print(f'  page {pi + 1}  {acc:5.1f}pt  {align:<6} '
                              f'{text[:58]!r}')
            if not edits:
                continue
            fixed += len([n for n in notes if n[1] is not None])
            if writer is not None:
                stream = DecodedStreamObject()
                stream.set_data(apply_edits(page, toks, edits))
                writer.pages[pi][NameObject('/Contents')] = writer._add_object(stream)

    if args.dry_run:
        print(f'\n{fixed} line(s) would be fixed (dry run, nothing written).')
        return

    writer.write(out)
    print(f'\n{fixed} line(s) fixed -> {out}')


if __name__ == '__main__':
    main()
