# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the DWD CAP weather-alerts request/result API."""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Wetterdienst
from wetterdienst.exceptions import (
    DownloadError,
    InvalidTimeIntervalError,
    MetaFileFormatError,
    MetaFileNotFoundError,
    RequestError,
)
from wetterdienst.provider.dwd.alerts import (
    DwdWeatherAlertGranularity,
    DwdWeatherAlertLanguage,
    DwdWeatherAlertRequest,
    DwdWeatherAlertResult,
)
from wetterdienst.provider.dwd.alerts.api import _SCHEMA

from .stubs import CAP_MUL, CAP_MUL_LANGUAGES, CAP_MUL_PARAMETERS, serve_snapshot
from .test_parser import CAP_XML

if TYPE_CHECKING:
    from pathlib import Path

UTC = ZoneInfo("UTC")
_URL = "https://opendata.dwd.de/weather/alerts/cap/COMMUNEUNION_DWD_STAT/snapshot.zip"


def test_registry_resolves_dwd_alerts() -> None:
    """Verify the provider is registered and resolvable via the Wetterdienst factory."""
    assert Wetterdienst.resolve_standalone("dwd", "alerts") is DwdWeatherAlertRequest


def test_url_community_english_default() -> None:
    """Verify the default request targets the community LATEST English snapshot."""
    request = DwdWeatherAlertRequest()
    assert request.granularity is DwdWeatherAlertGranularity.COMMUNITY
    assert request.language is DwdWeatherAlertLanguage.ENGLISH
    assert request.url == (
        "https://opendata.dwd.de/weather/alerts/cap/COMMUNEUNION_DWD_STAT/"
        "Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_COMMUNEUNION_EN.zip"
    )


def test_url_district_german() -> None:
    """Verify the district/German request targets the correct snapshot."""
    request = DwdWeatherAlertRequest(granularity="district", language="de")
    assert request.url == (
        "https://opendata.dwd.de/weather/alerts/cap/DISTRICT_DWD_STAT/"
        "Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_DISTRICT_DE.zip"
    )


def test_dateless_request_resolves_to_latest() -> None:
    """Verify a request without a date resolves to the LATEST alias with an unknown production time."""
    url, snapshot = DwdWeatherAlertRequest()._resolve_snapshot()  # noqa: SLF001
    assert url.endswith("Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_COMMUNEUNION_EN.zip")
    assert snapshot is None


def test_date_parsing_assumes_utc() -> None:
    """Verify naive date input is interpreted as UTC and tz-aware input is converted to UTC."""
    naive = DwdWeatherAlertRequest(timestamp="2026-07-26T10:00:00")
    assert naive.timestamp == dt.datetime(2026, 7, 26, 10, 0, tzinfo=UTC)
    aware = DwdWeatherAlertRequest(timestamp="2026-07-26T12:00:00+02:00")
    assert aware.timestamp == dt.datetime(2026, 7, 26, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_date_means_latest(value: str) -> None:
    """Verify an empty/whitespace date string is treated as 'latest' (None), not an invalid date."""
    request = DwdWeatherAlertRequest(timestamp=value)
    assert request.timestamp is None
    url, snapshot = request._resolve_snapshot()  # noqa: SLF001
    assert url.endswith("_COMMUNEUNION_EN.zip")
    assert snapshot is None


def _fake_listing(*timestamps: str) -> list[dict[str, str]]:
    return [
        {
            "name": (
                "https://opendata.dwd.de/weather/alerts/cap/COMMUNEUNION_DWD_STAT/"
                f"Z_CAP_C_EDZW_{ts}_PVW_STATUS_PREMIUMDWD_COMMUNEUNION_EN.zip"
            ),
            "type": "file",
        }
        for ts in timestamps
    ]


def test_resolve_snapshot_selects_newest_at_or_before_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify the newest snapshot produced at or before the requested date is chosen."""
    listing = _fake_listing("20260726100000", "20260726103220", "20260726110000")
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.list_remote_directory_fsspec", lambda *_a, **_k: listing)

    request = DwdWeatherAlertRequest(timestamp="2026-07-26T10:45:00")
    url, snapshot = request._resolve_snapshot()  # noqa: SLF001
    assert snapshot == dt.datetime(2026, 7, 26, 10, 32, 20, tzinfo=UTC)
    assert url.endswith("Z_CAP_C_EDZW_20260726103220_PVW_STATUS_PREMIUMDWD_COMMUNEUNION_EN.zip")


def test_resolve_snapshot_before_window_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify a date older than the whole rolling window raises a helpful error."""
    listing = _fake_listing("20260726100000", "20260726110000")
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.list_remote_directory_fsspec", lambda *_a, **_k: listing)

    request = DwdWeatherAlertRequest(timestamp="2026-07-01T00:00:00")
    with pytest.raises(ValueError, match="rolling ~48-hour window"):
        request._resolve_snapshot()  # noqa: SLF001


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("community", DwdWeatherAlertGranularity.COMMUNITY),
        ("communeunion", DwdWeatherAlertGranularity.COMMUNITY),
        ("gemeinde", DwdWeatherAlertGranularity.COMMUNITY),
        ("DISTRICT", DwdWeatherAlertGranularity.DISTRICT),
        ("landkreis", DwdWeatherAlertGranularity.DISTRICT),
    ],
)
def test_granularity_parsing(value: str, expected: DwdWeatherAlertGranularity) -> None:
    """Verify granularity aliases are accepted case-insensitively."""
    assert DwdWeatherAlertRequest(granularity=value).granularity is expected


def test_invalid_granularity_raises() -> None:
    """Verify an unknown granularity is rejected as a `RequestError`, still a `ValueError` (GH-2985)."""
    with pytest.raises(RequestError, match="granularity") as raised:
        DwdWeatherAlertRequest(granularity="bogus")
    assert isinstance(raised.value, ValueError)


def test_invalid_language_raises() -> None:
    """Verify an unknown language is rejected as a `RequestError`, still a `ValueError` (GH-2985)."""
    with pytest.raises(RequestError, match="language") as raised:
        DwdWeatherAlertRequest(language="it")
    assert isinstance(raised.value, ValueError)


def test_a_timestamp_that_does_not_parse_is_a_request_error() -> None:
    """A date that is no ISO 8601 is a `RequestError`, still a `ValueError`, not taken for a defect (GH-2985)."""
    with pytest.raises(RequestError, match="yesterday") as raised:
        DwdWeatherAlertRequest(timestamp="yesterday")
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize(
    ("cap", "cause"),
    [
        pytest.param(b"<alert><sent>0001-01-01T00:00:00+01:00</sent></alert>", OverflowError, id="overflow"),
        pytest.param(b"<alert><sent>not-a-time</sent></alert>", ValueError, id="time"),
        pytest.param(b"<alert><sent>", SyntaxError, id="xml"),
    ],
)
def test_query_wraps_an_alert_the_parser_cannot_read(
    monkeypatch: pytest.MonkeyPatch, cap: bytes, cause: type[Exception]
) -> None:
    """A snapshot the parser cannot read is a `MetaFileFormatError`, the feed's fault (GH-2985)."""
    from wetterdienst.util.network import File  # noqa: PLC0415

    zipped = _make_zip(cap)

    def fake_download(*_a: object, **_k: object) -> File:
        return File(url="http://x", content=zipped, status=200)

    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.download_file", fake_download)
    with pytest.raises(MetaFileFormatError, match="does not expect") as raised:
        DwdWeatherAlertRequest().query()
    assert isinstance(raised.value.__cause__, cause)


def _make_zip(*files: bytes) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for index, content in enumerate(files):
            archive.writestr(f"alert_{index}.xml", content)
    buffer.seek(0)
    return buffer


def test_parse_archive_builds_dataframe() -> None:
    """Verify an archive of CAP files is flattened into the schema-conformant DataFrame."""
    alerts = DwdWeatherAlertRequest._parse_archive(_make_zip(CAP_XML, CAP_XML), _URL)  # noqa: SLF001
    df = DwdWeatherAlertRequest._build_dataframe(alerts)  # noqa: SLF001
    assert df.height == 2
    assert df.schema == pl.Schema(_SCHEMA)
    assert df["event"].to_list() == ["gale-force gusts", "gale-force gusts"]
    assert df["warncell_ids"].to_list()[0] == ["809272121", "809276148"]
    # nested fields are JSON-encoded in the frame
    assert json.loads(df["parameters"][0]) == [
        {"name": "gusts", "value": "65-75 [km/h]"},
        {"name": "wind direction", "value": "west"},
    ]
    assert json.loads(df["geometry"][0])["type"] == "MultiPolygon"


def test_empty_archive_yields_empty_frame() -> None:
    """Verify an empty snapshot (no active warnings) produces an empty, schema-conformant frame."""
    df = DwdWeatherAlertRequest._build_dataframe(DwdWeatherAlertRequest._parse_archive(_make_zip(), _URL))  # noqa: SLF001
    assert df.is_empty()
    assert df.schema == pl.Schema(_SCHEMA)


def test_query_wraps_download_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify a download failure (e.g. a 404 from a rolled-off snapshot) is a `DownloadError` (GH-2985)."""
    from wetterdienst.util.network import File  # noqa: PLC0415

    def fake_download(*_a: object, **_k: object) -> File:
        return File(url="http://x", content=FileNotFoundError("404"), status=404)

    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.download_file", fake_download)
    with pytest.raises(DownloadError, match="Failed to download http://x: 404") as raised:
        DwdWeatherAlertRequest().query()
    assert isinstance(raised.value.__cause__, FileNotFoundError)


def test_query_raises_no_internet_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify a missing connection is the `NoInternetError` naming the URL, not wrapped as a plain OSError (GH-2640)."""
    from wetterdienst.exceptions import NoInternetError  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    error = NoInternetError("No internet connection: could not reach http://x")

    def fake_download(*_a: object, **_k: object) -> File:
        return File(url="http://x", content=error, status=503)

    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.download_file", fake_download)
    with pytest.raises(NoInternetError) as raised:
        DwdWeatherAlertRequest().query()
    assert raised.value is error


def test_query_wraps_bad_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify a non-zip 200 body becomes a `DownloadError` instead of a raw BadZipFile (GH-2985)."""
    from wetterdienst.util.network import File  # noqa: PLC0415

    def fake_download(*_a: object, **_k: object) -> File:
        return File(url="http://x", content=io.BytesIO(b"<html>error</html>"), status=200)

    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.download_file", fake_download)
    with pytest.raises(DownloadError, match="not a valid zip archive"):
        DwdWeatherAlertRequest().query()


def test_result_formats_round_trip() -> None:
    """Verify to_dict/to_geojson/to_csv render the parsed alerts consistently."""
    alerts = DwdWeatherAlertRequest._parse_archive(_make_zip(CAP_XML), _URL)  # noqa: SLF001
    df = DwdWeatherAlertRequest._build_dataframe(alerts)  # noqa: SLF001
    snapshot = dt.datetime(2026, 7, 26, 8, 0, tzinfo=UTC)
    result = DwdWeatherAlertResult(
        df,
        granularity=DwdWeatherAlertGranularity.COMMUNITY,
        language=DwdWeatherAlertLanguage.ENGLISH,
        snapshot=snapshot,
    )

    data = result.to_dict()
    assert data["snapshot"] == "2026-07-26T08:00:00.000000+00:00"
    assert len(data["alerts"]) == 1
    alert = data["alerts"][0]
    assert alert["event"] == "gale-force gusts"
    assert alert["geometry"]["type"] == "MultiPolygon"
    assert alert["parameters"] == [
        {"name": "gusts", "value": "65-75 [km/h]"},
        {"name": "wind direction", "value": "west"},
    ]
    # timestamps are serialised as ISO strings
    assert alert["sent"].startswith("2026-07-26T07:23:00")

    fc = json.loads(result.to_geojson())
    assert fc["type"] == "FeatureCollection"
    assert fc["snapshot"] == "2026-07-26T08:00:00.000000+00:00"
    feature = fc["features"][0]
    assert feature["geometry"]["type"] == "MultiPolygon"
    assert "geometry" not in feature["properties"]
    assert feature["properties"]["event"] == "gale-force gusts"

    csv = result.to_csv()
    header, first = csv.splitlines()[0], csv.splitlines()[1]
    assert "warncell_ids" in header
    # list column is comma-joined for CSV
    assert "809272121,809276148" in first
    # a stamp is written as in the JSON, not in the form `write_csv` gives a datetime
    assert alert["sent"] in first


def test_to_format_invalid_raises() -> None:
    """Verify an unsupported output format is rejected."""
    result = DwdWeatherAlertResult(
        pl.DataFrame(schema=_SCHEMA),
        granularity=DwdWeatherAlertGranularity.COMMUNITY,
        language=DwdWeatherAlertLanguage.ENGLISH,
    )
    with pytest.raises(ValueError, match="format"):
        result.to_format("xml")


@pytest.mark.remote
@pytest.mark.parametrize("granularity", ["community", "district"])
def test_query_live_snapshot(granularity: str) -> None:
    """Verify a live snapshot downloads and parses into the expected schema.

    The number of active warnings is weather-dependent (possibly zero), so only structural
    invariants are asserted.
    """
    result = DwdWeatherAlertRequest(granularity=granularity).query()
    assert result.df.schema == pl.Schema(_SCHEMA)
    assert result.snapshot is None
    for alert in result.to_dict()["alerts"]:
        assert alert["alert_id"]
        geometry = alert["geometry"]
        if geometry is not None:
            assert geometry["type"] == "MultiPolygon"
            assert geometry["coordinates"]


@pytest.mark.remote
def test_query_live_timestamped_snapshot() -> None:
    """Verify selecting a snapshot from the rolling window returns a snapshot at or before the date."""
    target = dt.datetime.now(UTC) - dt.timedelta(hours=6)
    result = DwdWeatherAlertRequest(granularity="district", timestamp=target).query()
    assert result.df.schema == pl.Schema(_SCHEMA)
    assert result.snapshot is not None
    assert result.snapshot <= target


@pytest.mark.remote
def test_query_live_date_before_window_raises() -> None:
    """Verify a date older than the rolling window raises a helpful error against the live listing."""
    with pytest.raises(ValueError, match="rolling ~48-hour window"):
        DwdWeatherAlertRequest(timestamp="2000-01-01T00:00:00").query()


def test_resolve_snapshot_before_window_is_the_dates(monkeypatch: pytest.MonkeyPatch) -> None:
    """A date before the window raises a typed refusal of the date, still a `ValueError` (GH-2294)."""
    listing = _fake_listing("20260726100000", "20260726110000")
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.list_remote_directory_fsspec", lambda *_a, **_k: listing)

    request = DwdWeatherAlertRequest(timestamp="2026-07-01T00:00:00")
    with pytest.raises(InvalidTimeIntervalError, match="earliest available is 2026-07-26T10:00:00"):
        request._resolve_snapshot()  # noqa: SLF001


def test_resolve_snapshot_an_empty_listing_is_not_the_dates(monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing without snapshots is no date's doing, so not a refusal of it (GH-2294)."""
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.api.list_remote_directory_fsspec", lambda *_a, **_k: [])

    request = DwdWeatherAlertRequest(timestamp="2026-07-01T00:00:00")
    with pytest.raises(MetaFileNotFoundError, match="no weather-alerts snapshot listed at"):
        request._resolve_snapshot()  # noqa: SLF001


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"date": "2026-07-26T10:00:00"}, id="date"),
        pytest.param({"bogus": 1, "date": "2026-07-26T10:00:00"}, id="after-an-unknown-keyword"),
    ],
)
def test_date_is_refused_naming_timestamp(kwargs: dict[str, object]) -> None:
    """`date` was renamed to `timestamp`, and is refused by naming it, whatever else is given (GH-2438)."""
    with pytest.raises(TypeError, match=r"^date was renamed to timestamp$"):
        DwdWeatherAlertRequest(**kwargs)


def test_an_unknown_keyword_is_refused_as_python_refuses_it() -> None:
    """A keyword that was never taken is refused in Python's own words, not as a rename (GH-2438)."""
    with pytest.raises(
        TypeError, match=r"^DwdWeatherAlertRequest\.__init__\(\) got an unexpected keyword argument 'bogus'$"
    ):
        DwdWeatherAlertRequest(bogus=1)


def _result_of_alerts_sent(*sent: str) -> DwdWeatherAlertResult:
    """Give the result of a snapshot whose warnings were each sent when the text says (one CAP message each)."""
    messages = [CAP_XML.replace(b"2026-07-26T09:23:00+02:00", stamp.encode()) for stamp in sent]
    df = DwdWeatherAlertRequest._build_dataframe(  # noqa: SLF001
        DwdWeatherAlertRequest._parse_archive(_make_zip(*messages), _URL)  # noqa: SLF001
    )
    return DwdWeatherAlertResult(
        df, granularity=DwdWeatherAlertGranularity.COMMUNITY, language=DwdWeatherAlertLanguage.ENGLISH
    )


def test_the_alerts_are_dated_by_the_newest_sent_of_them() -> None:
    """The date of the answer is the newest `sent` of the warnings in it, in UTC, whichever zone DWD wrote it in."""
    result = _result_of_alerts_sent(
        "2026-07-26T09:23:00+02:00", "2026-07-26T08:00:00+00:00", "2026-07-25T23:59:00+00:00"
    )

    assert result.data_updated_at == dt.datetime(2026, 7, 26, 8, 0, tzinfo=UTC)


def test_a_snapshot_without_a_warning_has_no_date() -> None:
    """No warning says nothing of when it was updated: null, never the time of the request."""
    assert _result_of_alerts_sent().data_updated_at is None


# --- the further <info> blocks of a message: the other languages of `mul` (GH-3801) --------------------------------


def test_a_mul_snapshot_keeps_every_language_of_an_alert_in_its_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `mul` message is one row of the first (German) language, with the seven others as its `translations`."""
    serve_snapshot(monkeypatch, CAP_MUL)
    result = DwdWeatherAlertRequest(language="mul").query()

    assert result.df.schema == pl.Schema(_SCHEMA)
    assert result.df.height == 1
    assert result.df["language"].to_list() == ["de-DE"]
    assert result.df.columns[-1] == "translations"
    alert = result.to_dict()["alerts"][0]
    assert alert["event"] == "NEBEL"
    assert [t["language"] for t in alert["translations"]] == CAP_MUL_LANGUAGES[1:]
    assert alert["translations"][0] == {
        "language": "en",
        "event": "fog",
        "headline": "Official WARNING of FOG",
        "description": alert["translations"][0]["description"],
        "instruction": alert["translations"][0]["instruction"],
    }
    # in the frame they are JSON text, as `parameters` is
    assert json.loads(result.df["translations"][0]) == alert["translations"]


def test_every_format_of_a_mul_snapshot_has_the_translations(monkeypatch: pytest.MonkeyPatch) -> None:
    """`to_dict`, `to_json`, GeoJSON and CSV each hold the seven further languages, and the CSV is still one row."""
    serve_snapshot(monkeypatch, CAP_MUL)
    result = DwdWeatherAlertRequest(language="mul").query()
    translations = result.to_dict()["alerts"][0]["translations"]

    assert json.loads(result.to_json())["alerts"][0]["translations"] == translations
    feature = result.to_ogc_feature_collection()["features"][0]
    assert feature["properties"]["translations"] == translations
    assert "geometry" not in feature["properties"]
    assert json.loads(result.to_geojson())["features"][0]["properties"]["translations"] == translations
    assert json.loads(result.to_format("JSON", with_metadata=True))["alerts"][0]["translations"] == translations

    csv = pl.read_csv(io.StringIO(result.to_csv()), infer_schema=False)
    assert csv.height == 1
    assert csv.columns == list(_SCHEMA)
    assert json.loads(csv["translations"][0]) == translations


def test_a_single_language_snapshot_has_empty_translations(monkeypatch: pytest.MonkeyPatch) -> None:
    """An answer of one language says so with `[]`, a few bytes, in the JSON, the GeoJSON and (as text) the CSV."""
    serve_snapshot(monkeypatch, CAP_XML)
    result = DwdWeatherAlertRequest().query()

    assert result.to_dict()["alerts"][0]["translations"] == []
    assert result.to_ogc_feature_collection()["features"][0]["properties"]["translations"] == []
    csv = pl.read_csv(io.StringIO(result.to_csv()), infer_schema=False)
    assert csv["translations"].to_list() == ["[]"]


def test_a_translation_with_other_parameters_has_them_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """A unit DWD writes in the language's script: that translation has the `parameters`, all of them (GH-5428)."""
    serve_snapshot(monkeypatch, CAP_MUL_PARAMETERS)
    alert = DwdWeatherAlertRequest(granularity="district", language="mul").query().to_dict()["alerts"][0]

    assert alert["parameters"] == [
        {"name": "gusts", "value": "~65 [km/h]"},
        {"name": "hail", "value": "<2 [cm]"},
        {"name": "direction of approach", "value": "west"},
    ]
    assert {t["language"]: t["parameters"] for t in alert["translations"] if "parameters" in t} == {
        "ru": [
            {"name": "gusts", "value": "~65 [km/h]"},
            {"name": "hail", "value": "<2 [см]"},
            {"name": "direction of approach", "value": "west"},
        ]
    }


@pytest.mark.remote
def test_query_live_mul_snapshot() -> None:
    """Verify the live `mul` product gives each alert the seven further languages.

    They differ in the texts, and now and then in `parameters`, where DWD writes a unit in the language's script.
    """
    result = DwdWeatherAlertRequest(granularity="district", language="mul").query()
    assert result.df.schema == pl.Schema(_SCHEMA)
    for alert in result.to_dict()["alerts"]:
        assert alert["language"] == CAP_MUL_LANGUAGES[0]
        assert [t["language"] for t in alert["translations"]] == CAP_MUL_LANGUAGES[1:]
        for translation in alert["translations"]:
            assert set(translation) <= {"language", "event", "headline", "description", "instruction", "parameters"}


def test_resolve_snapshot_a_200_page_that_is_no_index_is_a_download_error_not_no_snapshot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A listing that is an outage page with a 200 is told as one (a `DownloadError`), not as no snapshot at all.

    Both are a 502 over REST, but the second said "no weather-alerts snapshot listed" for an outage (GH-3834). A real
    index with no link is still the directory without a snapshot.
    """
    from tests.nginx_stub import serving  # noqa: PLC0415
    from wetterdienst import Settings  # noqa: PLC0415
    from wetterdienst.provider.dwd.alerts import api  # noqa: PLC0415

    with serving() as server:
        monkeypatch.setattr(api, "DWD_ALERTS_BASE_URL", f"{server.base}/weather/alerts/cap")
        directory = "/weather/alerts/cap/COMMUNEUNION_DWD_STAT/"
        server.pages[directory] = ("application/json", b'{"error": "unavailable"}')
        server.pages[directory.rstrip("/")] = ("application/json", b'{"error": "unavailable"}')
        request = DwdWeatherAlertRequest(timestamp="2026-07-01T00:00:00", settings=Settings(cache_dir=str(tmp_path)))

        with pytest.raises(DownloadError, match="not the index page of a directory"):
            request._resolve_snapshot()  # noqa: SLF001

        server.pages.clear()
        server.directories[directory] = []
        with pytest.raises(MetaFileNotFoundError, match="no weather-alerts snapshot listed at"):
            request._resolve_snapshot()  # noqa: SLF001


def test_resolve_snapshot_a_directory_that_is_gone_is_a_missing_file_and_a_502(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A snapshot directory that DWD has moved (a 404) is an `UpstreamError` naming the URL, not a bare error (GH-4203).

    The listing raises a `FileNotFoundError` for it; that is a 500 over REST, where a source that cannot be read is a
    502.
    """
    from tests.nginx_stub import serving  # noqa: PLC0415
    from wetterdienst import Settings  # noqa: PLC0415
    from wetterdienst.exceptions import UpstreamError  # noqa: PLC0415
    from wetterdienst.provider.dwd.alerts import api  # noqa: PLC0415
    from wetterdienst.ui.core import failure_status  # noqa: PLC0415

    with serving() as server:
        monkeypatch.setattr(api, "DWD_ALERTS_BASE_URL", f"{server.base}/weather/alerts/cap")
        directory = "/weather/alerts/cap/COMMUNEUNION_DWD_STAT/"
        server.missing.add(directory)
        request = DwdWeatherAlertRequest(timestamp="2026-07-01T00:00:00", settings=Settings(cache_dir=str(tmp_path)))

        with pytest.raises(MetaFileNotFoundError, match="no weather-alerts directory at") as raised:
            request._resolve_snapshot()  # noqa: SLF001

    assert f"{server.base}{directory}" in str(raised.value)
    assert isinstance(raised.value.__cause__, FileNotFoundError)
    assert isinstance(raised.value, UpstreamError)
    assert failure_status(raised.value) == 502
