#!/usr/bin/env python3

import os

from dancebooks import bib_parser
from dancebooks.config import config
from dancebooks import const
from dancebooks import index
from dancebooks import search
from dancebooks import utils

TEST_ITEMS = bib_parser.BibParser()._parse_string(
r"""
@book(
	tudor_1491,
	author = {Henry Eight of Tudor | Anne Boleyn | Catherine of Aragon},
	title = {Six Wives of Henry Eight. Some Words \& Letters \& Other Stuff Here},
	langid = {english},
	location = {London},
	year = {1491—1547?},
	url = {http://example.com},
	keywords = {renaissance | cinquecento | historical dance}
)

@book(
	petrovsky_1825,
	author = {Людовик Петровский | Николай Проклович Петров},
	pseudo_author = {Людвиг ван Бетховен},
	title = {Побрюзжим на досуге},
	langid = {russian},
	location = {Москва | Одесса},
	year = {1825},
	keywords = {grumbling | historical dance}
)

@book(
	raevsky_1896,
	pseudo_author = {Ф. В. Раевский},
	title = {Дирижёр через Ё},
	langid = {russian},
	location = {Санкт-Петербург},
	year = {1896}
)

@article(
	mayak_1924,
	author = {В. В. Маяковский},
	title = {В «Правде» пишется правда. В «Известиях» — известия},
	crossref = {pravda_1924},
	year = {1924}
)

@periodical(
	pravda_1924,
	shorthand = {Правда},
	title = {Правда},
	year = {1924},
	number = {1}
)
"""
)
SEARCH_INDEX = index.Index(TEST_ITEMS)

TUDOR_1491 = TEST_ITEMS[0]
PETROVSKY_1825 = TEST_ITEMS[1]
RAEVSKY_1896 = TEST_ITEMS[2]
MAYAK_1924 = TEST_ITEMS[3]


def test_indexing():
	"""
	Tests if string can be succesfully parsed by BibParser
	"""
	languages = set(langid for langid in SEARCH_INDEX["langid"].keys() if not langid.startswith("!"))
	keywords = set(SEARCH_INDEX["keywords"].keys())

	assert languages ==  {"russian", "english"}
	assert keywords == {
		"renaissance",
		"cinquecento",
		"grumbling",
		"historical dance",
		"!cinquecento",
		"!renaissance",
		"!grumbling",
		"!historical dance",
	}


def test_parsing():
	assert '{' not in TUDOR_1491.title
	assert '}' not in TUDOR_1491.title
	assert MAYAK_1924.get("crossref") == "pravda_1924"


def test_parsing_multiline_note():
	items = bib_parser.BibParser()._parse_string(
r"""
@book(
	wrapped_1900,
	title = {
		Multiline title,
		wrapped across

		several lines
	},
	series = {	Unwrapped  series	},
	year = {1900},
	note = {
		This note is wrapped across multiple lines.
		Line breaks are kept as is,

		so the author can make a paragraph.
	}
)
"""
	)
	item = items[0]
	#indentation of every line of the wrapped value is dropped,
	#as well as the spaces surrounding the value itself,
	#while other values are kept as is
	assert item.note == (
		"This note is wrapped across multiple lines.\n"
		"Line breaks are kept as is,\n"
		"\n"
		"so the author can make a paragraph."
	)
	#lines of the multiline value are joined with spaces
	assert item.title == "Multiline title, wrapped across several lines"
	assert item.get("series") == "\tUnwrapped  series\t"


def test_html_rendering():
	# FIXME: TODO
	pass


def test_search_items():
	"""
	Tests if parsed TEST_ITEMS can be searched by a bunch of parameters
	"""
	author_search = search.search_for_iterable("author", "Петров")
	filtered_items = filter(author_search, TEST_ITEMS)
	assert len(list(filtered_items)) == 1

	# testing exact match
	year_search = search.and_([
		search.search_for("year_from", 1825),
		search.search_for("year_to", 1825)
	])
	filtered_items = filter(year_search, TEST_ITEMS)
	assert len(list(filtered_items)) == 1

	# testing partial intersection
	year_search = search.and_([
		search.search_for("year_from", 1500),
		search.search_for("year_to", 1600)
	])
	filtered_items = filter(year_search, TEST_ITEMS)
	assert len(list(filtered_items)) == 1

	# testing inner containment
	year_search = search.and_([
		search.search_for("year_from", 1499),
		search.search_for("year_to", 1501)
	])
	filtered_items = filter(year_search, TEST_ITEMS)
	assert len(list(filtered_items)) == 1

	# testing outer containment
	year_search = search.and_([
		search.search_for("year_from", 1400),
		search.search_for("year_to", 1600)
	])
	filtered_items = filter(year_search, TEST_ITEMS)
	assert len(list(filtered_items)) == 1

	filtered_items = SEARCH_INDEX["keywords"]["grumbling"]
	assert len(list(filtered_items)) == 1

	filtered_items = \
		SEARCH_INDEX["keywords"]["cinquecento"] & \
		SEARCH_INDEX["keywords"]["historical dance"]
	assert len(list(filtered_items)) == 1


def test_inverted_index_search():
	DIRECT_KEY = "cinquecento"
	INVERTED_KEY = const.INVERTED_INDEX_KEY_PREFIX + DIRECT_KEY
	subindex = SEARCH_INDEX["keywords"]

	assert DIRECT_KEY in subindex
	assert INVERTED_KEY in subindex
	filtered_items = SEARCH_INDEX["keywords"][INVERTED_KEY]

	assert len(filtered_items) == 4
	assert {item.id for item in filtered_items} == {"petrovsky_1825", "raevsky_1896", "mayak_1924", "pravda_1924"}


def test_html_cite_formatting():
	assert utils.make_html_cite(PETROVSKY_1825) == (
		"<em>Людовик Петровский, Николай Проклович Петров</em> "
		"Побрюзжим на досуге. "
		"Москва, Одесса, "
		"1825. "
		'<a href="/books/petrovsky_1825">https://bib.hda.org.ru/books/petrovsky_1825</a>'
	)

	assert utils.make_html_cite(RAEVSKY_1896) == (
		"<em>Ф. В. Раевский</em> "
		"Дирижёр через Ё. "
		"Санкт-Петербург, "
		"1896. "
		'<a href="/books/raevsky_1896">https://bib.hda.org.ru/books/raevsky_1896</a>'
	)


def test_elibrary_filesize(tmp_path, monkeypatch):
	"""
	Sizes should be the very same no matter whether an elibrary was given
	"""
	ITEM = r"""
@book(
	sized_1900,
	title = {Sized book},
	year = {1900},
	filename = {Library/book.pdf | Library/missing.pdf}
)
"""
	(tmp_path / "Library").mkdir()
	(tmp_path / "Library" / "book.pdf").write_bytes(b"12345")
	# WARN: built before os.stat gets patched (ScannedDir uses DirEntry.stat())
	elibrary = utils.ScannedDir(tmp_path)

	stat_calls = []
	real_stat = os.stat
	def counting_stat(path, *args, **kwargs):
		stat_calls.append(path)
		return real_stat(path, *args, **kwargs)

	# the globals are only patched for the parsing itself
	with monkeypatch.context() as patched:
		patched.setattr(config.www, "elibrary_dir", tmp_path)
		patched.setattr(os, "stat", counting_stat)

		# this is the way www parses the bibliography: the sizes are stat()ed
		# one by one, and should not silently become zeroes.
		# _parse_string() touches no file on its own,
		# hence every call counted below is a size lookup
		item = bib_parser.BibParser()._parse_string(ITEM)[0]
		# the missing file is reported as a zero
		assert item.get("filesize") == [5, 0]
		assert len(stat_calls) == 2

		# an elibrary yields exactly the same sizes, issuing no stat() at all
		stat_calls.clear()
		item = bib_parser.BibParser(elibrary)._parse_string(ITEM)[0]
		assert item.get("filesize") == [5, 0]
		assert stat_calls == []
