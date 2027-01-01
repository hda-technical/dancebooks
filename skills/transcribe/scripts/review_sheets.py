#!/usr/bin/env python3
"""
Builds sheets with scan crops of the printed lines where a transcription and a reading disagree,
so that every difference can be settled by looking at the print.
"""
import argparse
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from segment_lines import page_images, reading_lines, text_bands  # noqa: E402

FONT_CANDIDATES = [
	"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
	"/usr/share/fonts/dejavu/DejaVuSans.ttf",
	"/Library/Fonts/Arial Unicode.ttf",
]


def load_font(size):
	for path in FONT_CANDIDATES:
		if os.path.exists(path):
			return ImageFont.truetype(path, size)
	return ImageFont.load_default()


def line_extent(bands, lines, idx, context):
	"""Returns (top, bottom, exact) of a reading line with `context` lines around it."""
	indices = [i for i, _ in lines]
	pos = indices.index(idx) if idx in indices else 0
	if len(bands) == len(indices):
		lo, hi = max(0, pos - context), min(len(bands) - 1, pos + context)
		return bands[lo][0] - 6, bands[hi][1] + 6, True
	# the counts differ: estimate the place, and take a wider strip
	top, bottom = bands[0][0], bands[-1][1]
	step = (bottom - top) / len(indices)
	return int(top + (pos - 1.5 - context) * step), int(top + (pos + 2.5 + context) * step), False


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("review", help="JSON written by align_lines.py")
	parser.add_argument("pages", help="folder with the page scans (p-NNN.jpg)")
	parser.add_argument("readings", help="folder with the per-page readings (p-NNN.txt)")
	parser.add_argument("lines", help="JSON written by segment_lines.py")
	parser.add_argument("output", help="folder for the sheets")
	parser.add_argument("--per-sheet", type=int, default=9)
	parser.add_argument("--context", type=int, default=1, help="printed lines to show above and below")
	args = parser.parse_args()

	with open(args.review, encoding="utf-8") as file:
		review = json.load(file)["review"]
	with open(args.lines, encoding="utf-8") as file:
		segmentation = json.load(file)
	images = page_images(args.pages)
	font = load_font(22)
	os.makedirs(args.output, exist_ok=True)

	# long segments are missing or misplaced pages, not misreadings
	entries = [e for e in review if len(e["orig"]) < 200]
	for start in range(0, len(entries), args.per_sheet):
		tiles = []
		for entry in entries[start:start + args.per_sheet]:
			name = "p-" + entry["page"]
			image = Image.open(images[name])
			bands = text_bands(segmentation[name])
			lines = reading_lines(os.path.join(args.readings, name + ".txt"))
			top, bottom, exact = line_extent(bands, lines, entry["line"], args.context)
			crop = image.crop((0, max(0, top), image.width, min(image.height, bottom)))
			label = Image.new("RGB", (crop.width, 34), (255, 255, 210))
			text = (
				f"[{entry['i1']}] {name}:{entry['line']}{'' if exact else ' ~'}"
				f"  T: {entry['orig'][:42]}  |  R: {entry['read'][:42]}"
			)
			ImageDraw.Draw(label).text((6, 4), text, fill=(0, 0, 0), font=font)
			tiles += [label, crop]
		sheet = Image.new("RGB", (max(t.width for t in tiles), sum(t.height for t in tiles)), "white")
		y = 0
		for tile in tiles:
			sheet.paste(tile, (0, y))
			y += tile.height
		path = os.path.join(args.output, f"sheet-{start // args.per_sheet:02d}.jpg")
		sheet.save(path, quality=90)
		print(path, sheet.size)


if __name__ == "__main__":
	main()
