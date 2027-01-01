# Brief for a page reader

Template of the instructions for a subagent that reads page scans line by line.
Fill in the `<...>` parts, save the result as `BRIEF.md` next to the scans,
copy it into the folder of every reader (see `readers.md`) and point the reader to that copy,
giving each subagent its own list of pages (8-10 pages work well).
The format of the output files is what the scripts of this skill consume, so keep it as is.
Do not name the existing transcription in the brief: a reader who can find it will use it.

For a source cut into columns (`prepare_pages.py --columns`) adapt the _Inputs_ and _Output_ sections:
the unit is the column `p-NNN-K`, the whole page lies in `full/p-NNN.jpg`
and serves for the layout and the page number only,
and the `#N` line goes into the file of the left column.
A page number standing above the columns is not on the column images.
Neither is a heading set across the columns:
cut it out of the whole page into an image of its own and name it in the brief,
with its `#H` lines going first into the file of the left column.

---

# Task: line-by-line reading of scanned pages of <a printed book / a manuscript>

You are producing an independent, letter-accurate reading of scanned pages of
<title, author, place, year>, in <language>, <printed in ... type / written in ... hand>.
The spelling is that of <the period>, not the modern one.
Your output will be compared with other readings of the same pages,
and used to learn where every line of the source ends.
So two things matter above all: (1) exact line breaks, (2) exact letters as they stand in the source.

**Do not read any file outside the working folder named below,
and do not search for the text of this source anywhere.**
Your reading must be independent, made from the images only.
Do not modify anything outside the working folder either.

## Inputs

Working folder: `<absolute path of the reader's folder, <workdir>/runs/<reader>>`

- `pages/p-NNN.jpg`: full page scan.
- `halves/p-NNNa.jpg`, `halves/p-NNNb.jpg`: enlarged top / bottom halves of the same page
  (they overlap by a few lines).

For every page assigned to you: look at the full page first, then at both halves,
and read from the enlarged halves, using the full page for the overall layout.
If a letter is still unclear, crop and enlarge that region with Python / PIL
(write the crops to `crops-<your first page number>/` in the working folder) and look again.

## Output

For page `p-NNN` write `lines/p-NNN.txt` (UTF-8) in the working folder:
one output line per line of the source, top to bottom, nothing merged, nothing split, no blank lines.

Line prefixes (exactly one of them when applicable, otherwise no prefix):

- `#N ` page number as it stands on the page (e.g. `#N 12`, `#N xiv`).
- `#S ` signature mark at the bottom (e.g. `#S A 2`).
- `#C ` catchword at the bottom right (a lone word repeating the start of the next page).
- `#H ` a line of a heading.
- `#F ` a line of a footnote or of a marginal note.
- `#P ` first line of a paragraph (the line is indented), in the main text or in a footnote
  (for a footnote use `#F#P `).
- `#X ` anything else that is not text of the source (ornaments, rules, stamps, later handwriting):
  describe it in a few English words.
  A running headline gets `#X ` as well, followed by its text: the scripts leave `#X` lines out.

## How to type the text

Apply ONLY these substitutions (they are the conventions of the target transcription):

<the substitutions for the language of the source,
copied from the `#unicode` section of docs/bib/transcriptions.md>

Also note the letterforms of this source that are easy to misread:

<e.g. "the letter т looks like a Latin m", "long ſ differs from f only by the crossbar",
"final ъ is a tall letter with a flag at the top left, capital Ь has no flag">

Everything else is typed EXACTLY as it stands, even when it looks wrong:

- Do not correct misprints, old spellings, odd grammar or doubled / missing words.
  Read letter by letter, do not guess a word from its outline, and never "repair" it.
  A real misprint (missing / swapped / wrong letter) is exactly what we are looking for.
- Keep capitalization, word division and abbreviations exactly as they stand.
- Punctuation marks exactly as they stand.
  If a mark is clearly missing where expected, do not add it, and mention it in your report.
- The spaces around the punctuation marks do not follow the print:
  <the rule of the `#spaces` section of docs/bib/transcriptions.md, with an example from this source>
- Word division at the end of a line: if the line ends with a hyphen
  (it may look like a short thick dash or `=`), end your line with `-`.
  If a word is evidently divided between two lines but no hyphen is there, end the line with `¬`.
  Do not join the two halves.
- A hyphen inside a line (compound word) is typed as `-`.
- Footnote references are typed as they stand, e.g. `(a)`, `(*)`,
  both in the text and at the start of the footnote.
- Italic is not marked, except: wrap an italic personal name in `_..._`.
- If, after enlarging, you still cannot decide between readings, type your best reading
  followed by `{?}` and list it in the report.

Example (a page top, a heading and a paragraph start):

```
#N 4
#H CHAP. II.
#H Of the Manner of Walking.
#P It is proper to observe, that in walk-
ing the body ought to be kept upright,
```

## Self-check before finishing

- Count the text lines on each page and compare with the number of lines in your file.
- Lines of justified text have similar lengths.
  A line much longer or shorter than its neighbours (except the last line of a paragraph)
  means you merged or split lines: read it again.
- Read every line once more against the enlarged half, letter by letter,
  looking specifically for letters you may have silently normalized.

## Report (your final message)

Keep it short:

- files written and line count per page;
- every `{?}` spot with page / line and the alternatives;
- every place where the source looked like a misprint or was otherwise odd
  (missing letter, doubled word, missing space, missing hyphen, wrong page number...),
  quoted exactly as it stands with page / line.
