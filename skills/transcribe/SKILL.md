---
name: transcribe
description: >
  Work on transcriptions of scanned sources (printed books and manuscripts) kept in transcriptions/:
  split an existing transcription into printed lines (wrapping, `[-]` hyphen marks),
  proofread an existing transcription against its scans with several independent readers
  (different models, preferably of different vendors, or OCR engines such as Tesseract and Kraken),
  or type a new transcription from a PDF or page images.
  Use this whenever the task touches a file in transcriptions/ or asks to check a text against a scan,
  hunt typos or misprints, wrap or unwrap lines, place `{N}` page marks or OCR a historical source,
  even when the user only says "check this text against the PDF" or "type up this manuscript".
---

# Transcriptions of scanned sources

A transcription is the typed text of a source, kept as close to the original as possible:
same spelling, same misprints, same line breaks.
Its value is that a reader can trust it and find any place of it in the scan.
So every task here is about two things: reading the letters that are really there,
and never losing track of where they stand on the page.

Run all the commands from the repo root.
`SKILL` below stands for the folder of this skill (`skills/transcribe`).

## Pick the task

| The user wants | Read |
| -------------- | ---- |
| An existing transcription split into lines as printed, the text itself untouched | `references/wrapping.md` |
| An existing transcription checked for errors against the scan | `references/proofreading.md` |
| A source typed from scratch | `references/new-transcription.md` |

Do the common steps below first, then follow the file of the task.
When a request covers two tasks (check and wrap), wrap first:
the wrapped text can be validated mechanically, and its line numbers make the error report usable.

## Common steps

### 1. Read the rules

`docs/bib/transcriptions.md` (in Russian) defines the markup and the typing conventions.
Read the whole page before creating or editing anything in `transcriptions/`.
It is the source of truth, and this skill does not repeat it.

One rule needs saying twice, because it differs between the scripts
and is the one broken most often (the lists are in the `#unicode` section of that page):

- **Cyrillic sources: letters are replaced, but only a select few.**
  The obsolete letters of the list are replaced or dropped, and nothing else is touched.
  The spelling stays that of the source (`перваго`, `итти`, `танцовать`) and is never modernized.
- **Latin sources: letters are not replaced, only typographic forms are resolved.**
  The long `ſ` and the stylistic ligatures are typed as plain letters.
  Every other letter, accent and abbreviation sign stays as it stands (`Œ`, `ã`, `&`, `⁊`).

In both cases the list is closed.
Never extend it by analogy, and never apply the list of one script to the other.

### 2. Identify the source: language and period

The language decides the letter substitutions, the period decides the letterforms and the spelling
a reader has to expect (long `ſ`, blackletter, pre-reform Russian, a scribe's hand).
A reader who is not told them normalizes old spelling into the modern one,
and an OCR engine gets the wrong model.

Look the source up in the bibliography:

```
grep -rnF -B12 -A4 "<file name of the transcription or of the scan>" bib/
```

From the entry take `langid`, `year`, `location` and `publisher` (they go into the reader brief),
`filename` (the scan inside the e-library) and the id.

When no entry is found, ask the user for the language and the period (a year or a rough date)
before doing anything else, in one question.
The `[year, lang]` prefix of a file name is a hint to offer as the default answer,
not a substitute for asking: it is typed by hand and may describe another edition.
Ask for the scan as well when the user did not give one.
Do not add the entry to the bibliography unless asked.

### 3. Prepare the scans

```
python SKILL/scripts/prepare_pages.py "<source>.pdf" <workdir>
```

This writes `pages/p-NNN.jpg` (NNN is the PDF page number, the embedded scans are not re-encoded),
`halves/` with the enlarged top and bottom half of every page (the letters are read from these)
and `sheets/` with contact sheets.
It needs `pdfimages`, `pdftoppm` and `pdfinfo` from poppler-utils.
Use a scratch folder for `<workdir>`, not the repo.

Look at the contact sheets and write down a page map before reading anything:
which scans carry text, which are plates, music, contents, blanks or fold-outs,
where the page numbering starts and where it has gaps.
The map decides what is read, and it catches a missing or misbound leaf early.

Pages set in two columns are cut into columns: run the script again,
naming the two-column pages of the map.

```
python SKILL/scripts/prepare_pages.py "<source>.pdf" <workdir> --columns 2,3,8-10
```

Every column then stands for a page in all the later steps:
`pages/p-NNN-1.jpg` and `pages/p-NNN-2.jpg` replace `pages/p-NNN.jpg`, which moves to `full/`,
and the readers write `lines/p-NNN-K.txt`.
Look at the top and the bottom of every column image before giving it to a reader.
The script finds the columns by the rule between them,
and a worn rule or a headline across the columns makes it cut them short or too tall.
Pass `--rows NNN:TOP-BOTTOM` for such a page.
Pass it as well for a page with several two-column sections, each with a rule of its own,
giving the rows of the section to be read.

### 4. Get independent readings

Every task needs at least one reading of the scans that is independent of the transcription:
one output line per printed line, letters typed as they stand.
`references/readers.md` tells who can read (models of several vendors, OCR engines),
how to launch them and how to check a reading against the page.
`references/reader-brief.md` is the template of the instructions every reader gets.

### 5. Decide doubtful places by the print

The readings are evidence, not the answer.
Every disagreement is settled by looking at the scan, never by what the word ought to be.

When a single letter is in question, cut it out at 8-10x and put it next to certain instances
of each candidate in the same fount, preferably from the same page:
a word where only one of the candidates is possible.
Compare features, not overall likeness.
Check more than one reference, including the capitals, and count how often the doubtful form occurs:
in an 18th-century Russian book a tall final letter without a flag looked like `ь`
next to the flagged `ъ`, and the capitals of the dedication agreed (`Ь` has no flag, `Ъ` has one).
A count then found the same flagless sort in thirty places where only `ъ` is possible,
so the flag alone could not tell the two letters apart.
Printers mixed similar sorts, so one stray instance proves little,
and a finding like this goes to the user as it is, with the count.

If the crops do not settle it, say so: list the place as doubtful with both readings.
A confident wrong claim costs the user more than an honest "can not decide".

## Keep this skill up to date

This skill grew from the work on a single printed Russian book of the 18th century.
Every other source will show something it lacks or gets wrong: a manuscript hand, a two-column page,
a script failing on an unusual layout, a reader tool that was not available before,
a decision of the user about how a case is to be treated.
When that happens, update the skill before finishing the task:

- Write down the general lesson, not the story of the case,
  in the file of the task it belongs to (`references/`), and fix the script when a script was at fault.
- Keep `SKILL.md` short, and keep the rules themselves in `docs/bib/transcriptions.md`.
  A rule missing there is proposed to the user, not added here.
- Tell the user what was changed in the skill, in the final message.

## Scripts

| Script | Purpose |
| ------ | ------- |
| `scripts/prepare_pages.py` | PDF → page images (one per column for two-column pages), enlarged halves, contact sheets |
| `scripts/segment_lines.py` | Counts and locates the printed lines of every page |
| `scripts/align_lines.py` | Moves line breaks from a reading onto a transcription, lists disagreements |
| `scripts/merge_reviews.py` | One table of the disagreements found by several readers |
| `scripts/review_sheets.py` | Scan crops of every disagreement, for checking by eye |
| `scripts/check_lines.py` | Line-by-line comparison of a wrapped transcription with a reading |
| `scripts/unwrap_transcription.py` | Joins every paragraph back into one line, in place |

All of them print their arguments with `--help`.
They need Pillow and click, which are already in `requirements.txt`.
