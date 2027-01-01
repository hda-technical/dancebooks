# Readers

A reader turns page scans into text, one output line per printed line.
No reader works without mistakes, and each kind errs in its own way.
A place is trustworthy when independent readers agree on it,
and the fewer habits the readers share, the more their agreement is worth.

## Who can read

| Reader | Good at | Weak at |
| ------ | ------- | ------- |
| A vision model (you, a subagent, a model of another vendor) | Worn type, unusual typefaces, manuscripts, mixed languages | Silently "repairs" odd spellings into normal words. Not deterministic. Costs tokens |
| Tesseract (`tesseract`, free, local) | Clean 19th-20th century print. Deterministic, gives the box of every line and word (`tsv`, `hocr`) | Old typefaces and pre-reform letters with the stock models. Damaged type becomes wrong letters |
| Kraken (`kraken`, free, local, Linux / macOS) | Historical print and hands, once a model trained for that typeface is found or trained | Finding or training the model takes time. Models have their own licences |
| Transkribus (hosted, paid in credits, small free monthly allowance) | Has public models for historical print and handwriting | The scans leave the machine. Costs money beyond the allowance |

## Choosing models

Prefer models of different vendors.
Models of one family are trained alike and normalize alike,
so two of them agreeing on a "repaired" word says less than two unrelated models agreeing.
Take stock before planning:

- Models of your own vendor: the `model` parameter of the Agent tool, whatever values it offers.
  Two tiers of one family still differ enough to be worth comparing:
  on one book the larger model reported every tall `ь`-like sort and missed no word,
  the smaller one ignored the sorts and misread five damaged letters.
- Models of other vendors: agent CLIs found on the machine
  (`command -v codex gemini llm ollama opencode`), and MCP tools that accept images.
  Read the tool's `--help` for its non-interactive mode and the way images are passed,
  and try it on one page before giving it the whole source.
- OCR engines (`command -v tesseract kraken`, `tesseract --list-langs`).
  With Tesseract pick the model by typeface, not only by language:
  blackletter needs a Fraktur model, whatever the language of the text is.
  Ask for line-level output (`tesseract page.jpg out -l <lang> --psm 6 tsv`).
  An engine is a useful witness even when it is poor:
  its mistakes (wrong single letters) differ from a model's mistakes (plausible wrong words).

What goes where:

- A CLI of another vendor that is already installed and logged in may be used,
  since the user set it up for work like this.
  Name the services that received the scans in your report.
- Do not install an engine or a CLI, sign up anywhere or upload scans to a web service
  (Transkribus and the like) without asking.
  Many scans in the e-library are held with the library's permission only (see `AGENTS.md`).
- When only one vendor is available, use its different models and say in the report
  that all the readers share a vendor.

## Launching model readers

1. Fill in `references/reader-brief.md` with the language and the period from the bibliography,
   the substitutions from the `#unicode` section of `docs/bib/transcriptions.md`
   and the letterforms of this source that are easy to confuse
   (look at a page yourself first to find them).
2. Give every reader its own folder with the shared scans linked in and a copy of the brief:

   ```
   mkdir -p <workdir>/runs/<reader> && cd <workdir>/runs/<reader> \
       && ln -s ../../pages ../../halves . && cp ../../BRIEF.md .
   ```

3. Split the text pages of the page map into portions of 8-10 and start one fresh subagent
   per portion and reader, all of them in parallel.
   The prompt is short: read the brief at the given path, these are your pages.

Three things decide whether a reading is worth anything:

- The reader must not see any transcription of the source.
  A reader who has seen the expected text confirms it instead of reading.
  So never use a fork of your own session (it inherits everything you have read),
  do not mention the transcription's path or your expectations in the prompt,
  and do not tell a reader what the other readers found.
- Letter-by-letter reading with no corrections.
  Models normalize: a reader once typed `заставляя` where the book prints `зазставляя`.
- Line-exact output, because the line breaks are taken from it.

An OCR engine's output has to be brought to the same per-page format
(`lines/p-NNN.txt`, one printed line per line) before the scripts can use it.

## Checking a reading against the page

```
python SKILL/scripts/segment_lines.py <workdir>/pages <workdir>/seg.json \
    --readings <workdir>/runs/<reader>/lines
```

The script counts the printed lines of every page from the row darkness of the scan
(it reads no letters) and reports the pages where the reading has a different number of lines.
Front matter with display type and pages with footnotes may legitimately differ.
A difference on a plain text page means merged or split lines:
look at the page and have it read again.
