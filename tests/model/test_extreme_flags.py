# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What makes an extreme read as flagged: the map of `model/extreme_flags.py`, held to the legends and the providers."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from tests.model.test_quality_legend import _kinds_written
from wetterdienst import Wetterdienst
from wetterdienst.model.extreme_flags import (
    EVERY_NETWORK,
    EXTREME_FLAGS,
    REASONS,
    flagged,
    number,
    reasons,
    rules_of,
    short_stamp,
)
from wetterdienst.model.quality_legend import LEGENDS
from wetterdienst.model.source_flags import SOURCE_FLAGS


def _reasons(network: str, resolution: str, flags: str | None) -> str | None:
    frame = pl.DataFrame({"quality_flags": [flags], "resolution": [resolution], "value": [1.0]})
    return frame.select(reasons(network)).item()


@pytest.mark.parametrize(
    ("network", "resolution", "flags", "reason"),
    [
        # the shared token, whoever writes it: the Environment Agency's own, Frost's and DMI's of a period not ended
        ("ea/hydrology", "daily", "Good,completeness:Incomplete", "incomplete"),
        ("metno/frost", "monthly", "0,completeness:Incomplete", "incomplete"),
        ("dmi/observation", "annual", "manual,validity:true,n:80,completeness:Incomplete", "incomplete"),
        ("ea/hydrology", "daily", "Good,completeness:Complete", None),
        ("ea/hydrology", "daily", "Good", None),
        # the core's verdict, whichever check wrote it, in any network
        ("ea/hydrology", "daily", "Suspect,suspect:source", "suspect"),
        ("dwd/observation", "daily", "3,suspect:range+stuck", "suspect"),
        ("dwd/observation", "daily", "3,rejected:range,raw:999", None),
        ("dwd/observation", "daily", "3", None),
        # a provider's estimate, in the resolutions it is written for
        ("ea/hydrology", "daily", "Estimated,completeness:Complete", "estimated"),
        ("ea/hydrology", "15_minutes", "Estimated", "estimated"),
        ("chmi/observation", "daily", "3,element:E", "estimated"),
        ("chmi/observation", "monthly", "3", None),
        ("chmi/observation", "daily", "0", None),
        ("eaufrance/hubeau", "hourly", "30", "estimated"),
        ("eaufrance/hubeau", "hourly", "20", None),
        ("eccc/observation", "monthly", "I", "incomplete"),
        ("eccc/observation", "daily", "I", None),
        # a code is the code of the flag it is written in: `3` of a plain flag is no `element:3`
        ("chmi/observation", "daily", "0,element:3", None),
        # another network's code is no code here
        ("dwd/observation", "daily", "Estimated", None),
        ("dwd/observation", "daily", "30", None),
        # the estimates of the NWCC (GH-4806): an estimate, a back estimate and an external one, and not an edit, a
        # correction or a valid value, which are no estimate; the second flag (`qa:`) is no code of the first
        ("nrcs/snotel", "daily", "K,qa:P", "estimated"),
        ("nrcs/snotel", "daily", "B,qa:A", "estimated"),
        ("nrcs/snotel", "hourly", "X,qa:R", "estimated"),
        ("nrcs/snotel", "daily", "E,qa:P", None),
        ("nrcs/snotel", "daily", "C,qa:P", None),
        ("nrcs/snotel", "daily", "V,qa:K", None),
        # several reasons are told in the order of REASONS
        ("ea/hydrology", "daily", "Estimated,completeness:Incomplete,suspect:step", "incomplete, suspect, estimated"),
    ],
)
def test_a_reading_is_flagged_for_the_reasons_the_map_gives(
    network: str, resolution: str, flags: str | None, reason: str | None
) -> None:
    """Each flag of the table of the issue, by network and resolution, and what is no flag at all."""
    assert _reasons(network, resolution, flags) == reason


def test_the_reasons_come_in_one_order() -> None:
    """The order the reasons are told in is the one the tests above expect."""
    assert REASONS == ("incomplete", "suspect", "estimated")


def test_a_reading_without_flags_or_without_a_value_is_no_flagged_extreme() -> None:
    """No flags is no doubt, and a row with no value is no extreme."""
    frame = pl.DataFrame(
        {
            "quality_flags": [None, "Estimated", "Estimated"],
            "resolution": ["daily"] * 3,
            "value": [1.0, None, 2.0],
        }
    )
    assert flagged(frame, "ea/hydrology").get_column("value").to_list() == [2.0]
    assert flagged(frame.drop("quality_flags"), "ea/hydrology").is_empty()


def test_every_network_of_the_map_is_a_network_with_a_legend() -> None:
    """A rule of a network that does not exist, or has no legend, is a rule nobody reads."""
    for network in EXTREME_FLAGS:
        if network == EVERY_NETWORK:
            continue
        assert network in LEGENDS, network
        provider, name = network.split("/")
        assert Wetterdienst.resolve(provider, name)


def test_the_resolutions_of_a_rule_exist_in_its_network() -> None:
    """A rule limited to a resolution names one the network has."""
    for network, rules in EXTREME_FLAGS.items():
        if network == EVERY_NETWORK:
            continue
        provider, name = network.split("/")
        existing = {resolution.name for resolution in Wetterdienst.resolve(provider, name).metadata}
        for rule in rules:
            assert set(rule.resolutions) <= existing, (network, sorted(set(rule.resolutions) - existing))


def test_every_code_of_the_map_is_a_code_of_the_legend_of_its_network() -> None:
    """The codes are those the reader writes (the legend is held to the readers), where the legend lists a set."""
    for network, rules in EXTREME_FLAGS.items():
        networks = [name for name in LEGENDS if name != network] if network == EVERY_NETWORK else [network]
        for rule in rules:
            for name in networks:
                kinds = {kind.kind: kind for kind in LEGENDS[name]}
                if rule.kind not in kinds:
                    # the shared token is read in every network, and only some write it
                    assert network == EVERY_NETWORK, (name, rule.kind)
                    continue
                codes = kinds[rule.kind].codes
                if codes is not None:
                    assert set(rule.codes) <= {code.code for code in codes}, (name, rule.kind, rule.codes)


def test_the_networks_that_write_the_shared_token_are_the_ones_that_legend_it() -> None:
    """A reader that writes `completeness` tells `Incomplete` in its legend, which is what the shared rule reads."""
    writers = {network for network, kinds in _kinds_written().items() if "completeness" in kinds}
    assert writers == {"dmi/observation", "ea/hydrology", "metno/frost"}
    for network in writers:
        kinds = {kind.kind: kind for kind in LEGENDS[network]}
        assert kinds["completeness"].codes is not None
        assert "Incomplete" in {code.code for code in kinds["completeness"].codes}


def test_no_code_of_the_map_is_a_verdict_the_source_check_reads_already() -> None:
    """A verdict is `suspect:source` and told by that token: a code in both would be read twice."""
    for network, rules in EXTREME_FLAGS.items():
        for rule in rules:
            for source in SOURCE_FLAGS.get(network, ()):
                if source.kind == rule.kind:
                    assert not set(rule.codes) & {code.code for code in source.codes}, (network, rule.codes)


def test_every_rule_cites_the_page_and_the_words_of_its_provider() -> None:
    """A code is in the map where the provider words it so, and the quote has the code in it."""
    for network, rules in EXTREME_FLAGS.items():
        for rule in rules:
            assert rule.url.startswith("https://"), (network, rule.codes)
            assert rule.meaning in ("incomplete", "estimated")
            for code in rule.codes:
                assert code in rule.quote, (network, code)


def test_the_rules_of_a_network_are_the_shared_ones_and_its_own() -> None:
    """`rules_of` gives the shared token first, then the network's, and only the shared ones for any other."""
    assert rules_of("dwd/observation") == EXTREME_FLAGS[EVERY_NETWORK]
    assert rules_of("ea/hydrology") == (*EXTREME_FLAGS[EVERY_NETWORK], *EXTREME_FLAGS["ea/hydrology"])
    assert rules_of("") == EXTREME_FLAGS[EVERY_NETWORK]


def test_a_value_and_a_date_are_written_as_they_read_best() -> None:
    """No exponent for a flow, no trailing zero, the day of a daily series and the minute of a finer one."""
    assert number(-135.0) == "-135"
    assert number(0.04) == "0.04"
    assert number(1234567.89) == "1234567.89"
    stamp = dt.datetime(1999, 5, 17, 9, 30, tzinfo=dt.UTC)
    assert short_stamp(stamp, "daily") == "1999-05-17"
    assert short_stamp(stamp, "monthly") == "1999-05-17"
    assert short_stamp(stamp, "10_minutes") == "1999-05-17T09:30Z"
