#!/usr/bin/env python3

import pathlib
import re

import click

# markup starting a new element even without a preceding blank line
ELEMENT_START = re.compile(r"#|>|\||\* |\d+\. |\*\*\*")
# `[-]` and `[-?]` mark a word divided between the lines
DIVISION = re.compile(r"\[-\??\]$")


def unwrap(text):
	"""Joins the lines of every paragraph, undoing the wrapping by printed lines."""
	result = []
	for line in text.split("\n"):
		if not result or not result[-1] or not line or ELEMENT_START.match(line):
			result.append(line)
			continue
		prev = result[-1]
		# continuation lines of a header are indented
		line = line.lstrip()
		if DIVISION.search(prev):
			result[-1] = DIVISION.sub("", prev) + line
		elif prev.endswith("-"):
			result[-1] = prev + line
		else:
			result[-1] = prev + " " + line
	return "\n".join(result)


@click.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, writable=True, path_type=pathlib.Path))
def main(path):
	"""Rewrites the transcription at PATH with one line per paragraph."""
	# newline="" keeps the line endings as they are
	with open(path, encoding="utf-8", newline="") as file:
		text = file.read()
	with open(path, "w", encoding="utf-8", newline="") as file:
		file.write(unwrap(text))


if __name__ == "__main__":
	main()
