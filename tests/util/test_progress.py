# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the live progress bar of the library and the command line (GH-5212).

The stations and their readings are stubbed below `query()`, and the terminal is a stream that says it is one, or a
pseudo-terminal for the command line. Nothing leaves the machine.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import os
import select
import subprocess
import sys
import textwrap
import threading
import time
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from click.testing import CliRunner
from tqdm import tqdm

from wetterdienst import Settings
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.mosmix.access import KMLReader
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui.cli import cli
from wetterdienst.util import network, progress

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_STATIONS = ["00001", "00002", "00003", "00004"]
_DAYS = [dt.datetime(2021, 2, day, tzinfo=ZoneInfo("UTC")) for day in (1, 2, 3)]
_LATLON = (50.0, 8.9)


class _Terminal(io.StringIO):
    """A stderr that is a terminal."""

    encoding = "utf-8"

    def isatty(self) -> bool:
        return True


def _screen(written: str) -> list[str]:
    """Give the lines a terminal shows after what was written, the blank ones left out."""
    lines, column = [[]], 0
    for character in written:
        if character == "\r":
            column = 0
        elif character == "\n":
            lines.append([])
            column = 0
        else:
            line = lines[-1]
            line.extend(" " * (column - len(line)))
            line[column : column + 1] = [character]
            column += 1
    return [text for text in ("".join(line).rstrip() for line in lines) if text]


def _terminal(monkeypatch: pytest.MonkeyPatch) -> _Terminal:
    """Give the test a terminal as stderr: in the test, as pytest sets its capture again after the fixtures."""
    stream = _Terminal()
    monkeypatch.setattr(sys, "stderr", stream)
    return stream


@pytest.fixture
def stubbed(monkeypatch: pytest.MonkeyPatch) -> list[Callable[[str], None]]:
    """Stub the stations and their readings; what is appended to the list is called with each station read."""
    offsets = dict(zip(_STATIONS, [(-0.03, -0.03), (-0.03, 0.03), (0.03, 0.03), (0.03, -0.03)], strict=True))
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": _LATLON[0] + d_lat,
                "longitude": _LATLON[1] + d_lon,
                "elevation": 100.0,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )
    on_read: list[Callable[[str], None]] = []

    def all_(self: DwdObservationRequest) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.ALL)

    def filter_by_distance(self: DwdObservationRequest, *_args: Any, **_kwargs: Any) -> StationsResult:  # noqa: ANN401
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def collect(_self: DwdObservationValues, station_id: str, _datasets: list) -> pl.DataFrame:
        for call in on_read:
            call(station_id)
        return pl.DataFrame(
            [
                {
                    "station_id": station_id,
                    "resolution": "daily",
                    "dataset": "climate_summary",
                    "parameter": "tmk",
                    "timestamp": timestamp,
                    "value": 10.0,
                    "quality_flags": "10",
                }
                for timestamp in _DAYS
            ],
        )

    monkeypatch.setattr(DwdObservationRequest, "all", all_)
    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "_collect_station_data", collect)
    return on_read


def _request(*, show: bool = True) -> DwdObservationRequest:
    return DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=_DAYS[0],
        end=_DAYS[-1],
        settings=Settings(progress=show),
    )


def _stations(*, show: bool = True) -> StationsResult:
    return _request(show=show).all()


@pytest.mark.parametrize("show", [False, True])
def test_the_bar_counts_the_stations_and_is_gone_at_the_end(
    monkeypatch: pytest.MonkeyPatch, stubbed: list, *, show: bool
) -> None:
    """Off, nothing is written; on, the bar counts to the total and leaves a clean line."""
    terminal = _terminal(monkeypatch)
    drawn: list[list[str]] = []
    stubbed.append(lambda _station: drawn.append(_screen(terminal.getvalue())))

    result = _stations(show=show).values().all()

    assert result.df.height == len(_STATIONS) * len(_DAYS)
    assert _screen(terminal.getvalue()) == []
    if not show:
        assert terminal.getvalue() == ""
        return
    assert [screen[-1].split(" |")[0] for screen in drawn[:1]] == ["values: 0/4 stations"]
    assert "\x1b" not in terminal.getvalue()


@pytest.mark.usefixtures("stubbed")
def test_a_rank_counts_without_a_percentage(monkeypatch: pytest.MonkeyPatch) -> None:
    """A walk for a rank may end early: it says how many stations were read, and how many there are."""
    terminal = _terminal(monkeypatch)
    stations = _stations()
    object.__setattr__(stations, "_rank", 2)

    stations.values().all()

    assert "values: 0 read, up to 4 stations" in terminal.getvalue()
    assert "%" not in terminal.getvalue()


@pytest.mark.usefixtures("stubbed")
@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_an_estimate_has_one_bar_without_a_percentage(monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    """The walk of an estimate, over all its rounds, has one bar."""
    terminal = _terminal(monkeypatch)
    pytest.importorskip("utm")

    getattr(_request(), method)(latlon=_LATLON)

    assert f"{method}: 0 read, up to 4 stations" in terminal.getvalue()
    assert "%" not in terminal.getvalue()
    assert "stations: " not in terminal.getvalue()
    assert _screen(terminal.getvalue()) == []


@pytest.mark.usefixtures("stubbed")
def test_a_walk_read_by_the_caller_leaves_the_line_to_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    """Between two results the line is blank, so a walk that is not read to its end leaves no bar behind."""
    terminal = _terminal(monkeypatch)
    walk = _stations().values().query()

    next(walk)

    assert terminal.getvalue() != ""
    assert _screen(terminal.getvalue()) == []
    walk.close()
    assert _screen(terminal.getvalue()) == []
    assert progress._bars == []  # noqa: SLF001


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_the_bar_is_closed_when_a_walk_fails(
    monkeypatch: pytest.MonkeyPatch, stubbed: list, error: type[BaseException]
) -> None:
    """An error, or Ctrl-C, leaves a clean line and gives the log handlers back."""
    terminal = _terminal(monkeypatch)

    def fail(station_id: str) -> None:
        if station_id == _STATIONS[1]:
            raise error

    stubbed.append(fail)

    with pytest.raises(error):
        _stations().values().all()

    assert _screen(terminal.getvalue()) == []
    assert progress._bars == []  # noqa: SLF001
    assert "emit" not in vars(logging.lastResort)


def test_log_records_and_warnings_go_above_the_bar(monkeypatch: pytest.MonkeyPatch, stubbed: list) -> None:
    """What is written while a bar is shown keeps its own line."""
    terminal = _terminal(monkeypatch)
    handler = logging.StreamHandler(terminal)
    logging.getLogger().addHandler(handler)

    def speak(station_id: str) -> None:
        logging.getLogger("elsewhere").warning("logged at %s", station_id)

    stubbed.append(speak)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.showwarning = lambda message, *_args, **_kwargs: terminal.write(f"{message}\n")
            shown = warnings.showwarning
            stubbed.append(lambda station: warnings.warn(f"warned at {station}", stacklevel=1))
            _stations().values().all()
            assert warnings.showwarning is shown
    finally:
        logging.getLogger().removeHandler(handler)

    expected = [line for station in _STATIONS for line in (f"logged at {station}", f"warned at {station}")]
    assert [line for line in _screen(terminal.getvalue()) if " at 0000" in line] == expected
    assert not any(line.startswith("values:") for line in _screen(terminal.getvalue()))
    assert "emit" not in vars(handler)


def test_a_bar_within_a_bar_takes_the_line_and_gives_it_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """The download of a file within a walk: one line."""
    terminal = _terminal(monkeypatch)
    settings = Settings(progress=True)
    with progress.progress_bar(settings, "walk", total=2):
        with progress.progress_bar(settings, "file", stations=False, total=10) as inner:
            inner.update(5)
            (line,) = _screen(terminal.getvalue())
            assert line.startswith("file:")
        (line,) = _screen(terminal.getvalue())
        assert line.startswith("walk:")
    assert _screen(terminal.getvalue()) == []


def test_bars_closed_out_of_order_leave_a_clean_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two threads of a caller do not close in the order they opened."""
    terminal = _terminal(monkeypatch)
    settings = Settings(progress=True)
    first = progress.progress_bar(settings, "first", total=1)
    second = progress.progress_bar(settings, "second", total=1)
    first.__enter__()
    second.__enter__()

    first.__exit__(None, None, None)
    (line,) = _screen(terminal.getvalue())
    assert line.startswith("second:")
    second.__exit__(None, None, None)

    assert _screen(terminal.getvalue()) == []


@pytest.mark.usefixtures("stubbed")
def test_a_server_shows_no_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request of a server shows none, whatever the setting."""
    terminal = _terminal(monkeypatch)

    with progress.silenced_for_server():
        _stations().values().all()

    assert terminal.getvalue() == ""
    # and the program that called the server in its own process has its bars again
    _stations().values().all()
    assert "values: " in terminal.getvalue()


def test_the_rest_api_shows_no_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    """The setting is on in the server's environment, and a request of it is answered without a bar."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from wetterdienst.ui import restapi  # noqa: PLC0415

    shown = []
    original = restapi.get_glossary

    def glossary(**kwargs: Any) -> Any:  # noqa: ANN401
        shown.append(progress._is_shown(Settings()))  # noqa: SLF001
        return original(**kwargs)

    monkeypatch.setenv("WD_PROGRESS", "true")
    monkeypatch.setattr(restapi, "get_glossary", glossary)

    response = TestClient(restapi.app).get("/api/glossary")

    assert response.status_code == 200, response.text
    assert shown == [False]
    assert progress._is_shown(Settings())  # noqa: SLF001


@pytest.mark.usefixtures("stubbed")
def test_the_command_line_off_a_terminal_shows_no_bar_whatever_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where stderr is no terminal the command line writes its log lines alone."""
    monkeypatch.setenv("WD_PROGRESS", "true")

    result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--all",
            "--start=2021-02-01",
            "--end=2021-02-03",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "values: " not in result.stderr


def test_a_bar_off_the_line_stays_off_it(monkeypatch: pytest.MonkeyPatch, stubbed: list) -> None:
    """What the caller of a walk logs, warns or reads while it has a result does not bring the walk's bar back."""
    terminal = _terminal(monkeypatch)
    handler = logging.StreamHandler(terminal)
    logging.getLogger().addHandler(handler)
    try:
        for _result in _stations().values().query():
            logging.getLogger("elsewhere").warning("a line of the caller")
            _stations().values().all()
            assert [line for line in _screen(terminal.getvalue()) if "station" in line] == []
    finally:
        logging.getLogger().removeHandler(handler)

    assert _screen(terminal.getvalue()).count("a line of the caller") == len(_STATIONS)
    assert stubbed == []


@pytest.mark.parametrize("hook", ["captureWarnings", "a hook that logs"])
def test_a_warning_and_a_record_of_two_threads_do_not_wait_for_each_other(hook: str) -> None:
    """A warning that is logged and a record take the locks of the bar and of the handler: neither holds both ways.

    In a process of its own, which a deadlock would hang.
    """
    code = textwrap.dedent(
        """
        import logging, sys, threading, warnings

        from wetterdienst import Settings
        from wetterdienst.util.progress import progress_bar

        logging.basicConfig(stream=sys.stderr)
        warnings.simplefilter("always")
        if sys.argv[1] == "captureWarnings":
            logging.captureWarnings(True)
        else:
            warnings.showwarning = lambda message, *_args, **_kwargs: logging.getLogger("x").warning("%s", message)

        def warn():
            for number in range(500):
                warnings.warn(f"warning {number}")

        def record():
            for number in range(500):
                logging.getLogger("y").warning("record %s", number)

        with progress_bar(Settings(progress=True), "walk", total=1):
            threads = [threading.Thread(target=warn), threading.Thread(target=record)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        """
    )

    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code, hook], capture_output=True, text=True, check=False, timeout=120
    )

    assert done.returncode == 0, done.stderr[-2000:]


def test_an_interrupt_in_the_first_draw_leaves_no_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ctrl-C while a bar is first written: nothing of it is left to be drawn after a later one."""
    terminal = _terminal(monkeypatch)
    write = terminal.write

    def interrupted(_text: str) -> int:
        monkeypatch.setattr(terminal, "write", write)
        raise KeyboardInterrupt

    monkeypatch.setattr(terminal, "write", interrupted)

    with pytest.raises(KeyboardInterrupt), progress.progress_bar(Settings(progress=True), "walk", total=1):
        pass

    assert progress._bars == []  # noqa: SLF001
    assert progress._restores == []  # noqa: SLF001
    # tqdm releases its lock with no `finally`: held, it would stop every other thread that draws
    free: list[bool] = []

    def take() -> None:
        lock = progress._lock  # noqa: SLF001
        free.append(lock.acquire(timeout=5))
        if free[0]:
            lock.release()

    thread = threading.Thread(target=take)
    thread.start()
    thread.join()
    assert free == [True]


@pytest.mark.parametrize("meanwhile", ["a bar is closed", "a bar is opened"])
def test_no_bar_is_drawn_while_a_line_is_written(monkeypatch: pytest.MonkeyPatch, meanwhile: str) -> None:
    """Another thread may open or close a bar while a record is written: none is drawn into its line."""
    terminal = _terminal(monkeypatch)
    settings = Settings(progress=True)

    def write(message: str, *_args: object, **_kwargs: object) -> None:
        terminal.write("the ")
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        terminal.write(f"{message}\n")

    def other() -> None:
        if meanwhile == "a bar is closed":
            inner.__exit__(None, None, None)
        else:
            inner.__enter__()

    monkeypatch.setattr(warnings, "showwarning", write)
    inner = progress.progress_bar(settings, "inner", total=1)
    with progress.progress_bar(settings, "outer", total=1):
        if meanwhile == "a bar is closed":
            inner.__enter__()
        warnings.showwarning("warning", UserWarning, "file", 1)
        if meanwhile == "a bar is opened":
            inner.__exit__(None, None, None)

    assert _screen(terminal.getvalue()) == ["the warning"]


def test_a_warning_of_the_draw_itself_does_not_draw_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """Old releases of tqdm warn as they draw: taking the line for that warning would draw, and warn, without end."""
    _terminal(monkeypatch)
    shown: list[str] = []
    monkeypatch.setattr(warnings, "showwarning", lambda message, *_args, **_kwargs: shown.append(str(message)))
    format_meter = tqdm.format_meter

    def warning_meter(*args: object, **kwargs: object) -> str:
        warnings.showwarning("in a draw", UserWarning, "file", 1)
        return format_meter(*args, **kwargs)

    monkeypatch.setattr(tqdm, "format_meter", warning_meter)

    with progress.progress_bar(Settings(progress=True), "walk", total=1) as bar:
        bar.update()

    assert shown


@pytest.mark.usefixtures("stubbed")
def test_a_terminal_that_cannot_be_written_to_costs_the_bar_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """A full or broken stderr, which a log handler takes quietly too."""
    terminal = _terminal(monkeypatch)

    def refuse(_text: str) -> int:
        raise BlockingIOError

    monkeypatch.setattr(terminal, "write", refuse)

    assert not _stations().values().all().df.is_empty()
    # what a failed write leaves in the buffer fails every flush from then on, the one of the next bar among them
    monkeypatch.setattr(terminal, "flush", lambda: refuse(""))
    assert not _stations().values().all().df.is_empty()


@pytest.mark.usefixtures("stubbed")
def test_a_closed_stderr_costs_the_bar_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A program that has closed its stderr gets its data."""
    with (tmp_path / "stderr").open("w", encoding="utf-8") as closed:
        monkeypatch.setattr(sys, "stderr", closed)

    assert not _stations().values().all().df.is_empty()


def test_a_walk_left_unfinished_is_closed_in_silence_at_exit() -> None:
    """A generator that is still referred to is closed while Python shuts down, when nothing can be imported."""
    code = textwrap.dedent(
        """
        from wetterdienst import Settings
        from wetterdienst.util.progress import progress_bar

        def walk():
            with progress_bar(Settings(progress=True), "walk", total=2) as bar:
                yield bar
                yield bar

        unfinished = walk()
        next(unfinished)
        """
    )

    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, check=False, timeout=120
    )

    assert done.returncode == 0, done.stderr
    assert "Exception ignored" not in done.stderr, done.stderr


def test_a_wrapper_put_back_is_not_wrapped_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """`warnings.catch_warnings` puts back what it found, a wrapper whose bar is gone by then among it."""
    _terminal(monkeypatch)
    monkeypatch.setattr(warnings, "showwarning", warnings.showwarning)
    settings = Settings(progress=True)
    bar = progress.progress_bar(settings, "walk", total=1)
    bar.__enter__()
    with warnings.catch_warnings():
        bar.__exit__(None, None, None)
    left = warnings.showwarning

    with progress.progress_bar(settings, "walk", total=1):
        assert warnings.showwarning is left


def test_a_slow_station_stands_under_the_right_count(monkeypatch: pytest.MonkeyPatch, stubbed: list) -> None:
    """Each station is drawn: one read quickly before a slow one is not left out of the count."""
    terminal = _terminal(monkeypatch)
    during: list[str] = []

    def read(station_id: str) -> None:
        if station_id == _STATIONS[-1]:
            during.extend(_screen(terminal.getvalue()))

    stubbed.append(read)

    _stations().values().all()

    assert during[-1].startswith("values: 3/4 stations")


def test_reading_the_station_list_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station list is read before anything can be counted."""
    terminal = _terminal(monkeypatch)
    during: list[list[str]] = []
    # the list is served empty, which is an error where stations are expected (GH-5360)
    monkeypatch.setattr(DwdObservationRequest, "_expects_stations", lambda _self: False)

    def all_(_self: DwdObservationRequest) -> pl.LazyFrame:
        during.append(_screen(terminal.getvalue()))
        return pl.LazyFrame(
            schema={
                "resolution": pl.String,
                "dataset": pl.String,
                "station_id": pl.String,
                "start_timestamp": pl.Datetime(time_zone="UTC"),
                "end_timestamp": pl.Datetime(time_zone="UTC"),
                "latitude": pl.Float64,
                "longitude": pl.Float64,
                "elevation": pl.Float64,
                "name": pl.String,
                "region": pl.String,
            }
        )

    monkeypatch.setattr(DwdObservationRequest, "_all", all_)

    _request().all()

    assert during == [["reading the station list ..."]]
    assert _screen(terminal.getvalue()) == []


_BODY = b"x" * 300_000


class _File(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(_BODY)))
        self.end_headers()
        self.wfile.write(_BODY)

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(_BODY)))
        self.end_headers()

    def log_message(self, *_args: object) -> None:
        """Keep the test output free of the access log."""


@pytest.fixture
def url() -> Iterator[str]:
    """Serve 300,000 bytes on the loopback interface."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _File)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/run.kmz"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("cache", ["cached", "no cache", "cache that cannot be written"])
@pytest.mark.parametrize("show", [False, True])
def test_the_download_of_a_run_counts_its_bytes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, url: str, cache: str, *, show: bool
) -> None:
    """A cache fetches the run as it is opened and a stream is read in pieces: both are counted, neither twice."""
    terminal = _terminal(monkeypatch)
    counted: list[int] = []
    update = progress.ProgressBar.update
    monkeypatch.setattr(
        progress.ProgressBar, "update", lambda self, n=1: counted.append(n if self.shown else 0) or update(self, n)
    )
    reader = KMLReader(["1"], Settings(cache_dir=tmp_path, cache_disable=cache == "no cache", progress=show))
    if cache == "cache that cannot be written":
        storage = Path(reader._filesystem_for(url).storage[-1])  # noqa: SLF001
        monkeypatch.setitem(network._cache_dirs_unwritable_until, storage, time.monotonic() + 100)  # noqa: SLF001

    assert reader.download(url).getvalue() == _BODY

    assert _screen(terminal.getvalue()) == []
    assert ("run.kmz" in terminal.getvalue()) is show
    # a cache that cannot be written reads the file in one piece, with nothing to count on the way
    assert sum(counted) == (len(_BODY) if show and cache != "cache that cannot be written" else 0)


@pytest.mark.parametrize("variable", ["TQDM_DISABLE", "TQDM_DELAY", "TQDM_INITIAL"])
def test_what_the_environment_tells_tqdm(variable: str) -> None:
    """Off where tqdm is off, and otherwise as ever. tqdm reads these as it is imported, so in a process of its own."""
    code = textwrap.dedent(
        """
        from wetterdienst import Settings
        from wetterdienst.util.progress import progress_bar

        with progress_bar(Settings(progress=True), "walk", total=1) as bar:
            with bar.hidden():
                bar.update()
        """
    )

    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        env={**os.environ, variable: "5"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    assert done.returncode == 0, done.stderr
    if variable == "TQDM_DISABLE":
        assert done.stderr == ""
    else:
        # cleared, and counted from 0; `text=True` reads a carriage return as a newline
        assert "0/1 stations" in done.stderr
        assert done.stderr.split("\n")[-2].strip() == ""


#: a command in a process of its own that reads two "stations" with a log line of each level
_COMMAND = textwrap.dedent(
    """
    import logging
    import os

    import polars as pl

    from wetterdienst import Settings
    from wetterdienst.io.export import ExportMixin
    from wetterdienst.ui import cli as cli_module
    from wetterdienst.util.progress import progress_bar

    def glossary(**_kwargs):
        log = logging.getLogger("wetterdienst.test")
        if "TARGET" in os.environ:
            ExportMixin(df=pl.DataFrame()).to_target(os.environ["TARGET"], if_exists="skip")
        with progress_bar(Settings(), "values", total=2) as bar:
            for number in (1, 2):
                log.debug("debug %s", number)
                log.info("info %s", number)
                log.warning("warning %s", number)
                bar.update()
        return []

    cli_module.get_glossary = glossary
    cli_module.cli(prog_name="wetterdienst")
    """
)


def _in_a_terminal(*options: str, columns: int = 0) -> str:
    """Run the command with a pseudo-terminal as its stderr and give what it wrote there."""
    pty = pytest.importorskip("pty")
    master, slave = pty.openpty()
    if columns:
        termios = pytest.importorskip("termios")
        termios.tcsetwinsize(slave, (24, columns))
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", _COMMAND, "glossary", "--parameter=x", *options],
        stdout=subprocess.DEVNULL,
        stderr=slave,
    ) as process:
        os.close(slave)
        written = b""
        # not `select`, which refuses a descriptor of 1024 or more, whatever the number of them that is open
        poller = select.poll()
        poller.register(master, select.POLLIN)
        while poller.poll(120_000):
            try:
                chunk = os.read(master, 4096)
            except OSError:  # the other end is closed
                break
            if not chunk:
                break
            written += chunk
    os.close(master)
    assert process.returncode in (0, 2), written
    # the terminal turns a newline into a carriage return and a newline
    return written.decode().replace("\r\n", "\n")


def _levels(written: str) -> set[str]:
    return {level for level in ("debug", "info", "warning") if f"{level} 1" in written}


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
@pytest.mark.parametrize(("options", "said"), [([], 1), (["-v"], 1), (["-q"], 0)])
def test_a_target_that_is_skipped_is_said(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, options: list[str], said: int
) -> None:
    """A skipped write must not end in silence, except with `-q`."""
    file = tmp_path / "there.csv"
    file.write_text("old")
    monkeypatch.setenv("TARGET", f"file://{file}")

    written = _in_a_terminal(*options)

    assert written.count("nothing was written (if_exists='skip')") == said, written
    assert file.read_text() == "old"


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
@pytest.mark.parametrize(
    ("options", "bar", "levels"),
    [
        ([], True, {"warning"}),
        (["-q"], False, set()),
        (["--quiet"], False, set()),
        (["-v"], False, {"info", "warning"}),
        (["--verbose"], False, {"info", "warning"}),
        (["-vv"], False, {"debug", "info", "warning"}),
        (["-vvvv"], False, {"debug", "info", "warning"}),
        (["--debug"], False, {"debug", "info", "warning"}),
        (["-v", "--debug"], False, {"debug", "info", "warning"}),
    ],
)
def test_what_a_terminal_shows(options: list[str], *, bar: bool, levels: set[str]) -> None:
    """The bar, the levels and the options of the command line, in a pseudo-terminal."""
    written = _in_a_terminal(*options)

    assert ("values: " in written) is bar, written
    assert _levels(written) == levels, written
    if bar:
        lines = [line.split("WARNING: ")[-1] for line in _screen(written)]
        assert lines == ["warning 1", "warning 2", "No parameter matches the given filters."]


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_a_line_is_cut_to_a_narrow_terminal() -> None:
    """A line wider than the terminal wraps, and a wrapped line cannot be taken back."""
    written = _in_a_terminal(columns=15)

    drawn = [part for part in written.replace("\n", "\r").split("\r") if part.startswith("values")]
    assert drawn, written
    assert max(len(part) for part in drawn) <= 15, written


@pytest.mark.parametrize(
    "options",
    [["-q", "-v"], ["-qv"], ["-vq"], ["-q", "-vv"], ["-q", "--debug"], ["--quiet", "--verbose"]],
)
def test_quiet_with_more_is_a_usage_error(options: list[str]) -> None:
    """`-q` goes with no `-v` and no `--debug`, however they are written."""
    result = CliRunner().invoke(cli, ["glossary", "--parameter=x", *options])

    assert result.exit_code == 2, result.output
    assert "cannot be used together" in result.stderr


@pytest.mark.parametrize("args", [["-v"], ["-vv"], ["--verbose"], ["-v", "glossary"]])
def test_v_before_a_command_names_the_version_option(args: list[str]) -> None:
    """`-v` was the version: told, with what to write instead."""
    result = CliRunner().invoke(cli, args)

    assert result.exit_code == 2, result.output
    assert "-V or --version" in result.stderr
    assert "wetterdienst <command> -v" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("args", [["-V"], ["--version"]])
def test_the_version(args: list[str]) -> None:
    """`-V` and `--version` print the version."""
    result = CliRunner().invoke(cli, args)

    assert result.exit_code == 0, result.output
    assert result.stdout.strip()[0].isdigit()
