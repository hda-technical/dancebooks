#!/usr/bin/env python3

import pytest

from dancebooks import utils


def test_making_genitive():
	# latin text - should be preserved without exceptions
	assert utils.make_genitive("University of Aberdeen") == "University of Aberdeen"

	# only lastname
	assert utils.make_genitive("Навальный") == "Навального"
	assert utils.make_genitive("Навальная") == "Навальной"
	assert utils.make_genitive("Пушкин") == "Пушкина"

	# firstname + lastname
	assert utils.make_genitive("Александр Пушкин") == "Александра Пушкина"
	assert utils.make_genitive("Александра Пушкина") == "Александры Пушкиной"
	assert utils.make_genitive("Алексей Навальный") == "Алексея Навального"

	# firstname + middlename + lastname
	assert utils.make_genitive("Александр Сергеевич Пушкин") == "Александра Сергеевича Пушкина"
	# same for feminine
	assert utils.make_genitive("Александра Сергеевна Пушкина") == "Александры Сергеевны Пушкиной"
	# some corner cases
	assert utils.make_genitive("Николай Иосифович Эльяш") == "Николая Иосифовича Эльяша"
	assert utils.make_genitive("Мария Михайловна Деркач") == "Марии Михайловны Деркач"

	# firstname + middle name + hyphened lastname
	assert utils.make_genitive("Владимир Дмитриевич Бонч-Бруевич") == "Владимира Дмитриевича Бонч-Бруевича"
	assert utils.make_genitive("Евгения Владимировна Еремина-Соленикова") == "Евгении Владимировны Ереминой-Солениковой"


def test_parse_file_size():
	assert utils.parse_file_size("100") == 100
	assert utils.parse_file_size("100B") == 100
	assert utils.parse_file_size("1.5 MB") == 1.5 * 1024 * 1024
	assert utils.parse_file_size("800kb") == 800 * 1024
	assert utils.parse_file_size("2GB") == 2 * 1024 ** 3
	# inverse of pretty printing
	assert utils.parse_file_size(utils.pretty_print_file_size(5 * 1024 * 1024)) == 5 * 1024 * 1024
	for value in ["", "MB", "1.5 parsecs", "-1MB"]:
		with pytest.raises(ValueError):
			utils.parse_file_size(value)


@pytest.mark.parametrize(
	"basename, owner, incomplete",
	[
		("[1895, fr] Guide du cotillon (Georg copy).pdf", "Georg", False),
		("[1895, fr] Guide du cotillon (incomplete Gillavert copy).pdf", "Gillavert", True),
		("[1895, ru] Title (Georg Gutheil copy).pdf", "Georg", False),
		("[1885, ru] Author - Title (RSL+NLR copy).pdf", "RSL+NLR", False),
		("[1709, en] Author - Title (Bodleian copy).pdf", None, False),
	],
)
def test_extract_owner_from_file(basename, owner, incomplete):
	metadata = utils.extract_metadata_from_file(basename)
	assert metadata.get("owner") == owner
	assert metadata.incomplete == incomplete
