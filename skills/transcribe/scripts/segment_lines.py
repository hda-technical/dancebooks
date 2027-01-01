#!/usr/bin/env python3
"""
Finds the printed text lines on page scans by their row darkness profile.
It recognizes no letters: the result is an independent count of the lines of every page
and the vertical extent of each line, used to cut crops for checking.
"""
import argparse
import glob
import json
import os
import re
import statistics

from PIL import Image

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".ppm", ".pbm")
COLUMN_NAME = re.compile(r"p-\d+-\d+\.txt")


def page_images(pages_dir):
	"""Returns {page name: path} for every scan named p-NNN.<ext>."""
	result = {}
	for path in sorted(glob.glob(os.path.join(pages_dir, "p-*"))):
		name, ext = os.path.splitext(os.path.basename(path))
		if ext.lower() in IMAGE_EXTENSIONS:
			result[name] = path
	return result


def segment(path, threshold=110, margin=30):
	"""Returns [(top, bottom, left, right)] of the text lines of a page."""
	im = Image.open(path).convert("L")
	w, h = im.size
	dark = im.point(lambda p: 255 if p < threshold else 0)
	core = dark.crop((margin, 0, w - margin, h))
	# mean of a row of the binarized image is the share of its dark pixels
	column = core.resize((1, h), Image.BOX)
	# getdata is deprecated since Pillow 12
	values = getattr(column, "get_flattened_data", column.getdata)()
	profile = [p * (w - 2 * margin) / 255 for p in values]
	bands = []
	start = None
	for y, value in enumerate(profile):
		if value > 4 and start is None:
			start = y
		elif value <= 4 and start is not None:
			bands.append([start, y])
			start = None
	if start is not None:
		bands.append([start, h])
	# descenders and diacritics leave tiny gaps inside a line
	merged = []
	for band in bands:
		if merged and band[0] - merged[-1][1] <= 3:
			merged[-1][1] = band[1]
		else:
			merged.append(band)
	result = []
	for top, bottom in merged:
		if bottom - top < 8:
			continue
		bbox = dark.crop((0, top, w, bottom)).getbbox()
		result.append((top, bottom, bbox[0], bbox[2]))
	return result


def text_bands(lines):
	"""Drops rules and specks and splits the bands made of several touching lines."""
	bands = [(top, bottom) for top, bottom, _, _ in lines if bottom - top >= 22]
	if not bands:
		return []
	height = statistics.median(bottom - top for top, bottom in bands)
	result = []
	for top, bottom in bands:
		count = max(1, round((bottom - top) / height)) if bottom - top > 1.7 * height else 1
		for k in range(count):
			result.append((top + k * (bottom - top) // count, top + (k + 1) * (bottom - top) // count))
	return result


def reading_lines(path):
	"""Returns [(index, line)] of the reading lines standing for printed lines (all but `#X`)."""
	with open(path, encoding="utf-8") as file:
		lines = file.read().split("\n")
	# the page number stands outside the column crops made by prepare_pages.py
	skipped = ("#X", "#N") if COLUMN_NAME.fullmatch(os.path.basename(path)) else ("#X",)
	return [(idx, line) for idx, line in enumerate(lines) if line.strip() and not line.startswith(skipped)]


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("pages", help="folder with the page scans (p-NNN.jpg)")
	parser.add_argument("output", help="where to write the JSON with the lines of every page")
	parser.add_argument("--readings", help="folder with the per-page readings to compare the line counts with")
	parser.add_argument("--threshold", type=int, default=110, help="gray level below which a pixel counts as ink")
	args = parser.parse_args()

	result = {}
	for name, path in page_images(args.pages).items():
		result[name] = segment(path, threshold=args.threshold)
		bands = text_bands(result[name])
		note = ""
		if args.readings:
			reading = os.path.join(args.readings, name + ".txt")
			if os.path.exists(reading):
				count = len(reading_lines(reading))
				note = "" if count == len(bands) else f"  != {count} lines in the reading"
			else:
				note = "  (no reading)"
		print(f"{name}: {len(bands)} lines{note}")
	with open(args.output, "w", encoding="utf-8") as file:
		json.dump(result, file)


if __name__ == "__main__":
	main()
