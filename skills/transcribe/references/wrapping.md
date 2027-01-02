# Wrapping an existing transcription

The transcription has to be split into lines as printed, with `[-]` at the divided words.
The text itself must not change: not a letter, not a comma.
That restriction is what makes the result checkable,
since joining the lines again has to give the unwrapped original back, byte for byte.
The one exception is a space missing where the print breaks the line (see step 3).

Do the common steps of `SKILL.md` first.

## 1. Unwrap a copy

```
cp "<transcription>.md" <workdir>/base.md
python SKILL/scripts/unwrap_transcription.py <workdir>/base.md
```

`unwrap_transcription.py` rewrites its argument **in place**, so always give it a copy.
`base.md` is the transcription of the steps below.
Whatever line breaks, `[-]` and `[-?]` marks the file had are gone from it:
the reading supplies all of them anew.

## 2. Get one reading

One complete reading is enough here: only its line breaks are used,
and the row-darkness count of `segment_lines.py` is the second witness for them.
See `references/readers.md`.

## 3. Transfer the line breaks

```
python SKILL/scripts/align_lines.py <workdir>/base.md <workdir>/runs/<reader>/lines \
    <workdir>/wrapped.md --review <workdir>/review.json
```

The script aligns the reading with the transcription word by word
and puts the line breaks of the reading into the transcription:
a break between words becomes a newline, a break inside a word becomes `[-]` and a newline
(`[-?]` when the reader saw no hyphen).
It checks the page marks and the paragraph breaks against the reading
and lists every place where the words disagree.
It takes every `p-*.txt` of the folder as a part of the text.
For a transcription covering a part of the source,
give it a folder with the readings of that part only,
the last page cut at the line where the transcription stops.

What it leaves to you:

- Where the words disagree, the break may be misplaced.
  Look at each listed place in the scan and fix the break by hand,
  or pass `--overrides` for the ones the script can not place at all.
- A real hyphen of a compound word standing at the line end stays a plain `-`, without brackets.
- A word divided between two pages is completed before the page mark:
  `по[-]` / `ложение {12} в ...`.
- Continuation lines of a heading are indented with four spaces.
- An author's footnote `[[...]]` stays on one line, whatever its length in print.
  The renderer drops line breaks inside a note and does not process `[-]` there,
  so a wrapped footnote would lose its word spaces on the site.
- Table cells stay on one line.
- When the print breaks a line right after a punctuation mark
  where the transcription lacks the space (`локтя,так`, `т.д.`),
  the script can not place the break and lists the place (`falls inside orig word`).
  Add the missing space to `base.md` and run the alignment again.
  The space is required there anyway
  by the `#spaces` section of `docs/bib/transcriptions.md`.
  Add no other space: the ones missing inside a line stay as they are and go to the report.

## 4. Validate

All five checks, on the finished file:

- Round trip.
  Unwrap a copy of the result and compare it with `base.md`,
  which carries the spaces added in step 3:

  ```
  cp "<wrapped>.md" <workdir>/roundtrip.md
  python SKILL/scripts/unwrap_transcription.py <workdir>/roundtrip.md
  cmp <workdir>/roundtrip.md <workdir>/base.md
  ```
- Rendering.
  The HTML of the original and of the wrapped file must be equal up to whitespace:

  ```
  DANCEBOOKS_UNITTEST= python -c "
  import sys
  from dancebooks import markdown as md
  html = [''.join(md.make_transcription_renderer().convert(open(p, encoding='utf-8').read()).split())
      for p in sys.argv[1:]]
  print(html[0] == html[1])" <original> <wrapped>
  ```

- Line count.
  `python SKILL/scripts/check_lines.py "<wrapped>.md" <workdir>/runs/<reader>/lines`
  compares the file line by line with the reading,
  and the number of lines per page should match the count of `segment_lines.py`.
  On a page with diagrams or ornaments compare the counts paragraph by paragraph,
  using the line positions in the JSON: the script counts a picture as lines.
- Line ends.
  Whether a hyphen is printed rests on one reading, and `[-]` against `[-?]` depends on it.
  Cut the right edge of the text block of every page into a strip
  and look at the end of each line with a divided word.
- `make test`, since `tests/handlers_test.py` renders real transcriptions.

## 5. Report

Do not fix the errors of the transcription that the alignment brought up.
Wrapping and correcting are separate changes, and only an untouched text passes the round trip.
The spaces added in step 3 are the exception: list each of them in the report as a finding,
with `Space added by the wrapping` in the note.
Report them as step 5 of `references/proofreading.md` tells, in the same format and the same file,
saying that they come from a single reading and were not looked for on purpose.
