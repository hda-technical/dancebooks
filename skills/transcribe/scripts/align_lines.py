#!/usr/bin/env python3
"""
Transfers printed line breaks from per-page readings onto an unwrapped transcription
without changing a single character of it, and lists every place where the two disagree.
"""
import argparse
import difflib
import glob
import json
import os
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("transcription", help="unwrapped transcription (one line per paragraph)")
parser.add_argument("readings", help="folder with the per-page readings (p-NNN.txt, see references/reader-brief.md)")
parser.add_argument("output", help="where to write the wrapped transcription")
parser.add_argument("--review", default="review.json", help="where to write the list of differences")
parser.add_argument("--overrides", help="JSON with manual break placement: {first word index: [[word offset, [[char offset, marker]], break after]]}")
args = parser.parse_args()

orig = open(args.transcription, encoding="utf-8").read()

# ---------------------------------------------------------------- lexer
LEX = re.compile(
	r"(?P<note>\[\[.*?\]\])"
	r"|(?P<page>\{[^{}\n]+\})"
	r"|(?P<table>^\|[^\n]*$)"
	r"|(?P<hdr>^###(?=\s))"
	r"|(?P<right>^>>(?=\s))"
	r"|(?P<ws>\s+)"
	r"|(?P<word>[^\s]+?(?=\s|\[\[|\{|\Z))",
	re.M | re.S,
)
items = []
pos = 0
for m in LEX.finditer(orig):
	assert m.start() == pos, (pos, orig[pos:pos + 40])
	pos = m.end()
	kind = m.lastgroup
	if kind == "ws":
		items[-1]["sep"] += m.group()
	else:
		items.append({"kind": kind, "text": m.group(), "sep": "", "inner": [], "after": False})
assert pos == len(orig)
assert "".join(i["text"] + i["sep"] for i in items) == orig

owords = [i for i in items if i["kind"] == "word"]
onorm = [w["text"].replace("_", "") for w in owords]

# ---------------------------------------------------------------- readings
FOOTREF = re.compile(r"^\((?:[a-zа-я]|\*)\)$")
main_lines = []
footnotes = {}
page_numbers = {}
uncertain = []
for path in sorted(glob.glob(os.path.join(args.readings, "p-*.txt"))):
	page = os.path.basename(path)[2:-4]
	# p-NNN-K.txt is column K of scan NNN (see prepare_pages.py)
	scan = page.partition("-")[0]
	for idx, line in enumerate(open(path, encoding="utf-8").read().split("\n")):
		line = line.rstrip()
		if not line:
			continue
		if "{?}" in line:
			uncertain.append((page, idx, line))
			line = line.replace("{?}", "")
		if line.startswith("#N"):
			page_numbers[scan] = line[2:].strip()
			continue
		if line.startswith(("#S", "#C", "#X")):
			continue
		if line.startswith("#F"):
			footnotes.setdefault(page, []).append(line[2:].removeprefix("#P").strip())
			continue
		head = line.startswith("#H")
		para = line.startswith("#P")
		if head or para:
			line = line[2:].strip()
		main_lines.append({"page": page, "scan": scan, "idx": idx, "text": line, "head": head, "para": para})

awords = []
footrefs = []
pending = None
prev_page = None
for L in main_lines:
	toks = L["text"].split()
	new_page = L["scan"] != prev_page
	prev_page = L["scan"]
	for ti, t in enumerate(toks):
		last = ti == len(toks) - 1
		if FOOTREF.match(t.rstrip(",.;:")) and pending is None:
			footrefs.append((L["page"], L["idx"], t, len(awords)))
			if last and awords:
				awords[-1]["after"] = True
			continue
		if pending is None:
			w = {
				"text": "", "inner": [], "after": False, "page": L["page"], "line": L["idx"],
				"para": L["para"] and ti == 0, "head": L["head"],
				"newpage": (L["scan"], "before") if (new_page and ti == 0) else None,
			}
		else:
			w = pending
			pending = None
			if new_page and ti == 0:
				w["newpage"] = (L["scan"], "inside")
		marker = None
		if last and t.endswith("-"):
			marker, t = "[-]", t[:-1]
		elif last and t.endswith("¬"):
			marker, t = "[-?]", t[:-1]
		w["text"] += t
		if marker:
			w["inner"].append((len(w["text"]), marker))
			pending = w
			continue
		if last:
			w["after"] = True
		awords.append(w)
assert pending is None, pending
anorm = [w["text"].replace("_", "") for w in awords]

# ---------------------------------------------------------------- overrides
# manual decisions for segments the automatic mapping can not handle:
# key = first orig word index of the segment, value = list of (orig word offset, inner, after)
OVERRIDES = {}
if args.overrides:
	OVERRIDES = {int(k): v for k, v in json.load(open(args.overrides, encoding="utf-8")).items()}

# ---------------------------------------------------------------- alignment
sm = difflib.SequenceMatcher(None, onorm, anorm, autojunk=False)
review = []
pairs = {}  # orig word index -> agent word index (for page / paragraph checks)


def map_segment(i1, i2, j1, j2):
	"""Maps agent breaks of awords[j1:j2] onto owords[i1:i2] through a char-level alignment."""
	ostr = " ".join(onorm[i1:i2])
	astr = " ".join(anorm[j1:j2])
	cm = difflib.SequenceMatcher(None, astr, ostr, autojunk=False)
	blocks = cm.get_matching_blocks()
	# orig string position -> (word, offset)
	ostarts = []
	p = 0
	for k in range(i1, i2):
		ostarts.append(p)
		p += len(onorm[k]) + 1
	problems = []

	def to_orig(apos):
		if apos >= len(astr):
			return len(ostr)
		for b in blocks:
			if b.size and b.a <= apos <= b.a + b.size:
				return b.b + (apos - b.a)
		return None

	p = 0
	for j in range(j1, j2):
		w = awords[j]
		for off, marker in w["inner"]:
			op = to_orig(p + off)
			if op is None:
				problems.append(f"inner break of {w['text']!r} at {off} unmapped")
				continue
			# locate orig word
			for n, st in enumerate(ostarts):
				ln = len(onorm[i1 + n])
				if st < op < st + ln:
					# offsets are in normalized text; shift for a leading underscore
					shift = 1 if owords[i1 + n]["text"].startswith("_") else 0
					owords[i1 + n]["inner"].append((op - st + shift, marker))
					break
				if op == st + ln:
					owords[i1 + n]["after"] = True
					problems.append(f"hyphenated break of {w['text']!r} falls between orig words")
					break
				if op == st and n > 0:
					owords[i1 + n - 1]["after"] = True
					problems.append(f"hyphenated break of {w['text']!r} falls between orig words")
					break
			else:
				problems.append(f"inner break of {w['text']!r} not placed")
		if w["after"]:
			op = to_orig(p + len(anorm[j]))
			if op is None:
				problems.append(f"line break after {w['text']!r} unmapped")
			else:
				for n, st in enumerate(ostarts):
					ln = len(onorm[i1 + n])
					if op == st + ln or (op == len(ostr) and n == len(ostarts) - 1):
						owords[i1 + n]["after"] = True
						break
					if st < op < st + ln:
						problems.append(f"line break after {w['text']!r} falls inside orig word {onorm[i1 + n]!r}")
						break
				else:
					if not ostarts:
						problems.append(f"line break after {w['text']!r}: orig segment is empty")
					else:
						problems.append(f"line break after {w['text']!r} not placed")
		p += len(anorm[j]) + 1
	return problems


for tag, i1, i2, j1, j2 in sm.get_opcodes():
	if tag == "equal":
		for k in range(i2 - i1):
			o, a = owords[i1 + k], awords[j1 + k]
			shift = 1 if o["text"].startswith("_") else 0
			o["inner"] = [(off + shift, mk) for off, mk in a["inner"]]
			o["after"] = a["after"]
			pairs[i1 + k] = j1 + k
		continue
	if i2 - i1 == j2 - j1:
		for k in range(i2 - i1):
			pairs[i1 + k] = j1 + k
	if i1 in OVERRIDES:
		for off, inner, after in OVERRIDES[i1]:
			owords[i1 + off]["inner"] = [tuple(x) for x in inner]
			owords[i1 + off]["after"] = after
		problems = ["OVERRIDDEN"]
	else:
		problems = map_segment(i1, i2, j1, j2)
	loc = awords[j1] if j1 < len(awords) else awords[-1]
	review.append({
		"tag": tag, "i1": i1, "i2": i2,
		"page": loc["page"], "line": loc["line"],
		"orig": " ".join(onorm[i1:i2]), "read": " ".join(
			a["text"][:a["inner"][0][0]] + "|" + a["text"][a["inner"][0][0]:] if a["inner"] else a["text"]
			for a in awords[j1:j2]
		),
		"before": " ".join(onorm[max(0, i1 - 3):i1]), "after": " ".join(onorm[i2:i2 + 3]),
		"problems": problems,
	})

# ---------------------------------------------------------------- emit
out = []
in_header = False
pending_break = False
warnings = []
cur_line = 1
for n, it in enumerate(items):
	text = it["text"]
	it["lineno"] = cur_line
	for off, marker in sorted(it["inner"], reverse=True):
		text = text[:off] + marker + "\n" + ("    " if in_header else "") + text[off:]
	out.append(text)
	if it["kind"] == "hdr":
		in_header = True
	sep = it["sep"]
	if it["after"] or pending_break:
		if sep == "":
			nxt = items[n + 1]["kind"] if n + 1 < len(items) else None
			if nxt == "word":
				warnings.append(f"break after {text!r} is followed by a glued word, break dropped")
				pending_break = False
			else:
				pending_break = True
		elif "\n" in sep:
			pending_break = False
		else:
			sep = sep[:-1] + "\n" + ("    " if in_header else "")
			pending_break = False
	if "\n" in it["sep"]:
		in_header = False
	out.append(sep)
	cur_line += text.count("\n") + sep.count("\n")
for r in review:
	r["fileline"] = owords[min(r["i1"], len(owords) - 1)]["lineno"]
	r["bookpage"] = page_numbers.get(r["page"].partition("-")[0], "—")
open(args.output, "w", encoding="utf-8").write("".join(out))

# ---------------------------------------------------------------- checks
report = []
# page starts
oword_index = {id(w): k for k, w in enumerate(owords)}
for n, it in enumerate(items):
	if it["kind"] != "page":
		continue
	nxt = next((x for x in items[n + 1:] if x["kind"] == "word"), None)
	prv = next((x for x in reversed(items[:n]) if x["kind"] == "word"), None)
	ok = None
	for cand, mode in ((nxt, "before"), (prv, "inside")):
		if cand is None:
			continue
		j = pairs.get(oword_index[id(cand)])
		if j is not None and awords[j]["newpage"] and awords[j]["newpage"][1] == mode:
			ok = awords[j]["newpage"][0]
	label = it["text"].strip("{}")
	if ok is None:
		report.append(f"PAGE {it['text']}: no page start found in readings near {nxt['text'] if nxt else None!r}")
	else:
		printed = page_numbers.get(ok, "Page")
		if printed != label:
			report.append(f"PAGE {it['text']}: scan p-{ok} carries number {printed!r}")
# page starts in the readings that have no marker in orig
marked = set()
for n, it in enumerate(items):
	if it["kind"] == "page":
		for cand in (next((x for x in items[n + 1:] if x["kind"] == "word"), None), next((x for x in reversed(items[:n]) if x["kind"] == "word"), None)):
			if cand is not None:
				j = pairs.get(oword_index[id(cand)])
				if j is not None and awords[j]["newpage"]:
					marked.add(awords[j]["newpage"][0])
for w in awords:
	if w["newpage"] and w["newpage"][0] not in marked:
		report.append(f"PAGE start of scan p-{w['newpage'][0]} (number {page_numbers.get(w['newpage'][0])}) at {w['text']!r} has no marker in transcription")
# paragraphs
starts_para = True
for it in items:
	if it["kind"] == "word":
		j = pairs.get(oword_index[id(it)])
		if j is not None and not awords[j]["head"]:
			a = awords[j]
			if a["para"] and not starts_para:
				report.append(f"PARA p-{a['page']} line {a['line']}: paragraph starts in print at {it['text']!r}, not in transcription")
			if starts_para and not a["para"] and not a["newpage"]:
				report.append(f"PARA p-{a['page']} line {a['line']}: transcription starts a paragraph at {it['text']!r}, print does not")
		starts_para = False
	if "\n" in it["sep"] or it["kind"] == "right":
		starts_para = True
	if it["kind"] == "hdr":
		starts_para = False

json.dump(
	{"review": review, "footnotes": footnotes, "footrefs": footrefs, "page_numbers": page_numbers},
	open(args.review, "w", encoding="utf-8"), ensure_ascii=False, indent=1,
)
print(f"orig words {len(owords)}, read words {len(awords)}, segments to review {len(review)}")
for r in review:
	flag = " !!" + "; ".join(r["problems"]) if r["problems"] else ""
	print(f"[{r['i1']}] p-{r['page']}:{r['line']} {r['tag']}: …{r['before']} «{r['orig']}» ≠ «{r['read']}» {r['after']}…{flag}")
print("\n".join(warnings))
print("\n".join(f"UNCERTAIN p-{p}:{i} {l}" for p, i, l in uncertain))
print("\n".join(report))
