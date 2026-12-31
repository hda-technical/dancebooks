#!/usr/bin/env python3

import textwrap


from dancebooks import markdown as md


def render(markup):
	rd = md.make_transcription_renderer()
	return rd.convert(markup.strip())


def dedent(text):
	return textwrap.dedent(text.strip())


def test_header():
	input = "## Level Two Heading"
	assert render(input) == "<h2>Level Two Heading</h2>"

	input = "\n".join([
		"# Wrapped",
		"Header",
	])
	assert render(input) == "<h1>Wrapped\nHeader</h1>"

	input = "\n".join([
		"# Header 1",
		"## Header 2",
		"### Header 3",
	])
	assert render(input) == '\n'.join([
		"<h1>Header 1</h1>",
		"<h2>Header 2</h2>",
		"<h3>Header 3</h3>",
	])


def test_italic():
	input = "_Italic_"
	assert render(input) == '<p><em>Italic</em></p>'


def test_strikethrough():
	input = "~~Strike through~~"
	assert render(input) == '<p><span class="strikethrough">Strike through</span></p>'


def test_superscript():
	input = "^Super script^"
	assert render(input) == '<p><sup>Super script</sup></p>'


def test_subscript():
	input = "↓Sub script↓"
	assert render(input) == '<p><span class="subscript">Sub script</span></p>'


def test_small_caps():
	input = "!!Small caps!!"
	assert render(input) == '<p><span class="smallcaps">Small caps</span></p>'

	input = "S!!mall!! caps in the M!!iddle!!"
	assert render(input) == '<p>S<span class="smallcaps">mall</span> caps in the M<span class="smallcaps">iddle</span></p>'


def test_page_number():
	input = "{42} Start of page 42"
	assert render(input) == '<p><span class="page_number">42</span> Start of page 42</p>'

	input = "text from page 41 {42} Start of page 42"
	assert render(input) == '<p>text from page 41 <span class="page_number">42</span> Start of page 42</p>'

	input = "### {42} Header on page 42"
	assert render(input) == '<h3><span class="page_number">42</span> Header on page 42</h3>'


def test_hyphen():
	input = \
"""
Preservable hyphen-separated text
"""
	assert render(input) == '<p>Preservable hyphen-separated text</p>'

	input = \
"""
Removable hyphen[-]
separated text
"""
	assert render(input) == '<p>Removable hyphenseparated text</p>'

	input = \
"""
Forgotten hyphen[-?]
separated text
"""

	assert render(input) == '<p>Forgotten hyphenseparated text</p>'


def test_guess():
	input = \
"""
fac[e?]
th[en?]
stil[l?]
[hands?]
plac[es?]
an[d go?]
"""

	assert render(input) == """
<p>fac[e]
th[en]
stil[l]
[hands]
plac[es]
an[d go]</p>
""".strip()


def test_combinations():
	input = \
"""
### Hyphenated multi[-]
    line header with multi-lingual gu[es?]ses
"""
	assert render(input) == '<h3>Hyphenated multiline header with multi-lingual gu[es]ses</h3>'


def test_ordered_list():
	# sequential numbering needs no extra markup
	input = "\n".join([
		"1. One",
		"2. Two",
	])
	assert render(input) == "\n".join([
		"<ol>",
		"<li>One</li>",
		"<li>Two</li>",
		"</ol>",
	])

	# repeated and skipped numbers are kept as typed
	input = "\n".join([
		"11. Eleven",
		"12. Twelve",
		"12. Twelve again",
		"13. Thirteen",
		"15. Fifteen",
	])
	assert render(input) == "\n".join([
		"<ol>",
		'<li value="11">Eleven</li>',
		"<li>Twelve</li>",
		'<li value="12">Twelve again</li>',
		"<li>Thirteen</li>",
		'<li value="15">Fifteen</li>',
		"</ol>",
	])

	# items separated by blank lines belong to the same list
	input = "\n".join([
		"1. One",
		"",
		"3. Three",
		"",
		"4. Four",
	])
	assert render(input) == "\n".join([
		"<ol>",
		"<li>",
		"<p>One</p>",
		"</li>",
		'<li value="3">',
		"<p>Three</p>",
		"</li>",
		"<li>",
		"<p>Four</p>",
		"</li>",
		"</ol>",
	])

	# nested lists are numbered independently
	input = "\n".join([
		"1. One",
		"    1. Nested one",
		"    3. Nested three",
		"3. Three",
	])
	assert render(input) == "\n".join([
		"<ol>",
		"<li>One<ol>",
		"<li>Nested one</li>",
		'<li value="3">Nested three</li>',
		"</ol>",
		"</li>",
		'<li value="3">Three</li>',
		"</ol>",
	])

	input = "\n".join([
		"* Bullet",
		"* Another bullet",
	])
	assert render(input) == "\n".join([
		"<ul>",
		"<li>Bullet</li>",
		"<li>Another bullet</li>",
		"</ul>",
	])


def test_library():
	rd = md.make_note_renderer({"id": {}})
	output = rd.convert("Courtesy of the :BNF:")
	assert output == '<p>Courtesy of the <a href="/docs/common/libraries/#BNF">BNF</a></p>'

	# any uppercase alias is rendered, even if it is not a bookkeeper
	output = rd.convert("In the :HUB: copy, see :RSCDS:.")
	assert output == (
		'<p>In the <a href="/docs/common/libraries/#HUB">HUB</a> copy, '
		'see <a href="/docs/common/libraries/#RSCDS">RSCDS</a>.</p>'
	)

	# urls containing colons are kept intact
	input = "See https://urn.fi/URN:NBN:fi-fe2019111840065 or https://www.dlib.si/?URN=URN:NBN:SI:doc-AX59XVDZ"
	assert rd.convert(input) == f"<p>{input}</p>"
