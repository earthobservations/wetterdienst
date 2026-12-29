# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The code samples of the documentation are code that exists (GH-2621).

`test_docs.py` holds the provider pages and the numbers in the prose to the code. This module holds the samples: the
Python blocks, the commands of the command line and the requests of the REST API that the pages and the README show.

Offline (the selection every pull request runs):

- every Python block parses, and every ``wetterdienst`` name it imports is there;
- a call of a class or function it imports names keywords that exist;
- every ``wetterdienst ...`` command is parsed by the command line itself, so an option that was renamed or removed, a
  value outside its choices, or a required option left out is a usage error here;
- every ``http localhost:7890/api/...`` request names a route of the OpenAPI document, query parameters it has and,
  where the document lists the values, one of them.

Remote (`pytest -m remote tests/test_docs_samples.py`): every Python block of a page is run, in order and in one
namespace as the notebook pages are, and a table a sample prints in a comment is compared with what it prints. The
documentation build runs the ``{code-cell}`` blocks as well and warns where one fails; the fenced ``python`` blocks,
which only a reader ever ran, are what this adds.

The same two marks run the commands and the requests (`test_cli_samples_run`, `test_rest_samples_are_answered`):
each ``wetterdienst`` command exits 0 and each request is answered with a 200 by the app, with the SQL filters
switched on, as the pages that show one say. A command that is not run is named in `CLI_NOT_RUN`, a request the
server answers differently in `REST_KNOWN_FAILURES`, each with the reason.

A command or request of a feed that keeps its last hours only (storm cells, radar, alerts, MOSMIX, ...) shows a
concrete date for a reader, and the runner moves its dates to recent ones (`_shifted`, by whole days): a date that is
written in the page leaves the window, and the sample fails, a day after it was written (GH-4256).

The same run can record what the ``{code-cell}`` blocks print (``WD_DOCS_RECORD=<file> pytest -m remote
tests/test_docs_samples.py -k record``, GH-3419): the app's documentation shows no notebook, so the outputs of its cells
are text that this writes, one JSON document keyed by page, the place of the cell on it and a hash of its code. The
build of the pages puts it into the page where the hash still matches (a cell that was edited shows its code until the
next recording). The release of the app records it (`docker-publish-app.yml`, GH-5178): a cell has
``_CELL_SECONDS`` to end, the document is written after every cell, so that a run that is cut short keeps what it
has, and what names the machine is taken out of the text (`_without_the_machine`).
``tests/docs_outputs_report.py`` says which cells have an output. ``test_the_recording_*`` hold the recording with
cells that call no provider.

A block that cannot run is named in `NOT_RUN` with the reason, and a statement that is meant to fail says so in a
comment before it, ``# raises InvalidParameterError``.
"""

from __future__ import annotations

import ast
import contextlib
import datetime as dt
import hashlib
import inspect
import io
import json
import os
import re
import shlex
import signal
import socket
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlsplit

import click
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
README = ROOT / "README.md"

#: a fenced block, with the number of backticks it opens with so that a longer fence can hold a shorter one
_FENCE = re.compile(r"^(?P<fence>`{3,})(?P<info>[^\n`]*)\n(?P<body>.*?)^(?P=fence)[ \t]*$", re.DOTALL | re.MULTILINE)
#: the header of a ``{code-cell}``: a YAML block between two dashed lines, or lines of ``:key: value``
_CELL_OPTIONS = re.compile(r"\A(?:---\n.*?\n---\n|(?::\w+:.*\n)+)", re.DOTALL)


@dataclass(frozen=True)
class Sample:
    """A fenced block of a page: where it is, what it says it is, and its code."""

    path: Path
    line: int
    kind: str  # "python", "shell", "json" or "other"
    cell: bool  # a ``{code-cell}``, which the documentation build runs
    code: str

    @property
    def where(self) -> str:
        """Give ``docs/usage/page.md:12`` for a message."""
        path = self.path.relative_to(ROOT) if self.path.is_relative_to(ROOT) else self.path
        return f"{path.as_posix()}:{self.line}"


def _sample_files() -> list[Path]:
    """Give the pages with samples: the README and the hand-written pages, not the changelog nor what Sphinx writes."""
    return [
        README,
        *(
            path
            for path in sorted(DOCS.rglob("*.md"))
            if path != DOCS / "changelog.md" and not {"_build", "apidocs"} & set(path.relative_to(DOCS).parts)
        ),
    ]


def _samples(path: Path) -> Iterator[Sample]:
    text = path.read_text(encoding="utf8")
    for match in _FENCE.finditer(text):
        info = match["info"].strip()
        body = match["body"]
        line = text.count("\n", 0, match.start("body")) + 1
        cell = info.startswith("{code-cell}")
        if cell:
            language = info.removeprefix("{code-cell}").strip()
            body = _CELL_OPTIONS.sub("", body, count=1)
            kind = "shell" if language == "bash" else "python"
        elif info in {"python", "py"}:
            kind = "python"
        elif info in {"bash", "sh", "shell", "console"}:
            kind = "shell"
        elif info == "json":
            kind = "json"
        else:
            kind = "other"
        yield Sample(path, line, kind, cell, body)


def _all_samples(kind: str) -> list[Sample]:
    return [sample for path in _sample_files() for sample in _samples(path) if sample.kind == kind]


def _ids(samples: list[Sample]) -> list[str]:
    return [sample.where for sample in samples]


PYTHON = _all_samples("python")
SHELL = _all_samples("shell")


# --- Python ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("sample", PYTHON, ids=_ids(PYTHON))
def test_python_samples_parse(sample: Sample) -> None:
    """A Python block is Python."""
    ast.parse(sample.code, filename=sample.where)


def _imported(tree: ast.Module) -> dict[str, Any]:
    """Run the ``wetterdienst`` imports of a block and give the names they bind."""
    namespace: dict[str, Any] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "wetterdienst":
            exec(compile(ast.Module([node], []), "<import>", "exec"), namespace)  # noqa: S102
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "wetterdienst":
                    exec(compile(ast.Module([ast.Import([alias])], []), "<import>", "exec"), namespace)  # noqa: S102
    return namespace


@pytest.mark.parametrize("sample", PYTHON, ids=_ids(PYTHON))
def test_python_samples_import_names_that_exist(sample: Sample) -> None:
    """Every ``from wetterdienst... import name`` of a block resolves, and its calls name keywords the name has."""
    tree = ast.parse(sample.code)
    namespace = _imported(tree)  # an ImportError is the failure
    wrong = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in namespace):
            continue
        target = namespace[node.func.id]
        if not callable(target):
            continue
        try:
            parameters = inspect.signature(target).parameters
        except (TypeError, ValueError):
            continue
        if any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()):
            continue
        wrong.extend(
            f"{node.func.id}() has no keyword {keyword.arg!r}"
            for keyword in node.keywords
            if keyword.arg is not None and keyword.arg not in parameters
        )
    assert not wrong, f"{sample.where}: " + "; ".join(wrong)


#: what a ``{code-cell}`` calls, by the extra that must be installed for the call to work
_CELL_NEEDS = {
    "sql": re.compile(r"\bfiltered_by_sql\b|\bfilter_by_sql\b|\bsql=|\bsql_values="),
    "interpolation": re.compile(r"\.(?:interpolate|summarize)\("),
    "radarplus": re.compile(r"\b(?:wradlib|xradar)\b"),
}


def _installed_extras() -> set[str]:
    """Give the extras the test jobs install (``install.sh testing``), which run the cells (``remote`` marker)."""
    script = (ROOT / ".github" / "workflows" / "install.sh").read_text(encoding="utf8")
    _, _, testing = script.partition('"${flavor}" = "testing"')
    return set(re.findall(r"--extra (\w+)", testing.split("\nfi", 1)[0]))


def test_the_test_jobs_install_what_the_code_cells_call() -> None:
    """The extras of ``install.sh testing`` hold what the ``{code-cell}`` blocks call.

    The cells are run, and their outputs recorded, by the test jobs of this repository (they fetch from the providers,
    so under the ``remote`` marker), and a cell whose extra is missing fails there with ``MissingDependencyError:
    Filtering with SQL requires duckdb``.
    """
    installed = _installed_extras()
    cells = [sample for sample in PYTHON if sample.cell]
    needed = {
        extra: [sample.where for sample in cells if pattern.search(sample.code)]
        for extra, pattern in _CELL_NEEDS.items()
    }
    # a pattern that matches no cell checks nothing: the table above is kept to what the pages call
    assert all(needed.values()), f"no cell calls {[extra for extra, where in needed.items() if not where]}"
    missing = {extra: where for extra, where in needed.items() if extra not in installed and where}
    assert not missing, f".github/workflows/install.sh installs {sorted(installed)} for the tests, not these: {missing}"


# --- the command line -----------------------------------------------------------------------------------------------


def _shell_lines(code: str) -> list[str]:
    """Give the commands of a shell block: continuations joined, comments and the prompt dropped."""
    joined = re.sub(r"\\\n\s*", " ", code)
    lines = []
    for raw in joined.splitlines():
        line = raw.strip().removeprefix("$ ").removeprefix("!")
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


#: an image reference of the registry the project publishes to: the host is the start of it, then the path and tag
_GHCR_IMAGE = re.compile(r"ghcr\.io/[\w.-]+/[\w.-]+(?::[\w.-]+)?")


def _commands(code: str) -> Iterator[tuple[str, list[str]]]:
    """Give each ``wetterdienst`` invocation of a block as (the line, the arguments after the program)."""
    for line in _shell_lines(code):
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError:
            continue
        for position, word in enumerate(tokens):
            # the program, first on a line (or by its path), or after the image a `docker run` starts it in
            first = position == 0 and word.rsplit("/", 1)[-1] == "wetterdienst"
            in_image = (
                word == "wetterdienst" and position > 0 and _GHCR_IMAGE.fullmatch(tokens[position - 1]) is not None
            )
            if (first or in_image) and position + 1 < len(tokens):
                yield line, tokens[position + 1 :]
                break


def _leaf(arguments: list[str]) -> tuple[click.Command, list[str], str]:
    """Walk the command groups to the command the arguments name; give it, its own arguments and its name."""
    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    command: click.Command = cli
    names = ["wetterdienst"]
    rest = list(arguments)
    while isinstance(command, click.Group):
        # the options of a group come first; none of ours takes a value
        index = next((i for i, token in enumerate(rest) if not token.startswith("-")), None)
        if index is None:
            break
        sub = command.get_command(click.Context(command), rest[index])
        if sub is None:
            msg = f"No such command {rest[index]!r}"
            raise click.UsageError(msg)
        names.append(rest[index])
        command, rest = sub, rest[index + 1 :]
    return command, rest, " ".join(names)


def _cli_samples() -> list[tuple[str, str, list[str]]]:
    return [(sample.where, line, arguments) for sample in SHELL for line, arguments in _commands(sample.code)]


CLI_SAMPLES = _cli_samples()


@pytest.mark.parametrize(
    ("where", "line", "arguments"),
    CLI_SAMPLES,
    ids=[f"{where} {line[:60]}" for where, line, _ in CLI_SAMPLES],
)
def test_cli_samples_are_commands_the_cli_parses(where: str, line: str, arguments: list[str]) -> None:
    """A command a page shows is one the command line accepts: its options exist, its values are among the choices."""
    if arguments[0] in {"--version", "--help"}:
        return
    command, rest, name = _leaf(arguments)
    try:
        command.make_context(name, rest, resilient_parsing=False)
    except click.exceptions.Exit:  # --help
        return
    except click.UsageError as error:
        pytest.fail(f"{where}: `{line}` is refused: {error.format_message()}")


def test_the_pages_show_commands_of_every_kind() -> None:
    """The extraction finds the commands (a parser that finds none passes every test above)."""
    shown = {arguments[0] for _, _, arguments in CLI_SAMPLES}
    assert {"stations", "values", "interpolate", "summarize", "history", "restapi"} <= shown


# --- the REST API ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    """An httpie or curl request of a page."""

    where: str
    line: str
    path: str
    query: list[tuple[str, str]]


#: the options of curl that put name=value pairs into the request (as the query with ``-G``, as a body without it)
_CURL_DATA = {"-d", "--data", "--data-raw", "--data-ascii", "--data-urlencode"}
#: the options of curl that take a value and are no part of the query
_CURL_VALUED = {
    "-o", "--output", "-H", "--header", "-u", "--user", "-A", "--user-agent", "-e", "--referer", "-b", "--cookie",
    "-c", "--cookie-jar", "-m", "--max-time", "--connect-timeout", "-w", "--write-out", "--retry",
}  # fmt: skip
#: the options of curl that send a body of their own, which no sample of the pages does
_CURL_BODY = {"-F", "--form", "-T", "--upload-file", "--json", "--data-binary", "-X", "--request"}


def _curl_arguments(tokens: list[str]) -> tuple[list[str], list[tuple[str, str]]]:  # noqa: C901
    """Give the words of a curl command that are no option, and the query its ``-G`` ``-d name=value`` options make.

    As curl does with ``-G``, the pairs of ``-d``, ``--data``, ``--data-raw`` and ``--data-urlencode`` (repeated, or
    attached as ``-dname=value``, each with ``name=value`` pairs joined by ``&``) are appended to the query of the URL:
    ``-d`` sends them as written, ``--data-urlencode`` encodes the content. A data option without ``-G`` is a request
    body and a body option is not understood, which is an error and not a request with no query.
    """
    words: list[str] = []
    pairs: list[tuple[str, str]] = []
    flags = 0
    get = False
    position = 0
    while position < len(tokens):
        token = tokens[position]
        position += 1
        option, attached = token, None
        if token.startswith("--") and "=" in token:
            option, attached = token.split("=", 1)
        elif token.startswith("-") and not token.startswith("--") and len(token) > 2 and token[:2] in _CURL_DATA:
            option, attached = token[:2], token[2:]
        if option in {"-G", "--get"} or re.fullmatch(r"-[sSLfkvi]*G[sSLfkvi]*", token):  # -G, or in a cluster (`-sG`)
            get = True
        elif option in _CURL_DATA:
            if attached is None:
                if position >= len(tokens):
                    msg = f"`{option}` has no value"
                    raise ValueError(msg)
                attached, position = tokens[position], position + 1
            if attached.startswith("@"):
                msg = f"`{option} {attached}` reads a file, which a sample cannot show"
                raise ValueError(msg)
            flags += 1
            if (
                option == "--data-urlencode"
            ):  # `name=content`: the name as written, the content as the server decodes it
                name, sep, content = attached.partition("=")
                pairs.append((name, content) if sep else ("", name))
            else:
                pairs.extend(parse_qsl(attached, keep_blank_values=True))
        elif option in _CURL_BODY:
            msg = f"`{option}` sends a body, which the request of a sample does not have (only `-G -d name=value` does)"
            raise ValueError(msg)
        elif option in _CURL_VALUED and attached is None:
            position += 1
        elif not token.startswith("-"):
            words.append(token)
    if flags and not get:
        msg = "`-d` without `-G` is a POST body, not a query: add `-G` to the sample or teach the parser what it is"
        raise ValueError(msg)
    # a parser that drops a pair makes a request the API refuses for what the sample does not show (GH-3531)
    assert len(pairs) >= flags, f"{flags} data options of the command, {len(pairs)} parameters read: {pairs}"
    return words, pairs


def _request_of(where: str, line: str) -> Request | None:
    """Give the request of a ``http`` or ``curl`` command line of a page, or None for another line."""
    try:
        tokens = shlex.split(line, comments=True)
    except ValueError:
        return None
    if not tokens or tokens[0] not in {"http", "curl"}:
        return None
    if tokens[0] == "curl":
        rest, data = _curl_arguments(tokens[1:])
    else:
        rest, data = [token for token in tokens[1:] if not token.startswith("-")], []
    url = next((token for token in rest if "/api/" in token or token.endswith("/api")), None)
    if url is None:
        return None
    split = urlsplit(url if "://" in url else f"http://{url}")
    # the query string of the URL; httpie: `name==value` items; curl: `-G` with `-d name=value`
    query = [(name, value) for name, value in parse_qsl(split.query, keep_blank_values=True)]
    query += [(name, value) for name, sep, value in (item.partition("==") for item in rest) if sep]
    return Request(where, line, split.path, query + data)


def _requests() -> list[Request]:
    return [
        request_
        for sample in SHELL
        for line in _shell_lines(sample.code)
        if (request_ := _request_of(sample.where, line)) is not None
    ]


REQUESTS = _requests()


def _enum_of(schema: dict[str, Any], components: dict[str, Any]) -> set[str] | None:
    """Give the values a parameter schema lists, if it lists any (a list of them or a single one)."""
    if "$ref" in schema:
        schema = components[schema["$ref"].rsplit("/", 1)[1]]
    if "enum" in schema:
        return {str(value) for value in schema["enum"]}
    if schema.get("type") == "array" and "items" in schema:
        return _enum_of(schema["items"], components)
    found: set[str] = set()
    for member in schema.get("anyOf", []):
        values = _enum_of(member, components)
        if values:
            found |= values
    return found or None


@pytest.fixture(scope="module")
def openapi() -> dict[str, Any]:
    """Give the OpenAPI document of the app."""
    from wetterdienst.ui import restapi  # noqa: PLC0415

    return restapi.app.openapi()


@pytest.mark.parametrize("request_", REQUESTS, ids=[f"{r.where} {r.path}" for r in REQUESTS])
def test_rest_samples_are_requests_the_api_takes(request_: Request, openapi: dict[str, Any]) -> None:
    """A request a page shows is a route of the document, with query parameters it has."""
    prefix = "/api/v1"
    assert request_.path.startswith("/api/"), f"{request_.where}: {request_.line} is not under /api"
    route = request_.path if request_.path.startswith(prefix) else prefix + request_.path.removeprefix("/api")
    assert route in openapi["paths"], f"{request_.where}: {request_.path} is no route (`{request_.line}`)"
    operation = openapi["paths"][route]["get"]
    declared = {parameter["name"]: parameter for parameter in operation.get("parameters", [])}
    components = openapi.get("components", {}).get("schemas", {})
    wrong = []
    for name, value in request_.query:
        if name not in declared:
            wrong.append(f"{name} is no query parameter of {route} (it has {sorted(declared)})")
            continue
        allowed = _enum_of(declared[name].get("schema", {}), components)
        if allowed and any(part not in allowed for part in value.split(",")):
            wrong.append(f"{name}=={value} is none of {sorted(allowed)}")
    assert not wrong, f"{request_.where}: `{request_.line}`: " + "; ".join(wrong)


def test_the_pages_show_requests_of_every_kind() -> None:
    """The extraction finds the requests (a parser that finds none passes every test above)."""
    shown = {request_.path.removeprefix("/api/").removeprefix("v1/") for request_ in REQUESTS}
    assert {"stations", "values", "coverage", "interpolate", "summarize"} <= shown


_README_CURL = """\
curl -G "http://localhost:7890/api/v1/values" \\
  -d provider=dwd -d network=observation \\
  -d parameters=daily/climate_summary/precipitation_amount \\
  -d stations=05779 -d timestamp=2002-08-11/2002-08-13 \\
  -d shape=long -d humanize=true
"""


@pytest.mark.parametrize(
    ("code", "path", "query"),
    [
        pytest.param(
            _README_CURL,
            "/api/v1/values",
            [
                ("provider", "dwd"),
                ("network", "observation"),
                ("parameters", "daily/climate_summary/precipitation_amount"),
                ("stations", "05779"),
                ("timestamp", "2002-08-11/2002-08-13"),
                ("shape", "long"),
                ("humanize", "true"),
            ],
            id="curl -G -d repeated, continued lines",
        ),
        pytest.param(
            'curl --get http://localhost:7890/api/stations?provider=dwd --data "network=observation&all=true"',
            "/api/stations",
            [("provider", "dwd"), ("network", "observation"), ("all", "true")],
            id="curl --get, the query of the URL and several pairs in one --data",
        ),
        pytest.param(
            "curl -G localhost:7890/api/values -dprovider=dwd --data-raw 'name=Zinnwald%2FGeorgenfeld'",
            "/api/values",
            [("provider", "dwd"), ("name", "Zinnwald/Georgenfeld")],
            id="curl -G, attached -d and a percent-encoded --data-raw",
        ),
        pytest.param(
            "curl -sG http://localhost:7890/api/stations -d provider=dwd",
            "/api/stations",
            [("provider", "dwd")],
            id="curl -sG, the -G in a cluster of flags",
        ),
        pytest.param(
            "curl -G http://localhost:7890/api/values --data-urlencode 'parameters=daily/kl,monthly/kl' "
            "--data-urlencode 'name=Köln Bonn'",
            "/api/values",
            [("parameters", "daily/kl,monthly/kl"), ("name", "Köln Bonn")],
            id="curl -G --data-urlencode: the content as written, which curl encodes",
        ),
        pytest.param(
            "http localhost:7890/api/values provider==dwd network==observation Accept:application/json",
            "/api/values",
            [("provider", "dwd"), ("network", "observation")],
            id="httpie name==value",
        ),
        pytest.param(
            'curl --fail-with-body -o dresden.csv "http://localhost:7890/api/values?provider=dwd&format=csv"',
            "/api/values",
            [("provider", "dwd"), ("format", "csv")],
            id="curl with the query in the URL and an output file",
        ),
    ],
)
def test_the_parser_of_the_requests_reads_httpie_and_curl(code: str, path: str, query: list[tuple[str, str]]) -> None:
    """The extraction of a request reads what the command sends: a parser that drops a parameter passes every test."""
    (line,) = _shell_lines(code)
    request_ = _request_of("sample", line)
    assert request_ is not None
    assert (request_.path, request_.query) == (path, query)


@pytest.mark.parametrize(
    "line",
    [
        "curl http://localhost:7890/api/values -d provider=dwd",
        "curl -X POST http://localhost:7890/api/values -d provider=dwd",
        "curl -G http://localhost:7890/api/values -d @parameters.txt",
        "curl --json '{}' http://localhost:7890/api/values",
    ],
)
def test_the_parser_of_the_requests_refuses_a_body(line: str) -> None:
    """A curl command that sends a body is no query the parser reads: it says so and does not send no query."""
    with pytest.raises(ValueError, match=r"body|file|POST"):
        _request_of("sample", line)


def test_the_readme_request_is_read_with_all_its_parameters() -> None:
    """The ``curl -G ... -d name=value`` request of the README comes out with every ``-d`` it shows (GH-3531)."""
    sample = next(
        sample
        for sample in SHELL
        if sample.path == README
        and re.search(r"^curl -G ", sample.code, re.MULTILINE)
        and "-d provider=" in sample.code
    )
    request_ = next(request_ for request_ in REQUESTS if request_.where == sample.where)
    flags = len(re.findall(r"(?<!\S)-d\s", sample.code))
    assert flags >= 14
    assert len(request_.query) == flags
    assert {"provider", "network", "parameters", "stations", "timestamp"} <= {name for name, _ in request_.query}


# --- the parameters the samples request -----------------------------------------------------------------------------

#: what a parameter of a sample is made of, so that a placeholder (`<parameter>`, `$PARAMETERS`) is left alone
_PARAMETER_TEXT = re.compile(r"[a-z0-9_/,]+")


def _unknown_parameters(source: tuple[str, str] | type, parameters: object) -> str | None:
    """Give what the metadata of a provider says of the parameters of a sample, or None where it has them all.

    The source is the class a Python sample requests from, or the provider and network a command or a request names.
    """
    from wetterdienst import Wetterdienst  # noqa: PLC0415
    from wetterdienst.exceptions import ApiNotFoundError, InvalidParameterError  # noqa: PLC0415
    from wetterdienst.model.metadata import parse_parameters  # noqa: PLC0415

    if isinstance(source, type):
        metadata = source.metadata  # ty: ignore[unresolved-attribute]
    else:
        try:
            metadata = Wetterdienst.resolve(*source).metadata
        except ApiNotFoundError:  # a standalone network has no parameters of this kind
            return None
    texts = [parameters] if isinstance(parameters, str) else list(parameters)  # ty: ignore[invalid-argument-type]
    flat: list[str] = []
    for text in texts:
        parts = text.split(",")
        if not all(_PARAMETER_TEXT.fullmatch(part) for part in parts):  # a placeholder
            return None
        flat.extend(parts)
    try:
        parse_parameters(flat, metadata)
    except InvalidParameterError as error:
        return str(error)
    return None


def _option(tokens: list[str], name: str) -> str | None:
    """Give the value of ``--name=value`` or ``--name value`` of a command."""
    for position, token in enumerate(tokens):
        if token == name and position + 1 < len(tokens):
            return tokens[position + 1]
        if token.startswith(f"{name}="):
            return token.removeprefix(f"{name}=")
    return None


def _literal_parameters(node: ast.expr) -> list[str] | None:
    """Give the parameters a ``parameters=`` argument spells out, or None where it is no literal of strings."""
    try:
        literal = ast.literal_eval(node)
    except ValueError:  # a name, a call
        return None
    # a tuple of strings is one parameter, `("daily", "kl", "name")`; a list holds one or several
    items = [literal] if isinstance(literal, tuple) and all(isinstance(part, str) for part in literal) else literal
    if isinstance(items, str):
        return [items]
    if not isinstance(items, list):
        return None
    parameters = ["/".join(item) if isinstance(item, tuple) else item for item in items]
    return parameters if all(isinstance(item, str) for item in parameters) else None


_Requested = tuple[str, str, "tuple[str, str] | type", object]


def _python_parameters() -> list[_Requested]:
    """Give the literal ``parameters=`` of the requests the Python samples make, with the class they call."""
    found: list[_Requested] = []
    for sample in PYTHON:
        tree = ast.parse(sample.code)
        namespace = _imported(tree)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in namespace):
                continue
            request_class = namespace[node.func.id]
            if not (isinstance(request_class, type) and hasattr(request_class, "metadata")):
                continue
            # a call meant to fail says so in the comment before it, one that goes on past an unknown name asks to
            if any(keyword.arg == "on_unknown" for keyword in node.keywords) or re.match(
                r"\s*#\s*raises ", sample.code.splitlines()[node.lineno - 2]
            ):
                continue
            found.extend(
                (sample.where, f"{node.func.id}(parameters=...)", request_class, parameters)
                for keyword in node.keywords
                if keyword.arg == "parameters" and (parameters := _literal_parameters(keyword.value)) is not None
            )
    return found


def _requested_parameters() -> list[_Requested]:
    """Give (where, what the sample shows, where its provider is, its parameters) of the samples that name a literal."""
    found: list[_Requested] = []
    for where, line, arguments in CLI_SAMPLES:
        provider, network = _option(arguments, "--provider"), _option(arguments, "--network")
        parameters = _option(arguments, "--parameters")
        if provider and network and parameters:
            found.append((where, line, (provider, network), parameters))
    for request_ in REQUESTS:
        query = dict(request_.query)
        if {"provider", "network", "parameters"} <= set(query):
            found.append((request_.where, request_.line, (query["provider"], query["network"]), query["parameters"]))
    found.extend(_python_parameters())
    return found


REQUESTED = _requested_parameters()


@pytest.mark.parametrize(
    ("where", "shown", "source", "parameters"),
    REQUESTED,
    ids=[f"{where} {shown[:50]}" for where, shown, _, _ in REQUESTED],
)
def test_the_parameters_the_samples_request_are_the_providers(
    where: str, shown: str, source: tuple[str, str] | type, parameters: object
) -> None:
    """A parameter a page shows is one its provider declares: a rename leaves the old name in the sample.

    A name that was renamed is refused and the error says what it is called now, which a sample that is never run
    does not show to anyone (GH-2614). The Python samples name the class they request from, the commands and the
    requests the provider and network.
    """
    problem = _unknown_parameters(source, parameters)
    assert problem is None, f"{where}: `{shown}` names a parameter its provider does not declare: {problem}"


def test_the_pages_request_parameters_of_every_kind_of_sample() -> None:
    """The extraction finds the parameters (a parser that finds none passes the test above)."""
    kinds = {"python": False, "command": False, "request": False}
    for _, shown, source, _ in REQUESTED:
        kinds[
            "python" if isinstance(source, type) else "command" if shown.startswith("wetterdienst") else "request"
        ] = True
    assert all(kinds.values()), kinds


# --- JSON the REST page shows ---------------------------------------------------------------------------------------


def _json_blocks(path: Path) -> list[Sample]:
    return [sample for sample in _samples(path) if sample.kind == "json"]


def _loads(sample: Sample) -> Any:  # noqa: ANN401
    """Parse a JSON sample, an ellipsis ``{...}`` standing for an object that is left out."""
    return json.loads(re.sub(r"\{\.\.\.\}", "{}", sample.code))


def test_the_version_samples_have_the_keys_of_the_answer() -> None:
    """The ``/api/version`` samples of the REST page are shaped as the answer is."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from wetterdienst.ui import restapi  # noqa: PLC0415

    answer = TestClient(restapi.app).get("/api/version").json()
    samples = [
        _loads(sample)
        for page in ("restapi/server.md",)
        for sample in _json_blocks(DOCS / "usage" / page)
        if '"mcp_enabled"' in sample.code
    ]
    assert len(samples) == 1, "the REST pages no longer show the answer of /api/version"
    for sample in samples:
        assert set(sample) == set(answer)
        assert set(sample["limits"]) == set(answer["limits"])


def _members_of(sample: Any, schema: dict[str, Any], defs: dict[str, Any], where: str) -> list[str]:  # noqa: ANN401
    """Compare the keys of a JSON sample with a JSON schema: none the schema lacks, every required one present."""
    if "$ref" in schema:
        schema = defs[schema["$ref"].rsplit("/", 1)[1]]
    for member in schema.get("anyOf", []):
        if member.get("type") != "null":
            return _members_of(sample, member, defs, where)
    wrong: list[str] = []
    if isinstance(sample, dict) and "properties" in schema:
        properties = schema["properties"]
        wrong.extend(f"{where}.{key} is no member" for key in sample if key not in properties)
        wrong.extend(f"{where}.{key} is missing" for key in schema.get("required", []) if key not in sample)
        for key, value in sample.items():
            if key in properties:
                wrong += _members_of(value, properties[key], defs, f"{where}.{key}")
    elif isinstance(sample, list) and sample and "items" in schema:
        wrong += _members_of(sample[0], schema["items"], defs, f"{where}[0]")
    return wrong


def test_the_metadata_sample_has_the_members_of_the_block() -> None:
    """The ``metadata`` sample of the REST page has the members, nested ones too, that the block has, and no other."""
    from wetterdienst.ui.response_metadata import ResponseMetadata  # noqa: PLC0415

    sample = next(
        _loads(sample)
        for sample in _json_blocks(DOCS / "usage" / "restapi" / "answers.md")
        if '"schema_version"' in sample.code and '"provider"' in sample.code
    )
    schema = ResponseMetadata.model_json_schema()
    wrong = _members_of(sample["metadata"], schema, schema["$defs"], "metadata")
    assert not wrong, "\n".join(wrong)


def _problem_samples() -> list[Any]:
    return [
        _loads(sample)
        for page in ("restapi/errors.md", "restapi/limits.md", "restapi/charts.md", "restapi/choose-the-rows.md")
        for sample in _json_blocks(DOCS / "usage" / page)
        if '"urn:wetterdienst:problem:' in sample.code
    ]


def test_the_problem_samples_are_problems_of_the_kinds_the_api_has() -> None:
    """Each problem the REST page shows has a kind of the table and the status that kind is answered with."""
    from wetterdienst.ui.problems import PROBLEMS, ProblemKind  # noqa: PLC0415

    samples = _problem_samples()
    assert samples, "the REST page no longer shows a problem"
    for sample in samples:
        kind = ProblemKind(sample["type"].removeprefix("urn:wetterdienst:problem:"))
        assert sample["status"] == PROBLEMS[kind].status
        assert sample["instance"] == f"urn:wetterdienst:request:{sample['request_id']}"
        assert {"type", "title", "status", "detail", "instance", "request_id"} <= set(sample)


def test_the_mcp_samples_name_the_path_the_app_serves() -> None:
    """The MCP client configuration of the REST page points at the path ``/api/version`` reports."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from wetterdienst.ui import restapi  # noqa: PLC0415

    path = TestClient(restapi.app).get("/api/version").json()["mcp_path"]
    if path is None:
        pytest.skip("the [mcp] extra is not installed")
    configuration = next(
        _loads(sample) for sample in _json_blocks(DOCS / "usage" / "mcp.md") if '"mcpServers"' in sample.code
    )
    assert configuration["mcpServers"]["wetterdienst"]["url"].endswith(path)


# --- the messages the pages quote ----------------------------------------------------------------------------------

#: sentences a page quotes of what the library writes: found as written in its source
QUOTED_LITERALS: dict[str, tuple[str, ...]] = {
    "docs/usage/scheduling.md": ("No data available for given constraints", "No internet connection: could not reach"),
    "docs/usage/restapi/requests.md": ("Cannot be combined with", "give exactly one of", "was renamed to"),
    "docs/usage/restapi/errors.md": ("HTTP error",),
}


def _invalid_enumeration() -> str:
    from wetterdienst.metadata.period import Period  # noqa: PLC0415
    from wetterdienst.util.enumeration import parse_enumeration_from_template  # noqa: PLC0415

    with pytest.raises(ValueError, match="could not be parsed") as caught:
        parse_enumeration_from_template("foo", Period)
    return str(caught.value)


def _invalid_parameter() -> str:
    from wetterdienst.exceptions import InvalidParameterError  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    with pytest.raises(InvalidParameterError) as caught:
        DwdObservationRequest(parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"])
    return str(caught.value)


#: sentences a page quotes of an error, with how to make the library raise it: the message starts as quoted
QUOTED_ERRORS = {
    "docs/usage/python-api.md": (
        (_invalid_parameter, "daily/klx not found in DwdObservationMetadata: 'klx'. Did you mean 'kl'?"),
    ),
    "docs/usage/python-api/exceptions.md": (
        (_invalid_parameter, "daily/klx not found in DwdObservationMetadata: 'klx'. Did you mean 'kl'?"),
    ),
    "docs/usage/python-api/request.md": (
        (_invalid_enumeration, "foo could not be parsed from Period. Valid values: historical, recent, now, future"),
    ),
}


def test_the_sentences_the_pages_quote_are_the_ones_the_library_writes() -> None:
    """A message a page quotes is the one the library raises, so a message that is reworded shows here."""
    source = "\n".join(path.read_text(encoding="utf8") for path in (ROOT / "src" / "wetterdienst").rglob("*.py"))
    wrong = []
    for page, fragments in QUOTED_LITERALS.items():
        text = (ROOT / page).read_text(encoding="utf8")
        for fragment in fragments:
            if fragment not in text:
                wrong.append(f"{page} no longer quotes {fragment!r}")
            if fragment not in source:
                wrong.append(f"{page} quotes {fragment!r}, which the library does not write")
    for page, errors in QUOTED_ERRORS.items():
        # a quoted line is wrapped in the page, in a sample with a comment mark on each line
        text = " ".join(re.sub(r"(?m)^\s*#", "", (ROOT / page).read_text(encoding="utf8")).split())
        for raise_it, quoted in errors:
            if quoted not in text:
                wrong.append(f"{page} no longer quotes {quoted!r}")
            if not raise_it().startswith(quoted):
                wrong.append(f"{page} quotes {quoted!r}, which is not how the library starts the message")
    assert not wrong, "\n".join(wrong)


# --- samples of a window that moves ---------------------------------------------------------------------------------

#: the commands of the feeds that keep their last hours or days only, which DWD does not archive: a date written in
#: such a sample leaves the window and the sample fails (GH-4256)
_ROLLING_COMMANDS = {"storm-cells", "alerts", "radar"}
#: the option of a network of those feeds (a command line, an httpie or a curl request) and the route of the others
_ROLLING_NETWORK = re.compile(r"(?:--network[= ]|\bnetwork==?)(?:mosmix|dmo|poi|road|swsmos|pollen|uvi)\b")
_ROLLING_ROUTE = re.compile(r"/api/(?:v1/)?(?:storm-cells|alerts|radar)\b")
#: the Python classes of those feeds
_ROLLING_PYTHON = re.compile(
    r"DwdRadar|DwdStormCells|DwdWeatherAlert|DwdMosmix|DwdDmo|DwdPoi|DwdRoad|DwdSwsmos|DwdPollen|DwdUvi"
)
#: a date or a timestamp of a sample, with the parts it is written with
_DATE = re.compile(r"\b20\d\d-\d\d-\d\d(?P<time>[T ]\d\d:\d\d(?P<seconds>:\d\d)?(?P<zone>Z)?)?")
#: the value of an option or parameter that names a window, which may be a month or a year as well as a day
_WINDOW_OPTION = re.compile(r"(?:--(?:timestamp|start|end)[= ]|\b(?:timestamp|start|end)==?)(?P<value>\S+)")
_PERIOD = re.compile(r"\b(?P<year>20\d\d)(?:-(?P<month>\d\d))?(?:-(?P<day>\d\d))?\b")
#: a date of Python code: a string with a day or a month, a year after `start=` or `end=`, a `date(` or `datetime(`
_PYTHON_DATE = re.compile(
    r"""\b20\d\d-\d\d(?:-\d\d)?|\b(?:start|end)\s*=\s*["']20\d\d|\b(?:date|datetime)\(\s*20\d\d"""
)
#: how far back a window may reach into the last days in a sample that is of no moving feed: the `recent` period of
#: the observations is about 500 days, and a window of that depth is one that the sample cannot keep valid
_RECENT_WINDOW = dt.timedelta(days=550)


def _tokens(line: str) -> list[str]:
    """Give the words of a command line, without its comments."""
    try:
        return shlex.split(line, comments=True)
    except ValueError:
        return line.split()


def _is_rolling(line: str) -> bool:
    """Tell a command or request of a feed that moves by its command, network or route, not by a word anywhere."""
    if any(arguments[0] in _ROLLING_COMMANDS for _, arguments in _commands(line)):
        return True
    words = " ".join(_tokens(line))
    return _ROLLING_NETWORK.search(words) is not None or _ROLLING_ROUTE.search(words) is not None


def _shifted(texts: list[str], now: dt.datetime | None = None) -> list[str]:
    """Move every date of the samples by the same whole days, so that the newest is at least an hour before now.

    A page shows a date that was recent when it was written; the runner asks for one that is. One offset keeps what
    the dates say of each other: which is first, how far apart they are, the lead of a forecast over its run and the
    hour of the run cycle. A date without a time counts from midnight.
    """
    now = now or dt.datetime.now(dt.UTC)
    instants = [
        dt.datetime.fromisoformat(match[0][:10] + "T" + (match["time"][1:6] if match["time"] else "00:00")).replace(
            tzinfo=dt.UTC
        )
        for text in texts
        for match in _DATE.finditer(text)
    ]
    if not instants:
        return texts
    shift = dt.timedelta(days=(now - dt.timedelta(hours=1) - max(instants)) // dt.timedelta(days=1))

    def replace(match: re.Match[str]) -> str:
        moved = dt.date.fromisoformat(match[0][:10]) + shift
        return moved.isoformat() + (match["time"] or "")

    return [_DATE.sub(replace, text) for text in texts]


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["--timestamp=2026-11-17T20:25"], ["--timestamp=2026-11-19T20:25"]),
        (["--timestamp=2026-11-20T10:00"], ["--timestamp=2026-11-20T10:00"]),  # recent: kept
        # start stays before end, and a day and an hour count as they were written
        (["2026-11-17T23:30", "2026-11-18T00:30"], ["2026-11-19T23:30", "2026-11-20T00:30"]),
        # the forecast of a run keeps its lead
        (["2026-11-17T21:40:00Z", "2026-11-17T21:10:00Z"], ["2026-11-19T21:40:00Z", "2026-11-19T21:10:00Z"]),
        (["--timestamp 2026-11-17 20:25"], ["--timestamp 2026-11-19 20:25"]),
        (["--date=2026-11-17"], ["--date=2026-11-20"]),
        (["--start-year=2020"], ["--start-year=2020"]),
    ],
)
def test_the_dates_of_a_moving_window_move_by_whole_days_in_the_shape_they_are_written(
    texts: list[str],
    expected: list[str],
) -> None:
    """The dates of a sample move together, by days, and are written as the sample writes them."""
    assert _shifted(texts, dt.datetime(2026, 11, 20, 12, 29, 41, tzinfo=dt.UTC)) == expected


def test_a_date_that_is_ahead_of_now_is_moved_back() -> None:
    """The newest date is an hour before now at the latest, also just after midnight."""
    now = dt.datetime(2026, 11, 20, 0, 30, tzinfo=dt.UTC)
    assert _shifted(["2026-11-20T00:00"], now) == ["2026-11-19T00:00"]


def test_a_sample_of_a_moving_feed_is_found_by_its_command_or_route() -> None:
    """The moving feeds are found by command, network and route (one that finds none would pass the tests below)."""
    assert _is_rolling("wetterdienst storm-cells --timestamp=2026-11-17T20:25")
    assert _is_rolling("http localhost:7890/api/radar/frame time==2026-11-19T21:10:00Z")
    assert _is_rolling("http localhost:7890/api/v1/alerts")
    assert _is_rolling("wetterdienst values --provider dwd --network mosmix --parameters hourly/large")
    assert _is_rolling("curl 'http://localhost:7890/api/values?provider=dwd&network=pollen&parameters=daily/pollen'")
    assert not _is_rolling("wetterdienst values --provider dwd --network observation --timestamp 2024-01")
    # a word of a file name or of a comment is not a feed
    assert not _is_rolling("wetterdienst values --provider dwd --network observation --target file://road.csv")
    assert not _is_rolling("wetterdienst values --provider dwd --network observation  # not the radar")


def _windows(line: str) -> list[dt.date]:
    """Give the last day of every window a command or request names with a timestamp, start or end (not a comment)."""
    days = []
    for option in _WINDOW_OPTION.finditer(" ".join(_tokens(line))):
        for period in _PERIOD.finditer(option["value"]):
            year, month = int(period["year"]), int(period["month"] or 12)
            if period["day"]:
                days.append(dt.date(year, month, int(period["day"])))
            else:
                days.append(dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1))
    return days


def test_the_windows_of_a_sample_are_read_to_their_last_day() -> None:
    """A year, a month and a day are windows with their last day, from an option, a parameter or a URL."""
    assert _windows("wetterdienst values --timestamp=2025") == [dt.date(2025, 12, 31)]
    assert _windows("wetterdienst values --timestamp 2024-02") == [dt.date(2024, 2, 29)]
    assert _windows("http localhost:7890/api/values timestamp==2020-08-01/2020-08-05") == [
        dt.date(2020, 8, 1),
        dt.date(2020, 8, 5),
    ]
    assert _windows("wetterdienst values --start-year 2020 --target=a.csv  # --end 2026") == []


def _dated_cli_and_rest_lines() -> list[tuple[str, str]]:
    return [(where, line) for where, line, _ in CLI_SAMPLES] + [
        (request_.where, request_.line) for request_ in REQUESTS
    ]


def test_a_date_of_a_recent_window_is_only_shown_where_the_runner_moves_it() -> None:
    """A command or request that names a window of the last 550 days is one of a moving feed, whose dates move.

    The window of any other sample is one of an archive, which stays there. A window in the last days of a feed that
    DWD keeps for two days, or in the `recent` observations of the last 500 days, makes the sample fail when it leaves
    that, as `storm-cells --timestamp` did (GH-4256): the page shows a date a reader can take, and the runner asks for
    a recent one through `_shifted`. A day, a month or a year counts, with the last day it holds.
    """
    first = dt.datetime.now(dt.UTC).date() - _RECENT_WINDOW
    wrong = []
    for where, line in _dated_cli_and_rest_lines():
        if _is_rolling(line):
            continue
        dates = [dt.date.fromisoformat(match[0][:10]) for match in _DATE.finditer(" ".join(_tokens(line)))]
        newest = max([*_windows(line), *dates], default=None)
        if newest is not None and newest >= first:
            wrong.append(f"{where}: `{line}` shows {newest}")
    assert not wrong, (
        f"a date after {first} in a sample expires; use an older one, or let the runner move it by naming the feed "
        "(`_ROLLING_COMMANDS`, `_ROLLING_NETWORK`, `_ROLLING_ROUTE`):\n" + "\n".join(wrong)
    )


def test_a_python_sample_of_a_moving_feed_shows_no_date() -> None:
    """A Python sample of a feed that keeps its last hours asks for a time relative to now, or for the newest."""
    wrong = []
    for sample in PYTHON:
        if not _ROLLING_PYTHON.search(sample.code):
            continue
        for statement in ast.parse(sample.code).body:
            source = ast.get_source_segment(sample.code, statement) or ""
            # RADOLAN_CDC is DWD's archive of the radar since 2006, which keeps every date
            if "RADOLAN_CDC" in source:
                continue
            for number, line in enumerate(source.splitlines(), statement.lineno):
                if _PYTHON_DATE.search(line.partition("#")[0]):
                    wrong.append(f"{sample.where}+{number - 1}: {line.strip()}")
    assert not wrong, "\n".join(wrong)


# --- recording the outputs of the cells (offline) ------------------------------------------------------------------


def _record(tmp_path: Path, page: str) -> tuple[list[CellOutput], BaseException | None]:
    """Record a page of cells that call no provider."""
    path = tmp_path / "page.md"
    path.write_text(page, encoding="utf8")
    outputs: list[CellOutput] = []
    try:
        _run_page(path, outputs=outputs, key="docs/page.md")
    except AssertionError as error:
        return outputs, error
    return outputs, None


def test_the_recording_holds_what_a_cell_prints_and_the_value_of_its_last_expression(tmp_path: Path) -> None:
    """What a notebook shows: the text printed, then the value of the last expression where it is not None."""
    outputs, error = _record(
        tmp_path,
        "# Page\n\n```{code-cell}\nprint('one')\nx = 2\n```\n\n"
        "```{code-cell} ipython3\n---\nmystnb:\n  number_source_lines: true\n---\n"
        "print('two')\nx + 40\n```\n\n```python\nprint('not a cell')\n```\n\n```{code-cell}\ny = None\ny\n```\n",
    )

    assert error is None
    assert [(item.index, item.output, item.error) for item in outputs] == [
        (0, "one", None),
        (1, "two\n42", None),
        (2, "", None),
    ]
    assert [item.page for item in outputs] == ["page.md"] * 3


def test_the_recording_holds_the_charts_a_cell_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An SVG file a cell writes is in the recording, of that cell alone, which is where the page shows it."""
    monkeypatch.chdir(tmp_path)
    write = "from pathlib import Path\nPath('chart.svg').write_text('<svg/>')\nNone"
    outputs, error = _record(tmp_path, f"```{{code-cell}}\n{write}\n```\n\n```{{code-cell}}\nprint(1)\n```\n")

    assert error is None
    assert [item.images for item in outputs] == [(("chart.svg", "<svg/>"),), ()]
    cells = outputs_document(outputs)["pages"]["page.md"]
    assert cells[0]["images"] == [{"name": "chart.svg", "svg": "<svg/>"}]
    assert "images" not in cells[1]


def test_the_recording_counts_every_cell_of_the_page_whatever_its_language(tmp_path: Path) -> None:
    """The place of a cell is the n-th ``{code-cell}`` of the page, which is how the build of the pages finds it."""
    outputs, _ = _record(tmp_path, "```{code-cell} bash\necho hi\n```\n\n```{code-cell}\nprint(1)\n```\n")

    assert [(item.index, item.output) for item in outputs] == [(1, "1")]


def test_a_cell_that_fails_is_recorded_with_its_error_and_fails_the_run(tmp_path: Path) -> None:
    """The failed cell is in the record with its error, the cells after it are too, and the run fails."""
    outputs, error = _record(
        tmp_path, "```{code-cell}\nprint('before')\n1 / 0\n```\n\n```{code-cell}\nprint('after')\n```\n"
    )

    assert error is not None
    assert "ZeroDivisionError: division by zero" in str(error)
    assert [(item.output, item.error) for item in outputs] == [
        ("before", "ZeroDivisionError: division by zero"),
        ("after", None),
    ]


def test_a_cell_that_is_meant_to_fail_is_no_failure(tmp_path: Path) -> None:
    """A ``# raises Name`` comment before a statement says it is meant to, as in the run of the pages."""
    outputs, error = _record(tmp_path, "```{code-cell}\n# raises ZeroDivisionError\n1 / 0\nprint('on')\n```\n")

    assert error is None
    assert [(item.output, item.error) for item in outputs] == [("on", None)]


def test_a_cell_that_does_not_end_is_cut_and_the_cells_after_it_are_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider that hangs costs its cell the output, not the recording (no ``except Exception`` takes it)."""
    if not hasattr(signal, "SIGALRM"):
        pytest.skip("no SIGALRM")
    monkeypatch.setattr(sys.modules[__name__], "_CELL_SECONDS", 0.2)
    path = tmp_path / "page.md"
    path.write_text(
        "```{code-cell}\nimport time\nprint('start')\ntry:\n    time.sleep(30)\nexcept Exception:\n    pass\n```\n\n"
        "```{code-cell}\nprint('after')\n```\n",
        encoding="utf8",
    )
    outputs: list[CellOutput] = []
    seen: list[int] = []

    with pytest.raises(AssertionError, match="did not end"):
        _run_page(path, outputs=outputs, key="docs/page.md", recorded=lambda: seen.append(len(outputs)))

    assert [(item.output, item.error is None) for item in outputs] == [("start", False), ("after", True)]
    # written after each cell, not at the end
    assert seen == [1, 2]


def test_the_recording_cuts_a_cell_that_waits_for_its_threads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A pool that is left waits for its threads, as the download of several files does: the cut comes again."""
    if not hasattr(signal, "SIGALRM"):
        pytest.skip("no SIGALRM")
    monkeypatch.setattr(sys.modules[__name__], "_CELL_SECONDS", 0.2)
    monkeypatch.setattr(sys.modules[__name__], "_AGAIN_SECONDS", 0.2)
    path = tmp_path / "page.md"
    path.write_text(
        "```{code-cell}\nimport time\nfrom concurrent.futures import ThreadPoolExecutor\n"
        "with ThreadPoolExecutor(1) as pool:\n    list(pool.map(time.sleep, [3]))\n```\n",
        encoding="utf8",
    )
    outputs: list[CellOutput] = []
    started = dt.datetime.now(tz=dt.UTC)

    with pytest.raises(AssertionError, match="did not end"):
        _run_page(path, outputs=outputs, key="docs/page.md")

    assert dt.datetime.now(tz=dt.UTC) - started < dt.timedelta(seconds=2)


def test_the_recording_gives_the_timer_back_as_it_found_it() -> None:
    """The limit of a cell borrows the process's one timer, which guards the test around it against hanging."""
    if not hasattr(signal, "SIGALRM"):
        pytest.skip("no SIGALRM")
    found = signal.getitimer(signal.ITIMER_REAL)[0]
    assert found > 0

    with _time_limit(1):
        pass

    assert signal.getitimer(signal.ITIMER_REAL)[0] > found - 1


def test_the_recording_is_not_rerun_and_runs_the_pages_that_have_cells() -> None:
    """A rerun would start the document again; a page without a cell has nothing to record."""
    marks = {mark.name: mark.kwargs for mark in test_record_the_outputs_of_the_code_cells.pytestmark}
    assert marks["flaky"] == {"reruns": 0}
    pages = _pages_with_cells()
    assert pages
    assert all(any(sample.cell for sample in _samples(path)) for path in pages)
    assert len(pages) < len(_pages_with_python())
    # a service that hangs does not stand before the settings and the units, which ask it little or not at all
    names = [path.relative_to(DOCS).as_posix() for path in pages]
    assert max(names.index("usage/settings.md"), names.index("usage/units.md")) < names.index(
        "usage/python-examples.md"
    )


def test_the_recording_prints_frames_that_the_web_font_can_line_up(tmp_path: Path) -> None:
    """ASCII lines, `us` for the microseconds, and a row on one line however many columns there are (``_PRINTED``)."""
    path = tmp_path / "page.md"
    path.write_text(
        "```{code-cell}\nimport datetime as dt\nimport polars as pl\n"
        'at = dt.datetime(1912, 1, 1, tzinfo=dt.UTC)\ndf = pl.DataFrame({f"timestamp_{i}": [at] for i in range(20)})\n'
        "print(df)\ndf\n```\n",
        encoding="utf8",
    )
    outputs: list[CellOutput] = []

    _run_page(path, outputs=outputs, key="docs/page.md")

    lines = outputs[0].output.splitlines()
    assert outputs[0].output.isascii()
    assert "datetime[us, UTC]" in outputs[0].output
    # the shape, the two borders, the names, the types and their dashes, the rule under them and the one row, twice
    assert len(lines) == 2 * 8
    assert lines[2].count("timestamp_") == 20


def test_the_recording_takes_the_machine_out_of_the_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The cache folder and the folders of the run are not shown to the readers of the page."""
    cache = tmp_path / "wd-cache"
    monkeypatch.setenv("WD_CACHE_DIR", str(cache))

    text, error = _without_the_machine(f'{{"cache_dir": "{cache}"}} in {Path.home()}/x and {ROOT}/docs')

    assert error is None
    assert text == '{"cache_dir": "~/.cache/wetterdienst"} in ~/x and <repository>/docs'


@pytest.mark.parametrize(
    "text",
    ["/home/somebody/file", "/Users/somebody/file", "/var/folders/ab/T/x", "/opt/hostedtoolcache/Python"],
)
def test_an_output_that_still_names_a_machine_is_not_shown(text: str) -> None:
    """What `_without_the_machine` cannot rewrite costs the cell its output."""
    shown, error = _without_the_machine(f"at {text}")

    assert shown == ""
    assert error is not None


def test_the_report_of_a_recording_counts_its_cells_by_page_and_place(tmp_path: Path) -> None:
    """A full recording of the pages' own cells counts each one; an empty one warns and names them."""
    from tests.docs_outputs_report import _expected, report  # noqa: PLC0415

    expected = _expected()
    outputs = [CellOutput(page, index, line, code_hash, "x") for page, index, line, code_hash in expected]
    outputs[0] = CellOutput(*expected[0], "", "NoInternetError: down")
    target = tmp_path / "outputs.json"
    _write_outputs(target, outputs)

    summary, warning = report(target)

    assert (
        f"{len(expected) - 1} of {len(expected)} cells have an output, 1 have none. Cells that print nothing: 0."
        in summary
    )
    assert "NoInternetError: down" in summary
    assert warning is None
    summary, warning = report(tmp_path / "none.json")
    assert f"0 of {len(expected)} cells" in summary
    assert warning is not None


def test_the_document_of_a_recording_is_replaced_whole(tmp_path: Path) -> None:
    """A run that is stopped while it writes leaves the file of the write before."""
    target = tmp_path / "folder" / "outputs.json"
    _write_outputs(target, [CellOutput("a.md", 0, 1, "h", "x")])
    _write_outputs(target, [CellOutput("a.md", 0, 1, "h", "y")])

    assert json.loads(target.read_text(encoding="utf8"))["pages"]["a.md"][0]["output"] == "y"
    assert [path.name for path in target.parent.iterdir()] == ["outputs.json"]


def test_the_hash_of_a_cell_ignores_the_space_at_the_ends_of_its_lines_and_around_it() -> None:
    """The build of the pages hashes the same text (``app/tests/unit/docs-convert.test.ts`` holds the value)."""
    assert cell_hash("a = 1  \nb = 2\n\n") == cell_hash("\na = 1\nb = 2")
    assert cell_hash("a = 1\nb = 2") != cell_hash("a = 1\nb = 3")
    # the build of the pages hashes the same text: this value is held by tests/unit/docs-outputs.test.ts
    assert cell_hash("print(1)\n") == "d287bb7f9d15abdc"


def test_the_outputs_are_one_document_keyed_by_page() -> None:
    """The document the build of the pages reads."""
    document = outputs_document(
        [
            CellOutput("a.md", 0, 3, "h0", "x"),
            CellOutput("a.md", 2, 9, "h2", "", "E: boom"),
            CellOutput("b.md", 0, 1, "h", "y"),
        ]
    )

    assert document == {
        "version": 1,
        "pages": {
            "a.md": [
                {"index": 0, "line": 3, "hash": "h0", "output": "x", "error": None},
                {"index": 2, "line": 9, "hash": "h2", "output": "", "error": "E: boom"},
            ],
            "b.md": [{"index": 0, "line": 1, "hash": "h", "output": "y", "error": None}],
        },
    }


# --- running the samples (remote) -----------------------------------------------------------------------------------

#: blocks that are not run, by page and a piece of their code, with the reason
NOT_RUN: dict[tuple[str, str], str] = {
    ("docs/usage/export.md", "influxdb://"): "writes to an InfluxDB that is not there",
    ("docs/usage/python-examples.md", "wradlib"): "needs wradlib, which the project does not install",
    (
        "docs/usage/large-requests.md",
        "# needs a server on localhost:7890",
    ): "asks a server on localhost:7890: `test_docs_large_requests.py` runs them against the app",
    (
        "docs/usage/large-requests.md",
        "# needs the dresden.csv",
    ): "reads the file of the curl command above it: `test_docs_large_requests.py` makes that request",
}


def _page_namespace_key(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _statements(sample: Sample) -> Iterator[tuple[ast.stmt, str | None]]:
    """Give the statements of a block with the exception a preceding ``# raises Name`` comment expects."""
    tree = ast.parse(sample.code)
    lines = sample.code.splitlines()
    for statement in tree.body:
        expected = None
        if statement.lineno >= 2:
            match = re.match(r"\s*#\s*raises (\w+)", lines[statement.lineno - 2])
            expected = match[1] if match else None
        yield statement, expected


@dataclass(frozen=True)
class CellOutput:
    """What one ``{code-cell}`` printed when the page ran: where it is on the page, a hash of its code, and the text."""

    page: str
    index: int
    line: int
    code_hash: str
    output: str
    error: str | None = None
    #: the SVG files the cell wrote into the working directory, as (name, text)
    images: tuple[tuple[str, str], ...] = ()


def cell_hash(code: str) -> str:
    """Hash the code of a cell as the build of the pages does (``app/modules/docs/convert.ts``): trimmed, sha256."""
    normal = "\n".join(line.rstrip() for line in code.strip("\n").split("\n"))
    return hashlib.sha256(normal.encode("utf8")).hexdigest()[:16]


#: how long a cell may run while it is recorded, in seconds; the slowest cell of a recording with a cold cache takes a
#: few seconds, so this is for a provider that does not answer
_CELL_SECONDS = 90.0
#: how often the cut comes again where the cell has not ended: a pool of threads that is left waits for its downloads
#: before it hands the exception on, and a second one ends that wait
_AGAIN_SECONDS = 5.0


class _CellTimeoutError(BaseException):
    """A cell has not ended: no ``Exception``, so that neither the cell nor a library it calls takes it for its own."""


@contextlib.contextmanager
def _time_limit(seconds: float | None) -> Generator[None]:
    """Raise `_CellTimeoutError` inside after `seconds`; no limit without them, or where there is no ``SIGALRM``."""
    if seconds is None or not hasattr(signal, "SIGALRM"):
        yield
        return

    def interrupt(_signum: int, _frame: object) -> None:
        msg = f"the cell did not end within {seconds:g} seconds"
        raise _CellTimeoutError(msg)

    previous = signal.signal(signal.SIGALRM, interrupt)
    # the process has one such timer, which the suite's hang guard (`_fail_if_hung`) may be using
    earlier = signal.setitimer(signal.ITIMER_REAL, seconds, _AGAIN_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        signal.setitimer(signal.ITIMER_REAL, *earlier)


#: a folder of a person or of a runner, which no output is to show
_MACHINE_PATH = re.compile(r"(?<![\w.~>-])/(?:home|Users|root|tmp|private|var/folders|opt/hostedtoolcache)/")


def _without_the_machine(text: str) -> tuple[str, str | None]:
    """Give an output without the folders and the name of the machine, or no output and why.

    The settings show the cache folder, which is one of the test run here: it is written as the default of a reader's
    Linux. What still looks like a folder of a machine after that is not shown at all.
    """
    cache = os.environ.get("WD_CACHE_DIR")
    replacements = {
        cache: "~/.cache/wetterdienst",
        str(Path.cwd()): ".",
        str(ROOT): "<repository>",
        sys.prefix: "<python>",
        tempfile.gettempdir(): "<tmp>",
        str(Path.home()): "~",
    }
    for folder, shown in list(replacements.items()):
        if folder:
            replacements[os.path.realpath(folder)] = shown
    # the longest first: the cache of a run is inside the temporary folder
    for folder in sorted((folder for folder in replacements if folder and len(folder) > 1), key=len, reverse=True):
        text = text.replace(folder, replacements[folder])
    host = socket.gethostname()
    if _MACHINE_PATH.search(text) or (len(host) > 5 and host != "localhost" and host in text):
        return "", "the output names a folder or the name of the machine it was recorded on"
    return text, None


#: how a cell prints a frame. The web font of the code has no box-drawing characters, and a browser takes them from
#: another font of another width, which leaves the lines of a table beside its columns: hence the ASCII table. The width
#: is one no table reaches, so that no cell wraps onto a second line, and a long text is cut instead.
_PRINTED = {"tbl_formatting": "ASCII_FULL_CONDENSED", "tbl_cols": -1, "tbl_width_chars": 10_000, "fmt_str_lengths": 40}


def _run_statements(
    sample: Sample, namespace: dict[str, Any], stdout: io.StringIO, failures: list[str]
) -> tuple[str | None, str | None]:
    """Run the statements of a block: what a notebook shows as its value, and the error of one that failed."""
    import polars as pl  # noqa: PLC0415

    shown: str | None = None
    failed: str | None = None
    statements = list(_statements(sample))
    last = statements[-1][0] if statements else None
    for statement, expected in statements:
        module = ast.Module([statement], [])
        if isinstance(statement, ast.Expr):  # keep the value of an expression, as a notebook cell does
            assign = ast.Assign([ast.Name("_", ast.Store())], statement.value)
            module = ast.Module([ast.copy_location(assign, statement)], [])
        ast.fix_missing_locations(module)
        try:
            with pl.Config(**_PRINTED), contextlib.redirect_stdout(stdout):
                exec(compile(module, sample.where, "exec"), namespace)  # noqa: S102
        except Exception as error:  # noqa: BLE001
            if expected is not None and type(error).__name__ == expected:
                continue
            failed = f"{type(error).__name__}: {str(error)[:200]}"
            failures.append(f"{sample.where}:{statement.lineno}: {failed}")
            continue
        if expected is not None:
            failures.append(f"{sample.where}:{statement.lineno}: did not raise {expected}")
        _compare_printed_table(sample, statement, namespace, failures)
        # a notebook shows the value of the last statement of a cell, where it is an expression and not None
        if isinstance(statement, ast.Expr) and statement is last:
            with pl.Config(**_PRINTED):
                shown = None if namespace["_"] is None else repr(namespace["_"])
    return shown, failed


def _run_page(
    path: Path,
    *,
    outputs: list[CellOutput] | None = None,
    key: str | None = None,
    recorded: Callable[[], None] | None = None,
) -> None:
    """Run the Python blocks of a page in order in one namespace; with ``outputs``, record what each cell printed.

    A cell that is recorded has ``_CELL_SECONDS`` to end; ``recorded`` is called after each one.
    """
    key = key or _page_namespace_key(path)
    namespace: dict[str, Any] = {"__name__": "__docs__"}
    failures = []
    page = path.relative_to(DOCS).as_posix() if path.is_relative_to(DOCS) else path.name
    cells = 0
    for sample in _samples(path):
        # the place of a cell on its page counts every ``{code-cell}``, of any language, as the build of the pages does
        index = cells
        cells += sample.cell
        if sample.kind != "python":
            continue
        reason = next((why for (page_, piece), why in NOT_RUN.items() if page_ == key and piece in sample.code), None)
        if reason:
            continue
        stdout = io.StringIO()
        shown: str | None = None
        failed: str | None = None
        before = _charts() if outputs is not None else {}
        try:
            with _time_limit(_CELL_SECONDS if outputs is not None else None):
                shown, failed = _run_statements(sample, namespace, stdout, failures)
        except _CellTimeoutError as error:
            failed = f"TimeoutError: {error}"
            failures.append(f"{sample.where}: {failed}")
        if outputs is not None and sample.cell:
            text = stdout.getvalue()
            if shown is not None:
                text += ("" if not text or text.endswith("\n") else "\n") + shown
            # polars writes `datetime[μs]` with a letter the web font has not, nor the micro sign; `us` is as long
            text, named = _without_the_machine(text.rstrip("\n").replace("[\u03bcs", "[us"))
            if named:
                failures.append(f"{sample.where}: {named}")
            if failed:
                failed = _without_the_machine(failed)[0] or "the error names the machine"
            images = tuple(
                (name, Path(name).read_text(encoding="utf8"))
                for name, changed in sorted(_charts().items())
                if before.get(name) != changed
            )
            outputs.append(CellOutput(page, index, sample.line, cell_hash(sample.code), text, failed or named, images))
            if recorded:
                recorded()
    assert not failures, "\n".join(failures)


def _charts() -> dict[str, tuple[int, int]]:
    """Give the SVG files of the working directory, each with what changes when it is written."""
    return {path.name: (path.stat().st_mtime_ns, path.stat().st_size) for path in Path.cwd().glob("*.svg")}


def outputs_document(outputs: list[CellOutput]) -> dict[str, Any]:
    """Give the recorded outputs as the document the build of the pages reads, keyed by page."""
    pages: dict[str, list[dict[str, Any]]] = {}
    for item in outputs:
        pages.setdefault(item.page, []).append(
            {
                "index": item.index,
                "line": item.line,
                "hash": item.code_hash,
                "output": item.output,
                "error": item.error,
                **({"images": [{"name": name, "svg": svg} for name, svg in item.images]} if item.images else {}),
            },
        )
    return {"version": 1, "pages": pages}


def _write_outputs(target: Path, outputs: list[CellOutput]) -> None:
    """Write the document whole: a run that is stopped leaves the one of the write before."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.partial")
    partial.write_text(json.dumps(outputs_document(outputs), indent=1, ensure_ascii=False) + "\n", encoding="utf8")
    partial.replace(target)


_TABLE_ROW = re.compile(r"^#\s*[│┆]")


def _compare_printed_table(sample: Sample, statement: ast.stmt, namespace: dict[str, Any], failures: list[str]) -> None:
    """Compare a table printed in the comment lines after a statement with the value of that statement.

    Every cell the comment shows has to be a cell of the frame, so a number that moved shows. The comment may leave
    columns out (polars shows ``…`` for them), so the frame is not held to the cells of the comment.
    """
    end = getattr(statement, "end_lineno", None)
    if end is None or not isinstance(statement, ast.Expr):
        return
    lines = sample.code.splitlines()[end:]
    table = []
    for line in lines:
        if line.lstrip().startswith("# ┌") or _TABLE_ROW.match(line) or line.lstrip().startswith("# ╞"):
            table.append(line)
        elif table or not line.lstrip().startswith("#"):
            break
    cells = {
        cell.strip()
        for line in table
        if _TABLE_ROW.match(line)
        for cell in re.split(r"[│┆]", line.lstrip("# "))
        if cell.strip() and cell.strip() != "…"
    }
    if not cells:
        return
    import polars as pl  # noqa: PLC0415

    with pl.Config(tbl_cols=-1, tbl_width_chars=1000, fmt_str_lengths=200):
        shown = str(namespace["_"])
    missing = sorted(cell for cell in cells if cell not in shown and cell != "---")
    if missing:
        failures.append(f"{sample.where}:{statement.lineno}: the comment shows cells the result does not: {missing}")


def _pages_with_python() -> list[Path]:
    return [path for path in _sample_files() if any(sample.kind == "python" for sample in _samples(path))]


#: the one example that shows that a single period can be given as a string (``docs/usage/python-api/request.md``)
_ONE_PERIOD_AS_A_STRING = "periods='recent'"


def _not_lists(tree: ast.AST) -> Iterator[str]:
    """Give ``parameters=`` and ``periods=`` that are written as a tuple, a set, a single value or a list of tuples.

    ``None``, a name and the result of a call say nothing about the form (the REST sample joins a list to a string).
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg in ("parameters", "periods"):
            value = node.value
            items = value.elts if isinstance(value, ast.List) else []
            literal = isinstance(value, ast.Tuple | ast.Set | ast.Attribute) or (
                isinstance(value, ast.Constant) and value.value is not None
            )
            if literal or any(isinstance(item, ast.Tuple) for item in items):
                yield f"{node.arg}={ast.unparse(value)}"


def test_the_examples_pass_parameters_and_periods_as_lists() -> None:
    """Other forms are accepted, but the examples show one: ``parameters=["daily/kl"], periods=["recent"]``."""
    trees = [
        (path, statement)
        for path in _sample_files()
        for sample in _samples(path)
        if sample.kind == "python"
        for statement, _ in _statements(sample)
    ]
    trees += [(path, ast.parse(path.read_text(encoding="utf8"))) for path in (ROOT / "examples").rglob("*.py")]

    found = [(path.relative_to(ROOT).as_posix(), written) for path, tree in trees for written in _not_lists(tree)]

    assert found == [("docs/usage/python-api/request.md", _ONE_PERIOD_AS_A_STRING)]


@pytest.mark.parametrize(
    "written",
    [
        'parameters=("daily", "kl")',
        'parameters=[("daily", "kl")]',
        'parameters="daily/kl"',
        'periods={"now"}',
        "periods=Period.NOW",
    ],
)
def test_the_search_for_other_forms_finds_them(written: str) -> None:
    """Tuple, list of tuples, string and set."""
    assert len(list(_not_lists(ast.parse(f"f({written})")))) == 1


def _pages_with_cells() -> list[Path]:
    """Give the pages that have something to record, those that ask a weather service the least first.

    A page of fenced blocks alone would cost the recording its time. So would a service that hangs, cell after cell, and
    the pages that need none must not come after it (the settings and the units sort last by name).
    """
    pages = [path for path in _pages_with_python() if any(s.kind == "python" and s.cell for s in _samples(path))]
    return sorted(pages, key=lambda path: sum("Request(" in s.code for s in _samples(path) if s.kind == "python"))


@pytest.mark.remote
@pytest.mark.slow
@pytest.mark.parametrize("path", _pages_with_python(), ids=lambda path: path.relative_to(ROOT).as_posix())
def test_python_samples_run(path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every Python block of a page runs, in order and in one namespace, and a table it prints is the table it shows.

    The samples run in a temporary directory, as the commands do: the ones that export write ``dwd.csv`` and
    ``alerts.csv`` to the working directory, which would otherwise be the repository (GH-3822).
    """
    _skip_without_knmi_key(path.as_posix())
    monkeypatch.chdir(tmp_path)
    _run_page(path)


@pytest.mark.remote
@pytest.mark.slow
# all pages in one test, each cell with a limit of its own: the step that runs it has the limit of the whole
@pytest.mark.time_limit(3600)
# never rerun: the suite reruns a failure that names a timeout or a 5xx, which the errors of the cells that the failure
# quotes do, and a second run would start the document again, in the time the first one left
@pytest.mark.flaky(reruns=0)
@pytest.mark.skipif(
    not os.environ.get("WD_DOCS_RECORD"), reason="WD_DOCS_RECORD names the file the outputs are written to"
)
def test_record_the_outputs_of_the_code_cells(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every page and write what its ``{code-cell}`` blocks print to ``$WD_DOCS_RECORD`` (GH-3419).

    The file is what the build of the app's pages reads (``.docs-generated/outputs.json``, never committed). It is
    written after every cell. A cell that fails or does not end stays in it with its error and no output, and fails
    this test, as it fails ``test_python_samples_run``, an outage of a provider included: it is a red run of the remote
    tests, which is read and rerun. The release of the app goes on with what was recorded.
    """
    monkeypatch.chdir(tmp_path)
    # a source that sends a file byte by byte is not to take more than a cell has (the default is an hour)
    monkeypatch.setattr("wetterdienst.util.network.MAX_DOWNLOAD_SECONDS", _CELL_SECONDS)
    target = Path(os.environ["WD_DOCS_RECORD"])
    target = target if target.is_absolute() else ROOT / target
    outputs: list[CellOutput] = []
    failures: list[str] = []
    for path in _pages_with_cells():
        try:
            _run_page(path, outputs=outputs, recorded=lambda: _write_outputs(target, outputs))
        except (KeyboardInterrupt, SystemExit):
            raise
        except pytest.skip.Exception:
            continue
        except BaseException as error:  # noqa: BLE001 -- one page is not to cost the others theirs
            failures.append(f"{path.relative_to(ROOT).as_posix()}: {type(error).__name__}: {str(error)[:2000]}")
    _write_outputs(target, outputs)
    assert not failures, "\n".join(failures)


def _skip_without_knmi_key(where: object) -> None:
    """Skip a sample of a KNMI page where its key is not set: one leg of the CI matrix has it (GH-4046)."""
    if "provider/knmi/" in str(where) and not os.environ.get("WD_AUTH__KNMI_EDR"):
        pytest.skip("WD_AUTH__KNMI_EDR is not set")


#: the commands that are not run, by a piece of the line, with the reason
CLI_NOT_RUN: dict[str, str] = {
    "docker run": "needs Docker",
    "wetterdienst restapi": "starts a server, which `test_rest_samples_are_answered` stands in for",
    "$(date -u -d": "a GNU `date` substitution of the shell, which the runner does not expand",
    "/var/lib/wetterdienst": "writes under /var/lib, which is the path of a service on the host",
}


@pytest.mark.remote
@pytest.mark.slow
@pytest.mark.parametrize(
    ("where", "line", "arguments"),
    CLI_SAMPLES,
    ids=[f"{where} {line[:60]}" for where, line, _ in CLI_SAMPLES],
)
def test_cli_samples_run(
    where: str,
    line: str,
    arguments: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A command a page shows runs and exits 0 (a `--target` it writes goes to a temporary directory)."""
    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    _skip_without_knmi_key(where)
    reason = next((why for piece, why in CLI_NOT_RUN.items() if piece in line), None)
    if reason:
        pytest.skip(reason)
    monkeypatch.chdir(tmp_path)
    if _is_rolling(line):
        arguments = _shifted(arguments)
    result = CliRunner().invoke(cli, arguments)
    assert result.exit_code == 0, f"{where}: `{line}` exits {result.exit_code}: {result.output[-500:]}"


#: the requests of a page that a default server does not answer with a 200: by a piece of the line, the status, the
#: kind of problem it answers, a piece of the line of a request of the same kind that is answered (the wide shape is
#: counted a row for each timestamp, not each parameter) and the reason. Each is a defect of the server, with its
#: issue, and goes when it is fixed (the test fails if the request is answered)
REST_KNOWN_FAILURES: dict[str, tuple[int, str, str, str]] = {}

#: the limits of a server, which a developer's environment may set to other values than the defaults the pages state
_LIMIT_VARIABLES = (
    "WD_RESTAPI_MAX_STATIONS",
    "WD_RESTAPI_MAX_ROWS",
    "WD_RESTAPI_MAX_ROWS_IN_FLIGHT",
    "WD_RESTAPI_MAX_STREAM_ROWS",
    "WD_RESTAPI_TIMEOUT",
    "WD_RESTAPI_MAX_CONCURRENT",
)


@pytest.mark.remote
@pytest.mark.slow
@pytest.mark.parametrize("request_", REQUESTS, ids=[f"{r.where} {r.path}" for r in REQUESTS])
def test_rest_samples_are_answered(request_: Request, monkeypatch: pytest.MonkeyPatch) -> None:
    """A request a page shows is answered with a 200 by the app, with the row and station limits at their defaults."""
    from starlette.testclient import TestClient  # noqa: PLC0415

    from wetterdienst.ui import restapi  # noqa: PLC0415

    _skip_without_knmi_key(request_.where)
    for variable in _LIMIT_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    # not the 60 s of the default: the interpolation of the first sample reads the whole record of 11 stations from a
    # cold cache, one file after the other, and 504 was DWD's pace on a runner and not the sample (GH-3489)
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "600")
    path = request_.path if request_.path.startswith("/api/v1") else "/api/v1" + request_.path.removeprefix("/api")
    client = TestClient(restapi.app)
    query = request_.query
    if _is_rolling(request_.line):
        query = list(zip((name for name, _ in query), _shifted([value for _, value in query]), strict=True))
    if request_.path.endswith("/radar/frame"):
        # a run that DWD skipped is a 404: ask for a frame of the list, which holds the runs DWD published
        frames = client.get(path.removesuffix("/frame") + "/frames").json()["frames"]
        analysis = max((frame for frame in frames if frame["kind"] == "observation"), key=lambda frame: frame["time"])
        query = [(name, analysis.get(name, value)) for name, value in query]
    response = client.get(path, params=query)
    for piece, (status, kind, unless, reason) in REST_KNOWN_FAILURES.items():
        if piece in request_.line and unless not in request_.line:
            problem = response.json().get("type", "") if response.status_code != 200 else ""
            assert (response.status_code, problem.rsplit(":", 1)[-1]) == (status, kind), (
                f"{reason} is fixed or changed: answered {response.status_code} {problem}"
            )
            return
    assert response.status_code == 200, f"{request_.where}: `{request_.line}` is answered {response.status_code}"
