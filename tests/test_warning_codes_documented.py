# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Every code a response warning can carry is in the registry and told in the docs of the REST API (GH-3539, GH-3419).

The registry (`wetterdienst/util/warning_codes.py`) is held to the code in both directions, and the page of the docs
that is written from it (`docs/usage/warnings.md`) is held to the registry.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest

from wetterdienst.util.warning_codes import BY_CODE, WARNING_CODES, WARNING_GROUPS

SRC = pathlib.Path(__file__).parent.parent / "src" / "wetterdienst"
DOCS = pathlib.Path(__file__).parent.parent / "docs" / "usage" / "restapi" / "partial-answers.md"
STATISTICS = DOCS.parent / "statistics.md"
WARNINGS_PAGE = pathlib.Path(__file__).parent.parent / "docs" / "usage" / "warnings.md"
#: where the code is in the call of each function that raises a warning, by position (it may be given as `code=` too)
_CODE_ARGUMENT = {"warn_response": 1, "count_response_warning": 0}
#: the other ways a warning is made, whose code is the first argument: `record_response_warning` records one without a
#: log line, and a `ResponseWarning` (or the dict that is one) is built where a warning is put into a block by hand
_RECORDED_ARGUMENT = {"record_response_warning": 0}
#: the functions that pass a code they were given on into a warning: `warn_response` is called with the code spelled,
#: `record_response_warning` keeps it, and `_counted_warning` is given the code of a `count_response_warning`. Another
#: helper that forwards one is a code the scan does not read at its calls, so it is reported
_FORWARDING_HELPERS = frozenset({"warn_response", "record_response_warning", "_counted_warning"})
#: the functions that record a warning of another one, by its `warning["code"]`: the station search puts the unchecked
#: stations it got from its file checks into the answer
_RE_RECORDERS = frozenset({"find_stations_by_id"})


def _constants(trees: list[ast.Module]) -> dict[str, str]:
    """Give the module-level names that are a text, by name: the constants a code is spelled by."""
    return {
        target.id: node.value.value
        for tree in trees
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _code_of(node: ast.expr, constants: dict[str, str]) -> str | None:
    """Read the code a call is given as a text, a pattern with `*` where an f-string fills it in, or None if it can't.

    A text, a name or an attribute (`module.CONSTANT`) of a constant, an f-string.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.Attribute):
        return constants.get(node.attr)
    if isinstance(node, ast.JoinedStr):
        parts = [
            part.value if isinstance(part, ast.Constant) else "*"
            for part in node.values
            if isinstance(part, (ast.Constant, ast.FormattedValue))
        ]
        pattern = "".join(str(part) for part in parts)
        # a code that is filled in entirely (`f"{kind}"`) matches any documented code and so checks nothing
        return pattern if re.search(r"[a-z]", pattern) else None
    return None


def _forwarded(argument: ast.expr | None, *, in_helper: bool, in_re_recorder: bool) -> bool:
    """Tell whether a code is passed on, not spelled: a parameter named `code`, or a member of another warning.

    `in_helper` is whether the call is inside one of `_FORWARDING_HELPERS` that has a parameter `code` (a variable of
    that name elsewhere is a code spelled in the module, which is read), `in_re_recorder` whether it is inside one of
    `_RE_RECORDERS`, which record the `warning["code"]` of a warning they were handed. A subscript anywhere else is a
    code looked up in a table, which is computed and so unread.

    A helper that records the warning it is given spells no code: the code is where the warning is made, which is read
    there.
    """
    if isinstance(argument, ast.Subscript):
        return in_re_recorder and isinstance(argument.slice, ast.Constant) and argument.slice.value == "code"
    return in_helper and isinstance(argument, ast.Name) and argument.id == "code"


def _code_argument(node: ast.AST) -> tuple[bool, ast.expr | None]:
    """Give whether `node` makes a warning and, if it does, the expression of its code (None if it has none).

    A call of `warn_response` or `count_response_warning`, of `record_response_warning`, a `ResponseWarning(code=...)`,
    or a dict of a `code` and a `message`. The code is the argument at its position, or `code=`.
    """
    if isinstance(node, ast.Call):
        name = getattr(node.func, "id", getattr(node.func, "attr", None))
        positions = {**_CODE_ARGUMENT, **_RECORDED_ARGUMENT, "ResponseWarning": None}
        if name not in positions:
            return False, None
        keyword = next((kw.value for kw in node.keywords if kw.arg == "code"), None)
        position = positions[name]
        if keyword is None and position is not None and len(node.args) > position:
            return True, node.args[position]
        # a `ResponseWarning(**fields)` has no code to read where it is made
        return name != "ResponseWarning" or keyword is not None, keyword
    if isinstance(node, ast.Dict):
        keys = [key.value if isinstance(key, ast.Constant) else None for key in node.keys]
        if "code" in keys and "message" in keys:
            code = node.values[keys.index("code")]
            try:
                is_number = not isinstance(ast.literal_eval(code), str)
            except ValueError:
                is_number = False
            # a number is the code of an error (JSON-RPC's), not of a warning
            return not is_number, code
    return False, None


def codes_in(trees: list[ast.Module]) -> tuple[set[str], list[int]]:
    """Give the codes of every warning that is made, and the lines of those that are made with a code not read.

    The calls of `warn_response` and `count_response_warning` are read strictly: the code is spelled there. The warnings
    put into an answer without a log line (`record_response_warning`, `ResponseWarning(code=...)`, a dict of a `code`
    and a `message`) may pass a code on from a parameter or from another warning, which is spelled where that is made.
    """
    constants = _constants(trees)
    codes: set[str] = set()
    unread: list[int] = []
    for tree in trees:
        functions = [f for f in ast.walk(tree) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
        takes_code = {
            id(inner)
            for function in functions
            if function.name in _FORWARDING_HELPERS
            and any(
                arg.arg == "code"
                for arg in [*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs]
            )
            for inner in ast.walk(function)
        }
        re_records = {
            id(inner) for function in functions if function.name in _RE_RECORDERS for inner in ast.walk(function)
        }
        for node in ast.walk(tree):
            made, argument = _code_argument(node)
            if not made:
                continue
            strict = (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", None)) in _CODE_ARGUMENT
            )
            if not strict and _forwarded(
                argument, in_helper=id(node) in takes_code, in_re_recorder=id(node) in re_records
            ):
                continue
            code = _code_of(argument, constants) if argument is not None else None
            if code is None:
                unread.append(node.lineno)
            else:
                codes.add(code)
    return codes, unread


def _source_trees() -> list[ast.Module]:
    return [ast.parse(path.read_text(encoding="utf-8")) for path in SRC.rglob("*.py")]


def test_every_warning_code_is_in_the_docs() -> None:
    """A client reads the codes it knows, so a code that is raised and not told there is one nobody can know."""
    codes, unread = codes_in(_source_trees())
    assert unread == [], "a code the scan cannot read is one the docs cannot be held to: spell it as a constant"
    assert {"unknown-station", "parameter-without-rows", "missing-value-marker"} <= codes, "the scan finds the codes"
    # the ones that are made by hand or recorded, which a scan of `warn_response` alone does not find
    assert {"answer-truncated", "no-alerts-for-place", "station-file-unchecked", "no-area-matched"} <= codes
    # the warnings of `statistics` are on the page of that endpoint
    text = DOCS.read_text(encoding="utf-8") + STATISTICS.read_text(encoding="utf-8")
    told = set(re.findall(r"`([a-z]+(?:-[a-z]+)+)`", text))
    missing = [
        code
        for code in sorted(codes)
        if not (any(re.fullmatch(code.replace("*", "[a-z-]+"), name) for name in told) if "*" in code else code in told)
    ]
    assert missing == []


# the registry and the code are in step, in both directions


def test_every_warning_code_that_is_told_has_an_entry_in_the_registry() -> None:
    """A code the library tells and the registry lacks is one the page of the docs cannot say what to do about."""
    codes, unread = codes_in(_source_trees())
    assert unread == [], "a code the scan cannot read is one the registry cannot be held to: spell it as a constant"
    assert not [code for code in codes if "*" in code], "spell each code as a constant, one entry for each"
    missing = sorted(code for code in codes if code not in BY_CODE)
    assert missing == [], (
        "add an entry to WARNING_CODES (wetterdienst/util/warning_codes.py), written from where it is told"
    )


def test_every_entry_of_the_registry_is_a_code_that_is_told() -> None:
    """An entry no code tells is a page that describes a warning nobody gets: it goes with the code that went."""
    codes, unread = codes_in(_source_trees())
    assert unread == [], "a code the scan cannot read is one the registry cannot be held to: spell it as a constant"
    assert not [code for code in codes if "*" in code], "spell each code as a constant, one entry for each"
    unused = sorted(entry for entry in BY_CODE if entry not in codes)
    assert unused == []


def test_the_registry_is_well_formed() -> None:
    """A code once, in a group that is there, in the words of a code, and every text a sentence that ends."""
    assert len(BY_CODE) == len(WARNING_CODES), "a code is in the registry once"
    slugs = [group.slug for group in WARNING_GROUPS]
    assert len(set(slugs)) == len(slugs)
    positions = [slugs.index(entry.group) for entry in WARNING_CODES]
    assert positions == sorted(positions), "the entries are in the order of their groups, the order of the page"
    assert {entry.group for entry in WARNING_CODES} == set(slugs), "every group has an entry"
    docs = pathlib.Path(__file__).parent.parent / "docs"
    for entry in WARNING_CODES:
        assert re.fullmatch(r"[a-z]+(?:-[a-z]+)+", entry.code), f"{entry.code} is no code in the words of the others"
        for text in (entry.meaning, entry.what_to_do, entry.where):
            assert text.strip() == text
            assert text.endswith((".", ")")), f"{entry.code}: a text ends as a sentence does: {text[-20:]!r}"
        for title, path in entry.see:
            assert title
            assert (docs / path.partition("#")[0]).is_file(), f"{entry.code}: {path} is no page of the docs"


def test_the_deprecated_parameter_entry_says_no_alias_is_declared_only_while_none_is() -> None:
    """The entry says no alias is declared today: it must stop saying so with the first alias of a rename."""
    from wetterdienst.metadata.aliases import PARAMETER_ALIASES, PARAMETER_ALIASES_IN_DATASET  # noqa: PLC0415

    in_datasets = any(aliases for datasets in PARAMETER_ALIASES_IN_DATASET.values() for aliases in datasets.values())
    none_declared = not PARAMETER_ALIASES and not in_datasets
    assert ("No alias is declared today" in BY_CODE["deprecated-parameter"].meaning) == none_declared


# the page of the docs says where the codes are, and the pages that explain warnings link to it


def test_the_warnings_page_asks_for_the_codes_and_the_pages_that_explain_warnings_link_to_it() -> None:
    """`docs/usage/warnings.md` has the directive that writes the entries, the pages about warnings link to it."""
    assert "```{warning-codes}\n```" in WARNINGS_PAGE.read_text(encoding="utf-8")
    docs = WARNINGS_PAGE.parent
    for page in ("restapi/partial-answers.md", "mcp.md", "python-api.md", "cli.md", "troubleshooting.md", "index.md"):
        link = "(../warnings.md)" if page.startswith("restapi/") else "(warnings.md)"
        assert link in (docs / page).read_text(encoding="utf-8"), f"{page} links to the page of the codes"
    start = (docs.parent / "index.md").read_text(encoding="utf-8")
    assert "(usage/warnings.md)" in start
    assert re.search(r":caption: Reference\n(?:(?!```).*\n)*?usage/warnings\.md\n", start), (
        "it is in the Reference group"
    )


# the scan reads every form a code is spelled in


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param('warn_response(log, "plain-code", "m")', {"plain-code"}, id="text"),
        pytest.param('warn_response(log, code="keyword-code", message="m")', {"keyword-code"}, id="keyword"),
        pytest.param('X = "named-code"\nwarn_response(log, X, "m")', {"named-code"}, id="constant"),
        pytest.param('X = "attribute-code"\nwarn_response(log, mod.X, "m")', {"attribute-code"}, id="attribute"),
        pytest.param('count_response_warning("counted-code", 1, "m")', {"counted-code"}, id="counted"),
        pytest.param(
            'count_response_warning(count=1, code="counted-keyword", message="m")', {"counted-keyword"}, id="k"
        ),
        pytest.param('warn_response(log, f"{kind}-skipped", "m")', {"*-skipped"}, id="f-string"),
        pytest.param('mod.warn_response(log, "method-code", "m")', {"method-code"}, id="called as an attribute"),
        pytest.param('record_response_warning("recorded-code", "m")', {"recorded-code"}, id="recorded"),
        pytest.param('X = "made-code"\nResponseWarning(code=X, message="m")', {"made-code"}, id="response warning"),
        pytest.param('{"code": "dict-code", "message": "m"}', {"dict-code"}, id="a dict of code and message"),
    ],
)
def test_the_scan_reads_each_form_a_code_is_spelled_in(source: str, expected: set[str]) -> None:
    """A text, a keyword, a constant by name or by attribute, a counted warning and an f-string are all read."""
    codes, unread = codes_in([ast.parse(source)])
    assert (codes, unread) == (expected, [])


def test_the_scan_leaves_a_code_that_is_passed_on_to_where_it_is_spelled() -> None:
    """A helper that records the warning it is given, or the member of another one, spells no code."""
    assert codes_in([ast.parse('def warn_response(code):\n    record_response_warning(code, "m")')]) == (set(), [])
    # a helper that is not one of those that forward a code makes its callers' codes unread, so it needs a look
    assert codes_in([ast.parse('def helper(code):\n    record_response_warning(code, "m")')]) == (set(), [2])
    recorder = 'def find_stations_by_id():\n    record_response_warning(warning["code"], "m")'
    assert codes_in([ast.parse(recorder)]) == (set(), [])
    # a `["code"]` of anything else is looked up, not passed on
    assert codes_in([ast.parse('record_response_warning(warning["code"], "m")')]) == (set(), [1])
    # nor has a dict whose code is a number, as a JSON-RPC error's is
    assert codes_in([ast.parse('{"code": -32602, "message": "m"}')]) == (set(), [])
    # a dict that is no warning has no `message`
    assert codes_in([ast.parse('{"code": "no-warning-here", "name": "m"}')]) == (set(), [])
    # a code that is computed where a warning is made by hand is one the scan cannot read
    assert codes_in([ast.parse('record_response_warning(make_code(), "m")')]) == (set(), [1])
    # a variable of the name `code` outside a function that takes one is spelled in the module
    assert codes_in([ast.parse('code = "spelled-here"\nrecord_response_warning(code, "m")')]) == ({"spelled-here"}, [])
    # a code looked up in a table is computed, not passed on from another warning
    assert codes_in([ast.parse('record_response_warning(CODES[kind], "m")')]) == (set(), [1])
    # the strict calls do not let a forwarded code through
    assert codes_in([ast.parse('warn_response(log, code, "m")')]) == (set(), [1])


def test_the_scan_reports_a_code_it_cannot_read() -> None:
    """A code that is computed is no code the docs can be held to, and the scan says where it is."""
    assert codes_in([ast.parse("warn_response(log, make_code(), 'm')")]) == (set(), [1])
    assert codes_in([ast.parse("warn_response(log)")]) == (set(), [1])
    # an f-string that is nothing but a field reads as any code, which checks nothing
    assert codes_in([ast.parse('warn_response(log, f"{kind}", "m")')]) == (set(), [1])
    assert codes_in([ast.parse('warn_response(log, f"{kind}-{other}", "m")')]) == (set(), [1])


def test_an_undocumented_code_is_found() -> None:
    """The check that holds the docs to the codes fails for a code the docs do not name."""
    codes, _ = codes_in([ast.parse('warn_response(log, "no-such-code-anywhere", "m")')])
    told = set(re.findall(r"`([a-z]+(?:-[a-z]+)+)`", DOCS.read_text(encoding="utf-8")))
    assert codes - told == {"no-such-code-anywhere"}


# the providers that tell the walk of a file they let go are the ones the docs name


def _names_of_the_note(tree: ast.Module) -> set[str]:
    """Give the names a module calls `note_skipped_download` by: its own name, and any `import ... as` alias of it."""
    names = {"note_skipped_download"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            names.update(alias.asname for alias in node.names if alias.name == "note_skipped_download" and alias.asname)
    return names


def _calls_the_note(tree: ast.Module) -> bool:
    """Tell whether a module calls `note_skipped_download` by name, by alias, or as an attribute of a module."""
    names = _names_of_the_note(tree)
    return any(
        isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) in names
        for node in ast.walk(tree)
    )


def _providers_calling(trees_by_path: dict[pathlib.Path, ast.Module]) -> set[str]:
    """Give `provider/network` of every module under `provider/` that calls `note_skipped_download`."""
    return {
        "/".join(path.relative_to(SRC / "provider").parts[:2])
        for path, tree in trees_by_path.items()
        if _calls_the_note(tree)
    }


def _providers_documented(text: str) -> set[str]:
    """Give the `provider/network` the docs name between "This is done for" and the sentence on the other providers."""
    match = re.search(r"This\s+is\s+done\s+for\s+(.*?);\s+for\s+any\s+other\s+provider", text, flags=re.DOTALL)
    assert match, "the docs say which providers tell the walk of a file they let go"
    return set(re.findall(r"`([a-z_]+/[a-z_]+)`", match.group(1)))


def test_the_providers_that_let_a_file_go_are_the_ones_the_docs_name() -> None:
    """The claim and the code cannot drift: a provider that calls `note_skipped_download` is in the docs, and back.

    A helper outside `provider/` that calls it would hide which provider lets a file go, so there is none.
    """
    trees = {path: ast.parse(path.read_text(encoding="utf-8")) for path in SRC.rglob("*.py")}
    outside = sorted(
        str(path.relative_to(SRC))
        for path, tree in trees.items()
        if (SRC / "provider") not in path.parents and path.name != "response_warnings.py" and _calls_the_note(tree)
    )
    providers = {path: tree for path, tree in trees.items() if (SRC / "provider") in path.parents}
    called = _providers_calling(providers)
    documented = _providers_documented(DOCS.read_text(encoding="utf-8"))

    assert outside == [], (
        "a helper outside provider/ calls note_skipped_download: name its providers in the docs by hand"
    )
    assert len(called) >= 10, "the scan finds the providers"
    assert called == documented


def test_the_providers_scan_reads_each_call_and_the_docs_sentence() -> None:
    """A call by name or by attribute counts, a mention does not, and the docs sentence is read across its lines."""
    trees = {
        SRC / "provider" / "a" / "b" / "api.py": ast.parse(
            "from x import note_skipped_download\nnote_skipped_download()"
        ),
        SRC / "provider" / "c" / "d" / "api.py": ast.parse("mod.note_skipped_download(whole_request=True)"),
        SRC / "provider" / "e" / "f" / "api.py": ast.parse("from x import note_skipped_download"),
        SRC / "provider" / "g" / "h" / "api.py": ast.parse("from x import note_skipped_download as let_go\nlet_go()"),
    }
    assert _providers_calling(trees) == {"a/b", "c/d", "g/h"}
    assert _providers_documented("This is done for `a/b`,\n  `c/d` and `g/h`; for any other provider `x/y`") == {
        "a/b",
        "c/d",
        "g/h",
    }
