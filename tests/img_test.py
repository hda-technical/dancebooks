#!/usr/bin/env python3

import io

import PIL.Image
import pytest

from dancebooks.img import Geometry, Matrix, TiledGeometry, TurboJpeg, estimate_jpeg_quality


def test_geometry_parse():
	assert Geometry.parse("100x200") == Geometry(100, 200)
	assert Geometry.parse("100x200+10+20") == Geometry(100, 200, 10, 20)
	assert str(Geometry(100, 200)) == "100x200"
	assert str(Geometry(100, 200, 10, 20)) == "100x200+10+20"
	with pytest.raises(ValueError):
		Geometry.parse("100x200+10")



def test_geometry_align():
	image = Geometry(1003, 777)
	mcu = Geometry(16, 16)
	# centered: (503 // 2 + 8) // 16 * 16, (376 // 2 + 8) // 16 * 16
	assert Geometry(500, 401).align(image, mcu) == Geometry(500, 401, 256, 192)
	# requested offset is rounded down to the grid
	assert Geometry(500, 401, 100, 50).align(image, mcu) == Geometry(500, 401, 96, 48)
	# yet the region is kept inside the image
	assert Geometry(500, 401, 900, 900).align(image, mcu) == Geometry(500, 401, 496, 368)
	# region larger than the image is clipped
	assert Geometry(2000, 401).align(image, mcu) == Geometry(1003, 401, 0, 192)


def test_geometry_from_rect():
	# 3.63x5.81 in page at 300 dpi
	box = (0, 0.02, 261.6, 418.32)
	assert Geometry.from_rect(box, box=box, dpi=(300, 300)) == Geometry(1090, 1743, 0, 0)
	# rect inside the box, y axis being flipped
	assert Geometry.from_rect((92.65, 169.68, 164.65, 204.72), box=box, dpi=(300, 300)) == Geometry(300, 146, 386, 890)
	# rect overflowing the box keeps its size
	assert Geometry.from_rect((-24, 0.02, 237.6, 418.32), box=box, dpi=(300, 300)) == Geometry(1090, 1743, -100, 0)
	# anisotropic resolution
	assert Geometry.from_rect((0, 0, 72, 72), box=(0, 0, 72, 72), dpi=(144, 72)) == Geometry(144, 72, 0, 0)


def test_matrix():
	scale = Matrix(scale_x=2, scale_y=3)
	shift = Matrix(translate_x=10, translate_y=20)
	assert Matrix() * scale == scale
	assert scale * shift == Matrix(2, 0, 0, 3, 10, 20)
	# the shift applied first gets scaled too
	assert shift * scale == Matrix(2, 0, 0, 3, 20, 60)
	# rotating by 90° twice flips both axes
	rotate = Matrix(0, 1, -1, 0, 0, 0)
	assert rotate * rotate == Matrix(-1, 0, 0, -1, 0, 0)
	assert (scale * shift).is_upright()
	assert not rotate.is_upright()
	assert not Matrix(scale_x=-1).is_upright()
	assert str(Matrix(4158, 0, 0, 5315, -79, -57)) == "[4158 0 0 5315 -79 -57]"


def test_matrix_get_visible_region():
	box = (0, 0, 4000, 5200)
	# image overflowing the box, as painted by PyFPDF 1.7
	assert Matrix(4158, 0, 0, 5315, -79, -57).get_visible_region(box, 4158, 5315) == Geometry(4000, 5200, 79, 58)
	# the same at 300 dpi, i. e. 0.24 user space units per pixel
	assert Matrix(997.92, 0, 0, 1275.6, -18.96, -13.68).get_visible_region((0, 0, 960, 1248), 4158, 5315) == Geometry(4000, 5200, 79, 58)
	assert Matrix(4000, 0, 0, 5200, 0, 0).get_visible_region(box, 4000, 5200) is None
	# box margins around the image are ignored
	assert Matrix(3000, 0, 0, 5000, 500, 100).get_visible_region(box, 3000, 5000) is None
	assert Matrix(3000, 0, 0, 5400, 500, -100).get_visible_region(box, 3000, 5400) == Geometry(3000, 5200, 0, 100)
	assert Matrix(4400, 0, 0, 5000, -200, 100).get_visible_region(box, 4400, 5000) == Geometry(4000, 5000, 200, 0)
	with pytest.raises(ValueError):
		# image outside the box
		Matrix(3000, 0, 0, 5200, 4000, 0).get_visible_region(box, 3000, 5200)
	with pytest.raises(ValueError):
		Matrix(0, 5200, -4000, 0, 4000, 0).get_visible_region(box, 5200, 4000)

def test_tiled_geometry_from_image_size():
	tiled = TiledGeometry(1000, 600, tile_size=256)
	assert (tiled.tiles_number_x, tiled.tiles_number_y) == (4, 3)
	assert str(tiled) == "1000x600"
	assert tiled.tile(0, 0) == Geometry(256, 256, 0, 0)
	# trailing tiles are partial
	assert tiled.tile(3, 2) == Geometry(232, 88, 768, 512)


def test_tiled_geometry_from_tiles_number():
	tiled = TiledGeometry.from_tiles_number(4, 3, 256, trim=True)
	assert tiled.size == (1024, 768)
	assert (tiled.tiles_number_x, tiled.tiles_number_y) == (4, 3)
	assert tiled.trim
	assert not tiled.reverse_axis_y
	assert tiled.tile(3, 2) == Geometry(256, 256, 768, 512)


@pytest.mark.parametrize("quality", [5, 10, 30, 55, 60, 75, 95])
@pytest.mark.parametrize("mode", ["L", "RGB"])
def test_estimate_jpeg_quality(quality, mode):
	buf = io.BytesIO()
	PIL.Image.radial_gradient("L").convert(mode).save(buf, "JPEG", quality=quality)
	assert estimate_jpeg_quality(buf.getvalue()) == pytest.approx(quality, abs=0.5)


@pytest.fixture(scope="module")
def turbojpeg():
	try:
		return TurboJpeg()
	except OSError:
		pytest.skip("libturbojpeg is not available")


@pytest.mark.parametrize("subsampling, mcu", [
	("4:4:4", Geometry(8, 8)),
	("4:2:2", Geometry(16, 8)),
	("4:2:0", Geometry(16, 16)),
	("gray", Geometry(8, 8)),
])
def test_turbojpeg(turbojpeg, subsampling, mcu):
	img = PIL.Image.radial_gradient("L").resize((203, 177))
	if subsampling == "gray":
		kwargs = {}
	else:
		img = PIL.Image.merge("RGB", (img, img.rotate(90), img.rotate(45)))
		kwargs = {"subsampling": subsampling}
	buf = io.BytesIO()
	img.save(buf, "JPEG", **kwargs)
	data = buf.getvalue()

	assert turbojpeg.decode_header(data) == (Geometry(203, 177), mcu)

	cropped = turbojpeg.crop(data, Geometry(100, 51, 32, 48))
	assert PIL.Image.open(io.BytesIO(cropped)).size == (100, 51)
	assert turbojpeg.decode_header(cropped) == (Geometry(100, 51), mcu)

	with pytest.raises(RuntimeError, match="multiple of"):
		turbojpeg.crop(data, Geometry(100, 51, 3, 3))


def test_turbojpeg_is_singleton(turbojpeg):
	assert TurboJpeg() is turbojpeg
