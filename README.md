# Fix Google Slides PDF export: extra space where text changes colour

**Google Slides adds a big gap which like a double space in exported PDFs wherever a line of text changes colour.** When you highlight one word in a different colour and go *File → Download → PDF Document (.pdf)*, and the PDF reads:

```text
Before:  New data processing capabilities can produce        new markets.
After:   New data processing capabilities can produce new markets.
```

The slide looks perfect in the browser. Only the exported PDF is broken. Google has not fixed it.

This tool fixes the PDF you already exported. One command. No Google account, no re-export, and nothing else in the file is touched 

---

## Quick start (about 60 seconds)

### 1. Install `uv` once (if you don't have it)

macOS / Linux:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Then open a **new** terminal window.

### 2. Run it on your PDF

```bash
uvx --from git+https://github.com/warproxxx/fix-google-slide-pdf-export fix-google-slides-pdf deck.pdf
```

### 3. Open `deck_fixed.pdf`

That's it. `uv` downloads Python and the two dependencies into its cache the first time; nothing is installed system-wide.

---

## Other ways to run it

**Clone the repo and run the script directly** (no install, `uv` reads the dependencies from the top of the file):

```bash
git clone https://github.com/warproxxx/fix-google-slide-pdf-export
cd fix-google-slide-pdf-export
uv run fix_color_spacing.py deck.pdf
```

**Install it as a permanent command:**

```bash
uv tool install git+https://github.com/warproxxx/fix-google-slide-pdf-export
fix-google-slides-pdf deck.pdf
```

**Plain Python / pip, no uv:**

```bash
pip install pypdf pdfplumber
python fix_color_spacing.py deck.pdf
```

---

## What you'll see

```text
$ fix-google-slides-pdf deck.pdf
  page 2   19.0pt  center 'New data processing capabilities can produce new markets.'
  page 4   19.2pt  center 'And, we’ll give it to them on a regulated venue.'

2 line(s) fixed -> deck_fixed.pdf
```

Each row is one line that was fixed: the page, how many points of extra gap were removed, the alignment that was preserved (left / center / right) and the text of the line.

Want to see what would change without writing anything?

```bash
fix-google-slides-pdf deck.pdf --dry-run
```

---

## Options

| Flag | Default | What it does |
|------|---------|--------------|
| `-o, --output FILE` | `<input>_fixed.pdf` | Where to write the fixed PDF |
| `--dry-run` | off | Report the lines that would change, write nothing |
| `--min-gap PT` | `0.5` | Ignore gaps smaller than this (points) |
| `--max-gap PT` | `40` | Ignore gaps larger than this — big gaps are probably real layout, e.g. table columns |
| `--align-margin PT` | `15` | A line closer than this to the edge of its text box counts as anchored to that edge, so it is re-anchored there after the gap closes |
| `-q, --quiet` | off | Only print the final summary |

---

## How it works

Google Slides writes every differently-coloured run of text on a line as a **separate text object** in the PDF, and positions each following run a little too far to the right — the width of the gap is roughly the width of the space that was already drawn, plus a bit. The result is a visible double (or triple) space at every colour change.

The script:

1. Reads each page's content stream and finds every text object, its colour and its starting position.
2. Uses `pdfplumber` to see where the glyphs actually landed on the page and measures the gap at every colour boundary on each line.
3. Shifts the following runs left so the gap is exactly the one space glyph that is already there.
4. Re-anchors the whole line so its alignment (left / centred / right) is unchanged — a centred title stays centred.
5. Rewrites only the x-coordinate of those text objects. Everything else in the PDF is untouched.

It also works on PDFs from some HTML-to-PDF pipelines that have the same habit.

---

## Limitations

- It fixes gaps at **colour** changes. If your gap is at a bold / italic / font-size change instead, please [open an issue](https://github.com/warproxxx/fix-google-slide-pdf-export/issues) with a one-slide sample PDF.
- Lines where the text objects can't be matched to the rendered glyphs are skipped and reported, never guessed at.
- Gaps wider than `--max-gap` (40pt by default) are assumed to be intentional layout, such as separate columns.
- Text inside embedded form XObjects and rotated text are not processed.

---

## Why not just re-export?

The usual workarounds all cost you something: making the whole line one colour (loses the emphasis), exporting to PowerPoint and converting from there (changes fonts and layout), or hand-editing the PDF in Acrobat (slow, per line). This keeps the PDF Google gave you and only closes the gaps.

---

## Also known as

People describe this bug in a lot of ways. If you got here searching for any of these, you're in the right place:

- Google Slides export PDF extra space between words
- Google Slides download as PDF double space
- Google Slides PDF spacing issue with coloured / highlighted text
- Google Slides PDF gap after coloured word
- Google Slides PDF text spacing wrong when font colour changes
- Google Slides PDF export adds whitespace mid-sentence
- Google Slides exported PDF kerning / letter spacing bug
- Google Slides PDF looks different from the slide, extra spaces

---

## Development

```bash
git clone https://github.com/warproxxx/fix-google-slide-pdf-export
cd fix-google-slide-pdf-export
uv sync                                   # creates .venv with pypdf + pdfplumber
uv run fix-google-slides-pdf deck.pdf --dry-run
```

Dependencies: [pypdf](https://github.com/py-pdf/pypdf) (rewrite the content stream) and [pdfplumber](https://github.com/jsvine/pdfplumber) (measure where glyphs land). Python 3.9+.

## License

MIT
