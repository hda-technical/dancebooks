# Wrapping an existing transcription

The transcription is typed as one line per paragraph and has to be split into lines as printed,
with `[-]` at the divided words.
The text itself must not change: not a letter, not a comma.
That restriction is what makes the result checkable,
since joining the lines again has to give the original file back, byte for byte.

Do the common steps of `SKILL.md` first.

## 1. Get one reading

One complete reading is enough here: only its line breaks are used,
and the row-darkness count of `segment_lines.py` is the second witness for them.
See `references/readers.md`.

## 2. Transfer the line breaks

```
python SKILL/scripts/align_lines.py "<transcription>.md" <workdir>/runs/<reader>/lines \
    <workdir>/wrapped.md --review <workdir>/review.json
```

The script aligns the reading with the transcription word by word
and puts the line breaks of the reading into the transcription:
a break between words becomes a newline, a break inside a word becomes `[-]` and a newline
(`[-?]` when the reader saw no hyphen).
It checks the page marks and the paragraph breaks against the reading
and lists every place where the words disagree.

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
- When the print breaks a line where the transcription lacks a space (`локтя,так`),
  the break can not be placed without changing the text.
  Leave the place unbroken, report it, and break it only when the user agrees to the change.

## 3. Validate

All four checks, on the finished file:

- Round trip.
  Unwrap a copy and compare it with the original:

  ```
  cp "<wrapped>.md" <workdir>/roundtrip.md
  python SKILL/scripts/unwrap_transcription.py <workdir>/roundtrip.md
  cmp <workdir>/roundtrip.md <(git show "HEAD:<path of the transcription>")
  ```

  `unwrap_transcription.py` rewrites its argument **in place**, so always give it a copy.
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
- `make test`, since `tests/handlers_test.py` renders real transcriptions.

## 4. Report

Do not fix the errors of the transcription that the alignment brought up.
Wrapping and correcting are separate changes, and only an untouched text passes the round trip.
Report them in the format of `references/proofreading.md` (step 5),
saying that they come from a single reading and were not looked for on purpose.
