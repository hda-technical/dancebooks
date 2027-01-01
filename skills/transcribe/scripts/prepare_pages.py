#!/usr/bin/env python3
"""
Turns a PDF of scans into the working folder of a transcription:
pages/p-NNN.jpg (NNN is the PDF page number), enlarged halves of every page for reading,
and contact sheets for mapping the source.
The pages named in --columns are cut into their two columns (pages/p-NNN-1.jpg, pages/p-NNN-2.jpg,
deskewed and enlarged), so that every column is read, counted and aligned as a page of its own,
and the whole page goes to full/p-NNN.jpg.
"""
import argparse
import glob
import os
import re
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFilter

COLUMN_NAME = re.compile(r"p-\d+-\d+")
INK = 140


def binarize(image):
	return image.point(lambda p: 255 if p < INK else 0)


def without_shadows(image):
	"""Whitens the large dark areas (scanner shadows, the table around the book)."""
	# only the areas thicker than any stroke or rule survive the erosion
	blobs = binarize(image.filter(ImageFilter.MaxFilter(9))).filter(ImageFilter.MaxFilter(21))
	result = image.copy()
	result.paste(255, mask=blobs)
	return result


def profile(dark, axis):
	"""Returns the number of dark pixels in every column (axis 0) or row (axis 1)."""
	w, h = dark.size
	strip = dark.resize((w, 1) if axis == 0 else (1, h), Image.BOX)
	# getdata is deprecated since Pillow 12
	values = getattr(strip, "get_flattened_data", strip.getdata)()
	return [v * (h if axis == 0 else w) / 255 for v in values]


def deskew(image, limit=2.0, step=0.1):
	"""Rotates the page so that its text lines are level: the row profile is then the sharpest."""
	small = binarize(without_shadows(image).resize((image.width // 2, image.height // 2), Image.BOX))
	best = (0, 0)
	for k in range(int(-limit / step), int(limit / step) + 1):
		rows = profile(small.rotate(k * step, resample=Image.BILINEAR), 1)
		score = sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))
		best = max(best, (score, k * step))
	return image.rotate(best[1], resample=Image.BICUBIC, fillcolor=255), best[1]


def runs_of(flags, gap=0):
	"""Returns [(start, end)] of the runs of true values, bridging gaps up to `gap`."""
	result = []
	for pos, flag in enumerate(flags):
		if not flag:
			continue
		if result and pos - result[-1][1] <= gap + 1:
			result[-1][1] = pos
		else:
			result.append([pos, pos])
	return [tuple(run) for run in result]


def longest_run(flags, gap=0):
	return max(runs_of(flags, gap), key=lambda run: run[1] - run[0], default=(0, 0))


def upright_runs(dark):
	"""Returns the longest unbroken dark run (start, end) of every pixel column."""
	w, h = dark.size
	# a rule that is not quite upright spreads over neighbouring pixel columns
	data = dark.filter(ImageFilter.MaxFilter(5)).tobytes()
	return [longest_run([data[y * w + x] for y in range(h)], gap=3) for x in range(w)]


def whole_lines(dark, box, limit=0.015):
	"""Grows the box up and down to the nearest blank row: a rule may end in the middle of a line."""
	w, h = dark.size
	rows = profile(dark.crop((box[0], 0, box[2], h)), 1)
	top, bottom = box[1], box[3]
	while top > 0 and box[1] - top < limit * h and rows[top] > 1:
		top -= 1
	while bottom < h and bottom - box[3] < limit * h and rows[bottom - 1] > 1:
		bottom += 1
	return (box[0], top, box[2], bottom)


def column_boxes(image, rows=None):
	"""Returns the boxes of the left and the right column and the kind of the gutter found."""
	w, h = image.size
	dark = binarize(without_shadows(image))
	lo, hi = int(w * 0.35), int(w * 0.65)
	# the rules of another section of the page must not be taken for those of the given rows
	runs = upright_runs(dark.crop((0, rows[0], w, rows[1])) if rows else dark)
	# no letter is that tall, so these are rules: the one between the columns and the frame
	tall = 0.6 * (rows[1] - rows[0]) if rows else 0.15 * h
	rules = [x for x in range(w) if runs[x][1] - runs[x][0] >= tall]
	inner = [x for x in rules if lo <= x < hi]
	if inner:
		rule = max(inner, key=lambda x: runs[x][1] - runs[x][0])
		# the gutter may carry a double rule
		gutter = [x for x in inner if abs(x - rule) <= 0.02 * w]
		first, last = min(gutter), max(gutter)
		# the rule may be broken by wear, but its pieces are longer than anything else in the gutter
		strip = profile(dark.crop((first - 4, 0, last + 5, h)), 1)
		pieces = [run for run in runs_of([v > 0 for v in strip], gap=3) if run[1] - run[0] >= 0.03 * h]
		top, bottom = rows or (pieces[0][0], pieces[-1][1])
		left = max((x for x in rules if x < first - 20), default=-6)
		right = min((x for x in rules if x > last + 20), default=w + 5)
		boxes = [(left + 3, top + 4, first - 5, bottom - 3), (last + 6, top + 4, right - 2, bottom - 3)]
		return [whole_lines(dark, box) for box in boxes], "rule"
	columns = profile(dark, 0)
	start, end = longest_run([columns[x] <= 0.005 * h for x in range(lo, hi)], gap=0)
	middle = lo + (start + end) // 2
	top, bottom = rows or (0, h)
	return [(0, top, middle, bottom), (middle, top, w, bottom)], "white gap"


def trim(image, box, pad=8):
	"""Shrinks the box to the ink inside it, specks aside."""
	region = binarize(without_shadows(image.crop(box))).filter(ImageFilter.MedianFilter(5))
	bbox = region.getbbox()
	if bbox is None:
		return box
	return (
		max(box[0], box[0] + bbox[0] - pad), max(box[1], box[1] + bbox[1] - pad),
		min(box[2], box[0] + bbox[2] + pad), min(box[3], box[1] + bbox[3] + pad),
	)


def parse_pages(spec):
	result = []
	for part in filter(None, spec.split(",")):
		first, _, last = part.partition("-")
		result += range(int(first), int(last or first) + 1)
	return result


def extract(pdf, pages_dir):
	"""Writes one image per PDF page, keeping the embedded scans as they are when possible."""
	listing = subprocess.run(["pdfimages", "-list", pdf], capture_output=True, text=True, check=True).stdout
	rows = [row.split() for row in listing.split("\n")[2:] if row.strip()]
	page_count = int(next(
		line.split()[1]
		for line in subprocess.run(["pdfinfo", pdf], capture_output=True, text=True, check=True).stdout.split("\n")
		if line.startswith("Pages:")
	))
	with tempfile.TemporaryDirectory() as tmp:
		if [int(row[0]) for row in rows] == list(range(1, page_count + 1)):
			# exactly one image per page: take the scans without re-encoding
			subprocess.run(["pdfimages", "-j", pdf, os.path.join(tmp, "p")], check=True)
		else:
			subprocess.run(["pdftoppm", "-r", "300", "-jpeg", pdf, os.path.join(tmp, "p")], check=True)
		files = sorted(glob.glob(os.path.join(tmp, "p-*")))
		assert len(files) == page_count, (len(files), page_count)
		for number, path in enumerate(files, start=1):
			target = os.path.join(pages_dir, f"p-{number:03d}")
			if path.endswith(".jpg"):
				with open(path, "rb") as src, open(target + ".jpg", "wb") as dst:
					dst.write(src.read())
			else:
				Image.open(path).convert("RGB").save(target + ".jpg", quality=95)
	return page_count


def split_columns(pages_dir, full_dir, numbers, rows, width):
	"""Replaces the given pages by the images of their columns."""
	for number in numbers:
		name = f"p-{number:03d}"
		os.rename(os.path.join(pages_dir, name + ".jpg"), os.path.join(full_dir, name + ".jpg"))
		page, angle = deskew(Image.open(os.path.join(full_dir, name + ".jpg")).convert("L"))
		boxes, kind = column_boxes(page, rows.get(number))
		for column, box in enumerate(boxes, start=1):
			box = trim(page, box)
			crop = page.crop(box)
			crop = crop.resize((width, round(crop.height * width / crop.width)), Image.LANCZOS)
			crop.save(os.path.join(pages_dir, f"{name}-{column}.jpg"), quality=95)
			print(f"{name}-{column}: {kind}, rotated by {angle:+.1f}, box {box}")


def make_halves(pages_dir, halves_dir, width=1560):
	for path in sorted(glob.glob(os.path.join(pages_dir, "p-*.jpg"))):
		name = os.path.basename(path)[:-4]
		image = Image.open(path)
		w, h = image.size
		# the halves overlap, so that no line is cut in both of them
		for tag, box in (("a", (0, 0, w, int(h * 0.54))), ("b", (0, int(h * 0.46), w, h))):
			crop = image.crop(box)
			# a column image is enlarged already
			if COLUMN_NAME.fullmatch(name) is None:
				crop = crop.resize((width, int(crop.height * width / crop.width)), Image.LANCZOS)
			crop.save(os.path.join(halves_dir, f"{name}{tag}.jpg"), quality=92)


def make_sheets(pages_dir, sheets_dir, columns=4, rows=4, cell=(380, 634)):
	paths = sorted(glob.glob(os.path.join(pages_dir, "p-*.jpg")))
	per_sheet = columns * rows
	for start in range(0, len(paths), per_sheet):
		sheet = Image.new("RGB", (cell[0] * columns, cell[1] * rows), "white")
		for i, path in enumerate(paths[start:start + per_sheet]):
			image = Image.open(path)
			image.thumbnail(cell)
			x, y = (i % columns) * cell[0], (i // columns) * cell[1]
			sheet.paste(image, (x, y))
			ImageDraw.Draw(sheet).text((x + 5, y + 5), os.path.basename(path)[2:-4], fill="red")
		sheet.save(os.path.join(sheets_dir, f"sheet-{start // per_sheet:02d}.jpg"), quality=80)


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("pdf")
	parser.add_argument("output", help="working folder to create pages/, halves/ and sheets/ in")
	parser.add_argument("--columns", default="", metavar="PAGES", help="PDF pages set in two columns, e.g. 2,3,8-10")
	parser.add_argument(
		"--rows", action="append", default=[], metavar="NNN:TOP-BOTTOM",
		help="vertical extent of the columns of a page in pixels of its scan, when the detected one is wrong",
	)
	parser.add_argument("--column-width", type=int, default=1100, help="width of a column image")
	args = parser.parse_args()
	rows = {int(page): tuple(map(int, extent.split("-"))) for page, extent in (item.split(":") for item in args.rows)}
	dirs = {name: os.path.join(args.output, name) for name in ("pages", "full", "halves", "sheets", "lines")}
	for name, path in dirs.items():
		os.makedirs(path, exist_ok=True)
		# the images of an earlier run may belong to another choice of columns
		for stale in glob.glob(os.path.join(path, "*.jpg")) if name != "lines" else []:
			os.remove(stale)
	count = extract(args.pdf, dirs["pages"])
	make_sheets(dirs["pages"], dirs["sheets"])
	split_columns(dirs["pages"], dirs["full"], parse_pages(args.columns), rows, args.column_width)
	make_halves(dirs["pages"], dirs["halves"])
	print(f"{count} pages in {dirs['pages']}, halves in {dirs['halves']}, contact sheets in {dirs['sheets']}")


if __name__ == "__main__":
	main()
