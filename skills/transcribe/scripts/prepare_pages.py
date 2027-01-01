#!/usr/bin/env python3
"""
Turns a PDF of scans into the working folder of a transcription:
pages/p-NNN.jpg (NNN is the PDF page number), enlarged halves of every page for reading,
and contact sheets for mapping the source.
"""
import argparse
import glob
import os
import subprocess
import tempfile

from PIL import Image, ImageDraw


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


def make_halves(pages_dir, halves_dir, width=1560):
	for path in sorted(glob.glob(os.path.join(pages_dir, "p-*.jpg"))):
		name = os.path.basename(path)[:-4]
		image = Image.open(path)
		w, h = image.size
		# the halves overlap, so that no line is cut in both of them
		for tag, box in (("a", (0, 0, w, int(h * 0.54))), ("b", (0, int(h * 0.46), w, h))):
			crop = image.crop(box)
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
	args = parser.parse_args()
	dirs = {name: os.path.join(args.output, name) for name in ("pages", "halves", "sheets", "lines")}
	for path in dirs.values():
		os.makedirs(path, exist_ok=True)
	count = extract(args.pdf, dirs["pages"])
	make_halves(dirs["pages"], dirs["halves"])
	make_sheets(dirs["pages"], dirs["sheets"])
	print(f"{count} pages in {dirs['pages']}, halves in {dirs['halves']}, contact sheets in {dirs['sheets']}")


if __name__ == "__main__":
	main()
