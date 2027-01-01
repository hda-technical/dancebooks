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


def flattened(image):
	"""Returns the pixels of a one-band image as a sequence."""
	# getdata is deprecated since Pillow 12
	return getattr(image, "get_flattened_data", image.getdata)()


def edge_margins(dark, margin, zone=0.06, share=0.5, pad=15):
	"""Returns the left and right margins hiding the black stripes a scan has along its edges."""
	w, h = dark.size
	columns = [p / 255 for p in flattened(dark.resize((w, 1), Image.BOX))]
	left = right = margin
	for x in range(int(w * zone)):
		if columns[x] > share:
			left = max(left, x + pad)
		if columns[w - 1 - x] > share:
			right = max(right, x + pad)
	return left, right


def line_pitch(profile):
	"""Returns the distance between the text lines: the shortest strong period of the profile."""
	mean = sum(profile) / len(profile)
	centered = [value - mean for value in profile]
	scores = [sum(a * b for a, b in zip(centered, centered[lag:])) for lag in range(12, 200)]
	top = max(scores)
	if top <= 0:
		return None
	for k in range(1, len(scores) - 1):
		if scores[k] >= 0.8 * top and scores[k - 1] <= scores[k] >= scores[k + 1]:
			return k + 12
	return None


def split_tight(bands, profile):
	"""Splits the bands of tightly set lines, which leave no white row between them."""
	pitch = line_pitch(profile)
	heights = [bottom - top for top, bottom in bands if bottom - top >= 22]
	if not pitch or not heights or statistics.median(heights) <= 1.5 * pitch:
		return bands
	result = []
	for top, bottom in bands:
		count = round((bottom - top) / pitch)
		cuts = [top]
		for k in range(1, count):
			y = top + k * (bottom - top) // count
			around = range(max(cuts[-1] + 1, y - pitch // 4), min(bottom, y + pitch // 4 + 1))
			cuts.append(min(around, key=lambda row: profile[row]))
		cuts.append(bottom)
		result.extend([a, b] for a, b in zip(cuts, cuts[1:]))
	return result


def segment(path, threshold=110, margin=30):
	"""Returns [(top, bottom, left, right)] of the text lines of a page."""
	im = Image.open(path).convert("L")
	w, h = im.size
	dark = im.point(lambda p: 255 if p < threshold else 0)
	left, right = edge_margins(dark, margin)
	core = dark.crop((left, 0, w - right, h))
	# mean of a row of the binarized image is the share of its dark pixels
	column = core.resize((1, h), Image.BOX)
	profile = [p * (w - left - right) / 255 for p in flattened(column)]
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
	for top, bottom in split_tight(merged, profile):
		if bottom - top < 8:
			continue
		bbox = core.crop((0, top, w - left - right, bottom)).getbbox()
		result.append((top, bottom, left + bbox[0], left + bbox[2]))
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
