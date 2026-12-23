# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`_same_directory_test` answers as `_is_the_same_directory` does, for a listing's names and the hard ones (GH-4676).

A cached listing is read through it on every read, and `_is_the_same_directory` over each of 6,000 entries was 70 % of
that read. It parses the URL once and tells a plain file of the directory by its name; every other name is compared
as before. The rules of the links of the page to itself (`./`, `?C=N;O=D`, an outage page's `retry`) are those of
`tests/util/test_listing_empty_directory.py`, which go through `_ls`.
"""

from __future__ import annotations

import itertools
import random

import pytest

from wetterdienst.util import network
from wetterdienst.util.network import _is_the_same_directory, _same_directory_test

URLS = [
    "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/",
    "https://opendata.dwd.de/",
    "http://host:8080/a/b/",
    "https://host/a/b",
    "https://host/a/b/?x=1",
    "https://host/a/./b/",
    "https://host/a/../b/",
    "https://host/a//b/",
    "https://host/a/b/#top",
    "https://host",
    "https://host/",
    "https:///a/",
    "file:///a/b/",
    "https://HOST/a/b/",
    "https://user@host/a/b/",
    "https://[::1]/a/",
    # a subdirectory as a walk asks for it, without the `/` (GH-5019)
    "https://host/x/1993",
    "https://host/x/1993/",
    "https://host/x/1993?x=1",
    "https://host/x/1993?",
    "https://host/x/1993#top",
    "https://host/x/1993#",
    "https://host/x/.",
    "https://host/x/..",
    "https://host/x/1993\t",
    "https://host/x/19 93",
    " https://host/x/1993",
    "https://host/x/1993 ",
    "host/x/1993",
    "",
]
#: what a link of a page makes of a name joined to the URL of the directory, written in the ways that are hard
NAMES = [
    "",
    ".",
    "..",
    "./",
    "../",
    "x",
    "x.zip",
    ".hidden",
    "x/",
    "x/y",
    "?C=N;O=D",
    "#top",
    "x?y",
    "x#y",
    "x y",
    "x\ty",
    "\t",
    "\n",
    "x\r\n",
    "..x",
    "...",
    "a%20b",
    "a:b",
    "tageswerte_KL_00001_19510101_20231231_hist.zip",
    "KL_Beschreibung_Stationen.txt",
    "//",
    "/",
    "b",
    "b/",
    "a/b/",
    # a neighbour whose name begins as the directory's does
    "a",
    "a/x",
    "1993a",
    "1993a/",
    "1993/",
    "1993/x.zip",
    "x.zip?x=1",
    "x.zip#top",
]


def _cases() -> list[tuple[str, str]]:
    cases = []
    for url in URLS:
        origin = url.split("//", maxsplit=1)[-1].split("/", maxsplit=1)[0]
        cases += [(url + name, url) for name in NAMES]
        cases += [(url.rstrip("/") + "/" + name, url) for name in NAMES]
        cases += [
            (f"{url.split('//', maxsplit=1)[0]}//{origin}{path}", url) for path in ("", "/", "/a/b", "/a/b/", "/a/b/.")
        ]
        cases += [(name, url) for name in ("", "/a/b/", "/x", "x", "https://other/a/b/", "http://host:8080/a/b/")]
    return cases


@pytest.mark.parametrize(("name", "url"), _cases())
def test_it_answers_as_the_function_of_a_name_and_a_url_does(name: str, url: str) -> None:
    """The same answer for every name and URL that is a hard case."""
    try:
        expected: bool | type[Exception] = _is_the_same_directory(name, url)
    except ValueError as error:
        expected = type(error)
    try:
        answered: bool | type[Exception] = _same_directory_test(url)(name)
    except ValueError as error:
        answered = type(error)

    assert answered == expected


def test_it_answers_as_the_function_does_for_names_made_of_the_pieces_of_a_link() -> None:
    """Names put together at random from the pieces of the hard ones, against every URL."""
    pieces = ["", ".", "..", "/", "x", "y.zip", "?", "#", "\t", "\n", "\r", " ", ":", "%2e", "a", "b", "./"]
    generator = random.Random(4676)  # noqa: S311
    names = {"".join(generator.choices(pieces, k=generator.randint(0, 5))) for _ in range(4000)}
    for url, name in itertools.product(URLS, sorted(names)):
        try:
            expected: bool | type[Exception] = _is_the_same_directory(url + name, url)
        except ValueError as error:
            expected = type(error)
        try:
            answered: bool | type[Exception] = _same_directory_test(url)(url + name)
        except ValueError as error:
            answered = type(error)
        assert answered == expected, (url, name)


@pytest.mark.parametrize(
    "url",
    [
        "https://opendata.dwd.de/climate/daily/kl/historical/",
        "https://opendata.dwd.de/climate/1_minute/historical/1993",
    ],
    ids=["with-slash", "without-slash"],
)
def test_a_plain_file_of_the_directory_is_told_without_parsing_its_name(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The URL is parsed once, and the names of a listing not at all: that is what the read of a listing saves."""
    parsed: list[str] = []
    original = network.urlsplit

    def counting(name: str, *args: object, **kwargs: object) -> object:
        parsed.append(name)
        return original(name, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(network, "urlsplit", counting)
    is_the_directory = _same_directory_test(url)
    directory = url if url.endswith("/") else f"{url}/"
    names = [f"{directory}tageswerte_KL_{number:05d}_19510101_20231231_hist.zip" for number in range(1000)]

    assert not any(is_the_directory(name) for name in names)
    assert parsed == [url]

    # a link that may be the directory itself is parsed, and is told
    assert is_the_directory(f"{directory}./")
    assert is_the_directory(f"{directory}?C=N;O=D")
    assert not is_the_directory(f"{directory}2024/")
    assert len(parsed) == 4
