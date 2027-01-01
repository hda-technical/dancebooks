#!/usr/bin/env python3
"""
Merges the differences found by several readers into one Markdown table,
so that the places reported by more than one reader stand out.
"""
import argparse
import json


def load(spec):
	name, _, path = spec.partition("=")
	if not path:
		raise SystemExit(f"expected NAME=review.json, got {spec!r}")
	with open(path, encoding="utf-8") as file:
		return name, json.load(file)["review"]


def cell(text):
	return " ".join(text.split()).replace("|", "\\|") or "—"


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument(
		"reviews", nargs="+", metavar="NAME=REVIEW",
		help="reader name and the JSON written by align_lines.py for its reading"
		" (all of them aligned with the same transcription)",
	)
	parser.add_argument("--max-length", type=int, default=200, help="skip longer segments (missing pages)")
	args = parser.parse_args()

	runs = [load(spec) for spec in args.reviews]
	entries = []
	for name, review in runs:
		for entry in review:
			if len(entry["orig"]) < args.max_length:
				# an insertion covers no word of the transcription
				entries.append((entry["i1"], max(entry["i2"], entry["i1"] + 1), name, entry))
	entries.sort(key=lambda e: e[:2])

	# differences touching the same words of the transcription are one place
	groups = []
	for i1, i2, name, entry in entries:
		if groups and i1 < groups[-1]["end"]:
			groups[-1]["end"] = max(groups[-1]["end"], i2)
		else:
			groups.append({"end": i2, "found": {}})
		groups[-1]["found"].setdefault(name, []).append(entry)

	names = [name for name, _ in runs]
	print("| Line | Page | Readers | Transcription | " + " | ".join(names) + " |")
	print("| ---- | ---- | ------- | ------------- | " + " | ".join("-" * len(n) for n in names) + " |")
	for group in groups:
		first = min((e for found in group["found"].values() for e in found), key=lambda e: e["i1"])
		# the widest segment shows the most context
		widest = max((e for found in group["found"].values() for e in found), key=lambda e: len(e["orig"]))
		readings = [
			cell(" … ".join(e["read"] for e in group["found"][name])) if name in group["found"] else "="
			for name in names
		]
		print(
			f"| {first.get('fileline', '?')} | {first.get('bookpage', first['page'])} "
			f"| {len(group['found'])} | {cell(widest['orig'])} | " + " | ".join(readings) + " |"
		)
	agreed = sum(1 for g in groups if len(g["found"]) > 1)
	print(f"\n{len(groups)} places, {agreed} of them reported by more than one reader.")


if __name__ == "__main__":
	main()
