# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `providers` (GH-4513): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.providers` is written from the grammar of `docs/usage/compact.md`. The answer of every provider
of the registry is written and read back, and the JSON it stands for comes out of the text field by field; random
answers with hostile text in every free field, licences with no identifier or with the same one, and extents of every
scope come back as they went in, and no text of the answer makes a line of the format that is not one.
"""

from __future__ import annotations

import copy
import json
import os
import random
from typing import TYPE_CHECKING, Any

import pytest

from tests.compact_reader import FormatError, parse, providers
from tests.test_compact import NASTY, structural
from wetterdienst import Wetterdienst
from wetterdienst.io import compact
from wetterdienst.ui.providers import ProvidersAnswer, get_providers
from wetterdienst.util.response_warnings import begin_response

if TYPE_CHECKING:
    import pathlib

#: how the header words `retrieved_at` and the producer: to the minute, and without the repository and the
#: documentation, which are the same for every answer of the library
RETRIEVED = "2026-12-02T21:01:11.548191+00:00"
RETRIEVED_TEXT = "2026-12-02T21:01Z"


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings (`configured`)."""
    for name in list(os.environ):
        if name.upper().startswith("WD_") and name.upper() != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    # the warnings of a response are recorded for the process: those of the test before are not this answer's
    begin_response()


def _json(answer: ProvidersAnswer) -> dict[str, Any]:
    """Give the answer as its JSON has it, as a dict."""
    return json.loads(answer.model_dump_json())


def _as_read(document: dict[str, Any]) -> dict[str, Any]:
    """Give the JSON of an answer as a reader of the text can have it: the header words some of it shortly."""
    out = copy.deepcopy(document)
    metadata = out["metadata"]
    metadata["retrieved_at"] = RETRIEVED_TEXT
    metadata["producer"] = {key: metadata["producer"][key] for key in ("name", "version", "doi")}
    metadata["warnings"] = [(w["code"], compact.warning_text(w)) for w in metadata["warnings"]]
    return out


def _round_trip(document: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Write a JSON document as compact text and read it back, as the JSON would have it."""
    document = copy.deepcopy(document)
    document["metadata"]["retrieved_at"] = RETRIEVED
    text = compact.providers_text(document)
    return text, providers(parse(text))


def _words_of_warning(code: str) -> str:
    """Give the code of a warning as the header writes it: one word of `A-Za-z0-9_.-`."""
    return compact._code(code)  # noqa: SLF001


# --- the registry: every provider, every field -----------------------------------------------------------------------


@pytest.mark.parametrize("provider", sorted(Wetterdienst.registry))
def test_the_reader_recovers_every_json_field_of_every_provider_and_its_networks(provider: str) -> None:
    """One provider asked for alone: the JSON of its row and of each of its networks comes out of the text."""
    answer = get_providers(provider)
    document = _json(answer)

    text, read = _round_trip(document)

    assert read["providers"] == document["providers"]
    assert read["metadata"]["counts"] == document["metadata"]["counts"]
    assert parse(text).end == f"rows={len(document['providers'][0]['networks'])}"


def test_the_reader_recovers_the_whole_answer_and_the_header_words_the_block() -> None:
    """Every provider at once: the providers, the metadata block as the header words it, and the end line."""
    document = _json(get_providers())

    text, read = _round_trip(document)

    assert read == _as_read({**document, "metadata": {**document["metadata"], "retrieved_at": RETRIEVED}})
    assert parse(text).end == f"rows={sum(len(p['networks']) for p in document['providers'])}"


def test_the_answer_is_the_first_line_a_header_and_four_tables() -> None:
    """The grammar of the answer: the header keys in order, then providers, licenses, networks, credentials."""
    text, _ = _round_trip(_json(get_providers()))

    parsed = parse(text)
    assert parsed.version == 1
    assert [key for key, _ in parsed.header] == [
        "producer",
        "retrieved",
        "api_version",
        "schema_version",
        "counts",
        "warnings",
    ]
    assert parsed.get("retrieved") == RETRIEVED_TEXT
    assert parsed.get("warnings") == "none"
    assert [t.heading for t in parsed.tables] == ["providers", "licenses", "networks", "credentials"]
    assert text.split("\n")[0] == "# wetterdienst-compact/1 providers"
    assert text.endswith(f"\n\n# end rows={len(parsed.table('networks').rows)}\n")


def test_a_licence_is_told_once_and_a_provider_names_it_by_key() -> None:
    """Fourteen providers publish under the same few terms: each is a row of `licenses`, whoever uses it."""
    document = _json(get_providers())
    text, _ = _round_trip(document)

    parsed = parse(text)
    used = [p["license"] for p in document["providers"] if p["license"]]
    rows = parsed.table("licenses").rows
    assert len(rows) == len({json.dumps(license_, sort_keys=True) for license_ in used}) < len(used)
    keys = [row[0] for row in rows]
    assert len(keys) == len(set(keys))
    # the name and the URL of CC-BY-4.0 are in the text once, however many providers use it
    assert text.count("https://creativecommons.org/licenses/by/4.0/") == 1
    providers_table = parsed.table("providers")
    column = providers_table.columns.index("license")
    assert {row[column] for row in providers_table.rows} - {None} <= set(keys)


def test_two_licences_of_one_identifier_are_two_rows_with_a_number_that_tells_them_apart() -> None:
    """DMI publishes CC-BY-4.0 under the terms of its own page: another row, `CC-BY-4.0#2`, with the same identifier."""
    document = _json(get_providers())

    text, read = _round_trip(document)

    parsed = parse(text)
    keys = [row[0] for row in parsed.table("licenses").rows]
    assert "CC-BY-4.0" in keys
    assert "CC-BY-4.0#2" in keys
    dmi = next(p for p in read["providers"] if p["provider"] == "dmi")
    assert dmi["license"]["spdx_id"] == "CC-BY-4.0"
    assert dmi["license"]["url"] != next(p for p in read["providers"] if p["provider"] == "dwd")["license"]["url"]
    # the identifier is the key without its number, so the table has no column of it
    assert "spdx_id" not in parsed.table("licenses").columns


def test_a_licence_without_an_identifier_is_keyed_by_its_name_and_a_provider_without_terms_has_an_empty_cell() -> None:
    """ECCC states terms with no SPDX identifier, and is keyed by its name; a provider with none has an empty cell."""
    document = _json(get_providers())
    document["providers"][0]["license"] = None

    text, read = _round_trip(document)

    assert read["providers"][0]["license"] is None
    eccc = next(p for p in read["providers"] if p["provider"] == "eccc")
    assert eccc["license"]["spdx_id"] is None
    assert eccc["license"]["name"] in {row[0] for row in parse(text).table("licenses").rows}


def test_the_networks_that_need_credentials_are_a_table_and_the_others_need_none() -> None:
    """Four of 36 networks need a key: they are the rows of `credentials`, whose default says what the rest are."""
    document = _json(get_providers())
    text, read = _round_trip(document)

    table = parse(text).table("credentials")
    assert table.attribute("default") == "auth=false configured=true, for a network not listed here"
    assert [(r[0], r[1]) for r in table.rows] == [
        (p["provider"], n["network"]) for p in document["providers"] for n in p["networks"] if n["auth"]
    ]
    # `auth` and `configured` are not columns of the table of networks: said once, by the default and the exceptions
    assert "auth" not in parse(text).table("networks").columns
    assert [n["auth"] for p in read["providers"] for n in p["networks"]] == [
        n["auth"] for p in document["providers"] for n in p["networks"]
    ]


NONE_NEEDED = "none needed (auth=false, configured=true for every network)"
DEFAULT_NOTE = "auth=false configured=true, for a network not listed here"


def test_an_answer_whose_networks_all_need_none_says_so_in_a_line_of_its_header_and_has_no_table() -> None:
    """One provider asked for: no network needs a key, and the header says it, after the counts; no empty table."""
    text, read = _round_trip(_json(get_providers("dwd")))

    parsed = parse(text)
    assert [key for key, _ in parsed.header] == [
        "producer",
        "retrieved",
        "api_version",
        "schema_version",
        "counts",
        "credentials",
        "warnings",
    ]
    assert parsed.get("credentials") == NONE_NEEDED
    assert [t.heading for t in parsed.tables] == ["providers", "licenses", "networks"]
    assert all(n["auth"] is False and n["configured"] is True for n in read["providers"][0]["networks"])


@pytest.mark.parametrize("provider", sorted(Wetterdienst.registry))
def test_every_answer_of_one_provider_states_its_credentials(provider: str) -> None:
    """A table with its default where a network needs a key, the header line where none does: never silence."""
    document = _json(get_providers(provider))
    needing = [(provider, n["network"]) for n in document["providers"][0]["networks"] if n["auth"]]

    text, read = _round_trip(document)

    parsed = parse(text)
    if needing:
        assert parsed.get("credentials") is None
        table = parsed.table("credentials")
        assert table.attribute("default") == DEFAULT_NOTE
        assert [(row[0], row[1]) for row in table.rows] == needing
    else:
        assert parsed.get("credentials") == NONE_NEEDED
        assert not any(t.heading == "credentials" for t in parsed.tables)
    assert read["providers"] == document["providers"]


def test_a_provider_without_a_network_has_nothing_to_say_of_credentials() -> None:
    """No network, no row of `networks` and no table of `credentials`: the default is of networks."""
    document = _json(get_providers("dwd"))
    document["providers"][0]["networks"] = []

    text, _ = _round_trip(document)

    assert [t.heading for t in parse(text).tables] == ["providers", "licenses"]


def test_the_table_of_licences_explains_its_keys_only_where_a_key_is_a_number_or_a_name() -> None:
    """`CC-BY-4.0#2` is no identifier, nor is a name: the table says what a key is, in one line, where one is."""
    note = "the SPDX id; #N tells two licences of one id apart; the name where there is none"
    text, _ = _round_trip(_json(get_providers()))
    assert parse(text).table("licenses").attribute("key") == note

    # the licence of one provider is a plain SPDX id: nothing to explain
    text, _ = _round_trip(_json(get_providers("dwd")))
    assert parse(text).table("licenses").attributes == []

    # a name as the key (ECCC states terms with no identifier)
    text, _ = _round_trip(_json(get_providers("eccc")))
    assert parse(text).table("licenses").attribute("key") == note

    # the second licence of one identifier is `#2`
    document = _json(get_providers("dwd"))
    document["providers"].append({**document["providers"][0], "provider": "dwd2"})
    document["providers"][1]["license"] = {**document["providers"][0]["license"], "url": "https://example.org/own"}
    text, _ = _round_trip(document)
    assert parse(text).table("licenses").attribute("key") == note
    assert "CC-BY-4.0#2" in text


def test_a_network_that_needs_a_key_and_has_it_is_listed_with_both() -> None:
    """The default is no key needed; a network with a key that the server holds is `auth=true configured=true`."""
    document = _json(get_providers())
    knmi = next(n for p in document["providers"] if p["provider"] == "knmi" for n in p["networks"])
    knmi["configured"] = True

    _, read = _round_trip(document)

    assert next(n for p in read["providers"] if p["provider"] == "knmi" for n in p["networks"])["configured"] is True
    assert next(n for p in read["providers"] if p["provider"] == "aemet" for n in p["networks"])["configured"] is False


def test_an_extent_is_in_the_row_of_its_network_and_a_regional_one_names_its_countries() -> None:
    """Scope, continents and box are columns of the row; `country_codes` is a column only where a network has some."""
    # no network of DWD names countries; one of the whole registry does, `nws/observation` (GH-4816)
    text, _ = _round_trip(_json(get_providers("dwd")))
    assert "country_codes" not in parse(text).table("networks").columns

    document = _json(get_providers())
    text, read = _round_trip(document)
    assert "country_codes" in parse(text).table("networks").columns
    nws = next(
        n for p in read["providers"] for n in p["networks"] if (p["provider"], n["network"]) == ("nws", "observation")
    )
    assert nws["extent"]["country_codes"] == ["US", "MH", "FM", "PW"]

    poi = next(n for p in document["providers"] for n in p["networks"] if n["network"] == "poi")
    poi["extent"] = {**poi["extent"], "country_codes": ["DE", "AT"]}
    text, read = _round_trip(document)

    assert "country_codes" in parse(text).table("networks").columns
    assert next(n for p in read["providers"] for n in p["networks"] if n["network"] == "poi")["extent"] == poi["extent"]
    # a network that has none has none in the JSON, and so in what is read
    assert (
        "country_codes"
        not in next(n for p in read["providers"] for n in p["networks"] if n["network"] == "road")["extent"]
    )


def test_a_box_and_a_count_are_numbers_as_short_as_they_read_back() -> None:
    """A whole degree has no `.0`, a fraction keeps its digits, and `parameters` is a number."""
    text, _ = _round_trip(_json(get_providers("chmi")))

    row = parse(text).table("networks").rows[0]
    assert row[parse(text).table("networks").columns.index("bbox")] == "12 48.5 18.9 51.1"
    assert row[parse(text).table("networks").columns.index("parameters")] == "26"


def test_the_header_words_the_block_and_its_warnings() -> None:
    """A warning is a line `warning <code>`, in the words of the JSON; with it, `warnings: none` is not there."""
    document = _json(get_providers("dwd"))
    document["metadata"]["warnings"] = [
        {"code": "network-not-importable", "message": "xyz/abc is left out of the providers"},
        {"code": "other", "message": "see", "parameter": "daily/kl/x", "stations": ["01975"]},
    ]

    text, read = _round_trip(document)

    parsed = parse(text)
    assert parsed.get("warnings") is None
    assert parsed.warnings() == [
        ("network-not-importable", "xyz/abc is left out of the providers"),
        ("other", "see [parameter daily/kl/x; stations 01975]"),
    ]
    assert read["metadata"]["warnings"] == parsed.warnings()
    assert (
        parsed.get("producer")
        == f"wetterdienst {document['metadata']['producer']['version']}, doi 10.5281/zenodo.3960624"
    )


def test_an_answer_with_no_provider_is_a_header_and_no_table() -> None:
    """A registry that lists none (every network left out) is a header with its warnings and an end line of zero."""
    document = _json(get_providers("dwd"))
    document["providers"] = []
    document["metadata"]["counts"] = {"providers": 0, "networks": 0, "parameters": 0}

    text, read = _round_trip(document)

    parsed = parse(text)
    assert parsed.tables == []
    assert parsed.end == "rows=0"
    assert read["providers"] == []


def test_a_provider_without_a_network_is_a_row_of_providers_and_no_row_of_networks() -> None:
    """The table of networks is the networks: a provider that lists none keeps its own row and has an empty list."""
    document = _json(get_providers())
    document["providers"][0]["networks"] = []

    _, read = _round_trip(document)

    assert read["providers"][0]["networks"] == []
    assert read["providers"][1:] == document["providers"][1:]


# --- the size ------------------------------------------------------------------------------------------------------


def test_the_whole_answer_is_far_less_than_its_json_and_inside_the_budget_of_a_tool() -> None:
    """About 12,000 characters against 20,700 of JSON, and a tool's budget is 40,000 (no cut is needed)."""
    from wetterdienst.ui.budget import ANSWER_BUDGET  # noqa: PLC0415

    answer = get_providers()

    text = answer.to_compact()

    as_json = len(answer.model_dump_json())
    assert len(text) < as_json * 0.62, (len(text), as_json)
    # a tool's size is that of the structured content, `{"result": text}`, in JSON
    assert len(json.dumps({"result": text}, separators=(",", ":"), ensure_ascii=False)) < ANSWER_BUDGET * 0.4


def test_to_compact_of_the_answer_is_what_the_writer_makes_of_its_json() -> None:
    """The Python entry is the writer applied to the answer's JSON, nothing else."""
    answer = get_providers("dwd")

    assert answer.to_compact() == compact.providers_text(json.loads(answer.model_dump_json()))


# --- hostile text ---------------------------------------------------------------------------------------------------

_SCOPES = {
    "national": {"continents": ["europe"], "country_codes": ["DE"], "bbox": [5.8, 47.2, 15.1, 55.1]},
    "regional": {"continents": ["africa", "europe"], "country_codes": ["DE", "AT"], "bbox": [-18.5, 27.5, 17.3, 55.1]},
    "global": {
        "continents": ["africa", "antarctica", "asia", "europe", "north_america", "oceania", "south_america"],
        "country_codes": [],
        "bbox": [-180, -90, 180, 90],
    },
}


def _extent(rnd: random.Random) -> dict[str, Any]:
    scope = rnd.choice(list(_SCOPES))
    return {"scope": scope, **_SCOPES[scope]}


def _network(rnd: random.Random, name: str, *, text: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "network": name,
        "kind": rnd.choice(["observation", "forecast", "derived", "radar", "alerts", "storm_cells"]),
        "extent": _extent(rnd),
        "url": text(),
        "copyright": text(),
        "auth": (auth := rnd.random() < 0.3),
        "configured": rnd.random() < 0.5 if auth else rnd.random() < 0.9,
        "date_required": rnd.random() < 0.5,
        "parameters": rnd.choice([0, 1, 26, 404]),
    }


def _license(rnd: random.Random, text: Any) -> dict[str, Any] | None:  # noqa: ANN401
    """Pick a licence of a pool with the cases of the key: two terms under one identifier, none, a number, the name."""
    pool = [
        None,
        {"spdx_id": "CC-BY-4.0", "name": "Creative Commons", "url": "https://creativecommons.org/licenses/by/4.0/"},
        {"spdx_id": "CC-BY-4.0", "name": "Creative Commons", "url": "https://example.org/own-terms"},
        {"spdx_id": None, "name": "Open data of a service", "url": "https://example.org/open"},
        {"spdx_id": "same", "name": "same", "url": "https://example.org/same"},
        {"spdx_id": "ends#2", "name": "Ends in a number", "url": "https://example.org/ends"},
        {"spdx_id": "Other#2", "name": "Not the second", "url": "https://example.org/other2"},
        {"spdx_id": "Other", "name": "Other", "url": "https://example.org/other"},
        {"spdx_id": None, "name": text(), "url": text()},
        {"spdx_id": text(), "name": text(), "url": text()},
    ]
    return rnd.choice(pool)


def _random_answer(seed: int) -> dict[str, Any]:
    """Make an answer of random providers, with hostile text in every free field, as the model would validate it."""
    rnd = random.Random(4513 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem"])

    chosen = [{**p, "license": _license(rnd, text)} for p in _template_providers(rnd, text)]
    # a network of a provider may have the same name as another provider's, and a provider can have none
    document = {
        "metadata": {
            "api_version": rnd.choice(["1", "2"]),
            "schema_version": rnd.choice(["1", "3"]),
            "retrieved_at": RETRIEVED,
            "producer": {
                "name": "wetterdienst",
                "version": "0.0.1",
                "repository": "https://github.com/earthobservations/wetterdienst",
                "documentation": "https://wetterdienst.eobs.org/docs",
                "doi": "10.5281/zenodo.3960624",
            },
            "counts": {
                "providers": len(chosen),
                "networks": sum(len(p["networks"]) for p in chosen),
                "parameters": rnd.choice([0, 656]),
            },
            "warnings": [
                {"code": text(), "message": text(), **({"parameter": text()} if rnd.random() < 0.5 else {})}
                for _ in range(rnd.choice([0, 0, 1, 3]))
            ],
        },
        "providers": chosen,
    }
    # the model validates it, as it does the answer of the route; its JSON is what the writer is given
    return json.loads(ProvidersAnswer.model_validate(document).model_dump_json())


def _template_providers(rnd: random.Random, text: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    """Make 0 to 6 providers whose free text is hostile; their keys are unique, as the registry's are."""
    out = []
    for index in range(rnd.randint(0, 6)):
        names = rnd.sample(["observation", "forecast", "obs", "a b", 'q"n', "x,y", "# n"], rnd.randint(0, 3))
        out.append(
            {
                "provider": f"p{index}" if rnd.random() < 0.6 else text() + str(index),
                "name_short": text(),
                "name_local": text(),
                "name_english": text(),
                "country": text(),
                "country_code": rnd.choice([None, "DE", "ZZ"]),
                "attribution": rnd.choice([None, text()]),
                "networks": [_network(rnd, name, text=text) for name in names],
            }
        )
    return out


@pytest.mark.parametrize("seed", range(40))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random providers, licences, networks and warnings, a name that is a forged line included: all come back."""
    document = _random_answer(seed)

    text, read = _round_trip(document)

    expected = _as_read({**document, "metadata": {**document["metadata"], "retrieved_at": RETRIEVED}})
    # a warning is its code as the header writes it (one word) and its text
    expected["metadata"]["warnings"] = [(_words_of_warning(c), t) for c, t in expected["metadata"]["warnings"]]
    assert read == expected
    parsed = parse(text)
    assert parsed.end == f"rows={sum(len(p['networks']) for p in document['providers'])}"
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A name, a credit line, a licence, a url and a warning come back as the text they are, and add no line."""
    document = _json(get_providers("dwd"))
    provider = document["providers"][0]
    provider.update(name_english=hostile, name_short=hostile, name_local=hostile, country=hostile, attribution=hostile)
    provider["license"] = {"spdx_id": None, "name": hostile, "url": hostile}
    provider["networks"][0].update(url=hostile, copyright=hostile)
    document["metadata"]["warnings"] = [
        {"code": hostile, "message": hostile, "parameter": hostile, "stations": [hostile]}
    ]

    text, read = _round_trip(document)

    parsed = parse(text)
    assert read["providers"][0]["name_english"] == hostile
    assert read["providers"][0]["attribution"] == hostile
    assert read["providers"][0]["license"] == {"spdx_id": None, "name": hostile, "url": hostile}
    assert read["providers"][0]["networks"][0]["url"] == hostile
    assert len(parsed.warnings()) == 1
    assert [t.heading for t in parsed.tables] == ["providers", "licenses", "networks"]
    # every line that starts a structure is the format's: the first line, the header, three headings, an end line
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 3
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert text.splitlines() == text.split("\n")[:-1]


def test_a_provider_named_as_a_forged_table_stays_one_cell() -> None:
    """The case of the issue for this tool: a provider whose name is a newline and a heading is one quoted cell."""
    document = _json(get_providers("dwd"))
    document["providers"][0]["name_english"] = "Evil\n\n## networks\nx"

    text, read = _round_trip(document)

    assert '"Evil\\n\\n## networks\\nx"' in text
    assert read["providers"][0]["name_english"] == "Evil\n\n## networks\nx"
    assert [t.heading for t in parse(text).tables] == ["providers", "licenses", "networks"]


@pytest.mark.parametrize(
    ("spdx_id", "name", "column"),
    [
        ("CC-BY-4.0", "A name", False),
        (None, "A name", False),
        ("A name", "A name", True),
        ("ends#2", "A name", True),
        ("plain#x", "A name", False),
    ],
)
def test_the_table_of_licences_has_a_column_of_identifiers_only_where_the_key_does_not_say_them(
    spdx_id: str | None, name: str, *, column: bool
) -> None:
    """The key is the identifier or, with none, the name; a column says it where that would read as another one."""
    document = _json(get_providers("dwd"))
    document["providers"][0]["license"] = {"spdx_id": spdx_id, "name": name, "url": "https://example.org/x"}

    text, read = _round_trip(document)

    assert ("spdx_id" in parse(text).table("licenses").columns) is column
    assert read["providers"][0]["license"]["spdx_id"] == spdx_id


# --- the reader ----------------------------------------------------------------------------------------------------


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """Held so that the tests above can fail: another tool's text, a bad producer line, a short row, a lost end line."""
    good, _ = _round_trip(_json(get_providers("dwd")))
    providers(parse(good))

    for bad in (
        good.replace("providers\n#", "values\n#", 1),
        good.replace("# producer: wetterdienst ", "# producer: ", 1),
        good.replace("dwd,DWD,", "dwd,", 1),
        good.replace(f"# credentials: {NONE_NEEDED}\n", ""),
        good.replace(f"# credentials: {NONE_NEEDED}", "# credentials: none needed"),
        good.replace("\n\n# end rows=13\n", "\n"),
    ):
        with pytest.raises(FormatError):
            providers(parse(bad))

    keyed, _ = _round_trip(_json(get_providers("knmi")))
    providers(parse(keyed))
    for bad in (
        keyed.replace("\n\n## credentials\n# default:", "\n\n## not-credentials\n# default:", 1),
        keyed.replace(f"# default: {DEFAULT_NOTE}\n", ""),
    ):
        with pytest.raises(FormatError):
            providers(parse(bad))
