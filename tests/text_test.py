#!/usr/bin/env python3
import codecs

import pytest

from dancebooks import text


def find_errors(tmp_path, data):
	path = tmp_path / "transcription.md"
	path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
	return text.find_typing_errors(path)


@pytest.mark.parametrize("markup", [
	"Plain text.\n",
	"### Header\n    continued on the next line\n",
	"\tindented with a tab\n",
	"| padded | cells  |  of a table |\n",
	"сторо[-]\nны и côté\n",
	"windows line endings\r\n",
	"Па d'été, мулине́ и pas de bourrée\n",
])
def test_valid_text(tmp_path, markup):
	assert find_errors(tmp_path, markup) == []


def test_byte_order_mark(tmp_path):
	(error,) = find_errors(tmp_path, codecs.BOM_UTF8 + b"text\n")
	assert "byte order mark" in error


def test_invalid_utf8(tmp_path):
	(error,) = find_errors(tmp_path, "первая\nвторая\n".encode("cp1251"))
	assert "not a valid UTF-8" in error
	assert "line 1" in error


def test_trailing_spaces(tmp_path):
	(error,) = find_errors(tmp_path, "good\nbad \nbad\t\n\n    \n")
	assert "trailing spaces at 3 lines: 2, 3, 5" in error


def test_double_spaces(tmp_path):
	(error,) = find_errors(tmp_path, "good\n    good too\nbad  line\n| good | bad  cell |\n")
	assert "double spaces between words at 2 lines: 3, 4" in error


def test_many_lines_are_not_listed(tmp_path):
	(error,) = find_errors(tmp_path, "bad \n" * 25)
	assert "at 25 lines: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 15 more" in error
	(error,) = find_errors(tmp_path, "bad \n")
	assert error.endswith("at 1 line: 1")


def test_many_mixed_words_are_not_listed(tmp_path):
	errors = find_errors(tmp_path, "обраcом\n" * 12)
	assert len(errors) == 11
	assert "in 12 words, only the first 10 are listed" in errors[-1]


@pytest.mark.parametrize("markup, line, expected", [
	#Latin c in a Cyrillic word
	("первая\nобраcом\n", 2, "'обраcом' has Latin 'c' (U+0063)"),
	#Cyrillic с in a Latin word
	("\u0441on\n", 1, "'\u0441on' has Cyrillic '\u0441' (U+0441)"),
	#the word is divided between the lines
	("обра[-]\n    cом\n", 1, "'обраcом' has Latin 'c' (U+0063)"),
	("обра[-?]\ncом\n", 1, "'обраcом' has Latin 'c' (U+0063)"),
])
def test_mixed_scripts(tmp_path, markup, line, expected):
	(error,) = find_errors(tmp_path, markup)
	assert f"at line {line}: {expected}" in error
