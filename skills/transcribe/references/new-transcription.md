# Typing a new transcription

Do the common steps of `SKILL.md` first.
Then open one or two finished transcriptions of the same language and period in `transcriptions/`
and follow their habits wherever the rules leave a choice
(for instance, how chapter number and chapter title are split into two `###` lines).

## 1. Get two readings

A new text has no transcription to be compared with, so the readings are compared with each other.
Get two complete readings from two different readers (`references/readers.md`),
and check both against the page with `segment_lines.py`.

## 2. Assemble the transcription

Build the file from the better reading, following the rules.
Points that the rules imply but that are easy to get wrong:

- A word divided at the end of a line ends with `[-]`, and with `[-?]` if the print has no hyphen.
  A real hyphen of a compound word that happens to stand at the line end stays a plain `-`.
- The page mark goes before the first whole word of the page.
  When a word is divided between two pages, the word is completed first:
  `по[-]` / `ложение {12} в ...`.
- Continuation lines of a heading are indented with four spaces.
- Keep every author's footnote on one line, at the place of its reference mark.
  The renderer drops line breaks inside `[[...]]` and does not process `[-]` there,
  so a wrapped footnote would lose its word spaces on the site.
- Table cells stay on one line (`#tables`).
- A misprint is typed as printed and explained in a note next to it
  (see step 6 of `references/proofreading.md` for the wording and for what counts as a misprint).
- Never fix anything silently: spelling, punctuation, capital letters and spacing are data.

## 3. Compare with the second reading

Treat the assembled file as the transcription and the second reading as its proofreader:

```
cp "<file>.md" <workdir>/text.md
python SKILL/scripts/unwrap_transcription.py <workdir>/text.md
python SKILL/scripts/align_lines.py <workdir>/text.md <workdir>/runs/<reader2>/lines \
    <workdir>/runs/<reader2>/wrapped.md --review <workdir>/runs/<reader2>/review.json
python SKILL/scripts/review_sheets.py <workdir>/runs/<reader2>/review.json <workdir>/pages \
    <workdir>/runs/<reader2>/lines <workdir>/seg.json <workdir>/runs/<reader2>/review
```

Settle every disagreement by the print and correct the file.
`diff "<file>.md" <workdir>/runs/<reader2>/wrapped.md` shows where the line breaks differ.

## 4. Verify

- Render the file and make sure nothing turned into a list, a code block or a broken note:

  ```
  DANCEBOOKS_UNITTEST= python -c "
  from dancebooks import markdown as md
  print(md.make_transcription_renderer().convert(open('<file>', encoding='utf-8').read())[:3000])"
  ```

- `python SKILL/scripts/check_lines.py "<file>.md" <workdir>/runs/<reader>/lines`
  lists every line that differs from a reading,
  which should be only the places you decided on purpose.
- Run the tests (`make test`), since `tests/handlers_test.py` renders real transcriptions.

## 5. Register the transcription

- The file goes to `transcriptions/`, named like the scan:
  `[year, lang] Author - Title.md` (see the existing files).
- In the bibliography entry set `transcription` (path relative to `transcriptions/`)
  and `transcriber`, and `transcription_features` if it applies
  (values in use: `hyphenated`, `proofread`, `partial`, `entitled`, ask the user when unsure).
- Run `python tools/validate.py` and `make test`.
- Tell the user which places stayed doubtful.
