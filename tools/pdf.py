#!/usr/bin/env python3

import concurrent.futures
import dataclasses
import functools
import io
import logging
import math
import pathlib
import random
import statistics
import sys
import tempfile
import time
import typing

import click
import fpdf
import PIL as pil
import pypdf

from dancebooks import utils
from dancebooks.config import config
from dancebooks.img import POINTS_PER_INCH, Geometry, Matrix, TurboJpeg, estimate_jpeg_quality


def is_path_valid(path):
	return path.is_file() and path.suffix in [".jpg"]


def crop_jpeg_image(
	img: pil.Image.Image,
	*,
	output: Geometry,
) -> tuple[str | io.BytesIO, Geometry]:
	"""
	Losslessly crop given jpeg image, just like `jpegtran -crop` would do.

	Only the crop origin is bound to the MCU (minimum coded unit) grid,
	the region size is arbitrary: the trailing partial MCUs are stored,
	yet are never shown by the decoder.

	Returns (image data, cropped region) tuple, image data being either
	the untouched source path, or an in-memory jpeg file.
	"""

	with open(img.filename, "rb") as fobj:
		data: bytes = fobj.read()

	cropped, region = crop_jpeg_data(data, output=output)
	if cropped is None:
		# nothing to crop, pass the source file through
		return (img.filename, region)
	return (io.BytesIO(cropped), region)


def crop_jpeg_data(data: bytes, *, output: Geometry) -> tuple[bytes | None, Geometry]:
	"""
	Losslessly crop given jpeg data (see crop_jpeg_image).

	Returns (cropped data, or None if there is nothing to crop, cropped region) tuple.
	"""
	image, mcu = TurboJpeg().decode_header(data)
	region = output.align(image, mcu)
	if region.size == image.size:
		return (None, region)
	return (TurboJpeg().crop(data, region), region)


def _print_page_info(
	idx: int,
	source: object,
	*,
	image: Geometry,
	region: Geometry | None,
	page_size: tuple[float, float],
	dpi: tuple[float, float],
) -> None:
	"""
	Print size of the page image, its region shown on the page (if cropped),
	page size (in inches) and image resolution.
	"""
	shown = f" -> {region}" if region is not None else ""
	x_dpi, y_dpi = (f"{d:.0f}" for d in dpi)
	resolution = x_dpi if x_dpi == y_dpi else f"{x_dpi}x{y_dpi}"
	print(
		f"Page {idx}: {source} ({image}){shown}, "
		f"{page_size[0]:.2f}x{page_size[1]:.2f} in at {resolution} dpi"
	)


@click.group()
def main():
	pass


def _assemble(
	paths: list[pathlib.Path],
	output: pathlib.Path,
	*,
	output_size: Geometry | None = None,
) -> pathlib.Path:
	"""
	Assemble jpeg images into a pdf file, an image per page.

	Page size is either the image size, or output_size, if the latter is set,
	the image being losslessly cropped to fit the page.

	Returns the path the pdf was actually written to,
	which differs from output if the latter is not writable (see _write_output).
	"""
	if output_size is None:
		print("Will not change image size during generation")
	else:
		print(f"Will generate images of geometry {output_size}")

	pdf = fpdf.FPDF(unit="in")
	for idx, path in enumerate(paths):
		img = pil.Image.open(path)
		x_dpi, y_dpi = img.info.get("dpi", (600, 600))

		data: str | io.BytesIO
		image: Geometry
		region: Geometry | None
		page_size: tuple[int, int]
		if output_size is None:
			data, image, region = img.filename, Geometry(*img.size, 0, 0), None
			page_size = img.size
		else:
			data, image = crop_jpeg_image(img, output=output_size)
			region = image
			page_size = output_size.size

		# center the image on the page (matters when the image is smaller than the page)
		x: float = (page_size[0] - image.width) / 2
		y: float = (page_size[1] - image.height) / 2

		_print_page_info(
			idx + 1,
			path,
			image=Geometry(*img.size),
			region=region,
			page_size=(page_size[0] / x_dpi, page_size[1] / y_dpi),
			dpi=(x_dpi, y_dpi),
		)
		pdf.add_page(
			format=(page_size[0] / x_dpi, page_size[1] / y_dpi)
		)
		pdf.image(
			data,
			x=x / x_dpi,
			y=y / y_dpi,
			w=image.width / x_dpi,
			h=image.height / y_dpi,
		)
	print(f"Merging {len(paths)} pages into {output}")
	return _write_output(pdf.output(), output)


def _write_output(data: bytes, output: pathlib.Path) -> pathlib.Path:
	"""
	Write data to output, or to output-tmp.pdf if the former is not writable.

	Returns the path data was written to.
	"""
	try:
		output.write_bytes(data)
		return output
	except OSError as ex:
		_log(f"Failed to write {output}: {ex!r}")

	tmp_path = output.with_stem(f"{output.stem}-tmp")
	tmp_path.write_bytes(data)
	_log(f"Saved the result to {tmp_path} instead")
	return tmp_path


def _pause(prompt: str) -> None:
	"""
	Wait for any key to be pressed.

	Unlike click.pause, which swallows them, Ctrl+C and Ctrl+D abort the command.
	"""
	click.echo(prompt, nl=False)
	try:
		click.getchar()
	finally:
		click.echo()


@main.command()
@click.option("--output-size", callback=Geometry.from_click, default=None)
def assemble(output_size: Geometry | None) -> None:
	"""
	Assemble jpeg images from current directory into output.pdf, an image per page.
	"""
	paths = []
	for path in sorted(pathlib.Path(".").iterdir()):
		if is_path_valid(path):
			paths.append(path)
		else:
			print(f"Skip non-jpeg file at {path}")

	if paths:
		_assemble(paths, pathlib.Path("output.pdf"), output_size=output_size)
	else:
		print("No pages to merge")


def _has_text(page: pypdf.PageObject) -> bool:
	"""
	Check if the page shows any text, invisible one (e. g. OCR layer) included.
	"""
	return any(operator == b"BT" for _, operator, _, _ in _iter_page_operations(page))


def _find_lost_content(reader: pypdf.PdfReader, *, text_pages: typing.Iterable[int]) -> list[str]:
	"""
	Describe the content lost upon re-assembly of the file from page images:
	outline, annotations and text.

	Text is looked for at the given pages (counted from 1) only, as parsing page contents is slow.
	"""
	lost = []
	outlines = reader.root_object.get("/Outlines")
	if outlines is not None and "/First" in outlines.get_object():
		lost.append("outline")
	annotated = next((idx for idx, page in enumerate(reader.pages, start=1) if page.annotations), None)
	if annotated is not None:
		lost.append(f"annotations (e. g. at page {annotated})")
	shown = next((idx for idx in text_pages if _has_text(reader.pages[idx - 1])), None)
	if shown is not None:
		lost.append(f"text (e. g. at page {shown})")
	return lost


def _get_page_size(page: pypdf.PageObject) -> tuple[float, float]:
	"""
	Visible page size, in inches.
	"""
	box = page.cropbox
	return (float(box.width) / POINTS_PER_INCH, float(box.height) / POINTS_PER_INCH)


def _get_resolution(ctm: Matrix, image: Geometry) -> tuple[float, float]:
	"""
	Resolution of the image painted by the matrix, in dots per inch along the image axes.
	"""
	# the image is painted onto the unit square, hence its axes are mapped to the matrix rows
	return (
		image.width / math.hypot(ctm.scale_x, ctm.shear_y) * POINTS_PER_INCH,
		image.height / math.hypot(ctm.shear_x, ctm.scale_y) * POINTS_PER_INCH,
	)


def _get_jpeg_image(xobject: pypdf.generic.StreamObject, idx: int, *, unsupported: tuple[str, ...]) -> _Image:
	"""
	Wrap image XObject painted at page idx, refusing non-jpeg ones and the ones having any of unsupported keys.
	"""
	image = _Image.from_settings(xobject, xobject.get_data)
	if not image.jpeg:
		raise click.ClickException(f"Only jpeg images are supported, got {image.filters} at page {idx}")
	if (key := next((k for k in unsupported if k in xobject), None)) is not None:
		raise click.ClickException(f"Images with {key} are not supported, got one at page {idx}")
	return image


def _extract(path: pathlib.Path, reader: pypdf.PdfReader, output_dir: pathlib.Path) -> list[pathlib.Path]:
	"""
	Extract jpeg images (exactly one per page) from pdf file read by reader into output_dir,
	cropping them losslessly to the visible region of the page.
	Page margins around the images and anything else (e. g. text) are lost.

	Returns paths of the extracted images, in page order.
	"""
	# check everything beforehand, so that nothing is written for unsupported files
	images = []
	for idx, page in enumerate(reader.pages, start=1):
		xobjects = list(_iter_page_images(page))
		if len(xobjects) != 1:
			raise click.ClickException(f"Exactly one image per page is expected, got {len(xobjects)} images at page {idx}")
		xobject, ctm = xobjects[0]
		size = Geometry(xobject["/Width"], xobject["/Height"])
		try:
			region = ctm.get_visible_region(page.cropbox, size.width, size.height)
		except ValueError as ex:
			raise click.ClickException(f"{ex} at page {idx}")
		# these would be lost upon extraction
		image = _get_jpeg_image(xobject, idx, unsupported=("/Decode", "/SMask", "/Mask"))
		images.append((image, size, region, _get_page_size(page), _get_resolution(ctm, size)))

	print(f"Extracting images from {path} into {output_dir}")
	# DCTDecode-encoded data is written as is, without transcoding,
	# each image is written in a single call, which matters a lot on WSL-mounted Windows drives
	paths = []
	for idx, (image, size, region, page_size, dpi) in enumerate(images, start=1):
		data = image.get_data()
		if region is not None:
			cropped, region = crop_jpeg_data(data, output=region)
			if cropped is None:
				region = None
			else:
				data = cropped
		p = output_dir / f"page-{idx:04}.jpg"
		_print_page_info(idx, p, image=size, region=region, page_size=page_size, dpi=dpi)
		p.write_bytes(data)
		paths.append(p)
	return paths


_output_dir_option = click.option(
	"--output-dir",
	type=click.Path(exists=True, file_okay=False, writable=True, path_type=pathlib.Path),
	default=pathlib.Path("."),
	show_default=True,
	help="Directory to write images to",
)


@main.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path))
@_output_dir_option
def extract(path: pathlib.Path, output_dir: pathlib.Path) -> None:
	"""
	Extract jpeg images (exactly one per page) from pdf file at PATH,
	cropping them losslessly to the visible region of the page.
	Page margins around the images and anything else (e. g. text) are lost.

	Images are written to output dir as page-NNNN.jpg, overwriting existing ones.
	"""
	paths = _extract(path, pypdf.PdfReader(path), output_dir)
	print(f"Extracted {len(paths)} images")


@dataclasses.dataclass(frozen=True)
class _Page:
	"""
	Canvas covering the visible region of the page and images to be painted onto it.
	"""
	canvas: Geometry
	dpi: tuple[float, float]
	images: list[_Image]


def _layout_page(page: pypdf.PageObject, idx: int) -> _Page:
	"""
	Place images painted on the page (at least one is expected) onto the canvas
	covering the visible region of the page at the highest resolution among them.

	Images are never resized, hence all of them are expected to be of the same resolution.
	"""
	images = []
	for xobject, ctm in _iter_page_images(page):
		image = _get_jpeg_image(xobject, idx, unsupported=("/Decode", "/SMask"))
		if not ctm.is_upright():
			raise click.ClickException(f"Only upright images are supported, got matrix {ctm} at page {idx}")
		mask = xobject["/Mask"] if "/Mask" in xobject else None
		if mask is not None and not isinstance(mask, pypdf.generic.StreamObject):
			raise click.ClickException(f"Color key masking is not supported, got one at page {idx}")
		# pixel size is taken from the jpeg header rather than from the image dictionary
		size, _ = TurboJpeg().decode_header(image.get_data())
		images.append((image, mask, ctm, size))
	if not images:
		raise click.ClickException(f"At least one image per page is expected, got none at page {idx}")

	resolutions = [_get_resolution(ctm, size) for _, _, ctm, size in images]
	dpi = (max(x for x, _ in resolutions), max(y for _, y in resolutions))
	box = page.cropbox

	result = []
	for image, mask, ctm, size in images:
		# the image is painted onto the unit square
		rect = (ctm.translate_x, ctm.translate_y, ctm.translate_x + ctm.scale_x, ctm.translate_y + ctm.scale_y)
		region = Geometry.from_rect(rect, box=box, dpi=dpi)
		if region.size != size.size:
			raise click.ClickException(
				f"Image of {size} would have to be resized to {region.width}x{region.height} at page {idx}"
			)
		if mask is not None and (mask["/Width"], mask["/Height"]) != size.size:
			raise click.ClickException(
				f"Mask of {mask['/Width']}x{mask['/Height']} would have to be resized to {size} at page {idx}"
			)
		result.append(dataclasses.replace(image, mask=mask, region=region))
	canvas = Geometry.from_rect(box, box=box, dpi=dpi)
	return _Page(canvas=canvas, dpi=dpi, images=result)


def _decode_mask(mask: pypdf.generic.StreamObject) -> pil.Image.Image:
	"""
	Decode stencil mask into the alpha channel.
	"""
	# pypdf applies /Decode, hence decoded sample of 0 marks the area to be painted
	return mask.decode_as_image().convert("L").point(lambda value: 255 - value)


def _paint_page(page: _Page) -> pil.Image.Image:
	"""
	Paint images onto white canvas as is, in painting order.
	"""
	canvas = pil.Image.new("RGB", page.canvas.size, "white")
	for image in page.images:
		img = pil.Image.open(io.BytesIO(image.get_data())).convert("RGB")
		mask = _decode_mask(image.mask) if image.mask is not None else None
		canvas.paste(img, image.region.offset, mask)
	return canvas


@main.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path))
@_output_dir_option
def render(path: pathlib.Path, output_dir: pathlib.Path) -> None:
	"""
	Render every page of pdf file at PATH by painting the jpeg images found on it
	at the highest resolution among them.
	Images are never resized, pages having images of different resolutions are refused.
	Anything else (e. g. text) is not painted.

	Pages are written to output dir as page-NNNN.bmp, overwriting existing ones.
	"""
	reader = pypdf.PdfReader(path)
	# check everything beforehand, so that nothing is written for unsupported files
	pages = [(page, _layout_page(page, idx)) for idx, page in enumerate(reader.pages, start=1)]

	print(f"Rendering pages of {path} into {output_dir}")
	for idx, (page, layout) in enumerate(pages, start=1):
		canvas = _paint_page(layout)
		dpi = layout.dpi
		if page.rotation:
			# /Rotate is clockwise, lossless for multiples of 90 degrees
			canvas = canvas.rotate(-page.rotation, expand=True)
			if page.rotation % 180:
				x_dpi, y_dpi = dpi
				dpi = (y_dpi, x_dpi)

		p = output_dir / f"page-{idx:04}.bmp"
		_print_page_info(
			idx,
			p,
			image=Geometry(*canvas.size),
			region=None,
			page_size=(canvas.width / dpi[0], canvas.height / dpi[1]),
			dpi=dpi,
		)
		with open(p, "wb") as bmp:
			canvas.save(bmp, format="BMP", dpi=dpi)
	print(f"Rendered {len(pages)} pages")


@main.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path))
def info(path: pathlib.Path) -> None:
	"""
	Print size and resolution of images painted on every page of pdf file at PATH.
	"""
	reader = pypdf.PdfReader(path)
	for idx, page in enumerate(reader.pages, start=1):
		xobjects = list(_iter_page_images(page))
		if not xobjects:
			print(f"Page {idx}: no images")
		for xobject, ctm in xobjects:
			size = Geometry(xobject["/Width"], xobject["/Height"])
			try:
				region = ctm.get_visible_region(page.cropbox, size.width, size.height)
			except ValueError as ex:
				_log(f"Page {idx}: {ex}")
				region = None
			filters = _Image.from_settings(xobject, xobject.get_data).filters
			_print_page_info(
				idx,
				", ".join(f.removeprefix("/") for f in filters) or "uncompressed",
				image=size,
				region=region,
				page_size=_get_page_size(page),
				dpi=_get_resolution(ctm, size),
			)


@main.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path))
@click.option("--force", is_flag=True, help="Optimize even if outline, annotations or text are lost")
def optimize(path: pathlib.Path, force: bool) -> None:
	"""
	Re-assemble pdf file made of jpeg images (one per page) with images optimized via JPEGmini.

	Files having outline, annotations or text are refused unless --force is passed,
	as these are lost upon re-assembly.

	The result is saved next to the source file overwriting it.
	"""
	original_size = path.stat().st_size
	reader = pypdf.PdfReader(path)
	if lost := _find_lost_content(reader, text_pages=range(1, len(reader.pages) + 1)):
		message = f"{path} has {', '.join(lost)}, which would be lost upon optimization"
		if not force:
			raise click.ClickException(f"{message}, pass --force to optimize anyway")
		_log(f"{message}, proceeding as forced")

	with tempfile.TemporaryDirectory(prefix="optimize.", dir=path.parent) as tmp:
		tmp_dir = pathlib.Path(tmp)
		paths = _extract(path, reader, tmp_dir)

		# checking every image is slow, hence a few random ones are checked
		SAMPLE_SIZE = 5

		def get_not_optimized() -> list[pathlib.Path]:
			sample = random.sample(paths, min(SAMPLE_SIZE, len(paths)))
			return sorted(p for p in sample if not _is_optimized(p.read_bytes()))

		if not get_not_optimized():
			raise click.ClickException(f"Images of {path} are optimized already")

		# guard against accidental key presses (and unfinished JPEGmini runs)
		prompt = f"Optimize {len(paths)} images at {tmp_dir} via JPEGmini, then press any key to continue"
		while True:
			_pause(prompt)
			not_optimized = get_not_optimized()
			if not not_optimized:
				break
			print(
				f"Some images are not optimized by JPEGmini yet, e. g. "
				f"{', '.join(p.name for p in not_optimized)}"
			)
			prompt = "Optimize them via JPEGmini, then press any key to continue"

		result = _assemble(paths, path)
	print(f"Optimized file to {original_size} -> {result.stat().st_size} bytes")


@dataclasses.dataclass(frozen=True)
class PdfStats:
	path: pathlib.Path
	size: int
	pages: int

	@property
	def bytes_per_page(self) -> float:
		return self.size / self.pages


def _is_colored(colorspace) -> bool:
	"""
	Inline images might use abbreviated names (/RGB, /CMYK, /I),
	or refer to a named colorspace from the page resources, the latter is considered grayscale.
	"""
	colorspace = colorspace.get_object()
	if isinstance(colorspace, pypdf.generic.ArrayObject):
		family = colorspace[0]
		if family == "/ICCBased":
			return colorspace[1].get_object()["/N"] >= 3
		if family in ("/Indexed", "/I"):
			return _is_colored(colorspace[1])
		return family in ("/CalRGB", "/Lab", "/DeviceN")
	return colorspace in ("/DeviceRGB", "/DeviceCMYK", "/RGB", "/CMYK")


@dataclasses.dataclass(frozen=True)
class _Image:
	"""
	Properties of an image, either an XObject or an inline one.
	"""
	filters: list[str]
	# /ColorSpace is legitimately missing for:
	# * stencil masks (/ImageMask true, e. g. CCITT-encoded scans), painted with the current color,
	#   these are effectively 1-bit monochrome images;
	# * /JPXDecode images, which embed the colorspace into the image data.
	# Neither of these is considered colored.
	colorspace: object | None
	get_data: typing.Callable[[], bytes]
	# stencil mask (/Mask) the image is painted through
	mask: pypdf.generic.StreamObject | None = None
	# canvas region the image is painted onto, set upon rendering
	region: Geometry | None = None

	@classmethod
	def from_settings(cls, settings, get_data: typing.Callable[[], bytes]) -> "_Image":
		"""
		Inline images use abbreviated keys (/F, /CS) and filter names (/DCT).
		"""
		filters = settings.get("/Filter", settings.get("/F", []))
		if not isinstance(filters, list):
			filters = [filters]
		return cls(
			filters=filters,
			colorspace=settings.get("/ColorSpace", settings.get("/CS")),
			get_data=get_data,
		)

	@property
	def jpeg(self) -> bool:
		return "/DCTDecode" in self.filters or "/DCT" in self.filters

	@property
	def colored(self) -> bool:
		return self.colorspace is not None and _is_colored(self.colorspace)


# JPEGmini refuses images of lower quality (e. g. quality 55), its own output is rarely below this
JPEGMINI_MIN_QUALITY = 60


def _is_optimized(data: bytes) -> bool:
	"""
	Check if JPEGmini left its comment ("Optimized by JPEGmini {version}") in the jpeg headers,
	or the image is saved at quality too low for JPEGmini to optimize it.

	The whole image is searched, as it is cheap, whilst false match within
	the entropy-coded data is practically impossible.
	"""
	return (
		b"Optimized by JPEGmini" in data or
		round(estimate_jpeg_quality(data)) < JPEGMINI_MIN_QUALITY
	)


def _iter_operations(
	resources: pypdf.generic.PdfObject,
	contents: pypdf.generic.ContentStream,
	pdf: pypdf.PdfReader,
	*,
	ctm: Matrix = Matrix(),
	depth: int = 0,
) -> typing.Iterator[tuple[list, bytes, Matrix, pypdf.generic.DictionaryObject]]:
	"""
	Iterate over operations of the content stream, along with the current transformation matrix and resources,
	descending into form XObjects instead of painting them, as some scans wrap page images into these.
	"""
	MAX_DEPTH = 3
	if depth > MAX_DEPTH:
		return
	resources = resources.get_object()
	stack: list[Matrix] = []
	for operands, operator in contents.operations:
		match operator:
			case b"q":
				stack.append(ctm)
			case b"Q":
				ctm = stack.pop()
			case b"cm":
				ctm = Matrix(*map(float, operands)) * ctm
			case b"Do":
				# unlike get(), indexing resolves indirect objects
				xobject = resources["/XObject"][operands[0]]
				if xobject["/Subtype"] == "/Form":
					# forms lacking resources inherit the enclosing ones
					yield from _iter_operations(
						xobject.get("/Resources", resources),
						pypdf.generic.ContentStream(xobject, pdf),
						pdf,
						ctm=Matrix(*map(float, xobject.get("/Matrix", []))) * ctm,
						depth=depth + 1,
					)
					continue
		yield (operands, operator, ctm, resources)


def _iter_page_operations(
	page: pypdf.PageObject,
) -> typing.Iterator[tuple[list, bytes, Matrix, pypdf.generic.DictionaryObject]]:
	"""
	Iterate over operations of the page contents (see _iter_operations).
	"""
	if (contents := page.get_contents()) is None:
		return
	# inherited resources are copied into the page by pypdf
	resources = page.get("/Resources", pypdf.generic.DictionaryObject())
	yield from _iter_operations(resources, contents, page.pdf)


def _iter_page_images(page: pypdf.PageObject) -> typing.Iterator[tuple[pypdf.generic.StreamObject, Matrix]]:
	"""
	Iterate over image XObjects painted on the page, along with their transformation matrices.

	Resources might list images painted elsewhere, e. g. PyFPDF 1.7 shares them between all pages.
	"""
	for operands, operator, ctm, resources in _iter_page_operations(page):
		if operator == b"Do" and (xobject := resources["/XObject"][operands[0]])["/Subtype"] == "/Image":
			yield (xobject, ctm)


def _find_image(page: pypdf.PageObject) -> _Image | None:
	for xobject, _ in _iter_page_images(page):
		# pypdf leaves DCTDecode-encoded data intact
		return _Image.from_settings(xobject, xobject.get_data)

	contents = page.get_contents()
	if contents is None:
		return None
	# some scans embed images right into the page content stream (BI ... ID ... EI)
	for operands, operator in contents.operations:
		if operator == b"INLINE IMAGE":
			data = operands["data"]
			return _Image.from_settings(operands["settings"], lambda: data)
	return None


def _get_pdf_stats(path: pathlib.Path, threshold: int | None) -> PdfStats | str | None:
	"""
	Quickly inspect the pdf file, cheapest checks going first:
	only the cross-reference table, the page tree and the contents of the middle page are read.

	Returns stats of colored jpeg-based files JPEGmini can optimize without losing anything else
	(having more bytes per page than the threshold, if set), None for the others,
	or error message if the file can not be inspected.
	"""
	# errors are reported by the caller, pypdf warnings are mere noise
	logging.getLogger("pypdf").setLevel(logging.ERROR)
	try:
		size = path.stat().st_size
		# there is at least one page in the file
		if threshold is not None and size <= threshold:
			return None
		# passing file object instead of path prevents pypdf from reading the whole file into memory
		with open(path, "rb") as fobj:
			reader = pypdf.PdfReader(fobj)
			pages = len(reader.pages)
			if pages == 0:
				return "no pages"
			if threshold is not None and size / pages <= threshold:
				return None
			# covers tend to differ from the rest of the book, hence the middle page is checked,
			# no images there means a text-only (i. e. born-digital) page, nothing to optimize
			image = _find_image(reader.pages[pages // 2])
			if (
				image is None or
				not image.jpeg or
				not image.colored or
				_is_optimized(image.get_data()) or
				_find_lost_content(reader, text_pages=[pages // 2 + 1])
			):
				return None
			return PdfStats(path=path, size=size, pages=pages)
	except Exception as ex:
		return repr(ex)


def _read_exceptions(path: pathlib.Path) -> set[pathlib.Path]:
	"""
	Read the list of files which are not to be optimized, one per line.

	Just like in yaml, lines starting with # are comments, blank lines (used for grouping) are ignored.
	Unlike yaml, there are no trailing comments, as # might be a part of the filename.
	"""
	result = set()
	for line in path.read_text(encoding="utf-8").splitlines():
		line = line.strip()
		if line and not line.startswith("#"):
			result.add(pathlib.Path(line))
	return result


def _log(*args) -> None:
	print(*args, file=sys.stderr)


def _parse_threshold(ctx, param, value: str | None) -> int | None:
	"""
	click option callback, turning the option value into the size in bytes.
	"""
	if value is None:
		return None
	try:
		return utils.parse_file_size(value)
	except ValueError as ex:
		raise click.BadParameter(str(ex))


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False, path_type=pathlib.Path))
@click.option(
	"--exceptions",
	type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path),
	default=pathlib.Path(__file__).resolve().parent / "exceptions.txt",
	show_default=True,
	help="Listing of non-optimizable files",
)
@click.option(
	"--threshold",
	callback=_parse_threshold,
	default=None,
	help="Minimal size per page of the file to be suggested (e. g. 2MB), median one is used by default",
)
def optimize_suggest(directory: pathlib.Path, exceptions: pathlib.Path, threshold: int | None) -> None:
	"""
	Find pdf files in DIRECTORY (recursively) worth being optimized:
	colored jpeg-based files JPEGmini can optimize without losing outline, annotations or text,
	having more bytes per page than the threshold (the median one, unless set explicitly).

	Files listed in exceptions (by name or by path relative to the elibrary root) are never suggested.

	Candidates are printed to stdout, one per line, everything else goes to stderr.
	"""
	PROGRESS_INTERVAL = 5

	def format_duration(seconds: float) -> str:
		minutes, seconds = divmod(round(seconds), 60)
		return f"{minutes}:{seconds:02d}"

	elibrary = utils.ScannedDir(config.www.elibrary_dir, scan=False)
	assert elibrary.relative_of(directory) is not None, f"{directory} is not located in {elibrary.root}"

	started = time.monotonic()
	excluded = _read_exceptions(exceptions)
	paths = []
	skipped = 0
	for path in sorted(directory.rglob("*.pdf", case_sensitive=False)):
		if pathlib.Path(path.name) in excluded or elibrary.relative_of(path) in excluded:
			skipped += 1
			continue
		paths.append(path)
	_log(
		f"Listed {len(paths)} files at {directory} in {format_duration(time.monotonic() - started)}, "
		f"skipped {skipped} excluded ones"
	)

	candidates: list[PdfStats] = []
	get_pdf_stats = functools.partial(_get_pdf_stats, threshold=threshold)
	inspection_started = reported = time.monotonic()
	with concurrent.futures.ProcessPoolExecutor() as executor:
		results = zip(paths, executor.map(get_pdf_stats, paths, chunksize=16))
		for inspected, (path, stats) in enumerate(results, start=1):
			if isinstance(stats, str):
				_log(f"Skip {elibrary.relative_of(path)}: {stats}")
			elif stats is not None:
				candidates.append(stats)

			now = time.monotonic()
			if now - reported >= PROGRESS_INTERVAL:
				reported = now
				elapsed = now - inspection_started
				left = elapsed / inspected * (len(paths) - inspected)
				_log(
					f"Inspected {inspected}/{len(paths)} files ({inspected / elapsed:.1f} files/s), "
					f"{len(candidates)} matching so far, "
					f"elapsed {format_duration(elapsed)}, left {format_duration(left)}"
				)
	_log(
		f"Inspected {len(paths)} files in {format_duration(time.monotonic() - inspection_started)}, "
		f"{len(candidates)} of them are optimizable"
		+ (f" above {utils.pretty_print_file_size(threshold)} per page" if threshold is not None else "")
	)

	if threshold is None and candidates:
		threshold = statistics.median(stats.bytes_per_page for stats in candidates)
		_log(f"Their median is {utils.pretty_print_file_size(threshold)} per page")
		candidates = [stats for stats in candidates if stats.bytes_per_page > threshold]
	if not candidates:
		_log(f"No candidates found at {directory}, nothing to optimize")
		_log(f"Done in {format_duration(time.monotonic() - started)}")
		return

	# group candidates by directory, then sort by name (i. e. by year),
	# plain character comparison places [190-, ...] after [1899, ...] and before [1900, ...]
	# since "-" precedes the digits
	candidates.sort(key=lambda stats: (stats.path.parent.parts, stats.path.name))
	_log(f"Found {len(candidates)} candidates above {utils.pretty_print_file_size(threshold)} per page")
	for stats in candidates:
		print(
			f"{utils.pretty_print_file_size(stats.bytes_per_page):>10}/page "
			f"{utils.pretty_print_file_size(stats.size):>10} "
			f"{stats.pages:6d} pages  {elibrary.relative_of(stats.path)}"
		)
	_log(f"Done in {format_duration(time.monotonic() - started)}")


if __name__ == "__main__":
	main()
