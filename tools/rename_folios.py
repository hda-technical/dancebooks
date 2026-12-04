#!/usr/bin/env python3

import errno
import os
import sys

import click


def safe_rename(src, dst):
	"""Rename src to dst, failing with FileExistsError if dst exists."""
	if os.path.lexists(dst):
		raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), dst)
	os.rename(src, dst)


def make_temp_name(ext, taken):
	index = 0
	while True:
		name = f".rename_folios_tmp_{index}{ext}"
		if name not in taken and not os.path.lexists(name):
			return name
		index += 1


@click.command()
@click.option("--start", default=1, type=int, help="First folio number")
@click.option("--prefix", default="", help="Prefix to be added to all folio numbers")
@click.option("--execute", is_flag=True, help="Perform the renames instead of printing them")
def main(start, prefix, execute):
	filenames = []
	for entry in os.scandir("."):
		if not entry.is_file():
			# take only files into account
			continue
		if entry.name.endswith(".py"):
			# skip some well-known extensions
			# generally, this filter must be improved
			continue
		filenames.append(entry.name)
	existing = set(os.listdir("."))

	# source name -> target name, only for files that actually change their names
	pending = {}
	folio = int(start)
	suffix = "r"
	for filename in sorted(filenames):
		basename, ext = os.path.splitext(filename)
		new_filename = f"{prefix}{folio:04d}{suffix}{ext}"
		if new_filename != filename:
			pending[filename] = new_filename
		if suffix == "r":
			suffix = "v"
		else:
			suffix = "r"
			folio += 1

	# refuse to start if any target is occupied by a file which is not going to be renamed
	conflicts = sorted(
		dst for dst in pending.values()
		if dst in existing and dst not in pending
	)
	if conflicts:
		for dst in conflicts:
			print(f"Target {dst} already exists and will not be renamed", file=sys.stderr)
		print("Nothing was renamed", file=sys.stderr)
		sys.exit(1)

	if not pending:
		print("Nothing to rename")
		return
	verb = "Renaming" if execute else "Would rename"

	# target name -> source waiting for that name to become free
	waiting_for = {dst: src for src, dst in pending.items()}
	ready = sorted(
		(src for src, dst in pending.items() if dst not in pending),
		reverse=True,
	)
	taken = existing | set(pending.values())
	while pending:
		while ready:
			src = ready.pop()
			dst = pending.pop(src)
			print(f"{verb} {src} to {dst}")
			if execute:
				safe_rename(src, dst)
			waiter = waiting_for.pop(src, None)
			if waiter is not None:
				ready.append(waiter)
		if pending:
			# only cycles remain: move one file aside to break its cycle
			src = min(pending)
			dst = pending.pop(src)
			tmp = make_temp_name(os.path.splitext(src)[1], taken)
			taken.add(tmp)
			print(f"{verb} {src} to {tmp} temporarily")
			if execute:
				safe_rename(src, tmp)
			pending[tmp] = dst
			waiting_for[dst] = tmp
			ready.append(waiting_for.pop(src))
	if not execute:
		print("Pass --execute to perform the renames")


if __name__ == "__main__":
	main()
