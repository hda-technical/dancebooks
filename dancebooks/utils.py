import codecs
import concurrent.futures
import copy
import cProfile
import csv
import functools
import http.client
import io
import itertools
import logging
import os
import os.path
import pathlib
import pstats
import re
from urllib import parse as urlparse

import requests

from dancebooks.config import config
from dancebooks import const
from dancebooks import search

SELF_SERVED_PATTERN = r"/books/(?P<item_id>[\w_]+)"

SELF_SERVED_URL_PATTERN = (
	SELF_SERVED_PATTERN +
	r"/pdf/(?P<pdf_index>\d+)"
)
SELF_SERVED_URL_REGEXP = re.compile(SELF_SERVED_URL_PATTERN)

SELF_SERVED_TRANSCRIPTION_PATTERN = (
	SELF_SERVED_PATTERN +
	r"/transcription/(?P<transcription_index>\d+)"
)
SELF_SERVED_TRANSCRIPTION_REGEXP = re.compile(SELF_SERVED_TRANSCRIPTION_PATTERN)

def strip_split_list(value, sep):
	"""
	Splits string on a given separator, strips spaces from resulting words
	"""
	return list(
		filter(
			None,
			(word.strip() for word in value.split(sep))
		)
	)


def require(condition, ex):
	"""
	Raises ex if condition is False.
	Just a piece of syntax sugar
	"""
	if (not condition):
		raise ex


def profile(sort="time", limits=50):
	"""
	Decorator to make profiling easy
	"""
	def profile_decorator(func):
		"""
		Real decorator to be returned
		"""
		@functools.wraps(func)
		def wrapper(*args, **kwargs):
			profiler = cProfile.Profile()
			profiler.enable()

			result = func(*args, **kwargs)

			profiler.disable()
			string_io = io.StringIO()
			stats = pstats.Stats(profiler, stream=string_io).sort_stats(sort)
			stats.print_stats(limits)
			print(string_io.getvalue())
			return result
		return wrapper
	return profile_decorator


class ScannedDir:
	"""
	Lists the files stored in the folder (and in all of its subfolders).

	The folder is scanned once, on construction: a single scandir() call returns
	both the names and the sizes of the whole folder content at once, while
	a per-file stat() takes about 8 ms on a WSL2 drvfs mount. An instance of
	this class thus answers "is this file there" and "how big is it" questions
	without issuing a single syscall.

	WARN: the content is never refreshed, hence the class is only suitable
	for the folders that do not change while the program is running
	"""

	# scanning is I/O bound (and releases the GIL),
	# hence it is worth running in several threads
	SCAN_WORKERS = 8

	def __init__(
		self,
		root: str | os.PathLike,
		*,
		excludes={},
		scan=True,
		max_workers=SCAN_WORKERS,
	):
		self.root = pathlib.Path(root).absolute()
		# {folder abspath: {name of the file stored in it: its size}}
		self._listings = dict()
		if not scan:
			return
		# WARN: the executor is shut down before the ctor returns:
		# no thread should be left running when the caller forks
		with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
			futures = {executor.submit(self._scan_folder, self.root)}
			while futures:
				# subfolders are submitted as soon as their parent is scanned,
				# hence the scans of the different tree levels do overlap
				done, futures = concurrent.futures.wait(
					futures,
					return_when=concurrent.futures.FIRST_COMPLETED
				)
				for future in done:
					folder, listing, subfolders = future.result()
					self._listings[folder] = listing
					futures |= {
						executor.submit(self._scan_folder, subfolder)
						for subfolder in subfolders
						if os.path.basename(subfolder) not in excludes
					}

	@staticmethod
	def _scan_folder(folder):
		"""
		Returns (folder, {name: size} of the files it holds, list of its subfolders)
		"""
		# WARN: the lookups split str paths, hence the keys should be str too.
		# os.path.join() of a PathLike yields a str anyway, so mixing the two
		# would silently hide the files stored in the root itself
		folder = os.fspath(folder)
		listing = dict()
		subfolders = []
		try:
			for entry in os.scandir(folder):
				if entry.is_dir():
					subfolders.append(os.path.join(folder, entry.name))
				else:
					listing[entry.name] = entry.stat().st_size
		except OSError:
			logging.warning(f"Could not scan folder {folder}")
		return (folder, listing, subfolders)

	def __contains__(self, abspath):
		"""
		Checks if the file is stored in the folder.
		WARN: unlike os.path.isfile() on a drvfs mount, the check is case-sensitive
		"""
		folder, basename = os.path.split(abspath)
		return basename in self._listings.get(folder, {})

	def getsize(self, abspath):
		"""
		Returns the size of the file, or None when it isn't stored in the folder
		"""
		folder, basename = os.path.split(abspath)
		return self._listings.get(folder, {}).get(basename)

	def relative_of(self, path: pathlib.Path) -> pathlib.Path | None:
		"""
		Returns the path relative to the root,
		or None when the path is located outside of it.
		WARN: neither symlinks nor ".." components are resolved
		"""
		path = path.absolute()
		if not path.is_relative_to(self.root):
			return None
		return path.relative_to(self.root)

	def files(self):
		"""
		Returns the list of abspaths of all files found
		"""
		return [
			os.path.join(folder, name)
			for folder, listing in self._listings.items()
			for name in listing
		]


def search_in_folder(path, filter, excludes={}):
	"""
	Iterates over folder yielding files matching pattern.
	filter is only applied to the files (folders are recursed into)
	"""
	results = []
	for entry in os.scandir(path):
		abspath = os.path.join(path, entry.name)
		if entry.is_dir():
			if entry.name not in excludes:
				results += search_in_folder(abspath, filter, excludes)
			continue
		if filter(abspath):
			results.append(abspath)
	return results


class FileMetadata(dict):
	def __init__(self):
		self.incomplete = False


def extract_metadata_from_file(path):
	"""
	Extracts dictionary with the following fields:

	* year (interval)
	* language (string)
	* author ([string])
	* title (string)
	* volume (integer)
	* number (string)
	* edition (integer)
	* part (integer)
	* keywords ([string])
	* owner (string, bookkeepers joined with plus)
	"""
	basename = os.path.basename(path)
	match = const.FILENAME_REGEXP.match(basename)
	if not match:
		raise ValueError(f"Filename {basename} does not match FILENAME_REGEXP")

	result = FileMetadata()
	result["year"] = match.group("year")
	result["langid"] = const.SHORT_LANG_MAP[match.group("langid")]

	if author := match.group("author"):
		result["author"] = strip_split_list(author, ",")

	result["title"] = match.group("title")

	if edition := match.group("edition"):
		result["edition"] = int(edition)

	if volume := match.group("volume1") or match.group("volume2"):
		result["volume"] = int(volume)

	if number := match.group("number1") or match.group("number2"):
		result["number"] = number.lstrip("0")

	if part := match.group("part"):
		result["part"] = int(part)

	if keywords := match.group("keywords"):
		result["keywords"] = set()
		for keyword in strip_split_list(keywords, ","):
			if keyword.startswith("incomplete "):
				result.incomplete = True
				keyword = keyword.removeprefix("incomplete ")
			# no else, as 'incomplete NLR copy' is a valid keyword
			if keyword.endswith(" copy"):
				# first word holds the owners: 'RSL+NLR copy', 'Georg Gutheil copy'
				owners = keyword.removesuffix(" copy").split(" ")[0]
				if set(owners.split("+")) <= config.parser.bookkeepers.keys():
					result["owner"] = owners
			else:
				result["keywords"].add(keyword)
	return result


def make_searches_from_metadata(metadata):
	"""
	Creates dict: {
		search_alias_key: callable applicable to an item
	},
	checking if this item match given metadata
	"""
	result = {}


	if edition := metadata.get("edition"):
		result["edition"] = search.search_for_eq("edition", edition)

	if part := metadata.get("part"):
		result["part"] = search.search_for_eq("part", part)

	if number := metadata.get("number"):
		result["number"] = search.or_([
			search.search_for_eq("number", number),
			search.search_for_eq("serial_number", number)
		])

	subset_searches = ["langid"]
	for search_key in subset_searches:
		search_value = metadata.get(search_key)
		if search_value is None:
			continue
		result[search_key] = search.search_for_any(
			search_key,
			search_value
		)

	synonym_searches = ["author"]
	for search_key in synonym_searches:
		search_value = metadata.get(search_key)
		if search_value is None:
			continue
		synonym_keys = config.www.search_synonyms.get(search_key) + [search_key]
		result[search_key] = search.search_for_synonyms(synonym_keys, search_value)


	if year := metadata.get("year"):
		year_from = int(year.replace("-", "0"))
		year_to = int(year.replace("-", "9"))
		srch = search.and_([
			search.search_for("year_from", year_from),
			search.search_for("year_to", year_to),
		])
		if year_from == year_to:
			srch = search.or_([
				srch,
				search.search_for_eq("year_for", year_from),
			])
		result["year"] = srch

	if title := metadata.get("title"):
		regexp = re.compile("^" + re.escape(title))
		result["title"] = search.or_([
			search.search_for_string_regexp("title", regexp),
			search.search_for_string_regexp("incipit", regexp),
		])

	if volume := metadata.get("volume"):
		search_for_volume = search.search_for_optional_eq("volume",	volume)
		search_for_volumes = search.search_for_integer_ge("volumes", volume)
		result["volume"] = search.or_([search_for_volume, search_for_volumes])
	return result

def all_or_none(iterable):
	return all(iterable) or not any(iterable)


def is_url_self_served(url):
	return "/pdf/" in url


def is_url_local(url):
	return url.startswith("/")


def get_file_info_from_url(url, item):
	"""
	Returns tuple (file_name, file_size)
	"""
	match = SELF_SERVED_URL_REGEXP.match(url)
	require(
		match,
		ValueError(f"Received url ({url}) doesn't match SELF_SERVED_URL_REGEXP")
	)
	extracted_id = match.group("item_id")
	extracted_index = int(match.group("pdf_index")) - 1
	require(
		extracted_id == item.id,
		ValueError(f"Extracted item_id ({extracted_id}) doesn't match item id ({item.id}")
	)
	require(
		(extracted_index >= 0) and (extracted_index < len(item.get("filename"))),
		ValueError(f"Extracted pdf index ({extracted_index}) isn't in filename list boundaries")
	)
	return (
		item.get("filename")[extracted_index],
		item.get("filesize")[extracted_index]
	)


def is_url_valid(url, item):
	"""
	Validates urls by a number of checks
	"""
	if is_url_local(url):
		return True
	split = urlparse.urlsplit(url)
	if split.scheme not in ("http", "https"):
		logging.debug(f"Scheme {split.scheme!r} is wrong")
		return False
	if not split.netloc:
		logging.debug("Network location isn't specified")
		return False

	host = split.hostname

	# normalize host
	host_normailized = host.removeprefix("www.")

	# validating blocked domains
	if host_normailized in config.parser.blocked_domains:
		logging.debug(f"{host=} is blocked")
		return False

	host = host.removeprefix("www.")
	if re := const.URL_REGEXPS.get(host):
		match = re.fullmatch(url)
		if not match:
			logging.debug(f"URL {url} should match {re.pattern}")
			return False

	# validating domains blocked for insecure (http) access
	# FIXME: this is a deprecated solution for the case, rewrite using URL_REGEXP
	if split.scheme == "http" and host not in config.parser.domains_allowed_http:
		logging.debug(f"{host=} is blocked for insecure access")
		return False

	return True


def is_url_accessible(url, item, method="HEAD"):
	"""
	Checks url accessibility via HTTP request.
	Tries to perform HTTP HEAD request, and if it fails with
	status=405 (method not allowed) retries it with HTTP GET
	"""
	if is_url_self_served(url):
		return True

	RETRIES = 3
	HEADERS = {
		"User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64; rv:51.0) Gecko/20100101 Firefox/51.0"
	}

	try:
		for n_try in range(RETRIES):
			if method == "HEAD":
				response = requests.head(url, allow_redirects=False, verify=True, headers=HEADERS)
			elif method == "GET":
				response = requests.get(url, allow_redirects=False, verify=True, headers=HEADERS)
			else:
				raise ValueError(f"Unexpected method {method}")
			if response.status_code not in (
				http.client.INTERNAL_SERVER_ERROR,
				http.client.SERVICE_UNAVAILABLE
			):
				#retrying in case of server error
				#retrying in
				break
	except Exception as ex:
		logging.debug(f"HTTP request for {url} raised an exception: {ex!r}")
		return False
	if (
		# some libraries (e. g. lib.ugent.be return strange errors for HEAD requests
		(response.status_code in (
			http.client.FORBIDDEN,
			http.client.NOT_FOUND,
			http.client.METHOD_NOT_ALLOWED
		)) and
		(method == "HEAD")
	):
		return is_url_accessible(url, item, method="GET")
	is_valid = (
		(response.status_code in const.VALID_HTTP_CODES) or
		(
			(response.status_code == http.client.MOVED_PERMANENTLY) and
			(urlparse.urlsplit(url).hostname in config.parser.domains_allowed_301)
		)
	)
	if not is_valid:
		logging.debug(f"HTTP request for {url} returned code {response.status_code}: {response.reason}")
		return False

	return True


YEAR_REGEXP = re.compile(r"(?P<year_from>\d+)(?:[-–—]+(?P<year_to>\d+)(?P<circa>\?)?)?")
def parse_year(year):
	"""
	Returns (year_from, year_to, circa) tuple
	"""
	match = YEAR_REGEXP.match(year)
	if not match:
		raise ValueError(f"Failed to parse year {year}")

	year_from = match.group("year_from")
	year_from = int(year_from)

	year_to = match.group("year_to")
	if year_to is not None:
		year_to = int(year_to)
	else:
		year_to = year_from

	circa = match.group("circa") is not None

	return (year_from, year_to, circa)


def read_utf8_file(path):
	with open(path, "rb") as input_file:
		data = input_file.read()
		#trimming utf-8 byte order mark
		if data.startswith(codecs.BOM_UTF8):
			return data[len(codecs.BOM_UTF8):].decode()
		else:
			return data.decode()


def first(iterable):
	"""
	Returns first item in a container
	"""
	return next(iter(iterable))


def batched(iterable, size):
	"""
	Batches input iterable, producing batches of size (or less) items
	"""
	sourceiter = iter(iterable)
	while True:
		batchiter = itertools.islice(sourceiter, size)
		# When sourceiter becames empty,
		# islice returns empty iterator (without raising StopIteration)
		#
		# Invoking next on batchiter in order to raise StopIteration when needed
		yield [next(batchiter)] + list(batchiter)


def extract_parent_keyword(keyword):
	"""
	Extracts parent keyword from keyword.
	Returns input value if no KEYWORD_SEPARATOR was found
	"""
	colon_pos = keyword.find(":")
	if colon_pos != -1:
		parent_candidate = keyword[:colon_pos]
		if parent_candidate in config.parser.keywords:
			return parent_candidate
	#no parent can be extracted
	return keyword


def pretty_print_file_size(size):
	"""
	Returns string containing pretty printed file size
	"""
	unit_index = 0
	while (size > const.FILE_SIZE_EXPONENT):
		unit_index += 1
		size /= const.FILE_SIZE_EXPONENT
	unit = const.FILE_SIZE_UNITS[unit_index]
	return f"{size:0.1f} {unit}"


def parse_file_size(value: str) -> int:
	"""
	Parses file size, either in bytes or with a unit suffix (e. g. 1.5MB or 800 KB),
	i. e. the inverse of pretty_print_file_size.
	"""
	# the number ends with the last digit, the unit (if any) follows it
	end = len(value)
	while end > 0 and not value[end - 1].isdigit():
		end -= 1
	unit = value[end:].strip().upper() or const.FILE_SIZE_UNITS[0]
	try:
		size = float(value[:end])
		exponent = const.FILE_SIZE_UNITS.index(unit)
	except ValueError:
		raise ValueError(f"{value} is not a valid file size") from None
	if size < 0:
		raise ValueError(f"{value} is not a valid file size")
	return round(size * const.FILE_SIZE_EXPONENT ** exponent)


def isfile_case_sensitive(abspath):
	"""
	Checks if file exists using case-sensitive path.
	Makes sense only on Windows / Cygwin
	"""
	if not os.path.isfile(abspath):
		return False
	path = copy.copy(abspath)
	while path != '/':
		path, basename = os.path.split(path)
		if basename not in os.listdir(path):
			return False
	return True


def render_to_csv(items):
	fields = ["author", "title", "edition", "location", "year", "url"]
	stream = io.StringIO()
	writer = csv.DictWriter(stream, fieldnames=fields)
	writer.writeheader()
	for item in items:
		writer.writerow({
			field: item.get_as_string(field) or ""
			for field in fields
		})
	return stream.getvalue()


def get_last_name(fullname):
	return fullname.split()[-1]


def make_cite_label(item):
	"""
	Returns citation label formatted according to GOST-2008
	bibliography style in square brackets
	"""
	shorthand = item.get("shorthand")
	author = item.get_heuristical_authors()
	year = item.get("year")
	langid = item.get("langid")
	if (author is None) and (shorthand is None):
		raise ValueError("Can't make cite label without author or shorthand")
	if shorthand:
		return f"[{shorthand}, {year}]"
	elif len(author) <= const.MAX_AUTHORS_IN_CITE_LABEL:
		### WARN: this code doesn't process repeated surnames in any way
		surnames = ", ".join(map(get_last_name, author))
		return f"[{surnames}, {year}]"
	else:
		if langid == "russian":
			postfix = "и др."
		else:
			postfix = "et al."
		surnames = ", ".join(map(get_last_name, author[0:const.MAX_AUTHORS_IN_CITE_LABEL]))
		return f"[{surnames}, {postfix}, {year}]"


def make_html_cite(item):
	"""
	Returns full citation, formatted according to some simple style
	"""
	result = ""
	author = item.get_heuristical_authors()
	langid = item.get("langid")
	title = item.get("title") or item.get("incipit")
	location = item.get("location")
	booktitle = item.get("booktitle")
	journaltitle = item.get("journaltitle")
	number = item.get("number")
	year = item.get("year")
	if author:
		result += "<em>"
		result += ", ".join(author[0:const.MAX_AUTHORS_IN_CITE_LABEL])
		if len(author) > const.MAX_AUTHORS_IN_CITE_LABEL:
			result += " "
			result += "и др." if langid == "russian" else "et al."
		result += "</em>"
	result += " "
	result += title
	if booktitle is not None:
		result += " // " + booktitle
	if journaltitle is not None:
		result += " // " + journaltitle
		if number is not None:
			result += " №" + str(number)
	result += ". "
	if location:
		#location is a list
		result += ", ".join(location)
		result += ", "
	result += year
	result += ". "
	result += f'<a href="/books/{item.id}">https://{config.www.app_domain}/books/{item.id}</a>'
	return result


from pytrovich.detector import PetrovichGenderDetector
from pytrovich.enums import Case, NamePart
from pytrovich.maker import PetrovichDeclinationMaker

@functools.cache
def _get_pytrovich():
	"""
	Lazily load pytrovich rules, as it takes a while and spams the log,
	whilst most of the importers of this module never need them.
	"""
	return PetrovichGenderDetector(), PetrovichDeclinationMaker()


def make_genitive(nominative):

	def has_cyrillic(text):
		return bool(re.search('[\u0400-\u04FF]', text))

	def decline_first_name(token, *, gender):
		return declinator.make(NamePart.FIRSTNAME, gender, Case.GENITIVE, token)

	def decline_middle_name(token, *, gender):
		return declinator.make(NamePart.MIDDLENAME, gender, Case.GENITIVE, token)

	def decline_last_name(token, *, gender):
		return declinator.make(NamePart.LASTNAME, gender, Case.GENITIVE, token)

	if not has_cyrillic(nominative):
		return nominative

	detector, declinator = _get_pytrovich()

	lexemes = nominative.split()
	if len(lexemes) == 1:
		# only {lastname}
		gender = detector.detect(lastname=lexemes[0])
		last = decline_last_name(lexemes[0], gender=gender)
		return last
	elif len(lexemes) == 2:
		# {firstname} {lastname}
		gender = detector.detect(firstname=lexemes[0])
		first = decline_first_name(lexemes[0], gender=gender)
		last = decline_last_name(lexemes[1], gender=gender)
		return f"{first} {last}"
	elif len(lexemes) == 3:
		# {firstname} {middlename} {lastname}
		gender = detector.detect(firstname=lexemes[0])
		first = decline_first_name(lexemes[0], gender=gender)
		middle = decline_middle_name(lexemes[1], gender=gender)
		last = decline_last_name(lexemes[2], gender=gender)
		return f"{first} {middle} {last}"
	else:
		raise ValueError(f"Unsupported name length for {nominative}")
