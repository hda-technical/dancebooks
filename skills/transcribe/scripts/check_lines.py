#!/usr/bin/env python3
"""Compares a wrapped transcription line by line with the per-page readings."""
import argparse
import difflib
import glob
import os
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("transcription", help="transcription split into printed lines")
parser.add_argument("readings", help="folder with the per-page readings (p-NNN.txt)")
args = parser.parse_args()
wrapped = open(args.transcription, encoding="utf-8").read()
FOOTREF = re.compile(r"\s?\((?:[a-zа-я]|\*)\)(?=[\s,]|$)")
def norm_w(l):
	l = re.sub(r"\[\[.*?\]\]", "", l)
	l = re.sub(r"\{[^{}]+\}", "", l)
	l = re.sub(r"^(###|>>)", "", l)
	l = l.replace("[-]", "-").replace("[-?]", "¬").replace("_", "")
	return " ".join(l.split())
wl = []
for l in wrapped.split("\n"):
	if l.startswith("|") or not l.strip():
		continue
	n = norm_w(l)
	if n:
		wl.append((n, l))
al = []
for path in sorted(glob.glob(os.path.join(args.readings, "p-*.txt"))):
	page = os.path.basename(path)[2:-4]
	for idx, line in enumerate(open(path, encoding="utf-8").read().split("\n")):
		line = line.strip()
		if not line or line.startswith(("#N", "#S", "#C", "#X", "#F")):
			continue
		if line.startswith(("#H", "#P")):
			line = line[2:]
		line = FOOTREF.sub("", line.replace("{?}", "").replace("_", ""))
		al.append((" ".join(line.split()), page, idx))
print("wrapped lines", len(wl), "printed lines", len(al))
sm = difflib.SequenceMatcher(None, [w[0] for w in wl], [a[0] for a in al], autojunk=False)
for tag, i1, i2, j1, j2 in sm.get_opcodes():
	if tag == "equal":
		continue
	print(f"--- {tag} p-{al[j1][1] if j1 < len(al) else '?'}:{al[j1][2] if j1 < len(al) else '?'}")
	for k in range(i1, i2):
		print("  W:", wl[k][0])
	for k in range(j1, j2):
		print("  R:", al[k][0])
