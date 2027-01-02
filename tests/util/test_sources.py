# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The files a request read, as `with_sources` lists them (GH-4802)."""

import ast
import copy
import datetime as dt
import hashlib
import json
import re
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import polars as pl
import pytest
from click.testing import CliRunner, Result
from fastapi.testclient import TestClient

import wetterdienst
from wetterdienst import Settings
from wetterdienst.exceptions import ExportRefusedError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui.cli import cli
from wetterdienst.util import sources
from wetterdienst.util.network import File, download_file, download_files
from wetterdienst.util.sources import UrlPolicy, collecting, note_file, source_log

DAY = dt.datetime(2024, 6, 15, tzinfo=dt.UTC)
BODY = b"station;value\n01048;1.0\n"
SECRET = "s3cr3t-value"  # noqa: S105


@pytest.mark.parametrize(
    ("url", "policy", "told"),
    [
        ("https://user:" + SECRET + "@host.org/a.zip", UrlPolicy(), "https://host.org/a.zip"),
        (f"https://host.org/a?apikey={SECRET}", UrlPolicy(), "https://host.org/a?…"),
        (f"https://host.org/a?api_key={SECRET}", UrlPolicy(public_query=True), "https://host.org/a?…"),
        (f"https://host.org/a?access_token={SECRET}", UrlPolicy(public_query=True), "https://host.org/a?…"),
        (f"https://s3.host.org/a?X-Amz-Signature={SECRET}", UrlPolicy(public_query=True), "https://s3.host.org/a?…"),
        (f"https://host.org/a?sig={SECRET}&se=1", UrlPolicy(public_query=True), "https://host.org/a?…"),
        (f"https://host.org/a#{SECRET}", UrlPolicy(), "https://host.org/a"),
        (
            f"https://opendata.aemet.es/opendata/sh/{SECRET}",
            UrlPolicy(public_paths=("/opendata/api/",)),
            "https://opendata.aemet.es/…",
        ),
        (
            f"https://opendata.aemet.es//opendata/SH/{SECRET}",
            UrlPolicy(public_paths=("/opendata/api/",)),
            "https://opendata.aemet.es/…",
        ),
        ("https://host.org/a?stationId=1&datetime=2024", UrlPolicy(), "https://host.org/a?…"),
        (
            "https://host.org/a?stationId=1&datetime=2024",
            UrlPolicy(public_query=True),
            "https://host.org/a?stationId=1&datetime=2024",
        ),
        ("file:///Users/someone/data/a.zip", UrlPolicy(), None),
        ("/Users/someone/data/a.zip", UrlPolicy(), None),
    ],
)
def test_a_url_is_told_without_what_must_never_appear(url: str, policy: UrlPolicy, told: str | None) -> None:
    """Credentials, tokens, signed links and host paths are cut."""
    with source_log(wanted=True) as log, collecting(wanted=True, policy=policy):
        note_file(File(url=url, content=BytesIO(BODY), status=200))
    assert [file.url for file in log.sources().files] == ([] if told is None else [told])
    assert log.sources().complete is (told is not None)
    assert SECRET not in repr(log.sources())


def test_no_provider_writes_a_credential_into_a_query() -> None:
    """Every query parameter a provider's code writes: none is named like a credential."""
    root = Path(wetterdienst.__file__).parent / "provider"
    names: set[str] = set()
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "\n" not in node.value:
                names.update(re.findall(r"[?&]([A-Za-z_][\w$.-]*)=", node.value))
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "urlencode":
                for argument in node.args:
                    if isinstance(argument, ast.Dict):
                        names.update(key.value for key in argument.keys if isinstance(key, ast.Constant))
    assert {"stationId", "datetime", "limit"} <= names, "the sweep finds the parameters there are"
    assert sorted(name for name in names if sources._SECRET_PARAMETER.search(name)) == []  # noqa: SLF001


class _Handler(BaseHTTPRequestHandler):
    """Serve one body, dated, at every path but `/gone.csv`."""

    def do_GET(self) -> None:
        """Answer a request."""
        found = not self.path.startswith("/gone")
        self.send_response(200 if found else 404)
        self.send_header("Content-Length", str(len(BODY) if found else 0))
        self.send_header("Last-Modified", "Mon, 03 Jun 2024 08:00:00 GMT")
        self.end_headers()
        if found:
            self.wfile.write(BODY)

    def log_message(self, *_args: object) -> None:
        """Say nothing."""


@pytest.fixture
def server() -> Generator[str]:
    """Give the address of a local server."""
    served = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=served.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{served.server_port}"
    served.shutdown()
    served.server_close()


def test_downloads_are_noted_only_where_they_are_asked_for(server: str, tmp_path: Path) -> None:
    """A download, one from the cache, one of the pool's threads and a 404, and none outside a log."""
    url, gone = f"{server}/a.csv", f"{server}/gone.csv"
    download_file(url, tmp_path, ttl=CacheExpiry.METAINDEX)
    with source_log(wanted=True) as log:
        with collecting(wanted=True, policy=UrlPolicy()):
            download_files([url, gone], tmp_path, ttl=CacheExpiry.METAINDEX)
        download_file(url, tmp_path, ttl=CacheExpiry.METAINDEX)
    gone_, read = sorted(log.sources().files, key=lambda file: file.status)
    assert (gone_.url, gone_.status, gone_.sha256, gone_.bytes) == (gone, "not_found", None, None)
    assert (read.url, read.status, read.from_cache) == (url, "read", True)
    assert read.sha256 == hashlib.sha256(BODY).hexdigest()
    assert read.bytes == len(BODY)
    assert read.last_modified == dt.datetime(2024, 6, 3, 8, tzinfo=dt.UTC)
    assert read.fetched_at is not None


@pytest.fixture
def served(server: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    """Give the file of a local server that the values of a station are read from."""
    url = f"{server}/01048.csv"

    def collect(_self: DwdObservationValues, station_id: str, datasets: list[DatasetModel]) -> pl.DataFrame:
        download_file(url, tmp_path).raise_if_exception()
        return pl.DataFrame(
            {
                "station_id": [station_id],
                "resolution": [datasets[0].resolution.name],
                "dataset": [datasets[0].name],
                "parameter": ["tmk"],
                "timestamp": [DAY],
                "value": [1.0],
                "quality": [None],
            },
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_data", collect)
    stations = pl.DataFrame(
        {
            "resolution": ["daily"],
            "dataset": ["climate_summary"],
            "station_id": ["01048"],
            "start_timestamp": [dt.datetime(1930, 1, 1, tzinfo=dt.UTC)],
            "end_timestamp": [dt.datetime(2026, 1, 1, tzinfo=dt.UTC)],
            "height": [100.0],
            "latitude": [51.1],
            "longitude": [13.7],
            "name": ["Dresden"],
            "state": ["Sachsen"],
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: stations.lazy())
    return url


def _values(**settings: object) -> object:
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=DAY,
        end=DAY,
        **settings,
    )
    return request.filter_by_station_id("01048").values()


def test_results_of_the_library_name_their_files(served: str) -> None:
    """`values`, `query` and `statistics` name them where asked, and hold None where not."""
    from wetterdienst.options import Options  # noqa: PLC0415

    assert _values().all().sources is None
    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    for result in (values.all(), *values.query(), values.statistics("mean")):
        assert [file.url for file in result.sources.files] == [served]
        assert result.sources.complete
    assert [file.url for file in values.all().statistics("mean").sources.files] == [served]
    assert values.all() == values.all()


def test_a_file_held_in_memory_is_named_by_every_answer_made_from_it(
    served: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reader that reads a file once names it in a second walk too; a reader that names none is not complete."""
    from wetterdienst.options import Options  # noqa: PLC0415

    collect = DwdObservationValues._collect_station_data  # noqa: SLF001
    held: dict[str, pl.DataFrame] = {}

    def memoized(self: DwdObservationValues, station_id: str, datasets: list[DatasetModel]) -> pl.DataFrame:
        if station_id not in held:
            held[station_id] = collect(self, station_id, datasets)
        return held[station_id]

    monkeypatch.setattr(DwdObservationValues, "_collect_station_data", memoized)
    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    for result in (values.all(), values.all(), *values.query()):
        assert [file.url for file in result.sources.files] == [served]
        assert result.sources.complete
    # a reader that never read it, as the memo outlives this one
    other = _values(options=Options(with_sources=True))
    for result in (other.all(), *other.query()):
        assert result.sources.files == ()
        assert not result.sources.complete


def test_a_file_found_unreadable_stays_so_and_a_changed_one_is_listed_twice() -> None:
    """A second read of the same body does not undo the finding; another body under the URL is another entry."""
    with source_log(wanted=True) as log, collecting(wanted=True, policy=UrlPolicy()):
        url = "https://host.org/a"
        note_file(File(url=url, content=BytesIO(BODY), status=200))
        sources.note_unreadable(url)
        note_file(File(url=url, content=BytesIO(BODY), status=200))
        note_file(File(url=url, content=BytesIO(b"other"), status=200))
    assert sorted(file.status for file in log.sources().files) == ["read", "unreadable"]


def test_a_retry_that_succeeds_leaves_no_gap_and_a_reader_can_still_be_copied(served: str) -> None:
    """A failed download gives way to the body that arrived; the log does not keep a reader from being copied."""
    from wetterdienst.options import Options  # noqa: PLC0415

    with source_log(wanted=True) as log, collecting(wanted=True, policy=UrlPolicy()):
        note_file(File(url=served, content=ValueError("429"), status=429))
        note_file(File(url=served, content=BytesIO(BODY), status=200))
    assert [file.status for file in log.sources().files] == ["read"]
    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    values.all()
    assert [file.url for file in copy.deepcopy(values).all().sources.files] == [served]


def test_the_rest_api_lists_the_sources(served: str) -> None:
    """JSON lists them when asked; another format is refused; the host's environment adds none."""
    from wetterdienst.ui.restapi import app  # noqa: PLC0415

    client = TestClient(app)
    params = {
        "provider": "dwd",
        "network": "observation",
        "parameters": "daily/climate_summary/temperature_air_mean_2m",
        "stations": "01048",
        "timestamp": "2024-06-15",
    }
    for route, extra in (("values", {}), ("statistics", {"aggregate": "mean"})):
        plain = client.get(f"/api/v1/{route}", params=params | extra).json()["metadata"]
        assert "sources" not in plain
        assert "sources_complete" not in plain
        block = client.get(f"/api/v1/{route}", params=params | extra | {"with_sources": True}).json()["metadata"]
        assert [file["url"] for file in block["sources"]] == [served]
        assert block["sources_complete"] is True
        for format_ in ("csv", "compact", "ndjson"):
            response = client.get(f"/api/v1/{route}", params=params | extra | {"with_sources": True, "format": format_})
            assert response.status_code in {400, 422}, format_
            assert "with_sources" in json.dumps(response.json())


def test_no_tool_takes_with_sources() -> None:
    """The parameter is not in the input schema of any MCP tool."""
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui import restapi  # noqa: PLC0415
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def tools() -> list:
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    listed = asyncio.run(tools())
    assert {"values", "statistics", "interpolate", "summarize"} <= {tool.name for tool in listed}
    assert "with_sources" not in json.dumps([tool.input_schema for tool in listed])

    async def call() -> str:
        async with Client(build_mcp_server(restapi.app)) as client:
            arguments = {"provider": "dwd", "network": "observation", "parameters": "daily/kl", "with_sources": True}
            result = await client.call_tool("values", arguments, raise_on_error=False)
            assert result.is_error
            return result.content[0].text

    assert asyncio.run(call()).startswith("with_sources is not an argument of values")


#: targets that have no place for the list
_DROPPING = [
    "file://{dir}/a.csv",
    "file://{dir}/a.CSV",
    "file://{dir}/a.xlsx",
    "file://{dir}/a.json",
    "file://{dir}/a.jsonl",
    "file://{dir}/a.geojson",
    "file://{dir}/a.feather",
    "duckdb:///{dir}/a.duckdb?table=weather",
    "sqlite:///{dir}/a.sqlite?table=weather",
    "crate://localhost/?table=weather",
    "influxdb://localhost/?database=dwd&table=weather",
    "influxdb3://localhost/?database=dwd&table=weather",
    "postgresql://localhost/dwd?table=weather",
]


def _block_of(path: Path) -> dict:
    """Give the `metadata` block that a self-describing file holds."""
    if path.suffix == ".parquet":
        return json.loads(pl.read_parquet_metadata(path)["wetterdienst_metadata"])
    import xarray as xr  # noqa: PLC0415

    group = "climate_summary"
    with xr.open_zarr(path, group=group) if path.suffix == ".zarr" else xr.open_dataset(path, group=group) as dataset:
        return json.loads(dataset.attrs["wetterdienst_metadata"])


@pytest.mark.parametrize("target", _DROPPING)
@pytest.mark.usefixtures("served")
def test_to_target_refuses_a_target_that_drops_the_list(target: str, tmp_path: Path) -> None:
    """A result and the walk over the stations refuse it, and write nothing; the walk before any download."""
    from wetterdienst.options import Options  # noqa: PLC0415

    target = target.format(dir=tmp_path / "out")
    (tmp_path / "out").mkdir()
    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    result = values.all()
    for write in (result.to_target, values.to_target):
        with pytest.raises(ExportRefusedError, match="no place for the list"):
            write(target)
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("name", ["a.parquet", "a.nc", "a.zarr"])
def test_a_self_describing_file_holds_the_list(served: str, name: str, tmp_path: Path) -> None:
    """Parquet, NetCDF and Zarr hold it without `with_metadata`, from a result and from the walk."""
    from wetterdienst.options import Options  # noqa: PLC0415

    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    for write, path in ((values.all().to_target, tmp_path / name), (values.to_target, tmp_path / f"walk-{name}")):
        write(f"file://{path}")
        assert [file["url"] for file in _block_of(path)["sources"]] == [served]


@pytest.mark.parametrize("name", ["a.csv", "a.xlsx", "a.json", "a.feather"])
def test_a_bare_file_holds_the_list_beside_it(served: str, name: str, tmp_path: Path) -> None:
    """With `with_metadata` the sidecar holds it, so the target is taken."""
    from wetterdienst.options import Options  # noqa: PLC0415

    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    values.all().to_target(f"file://{tmp_path / name}", with_metadata=True)
    block = json.loads((tmp_path / f"{name}.metadata.json").read_text(encoding="utf-8"))
    assert [file["url"] for file in block["sources"]] == [served]


def _cli(*args: str) -> Result:
    return CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--stations=01048",
            "--timestamp=2024-06-15",
            *args,
        ],
    )


@pytest.mark.usefixtures("served")
@pytest.mark.parametrize("target", _DROPPING)
def test_the_command_line_refuses_it_before_any_download(
    target: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Exit 1 with the reason, no station read and nothing written."""

    def collect(*_: object) -> pl.DataFrame:
        msg = "a download was started"
        raise AssertionError(msg)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_data", collect)
    monkeypatch.setattr(DwdObservationRequest, "_all", collect)
    (tmp_path / "out").mkdir()
    result = _cli("--with-sources", f"--target={target.format(dir=tmp_path / 'out')}")
    assert result.exit_code == 1, result.output
    assert "no place for the list" in caplog.text
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize(
    ("name", "args"), [("a.parquet", ()), ("a.csv", ("--with-metadata",)), ("a.json", ("--with-metadata",))]
)
def test_the_command_line_writes_the_list(served: str, name: str, args: tuple[str, ...], tmp_path: Path) -> None:
    """The file, or the one beside it, names the file read."""
    result = _cli("--with-sources", f"--target=file://{tmp_path / name}", *args)
    assert result.exit_code == 0, result.output
    if args:
        block = json.loads((tmp_path / f"{name}.metadata.json").read_text(encoding="utf-8"))
    else:
        block = _block_of(tmp_path / name)
    assert [file["url"] for file in block["sources"]] == [served]


@pytest.mark.parametrize("command", ["values", "interpolate", "summarize"])
def test_the_variable_is_refused_before_any_download_too(
    command: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """`WD_TS_WITH_SOURCES` asks for the list as the option does."""

    def collect(*_: object, **__: object) -> None:
        msg = "a download was started"
        raise AssertionError(msg)

    monkeypatch.setenv("WD_TS_WITH_SOURCES", "true")
    monkeypatch.setattr(DwdObservationRequest, "_all", collect)
    where = ["--stations=01048"] if command == "values" else ["--station=01048"]
    result = CliRunner().invoke(
        cli,
        [
            command,
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            *where,
            "--timestamp=2024-06-15",
            f"--target=file://{tmp_path / 'a.csv'}",
        ],
    )
    assert result.exit_code == 1, result.output
    assert "no place for the list" in caplog.text
    assert not (tmp_path / "a.csv").exists()


@pytest.mark.usefixtures("served")
@pytest.mark.parametrize("name", ["a.parquet", "a.nc"])
def test_a_result_with_no_provider_to_describe_is_refused(
    name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A request class of one's own has no block, so a self-describing file would drop the list."""
    from wetterdienst.options import Options  # noqa: PLC0415

    result = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True)).all()
    monkeypatch.setattr(wetterdienst.Wetterdienst, "_network_of", classmethod(lambda *_: ""))
    with pytest.raises(ExportRefusedError, match="no place for the list"):
        result.to_target(f"file://{tmp_path / name}")
    assert not (tmp_path / name).exists()


@pytest.mark.usefixtures("served")
def test_the_walk_says_how_to_keep_the_list(tmp_path: Path) -> None:
    """It takes no `with_metadata`, so it names the call that does."""
    from wetterdienst.options import Options  # noqa: PLC0415

    values = _values(options=Options(with_sources=True), settings=Settings(cache_disable=True))
    with pytest.raises(ExportRefusedError, match=re.escape("values().all().to_target(..., with_metadata=True)")):
        values.to_target(f"file://{tmp_path / 'a.csv'}")
