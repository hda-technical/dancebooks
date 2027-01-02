# Proofreading an existing transcription

The transcription is compared with several independent readings of the scan.
Each reading is made by a different model, preferably of a different vendor,
and none of the readers sees the transcription.
Every place where a reading disagrees with the transcription is then settled by the print.

Do the common steps of `SKILL.md` first.
Step 2 there matters most: without the language and the period there is no usable reader brief,
so ask the user for them when the source is not in the bibliography.

## 1. Freeze the text

The scripts compare with a transcription of one line per paragraph, so work on a copy:

```
cp "<transcription>.md" <workdir>/text.md
python SKILL/scripts/unwrap_transcription.py <workdir>/text.md
```

`unwrap_transcription.py` rewrites its argument in place, hence the copy.
On a transcription that was never wrapped it changes nothing.
The user may go on editing the transcription while you work:
make the copy again before the final comparison if the file has changed.

## 2. Launch the readers

Follow `references/readers.md`.
Aim at three complete readings from three different models, two at the least,
and take models of different vendors whenever they are available.
Every reader gets the whole text, its own folder `<workdir>/runs/<reader>/`
and the same brief.

This starts many subagents at once (readers × portions of 8-10 pages).
Tell the user in one line which models read the source before starting,
then go on without waiting for an answer.

Check every finished reading with `segment_lines.py` before using it.

## 3. Compare

For every reader:

```
python SKILL/scripts/align_lines.py <workdir>/text.md <workdir>/runs/<reader>/lines \
    <workdir>/runs/<reader>/wrapped.md --review <workdir>/runs/<reader>/review.json
```

Then put the findings of all the readers into one table:

```
python SKILL/scripts/merge_reviews.py <reader1>=<workdir>/runs/<reader1>/review.json \
    <reader2>=<workdir>/runs/<reader2>/review.json > <workdir>/merged.md
```

The `Readers` column tells how many readers disagree with the transcription at a place
(`=` in a reader's column means it read what the transcription has).
Line numbers refer to the wrapped files written by `align_lines.py`.

When the transcription is already split into printed lines, also check its line breaks:
`diff "<transcription>.md" <workdir>/runs/<reader>/wrapped.md`.
No output means the reader confirms every line break.

Known false alarms of the comparison:

- A note `[[...]]` or a page mark standing between a word and its punctuation
  splits the word from the comma, so the place is listed although nothing differs.
- Headings and text left out by the rules (contents, captions of plates) show up as missing.
- Footnotes are compared separately, see the `footnotes` key of `review.json`.
  The script only collects them: join their lines and compare them
  with the author's `[[...]]` notes of the transcription yourself.
- Text outside the page flow (an engraved leaf, a bookplate) is in no reading.
  Read it yourself before opening that part of the transcription.
- An italic word divided between two lines comes back from a reader as two spans
  (`_фан-_` / `_данго_`): the place is listed, and its line break is missing in `wrapped.md`,
  although nothing differs.
- A word printed twice across a line break and typed once in the transcription
  is listed as an insertion, and the line break next to it is missing in `wrapped.md`.

The comparison looks at letters and punctuation only, not at the emphasis.
When the transcription marks italic, have the readers mark all of it
(the brief template asks for personal names only),
and compare the `_..._` spans of every reading with those of the transcription yourself.

## 4. Settle every place by the print

```
python SKILL/scripts/review_sheets.py <workdir>/runs/<reader>/review.json <workdir>/pages \
    <workdir>/runs/<reader>/lines <workdir>/seg.json <workdir>/runs/<reader>/review
```

This cuts the printed lines of every disagreement out of the scans.
Look at every one of them yourself, including the places all the readers agree on:
readers of one family repeat each other's mistakes.
How much weight the counts deserve:

- Reported by several unrelated readers: very likely a real error of the transcription.
- Reported by one reader only: mostly a misreading of a damaged letter,
  but a real error that the other readers silently normalized looks exactly the same.
- Reported by nobody: not proven correct.
  All the readers may have normalized the same odd spelling, so do not promise the user
  that the text is free of errors.

The sheets show whole lines at a low zoom.
A single letter still needs its own enlarged crop (step 5 of `SKILL.md`).
The line numbers of `review.json` count every line of the reading file,
so on a page with `#X` or heading lines they may run ahead of the lines of `seg.json`.

Read the final reports of the readers as well, not only the table of disagreements.
An oddity that a reader describes but types normalized (a "tail" under a letter,
a bar on the wrong side) is a finding too, and it is in no `review.json`.

Drop the places where the print agrees with the transcription (the reader was wrong).
What is left is one of these:

- an error of the transcription: the print has one thing, the file another
  (wrong letter, lost word, lost comma, modernized spelling);
- a misprint of the source that the transcription corrected without a note:
  the printed form is to be restored and explained in a note;
- a doubtful place that the crops do not settle (step 5 of `SKILL.md`).

Before calling a printed form a misprint, count how often it occurs in the whole text
(`grep -o`), against the form you expected.
A spelling the author or the printer uses all the time (`итти`, `лопостях` next to `лопастях`)
is the usage of the source and gets no note.
Only a form that stands nearly alone against many regular ones is a misprint
(`минуете` once against `менует` fifty times).

A letter that differs from the expected one only by the side its bar stands on
may be a sort set upside down (`т` and `ш` in the Russian civil type, `n` and `u`, `p` and `d`).
Compare it with a certain instance of the letter it resembles
(a turned `т` has no tail of `щ`), and report it as a turned letter:
whether it is typed as it looks or as it was meant is for the user to decide.

## 5. Report

Do not change the transcription unless the user asked for corrections.
Write the report to `work/report.md` under the repo root, unless the user named another file.
The scratch `<workdir>` does not outlive the session, and the user works through the report after it.
When a report is already there, take another name (`work/report-2.md`):
it may carry the decisions of the user.
The findings go into the file only.
The final message gives the path of the report and the statistics:
the readers, the number of lines checked and the number of findings of every kind.

The report is read and worked through by a person, line by line, with the file open next to it.
Its format is fixed.
Write it exactly as below, adding, leaving out or reordering no part and no column:

```
# Findings of the <proofreading | wrapping> of [<entry id>]

<Which readers were used and which services received the scans.>
<How many lines were checked and how many findings there are.>

| # | Line | Page | Transcription | Print | Note |
| - | ---- | ---- | ------------- | ----- | ---- |
| 1 | 147 | 3 | правила **мужскаго** поклона | правила **мускаго** поклона | Misprint of the source, corrected without a note. `мускаго` 2 times in the text, `мужскаго` 2 times |
| 2 | 363 | 9 | снять и наде**ть** шляпу | снять и наде**шь** шляпу | |
| 3 | 435 | 11 | таким образом**,** | таким образом | Doubtful: a speck below the line, one reader of three takes it for a comma |
| 4 | 960 | 29 | **Во** время | **Во** время | Not an error. Two readers of three saw `Вс`: the `о` is damaged |

## Not checked

<Pages left out and unreadable places, or `Nothing was left out.`>
```

The rules of the table:

- All the findings go into this one table, one row per finding, whatever its kind.
  The rows are sorted by `Line`.
- `#` numbers the rows from 1, without gaps, in the order of the table.
  The user names a finding by this number, and so do you in every message about the report.
  A number is never given to another finding once the report is delivered:
  a later edit of the report keeps the numbers, whatever happens to the lines.
- `Line` is the line of the transcription file as it is now, `Page` the printed page number.
- `Transcription` and `Print` quote enough words to find the place by eye,
  with the differing letters in bold.
- `Note` is empty for a plain case: the print is clear and all the readers agree on it.
  It is filled, in one or two plain sentences, when the case is not trivial:
  - the readers disagree (say who read what and which of them the print supports);
  - the printed form is a misprint of the source, with the counts that show it;
  - the place is doubtful (start with `Doubtful:` and give both readings);
  - the letter is damaged, or the decision rests on a comparison the user may want to repeat
    (name the image you made);
  - fixing it needs more than replacing the word (a page mark moves, a note is needed).
- A place that several readers reported goes into the table even when the print
  proved the transcription right, with `Not an error` in the note:
  the next proofreader will stumble there again, and the user should know it was looked at.
  The places where a single reader was plainly wrong are left out.
- The table has no reader jargon: no `p-017`, no word indexes, no prefixes of the reading format.

Once delivered, the report is the user's working document.
They annotate it with their decisions, so do not edit it again unless asked,
and put the findings of a later round into a new file.

## 6. Notes about misprints

When the user asks to mark the misprints, add a note right after the word, with no space,
in the wording the file already uses.
When the file has none yet, use these forms:

```
мускаго[[Опечатка: следует читать _мужскаго_]]
на пояснице[[Опечатка: пропущена точка]] Для начатия
сторо[-]
роны[[Опечатка: повторён слог _ро_]]
```

Describe the misprint instead of giving the right word when the right word would only repeat
what stands there (a doubled syllable, a missing mark).
The notes are in the language of the source's other notes, which is Russian for most of the files.
