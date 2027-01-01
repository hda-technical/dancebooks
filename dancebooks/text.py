import codecs
import pathlib
import re
import unicodedata


#a word, possibly divided between the lines with [-] or [-?]
WORD_REGEXP = re.compile(
	r"(?:[^\W\d_]|[\u0300-\u036F])+"
	r"(?:\[-\??\]\n[ \t]*(?:[^\W\d_]|[\u0300-\u036F])+)*"
)
DIVISION_REGEXP = re.compile(r"\[-\??\]\n[ \t]*")
DOUBLE_SPACE_REGEXP = re.compile(r"\S {2,}\S")
#number of places listed in a single error message
MAX_LISTED_PLACES = 10


def get_letter_script(letter):
	name = unicodedata.name(letter, "")
	for script in ("CYRILLIC", "LATIN"):
		if name.startswith(script):
			return script.capitalize()
	return None


def find_mixed_script_words(text):
	"""
	Returns [(line number, word, description of the alien letters)]
	for the words mixing Cyrillic and Latin letters
	"""
	result = []
	for match in WORD_REGEXP.finditer(text):
		word = DIVISION_REGEXP.sub("", match.group())
		letters = {"Cyrillic": [], "Latin": []}
		for letter in word:
			script = get_letter_script(letter)
			if script is not None:
				letters[script].append(letter)
		if not (letters["Cyrillic"] and letters["Latin"]):
			continue
		#letters of the rarer script are the alien ones
		alien = "Latin" if len(letters["Latin"]) <= len(letters["Cyrillic"]) else "Cyrillic"
		description = ", ".join(
			f"{letter!r} (U+{ord(letter):04X})"
			for letter in sorted(set(letters[alien]))
		)
		line = text.count("\n", 0, match.start()) + 1
		result.append((line, word, f"{alien} {description}"))
	return result


def format_lines(lines):
	"""
	Formats line numbers as '3 lines: 2, 5, 8'
	"""
	listed = ", ".join(map(str, lines[:MAX_LISTED_PLACES]))
	rest = len(lines) - MAX_LISTED_PLACES
	return (
		f"{len(lines)} line{'s' if len(lines) > 1 else ''}: {listed}" +
		(f" and {rest} more" if rest > 0 else "")
	)


def find_typing_errors(path):
	"""
	Looks for the obvious typing errors in a text file:
	wrong encoding, stray spaces, words mixing Cyrillic and Latin letters.
	Returns the list of error descriptions, each one continuing the name of the file
	"""
	#decoding by hand to tell the line of an invalid byte
	data = pathlib.Path(path).read_bytes()
	errors = []
	if data.startswith(codecs.BOM_UTF8):
		errors.append("starts with a byte order mark")
		data = data[len(codecs.BOM_UTF8):]
	try:
		text = data.decode("utf-8")
	except UnicodeDecodeError as ex:
		line = data.count(b"\n", 0, ex.start) + 1
		errors.append(f"is not a valid UTF-8: {ex.reason} at line {line}")
		return errors

	trailing = []
	double = []
	for number, line in enumerate(text.splitlines(), start=1):
		if line != line.rstrip(" \t"):
			trailing.append(number)
		#cells of a table may be padded to align the columns
		chunks = line.split("|") if line.startswith("|") else [line]
		if any(DOUBLE_SPACE_REGEXP.search(chunk.strip()) for chunk in chunks):
			double.append(number)
	if trailing:
		errors.append(f"has trailing spaces at {format_lines(trailing)}")
	if double:
		errors.append(f"has double spaces between words at {format_lines(double)}")

	mixed = find_mixed_script_words(text)
	for line, word, description in mixed[:MAX_LISTED_PLACES]:
		errors.append(f"mixes Cyrillic and Latin letters at line {line}: {word!r} has {description}")
	if len(mixed) > MAX_LISTED_PLACES:
		errors.append(
			f"mixes Cyrillic and Latin letters in {len(mixed)} words, "
			f"only the first {MAX_LISTED_PLACES} are listed"
		)
	return errors
