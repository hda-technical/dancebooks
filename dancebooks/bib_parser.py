# coding: utf-8
import concurrent.futures
import datetime
import enum
import logging
import multiprocessing
import os.path
import stat

from dancebooks.config import config
from dancebooks import const
from dancebooks import markdown
from dancebooks import index as search_index
from dancebooks import utils

#values wrapped across several lines just like markdown ones, but joined into a single line
MULTILINE_FIELDS = {"title"}

class Availability(enum.Enum):
	Unavailable = "unavailable"
	AvailableElsewhere = "available-elsewhere"
	AvailableHere = "available-here"

	@staticmethod
	def from_url(single_url, item):
		if utils.is_url_self_served(single_url):
			return Availability.AvailableHere
		else:
			return Availability.AvailableElsewhere


class BibItem:
	"""
	Class representing a bibliography item
	"""

	def __init__(self):
		self._params = {
			"all_fields": "",
			"availability": set([Availability.Unavailable])
		}

	def __hash__(self):
		return hash(self.get("id"))

	def get_heuristical_authors(self):
		return self.get("author") or self.get("pseudo_author") or self.get("compiler")

	@property
	def type(self):
		return self.get_as_string("type")

	@property
	def id(self):
		return self.get_as_string("id")

	@property
	def source(self):
		return self.get_as_string("source")

	@property
	def author(self):
		return self.get_as_string("author")

	@property
	def shorthand(self):
		return self.get_as_string("shorthand")

	@property
	def title(self):
		return self.get_as_string("title")

	@property
	def incipit(self):
		return self.get_as_string("incipit")

	@property
	def publisher(self):
		return self.get_as_string("publisher")

	@property
	def series(self):
		return self.get_as_string("series")

	@property
	def number(self):
		return self.get_as_string("number")

	@property
	def edition(self):
		return self.get_as_string("edition")

	@property
	def volume(self):
		return self.get_as_string("volume")

	@property
	def volumes(self):
		return self.get_as_string("volumes")

	@property
	def location(self):
		return self.get_as_string("location")

	@property
	def year(self):
		return self.get_as_string("year")

	@property
	def keywords(self):
		return self.get_as_string("keywords")

	@property
	def url(self):
		return self.get_as_string("url")

	@property
	def filename(self):
		return self.get_as_string("filename")

	@property
	def note(self):
		return self.get_as_string("note")

	@property
	def added_on(self):
		return self.get_as_string("added_on")

	@staticmethod
	def value_to_string(value, sep=","):
		if isinstance(value, str):
			return value
		elif isinstance(value, (list, set)):
			return (sep + " ").join(map(str, value))
		elif isinstance(value, datetime.datetime):
			return value.strftime(config.parser.date_format)
		else:
			return str(value)

	# getters / setters
	def get_as_string(self, key):
		if key in self._params:
			value = self._params[key]
			return BibItem.value_to_string(value)
		else:
			return None

	def get(self, key):
		return self._params.get(key, None)

	def has(self, key):
		return (key in self._params)

	def set(self, key, value):
		if key in self._params:
			raise RuntimeError(f"Can't set {key} twice for item {self.id}")
		self._params[key] = value
		#TODO: move to finalize()
		self._params["all_fields"] += BibItem.value_to_string(value, "")
		#warning handling value in a dirty unconfigured way
		if key == "url":
			self._params["availability"] = set([
				Availability.from_url(single_url, self)
				for single_url in value
			])

	def params(self):
		return self._params

	def fields(self):
		return set(self._params.keys())

	def finalize(self):
		"""
		Method to be called once after parsing every entries.
		Renders note from
		"""
		self.set("cite_label", utils.make_cite_label(self))

class ParserState(enum.Enum):
	NoItem = 0
	WaitingForType = 1
	WaitingForId = 2
	ReadingId = 3
	WaitingForCommaAfterId = 4
	WaitingForKey = 5
	ReadingKey = 6
	WaitingForEq = 7
	WaitingForParenthesis = 8
	ReadingValue = 9
	SkippingIndentation = 10
	DoneReadingValue = 11


class BibParser:
	"""
	Class for parsing .bib files, folders and multiline strings
	"""

	def __init__(self, elibrary=None):
		"""
		Default ctor.
		elibrary is an optional utils.ScannedDir over config.www.elibrary_dir,
		used to look the sizes of the referenced files up
		"""
		self.elibrary = elibrary
		self.state = ParserState.NoItem
		self.key = ""
		self.lexeme = ""
		self.trim_lines = False

	def get_file_size(self, abspath):
		"""
		Returns the size of the file, or None when it is not accessible.
		"""
		if self.elibrary is not None:
			return self.elibrary.getsize(abspath)
		try:
			stat_result = os.stat(abspath)
		except OSError:
			return None
		return stat_result.st_size if stat.S_ISREG(stat_result.st_mode) else None

	def raise_error(self):
		"""
		Raises human-readable Exception based on parser state and current file position
		"""
		raise ValueError(f"In state={self.state}: wrong syntax at line {self.line}")

	def finish_value(self, item):
		"""
		Stores the value read so far, dropping spaces trailing the wrapped values
		"""
		#WARN: value can be empty here in case of "key = {}" syntax
		value = self.lexeme.rstrip() if self.trim_lines else self.lexeme
		if self.key in MULTILINE_FIELDS:
			value = " ".join(filter(None, map(str.strip, value.splitlines())))
		self.set_item_param(item, self.key, value)
		self.state = ParserState.DoneReadingValue
		self.key = ""
		self.lexeme = ""
		self.trim_lines = False

	def skip_to(self, data, delimiter, pos):
		"""
		Skips everything up to and including the next delimiter occurence,
		advancing the line counter.
		Returns the position of the delimiter itself (or the end of data)
		"""
		end = data.find(delimiter, pos)
		if end < 0:
			end = len(data)
		self.line += data.count(os.linesep, pos, end)
		return end

	def set_item_param(self, item, key, value):
		"""
		Sets item param, applying additional conversion if needed.
		"""
		try:
			if key in config.parser.list_params:
				value = utils.strip_split_list(value, config.parser.list_sep)
			elif key in config.parser.file_list_params:
				value = utils.strip_split_list(value, config.parser.list_sep)
				filesize_value = []
				for single_filename in value:
					abspath = os.path.join(config.www.elibrary_dir, single_filename)
					filesize = self.get_file_size(abspath)
					if filesize is None:
						logging.warning(f"File is not accessible: {abspath}")
						filesize = 0
					filesize_value.append(filesize)
				item.set(const.FILE_SIZE_PARAM, filesize_value)
			elif key in config.parser.keyword_list_params:
				value = utils.strip_split_list(value, config.parser.list_sep)
			elif key in config.parser.int_params:
				value = int(value)
			elif key in config.parser.year_params:
				(year_from, year_to, year_circa) = utils.parse_year(value)
				item.set(key + config.parser.start_suffix, year_from)
				item.set(key + config.parser.end_suffix, year_to)
				item.set(key + config.parser.circa_suffix, year_circa)
			elif key in config.parser.date_params:
				value = datetime.datetime.strptime(value, config.parser.date_format)

		except ValueError:
			self.raise_error()

		item.set(key, value)

	@staticmethod
	def parse_folder(path, *, elibrary=None):
		"""
		Parses all .bib files in given folder.
		Returns a tuple (parsed_items, search_index) containing all items found.
		elibrary is passed over to the parsers doing the job
		"""
		if not os.path.isdir(path):
			raise Exception("Path to folder expected")

		parsed_items = []
		files = utils.search_in_folder(path, lambda path: path.endswith(".bib"))
		executor = concurrent.futures.ProcessPoolExecutor(
			max_workers=multiprocessing.cpu_count(),
			mp_context=multiprocessing.get_context("fork"),
		)
		futures = [
			executor.submit(
				BibParser(elibrary)._parse_file,
				os.path.join(path, filename)
			)
			for filename in files
		]
		for future in futures:
			parsed_items += future.result()
		executor.shutdown()

		item_index = search_index.Index(parsed_items)
		for item in parsed_items:
			item.finalize()
		return (parsed_items, item_index)

	def _parse_file(self, path):
		"""
		Parses file at given path, handling utf-8-bom correctly.
		@returns list of parsed BibItem
		"""
		if not os.path.isfile(path):
			raise Exception("Path to file expected")

		data = utils.read_utf8_file(path)
		try:
			source_file = os.path.basename(path)
			items = self._parse_string(data)
			for item in items:
				source_line = item.get("source_line")
				self.set_item_param(item, "source_file", source_file)
				self.set_item_param(item, "source", f"{source_file}:{source_line:04d}")
			return items
		except Exception as ex:
			raise Exception(f"While parsing {path}: {ex!r}")

	def _parse_string(self, data):
		"""
		Returns list of parsed BibItem
		"""
		item = BibItem()
		items = []
		self.line = 1
		data_len = len(data)
		pos = 0
		while pos < data_len:
			c = data[pos]
			pos += 1
			if c == os.linesep:
				self.line += 1

			if self.state == ParserState.NoItem:
				if c != "@":
					# anything else is a comment:
					# no state can be entered before the next '@',
					# hence the whole comment is skipped in a single scan
					pos = self.skip_to(data, "@", pos) + 1
				self.state = ParserState.WaitingForType

			elif self.state == ParserState.WaitingForType:
				if c.isspace():
					self.raise_error()
				elif c == '(':
					if not self.lexeme:
						#empty item type is not allowed
						self.raise_error()
					self.set_item_param(item, "type", self.lexeme.lower())
					self.set_item_param(item, "source_line", self.line)
					self.state = ParserState.WaitingForId
					self.lexeme = ""
				else:
					self.lexeme += c
			#TODO: add 'ReadingType' state

			elif self.state == ParserState.WaitingForId:
				if c.isspace():
					continue
				elif c.isidentifier():
					self.state = ParserState.ReadingId
					self.lexeme += c
				else:
					self.raise_error()

			elif self.state == ParserState.ReadingId:
				if c.isspace() or c == ',':
					self.set_item_param(item, "id", self.lexeme)
					self.lexeme = ""
					if c.isspace():
						self.state = ParserState.WaitingForCommaAfterId
					else:
						# c is comma
						self.state = ParserState.WaitingForKey
				else:
					self.lexeme += c

			elif self.state == ParserState.WaitingForCommaAfterId:
				if c.isspace():
					continue
				elif c == ',':
					self.state = ParserState.WaitingForKey
				else:
					self.raise_error()

			elif self.state == ParserState.WaitingForKey:
				if c.isspace():
					continue
				elif c.isidentifier():
					self.state = ParserState.ReadingKey
					self.lexeme += c
				else:
					self.raise_error()

			elif self.state == ParserState.ReadingKey:
				if c.isspace():
					self.state = ParserState.WaitingForEq
					self.key = self.lexeme
					self.lexeme = ""
				elif c == '=':
					self.state = ParserState.WaitingForParenthesis
					self.key = self.lexeme
					self.lexeme = ""
				else:
					self.lexeme += c

			elif self.state == ParserState.WaitingForEq:
				if c.isspace():
					continue
				elif c == '=':
					self.state = ParserState.WaitingForParenthesis
				else:
					self.raise_error()

			elif self.state == ParserState.WaitingForParenthesis:
				if c.isspace():
					continue
				elif c == '{':
					#markdown values may be wrapped across several lines:
					#their line breaks are kept as is, letting the note author decide
					#whether the value should be wrapped when rendered,
					#while the indentation of every line is dropped
					#multiline values are wrapped the same way, but their lines are joined with spaces
					self.trim_lines = (
						self.key in config.parser.markdown_params or
						self.key in MULTILINE_FIELDS
					)
					if self.trim_lines:
						#spaces leading the value are dropped as well
						self.state = ParserState.SkippingIndentation
					else:
						self.state = ParserState.ReadingValue
				else:
					self.raise_error()

			elif self.state == ParserState.ReadingValue:
				if c == '}':
					self.finish_value(item)
				elif self.trim_lines:
					# line breaks are meaningful for the markdown values,
					# such values are still read char by char
					self.lexeme += c
					if c in const.LINE_BREAKS:
						self.state = ParserState.SkippingIndentation
				else:
					# no escaping is supported inside the value,
					# hence the very first '}' always terminates it
					# (just like it does in the branch above)
					end = self.skip_to(data, '}', pos)
					self.lexeme += data[pos - 1:end]
					pos = end + 1
					self.finish_value(item)

			elif self.state == ParserState.SkippingIndentation:
				if c == '}':
					self.finish_value(item)
				elif c in const.LINE_BREAKS:
					#empty lines are kept as is (unless they lead the value),
					#allowing the note author to start a new markdown paragraph
					if self.lexeme:
						self.lexeme += c
				elif c.isspace():
					continue
				else:
					self.lexeme += c
					self.state = ParserState.ReadingValue

			elif self.state == ParserState.DoneReadingValue:
				if c.isspace():
					continue
				elif c == ')':
					items.append(item)
					item = BibItem()
					self.state = ParserState.NoItem
				elif c == ',':
					self.state = ParserState.WaitingForKey
				else:
					self.raise_error()

			else:
				self.raise_error()

		#giant for cycle ends here
		return items
