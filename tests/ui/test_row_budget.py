# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The rows the answers of the REST API hold at once, over every request (GH-4899).

Offline. The budget and its tickets are tried with threads, as the handlers are; the middleware, with the routes of the
app and a `values` whose reader is stood in for, and with a small app of its own for a stream.
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from tests.ui.test_restapi import _OBSERVATION
from wetterdienst import Settings, exceptions
from wetterdienst.settings import RESTAPI_MAX_CONCURRENT, RESTAPI_MAX_ROWS, RESTAPI_MAX_ROWS_IN_FLIGHT
from wetterdienst.ui import restapi, row_budget
from wetterdienst.ui.limits import Limits, limits_of
from wetterdienst.ui.middleware import RequestContextMiddleware
from wetterdienst.ui.problems import ProblemError, ProblemKind
from wetterdienst.ui.row_budget import RowBudget, RowTicket, hold_rows, ticketed
from wetterdienst.ui.streaming import stream_response
from wetterdienst.util import network
from wetterdienst.util.cancellation import Cancellation, WorkAbandoned, cancellable, partial_answers
from wetterdienst.util.cancellation import check as check_cancellation
from wetterdienst.util.row_claim import claiming

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from starlette.types import Message

#: seconds after which a test that waits gives up: a hang guard that no runner reaches, not a margin
_HANG = 30
#: rows of the stand-in budget of the tests of the budget itself; an answer of `_BIG` rows takes most of it
_TOTAL = 100_000
_BIG = 60_000


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    for name in list(__import__("os").environ):
        if name.startswith("WD_"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


def _limits(**changes: Any) -> Limits:  # noqa: ANN401
    """Give the limits of a server whose budget is `_TOTAL` rows, a timeout of a minute and a cap of 8."""
    base = {
        "max_stations": 100,
        "max_rows": 0,
        "max_stream_rows": 0,
        "max_files": 0,
        "max_groups": 0,
        "max_rows_in_flight": _TOTAL,
        "timeout": 60.0,
        "stall_timeout": 0,
        "max_concurrent": 8,
    }
    return Limits(**{**base, **changes})


def _in_thread(call: Callable[[], object]) -> tuple[threading.Thread, list[object]]:
    """Run `call` in a thread and give the thread with the list its outcome (a result or the exception) lands in."""
    outcome: list[object] = []

    def run() -> None:
        try:
            outcome.append(call())
        except BaseException as e:  # noqa: BLE001
            outcome.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, outcome


def _until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _HANG
    while not condition():
        assert time.monotonic() < deadline, f"no {what} within {_HANG} seconds"
        time.sleep(0.002)


# --- the defaults -------------------------------------------------------------------------------------------------


def test_the_defaults_fit_a_host_of_4_gb() -> None:
    """500,000 rows an answer, 20 requests, 500,000 rows in all (about 0.5 GB at 1 KB a row), reported by version."""
    settings = Settings()
    assert (RESTAPI_MAX_ROWS, RESTAPI_MAX_CONCURRENT, RESTAPI_MAX_ROWS_IN_FLIGHT) == (500_000, 20, 500_000)
    # the largest answer fits an idle server: the budget is not below the limit of one answer
    assert RESTAPI_MAX_ROWS_IN_FLIGHT >= RESTAPI_MAX_ROWS
    assert (settings.restapi_max_rows, settings.restapi_max_concurrent, settings.restapi_max_rows_in_flight) == (
        500_000,
        20,
        500_000,
    )
    assert limits_of(settings).max_rows_in_flight == 500_000


def test_the_budget_is_a_setting_that_may_be_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """`WD_RESTAPI_MAX_ROWS_IN_FLIGHT` sets it, 0 switches it off, a negative number is refused."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "250000")
    assert Settings().restapi_max_rows_in_flight == 250_000
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "0")
    assert Settings().restapi_max_rows_in_flight == 0
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "-1")
    with pytest.raises(ValueError, match="restapi_max_rows_in_flight"):
        Settings()


# --- the budget and its tickets -----------------------------------------------------------------------------------


def _ticket(budget: RowBudget, cancellation: Cancellation | None = None) -> RowTicket:
    return RowTicket(budget, cancellation)


def test_a_request_that_fits_takes_its_rows_and_gives_them_back() -> None:
    """The rows are held from the reservation until the ticket is released, once, whatever calls release."""
    budget = RowBudget()
    ticket = _ticket(budget)

    ticket.reserve(_BIG, _limits())
    assert (budget.held, budget.waiting) == (_BIG, 0)
    ticket.release()
    ticket.release()

    assert (budget.held, budget.waiting) == (0, 0)


def test_a_request_reserves_once() -> None:
    """The first reservation is the request's: a second call does not take more, or wait for it."""
    budget = RowBudget()
    ticket = _ticket(budget)

    ticket.reserve(30_000, _limits())
    ticket.reserve(90_000, _limits())

    assert budget.held == 30_000


def test_a_small_answer_is_not_counted_and_never_waits() -> None:
    """Answers of up to 10,000 rows (a tenth of a small budget) reserve nothing: they pass a budget that is full."""
    budget = RowBudget()
    big = _ticket(budget)
    big.reserve(_TOTAL, _limits())

    small = _ticket(budget)
    small.reserve(row_budget.UNCOUNTED_ROWS, _limits())
    small.reserve(1, _limits())

    assert (budget.held, budget.waiting) == (_TOTAL, 0)
    assert row_budget.uncounted_rows(40_000) == 4_000


def test_no_budget_is_no_reservation() -> None:
    """A budget of 0 holds nothing and waits for nothing."""
    budget = RowBudget()
    ticket = _ticket(budget)

    ticket.reserve(10**9, _limits(max_rows_in_flight=0))

    assert budget.held == 0


def test_a_request_that_does_not_fit_waits_for_the_rows_of_another() -> None:
    """Two of 60,000 rows do not fit 100,000: the second is served as the first gives its rows back."""
    budget = RowBudget()
    first, second = _ticket(budget), _ticket(budget)
    first.reserve(_BIG, _limits())

    thread, outcome = _in_thread(lambda: second.reserve(_BIG, _limits()))
    _until(lambda: budget.waiting == 1, "request waiting")
    assert (budget.held, thread.is_alive()) == (_BIG, True)

    first.release()
    thread.join(_HANG)

    assert outcome == [None]
    assert (budget.held, budget.waiting) == (_BIG, 0)
    second.release()
    assert budget.held == 0


def test_a_request_larger_than_the_whole_budget_is_served_alone() -> None:
    """It waits while anything is held, takes the whole budget when nothing is, and holds the others back meanwhile."""
    budget = RowBudget()
    other, huge, behind = _ticket(budget), _ticket(budget), _ticket(budget)
    other.reserve(_BIG, _limits())

    thread, outcome = _in_thread(lambda: huge.reserve(10 * _TOTAL, _limits()))
    _until(lambda: budget.waiting == 1, "request waiting")
    other.release()
    thread.join(_HANG)

    assert outcome == [None]
    assert budget.held == _TOTAL
    # nothing else is served while it holds the budget
    thread, outcome = _in_thread(lambda: behind.reserve(_BIG, _limits(timeout=0.4)))
    thread.join(_HANG)
    assert isinstance(outcome[0], ProblemError)
    huge.release()
    assert budget.held == 0


def test_the_requests_that_wait_are_served_in_order() -> None:
    """A large request is not passed by the ones that come after it, though they would fit the room that is left."""
    budget = RowBudget()
    holder, large, later = _ticket(budget), _ticket(budget), _ticket(budget)
    holder.reserve(_BIG, _limits())
    served: list[str] = []

    def reserve(name: str, ticket: RowTicket, rows: int) -> None:
        ticket.reserve(rows, _limits())
        served.append(name)

    large_thread, _ = _in_thread(lambda: reserve("large", large, _BIG))
    _until(lambda: budget.waiting == 1, "the large request waiting")
    # 30,000 would fit the 40,000 that are free, but the large request is ahead
    later_thread, _ = _in_thread(lambda: reserve("later", later, 30_000))
    _until(lambda: budget.waiting == 2, "the later request waiting")
    assert served == []

    holder.release()
    large_thread.join(_HANG)
    # 60,000 are held, 40,000 free: the one behind it follows at once
    later_thread.join(_HANG)

    assert served == ["large", "later"]
    assert budget.held == _BIG + 30_000


def test_a_request_that_waits_too_long_is_the_busy_server_of_the_cap() -> None:
    """After half its timeout it is a 503 of the kind `server-busy`, which Retry-After goes with; its place is free."""
    budget = RowBudget()
    holder, waiter = _ticket(budget), _ticket(budget)
    holder.reserve(_BIG, _limits())

    thread, outcome = _in_thread(lambda: waiter.reserve(_BIG, _limits(timeout=0.4)))
    thread.join(_HANG)

    error = outcome[0]
    assert isinstance(error, ProblemError)
    assert (error.status_code, error.kind) == (503, ProblemKind.SERVER_BUSY)
    assert "WD_RESTAPI_MAX_ROWS_IN_FLIGHT" in str(error.detail)
    assert (budget.held, budget.waiting) == (_BIG, 0)


def test_the_wait_counts_against_the_timeout_of_the_request() -> None:
    """A request that began long ago and waits for the first time has its half of the timeout used up."""
    budget = RowBudget()
    holder, waiter = _ticket(budget), RowTicket(budget, Cancellation())
    holder.reserve(_BIG, _limits())
    waiter._cancellation.started -= 100  # noqa: SLF001 -- began 100 seconds ago

    started = time.monotonic()
    thread, outcome = _in_thread(lambda: waiter.reserve(_BIG, _limits(timeout=120.0)))
    thread.join(_HANG)

    assert isinstance(outcome[0], ProblemError)
    # it waited what is left of its 60 seconds of waiting (none), not 60 more
    assert time.monotonic() - started < 5


def test_more_requests_wait_than_the_cap_lets_work_is_refused_at_once() -> None:
    """With a cap of 2, two wait and the third is told the server is busy without waiting."""
    budget = RowBudget()
    holder = _ticket(budget)
    holder.reserve(_BIG, _limits())
    limits = _limits(max_concurrent=2)
    waiting = [_ticket(budget) for _ in range(2)]
    threads = [_in_thread(lambda ticket=ticket: ticket.reserve(_BIG, limits)) for ticket in waiting]
    _until(lambda: budget.waiting == 2, "two requests waiting")

    third = _ticket(budget)
    started = time.monotonic()
    thread, outcome = _in_thread(lambda: third.reserve(_BIG, limits))
    thread.join(_HANG)

    assert isinstance(outcome[0], ProblemError)
    assert outcome[0].status_code == 503
    assert "2 requests are waiting" in str(outcome[0].detail)
    assert time.monotonic() - started < 5
    holder.release()
    for ticket, (waiter, _) in zip(waiting, threads, strict=True):
        waiter.join(_HANG)
        ticket.release()
    assert (budget.held, budget.waiting) == (0, 0)


def test_a_request_whose_work_is_ended_leaves_the_queue_and_the_next_is_served() -> None:
    """The timeout or a client that left sets the cancellation: the wait ends and the one behind it is looked at."""
    budget = RowBudget()
    holder = _ticket(budget)
    holder.reserve(30_000, _limits())
    cancellation = Cancellation()
    gone, behind = RowTicket(budget, cancellation), _ticket(budget)
    # the first in line needs more than is free; the one behind it would fit if it were not ahead
    gone_thread, gone_outcome = _in_thread(lambda: gone.reserve(_BIG + 30_000, _limits()))
    _until(lambda: budget.waiting == 1, "the first request waiting")
    behind_thread, behind_outcome = _in_thread(lambda: behind.reserve(40_000, _limits()))
    _until(lambda: budget.waiting == 2, "the second request waiting")

    cancellation.set("client-left")
    gone_thread.join(_HANG)
    behind_thread.join(_HANG)

    assert isinstance(gone_outcome[0], WorkAbandoned)
    assert behind_outcome == [None]
    assert (budget.held, budget.waiting) == (30_000 + 40_000, 0)


def test_a_ticket_released_while_it_waits_takes_nothing_and_refuses_later_ones() -> None:
    """A request that is over (a cancelled task) gives up its place in the queue, and takes no rows after."""
    budget = RowBudget()
    holder, waiter = _ticket(budget), _ticket(budget)
    holder.reserve(_BIG, _limits())
    thread, outcome = _in_thread(lambda: waiter.reserve(_BIG, _limits()))
    _until(lambda: budget.waiting == 1, "request waiting")

    waiter.release()
    thread.join(_HANG)
    holder.release()

    assert isinstance(outcome[0], WorkAbandoned)
    assert (budget.held, budget.waiting) == (0, 0)
    # a request that is over and reserves late (its thread outlived the task) takes nothing
    over = _ticket(budget)
    over.release()
    late = _in_thread(lambda: over.reserve(_BIG, _limits()))
    late[0].join(_HANG)
    assert isinstance(late[1][0], WorkAbandoned)
    assert budget.held == 0


def test_hold_rows_reserves_for_the_ticket_of_the_request_and_for_none_without() -> None:
    """The library and the command line have no ticket, so a check that reserves is nothing there."""
    hold_rows(10**9, _limits())

    budget = RowBudget()
    ticket = _ticket(budget)
    with ticketed(ticket):
        hold_rows(_BIG, _limits())
    assert budget.held == _BIG
    ticket.release()
    assert budget.held == 0


# --- the middleware: the routes of the app ------------------------------------------------------------------------

#: the stand-in for the reader: the rows a request holds are the number its `stations` names
_ROWS_HELD = "rows-held"


def _async_client() -> Any:  # noqa: ANN401
    import httpx2  # noqa: PLC0415

    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=restapi.app, raise_app_exceptions=False), base_url="http://testserver"
    )


def _middleware() -> RequestContextMiddleware:
    """Give the middleware of the app, which holds the budget of the server."""
    if restapi.app.middleware_stack is None:
        restapi.app.middleware_stack = restapi.app.build_middleware_stack()
    layer = restapi.app.middleware_stack
    while layer is not None and not isinstance(layer, RequestContextMiddleware):
        layer = getattr(layer, "app", None)
    assert isinstance(layer, RequestContextMiddleware)
    return layer


def _reader_holding_rows(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, list[str], list[str]]:
    """Make `values` reserve the rows its `stations` names, and then hold them in its thread until the test lets go.

    Returns the event that lets the handlers go, the requests that were served (they reserved and began) and those
    that were done.
    """
    release, begun, ended = threading.Event(), [], []

    def check(rows: str, limits: Limits, **_kwargs: object) -> None:
        hold_rows(int(rows), limits)

    def get_values(*, request: Any, check: Callable[[Any], None], **_kwargs: object) -> None:  # noqa: ANN401
        rows = str(request.stations[0]) if isinstance(request.stations, (list, tuple)) else str(request.stations)
        check(rows)
        begun.append(rows)
        release.wait(_HANG)
        ended.append(rows)
        msg = "released"
        raise exceptions.RequestError(msg)

    monkeypatch.setattr(restapi, "_check_values_limits", check)
    monkeypatch.setattr(restapi, "get_values", get_values)
    return release, begun, ended


def _values(rows: int) -> dict[str, str]:
    return {**_OBSERVATION, "stations": str(rows)}


async def _until_async(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _HANG
    while not condition():
        assert time.monotonic() < deadline, f"no {what} within {_HANG} seconds"
        await asyncio.sleep(0.005)


def test_a_large_request_waits_its_turn_and_small_ones_and_the_probes_are_served_meanwhile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second large answer waits for the first, and neither a small answer nor a cheap route waits behind it."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", str(_TOTAL))
    release, begun, ended = _reader_holding_rows(monkeypatch)

    async def run() -> dict[str, Any]:
        middleware = _middleware()
        async with _async_client() as client:
            first = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG)))
            await _until_async(lambda: begun == [str(_BIG)], "first request served")
            second = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG + 1)))
            await _until_async(lambda: middleware.budget.waiting == 1, "second request waiting")
            small = asyncio.ensure_future(client.get("/api/v1/values", params=_values(500)))
            await _until_async(lambda: "500" in begun, "small request served")
            seen = {
                "begun_while_waiting": list(begun),
                "health": (await client.get("/health")).status_code,
                "ready": (await client.get("/ready")).status_code,
                "version": (await client.get("/api/v1/version")).status_code,
                "held": middleware.budget.held,
                "waiting": middleware.budget.waiting,
            }
            release.set()
            seen["statuses"] = [r.status_code for r in await asyncio.gather(first, second, small)]
            seen["begun"] = list(begun)
            await _until_async(lambda: middleware.budget.held == 0, "the rows given back")
            return seen

    try:
        seen = asyncio.run(run())
    finally:
        release.set()

    # the first two of the begun are in the order they asked; the second began only after the first was let go
    assert seen["begun_while_waiting"] == [str(_BIG), "500"]
    assert (seen["health"], seen["ready"], seen["version"]) == (200, 200, 200)
    assert (seen["held"], seen["waiting"]) == (_BIG, 1)
    assert seen["statuses"] == [400, 400, 400]
    assert seen["begun"] == [str(_BIG), "500", str(_BIG + 1)]
    assert len(ended) == 3


def test_a_request_that_waited_in_vain_is_a_503_with_retry_after_and_the_others_go_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refusal is the cap's: type `server-busy`, `Retry-After`; the request that holds the rows is not touched."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", str(_TOTAL))
    release, begun, _ended = _reader_holding_rows(monkeypatch)

    async def run() -> tuple[Any, Any]:
        async with _async_client() as client:
            first = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG)))
            await _until_async(lambda: begun == [str(_BIG)], "first request served")
            monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "1")
            refused = await client.get("/api/v1/values", params=_values(_BIG), headers={"X-Request-ID": "waited-1"})
            release.set()
            return refused, await first

    try:
        refused, first = asyncio.run(run())
    finally:
        release.set()

    assert refused.status_code == 503
    assert refused.json()["type"] == "urn:wetterdienst:problem:server-busy"
    assert refused.json()["request_id"] == "waited-1"
    assert refused.headers["Retry-After"] == "30"
    assert begun == [str(_BIG)]
    # the one that held the rows was answered by its own reader (the stand-in's refusal), not by the budget
    assert first.status_code == 400


def test_a_request_that_waits_does_not_count_against_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """With a cap of 2, a large request waits for rows and a small one is still served meanwhile."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", str(_TOTAL))
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "2")
    release, begun, _ended = _reader_holding_rows(monkeypatch)

    async def run() -> list[int]:
        middleware = _middleware()
        async with _async_client() as client:
            holder = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG)))
            await _until_async(lambda: begun == [str(_BIG)], "holder served")
            waiter = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG + 1)))
            await _until_async(lambda: middleware.budget.waiting == 1, "waiter waiting")
            # in flight: the holder and the waiter, which is not counted: a small request is not turned away
            small = asyncio.ensure_future(client.get("/api/v1/values", params=_values(500)))
            await _until_async(lambda: "500" in begun, "small request served")
            release.set()
            return [r.status_code for r in await asyncio.gather(holder, waiter, small)]

    try:
        statuses = asyncio.run(run())
    finally:
        release.set()

    assert statuses == [400, 400, 400]


def test_a_client_that_leaves_while_its_request_waits_gives_its_place_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """The disconnect is heard while a thread of the request waits: it leaves the queue, and holds nothing."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", str(_TOTAL))
    # the wait is half of this, longer than the test: only the client's leaving can end it
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "600")
    release, begun, _ended = _reader_holding_rows(monkeypatch)

    async def run() -> tuple[int, int, int, list[Message]]:
        middleware = _middleware()
        async with _async_client() as client:
            holder = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG)))
            await _until_async(lambda: begun == [str(_BIG)], "holder served")
            leave = asyncio.Event()
            sent: list[Message] = []

            async def receive() -> Message:
                if not sent and not getattr(receive, "asked", False):
                    receive.asked = True  # type: ignore[attr-defined]
                    return {"type": "http.request", "body": b"", "more_body": False}
                await leave.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                sent.append(message)

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/v1/values",
                "raw_path": b"/api/v1/values",
                "query_string": "&".join(f"{k}={v}" for k, v in _values(_BIG + 1).items()).encode(),
                "headers": [(b"host", b"testserver")],
                "client": ("127.0.0.1", 1),
                "server": ("testserver", 80),
            }
            leaving = asyncio.ensure_future(restapi.app(scope, receive, send))
            await _until_async(lambda: middleware.budget.waiting == 1, "request waiting")
            held_with_waiter = middleware.budget.held
            leave.set()
            started = time.monotonic()
            await _until_async(lambda: middleware.budget.waiting == 0, "the waiter gone")
            assert time.monotonic() - started < 5, "the waiter left only when its wait ran out"
            held_after = middleware.budget.held
            release.set()
            await holder
            await asyncio.wait_for(leaving, _HANG)
            return held_with_waiter, held_after, middleware.in_flight, sent

    try:
        held_with_waiter, held_after, in_flight, _sent = asyncio.run(run())
    finally:
        release.set()

    assert (held_with_waiter, held_after) == (_BIG, _BIG)
    assert in_flight == 0
    assert begun == [str(_BIG)]


@pytest.mark.parametrize("how", ["error", "timeout", "cancelled"])
def test_the_rows_are_given_back_whatever_ends_the_request(monkeypatch: pytest.MonkeyPatch, how: str) -> None:
    """After an error of the reader, a timeout and a cancelled request (once the work that went on is done)."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", str(_TOTAL))
    if how == "timeout":
        monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.3")
    release, begun, ended = _reader_holding_rows(monkeypatch)
    if how == "error":
        release.set()

    async def run() -> tuple[int, int, int]:
        middleware = _middleware()
        async with _async_client() as client:
            request = asyncio.ensure_future(client.get("/api/v1/values", params=_values(_BIG)))
            await _until_async(lambda: begun == [str(_BIG)], "request served")
            if how == "cancelled":
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)
                # a cancelled request is told to stop, and holds its rows, as its place, until its thread has ended
                assert middleware.budget.held == _BIG
                assert middleware.in_flight == 1
            elif how == "timeout":
                assert (await request).status_code == 504
                # the work goes on in its thread, and holds its rows
                held_meanwhile = middleware.budget.held
                assert held_meanwhile == _BIG
                monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "60")
            else:
                assert (await request).status_code == 400
            release.set()
            await _until_async(lambda: middleware.budget.held == 0, "the rows given back")
            await _until_async(lambda: middleware.in_flight == 0, "the place given back")
            await _until_async(lambda: len(ended) == 1, "the thread ended")
            return middleware.budget.held, middleware.budget.waiting, len(ended)

    try:
        held, waiting, done = asyncio.run(run())
    finally:
        release.set()

    assert (held, waiting) == (0, 0)
    assert done == 1


# --- the middleware: a stream -------------------------------------------------------------------------------------


def _streaming_app(limits: Limits, begun: list[str]) -> Starlette:
    """Give a small app whose one route under `/api` streams, and whose first chunk reserves the rows of the request."""

    def chunks() -> Iterator[bytes]:
        hold_rows(_BIG, limits)
        begun.append("reserved")
        yield b"first\n"
        while True:
            # as the walk over the stations does, between two stations
            check_cancellation()
            time.sleep(0.01)
            yield b"more\n"

    def stream(_request: Any) -> Any:  # noqa: ANN401
        return stream_response(
            chunks(),
            "text/plain",
            {},
            context=contextvars.copy_context(),
            timeout=None,
            on_timeout=lambda: None,
        )

    return Starlette(routes=[Route("/api/stream", stream)])


def test_a_client_that_leaves_in_the_middle_of_a_stream_gives_its_rows_back() -> None:
    """The rows of a stream are held until it ends, and a client that goes away ends it and gives them back."""
    limits = _limits(timeout=0.0)

    async def run() -> tuple[int, int, int]:
        begun: list[str] = []
        app = _streaming_app(limits, begun)
        middleware = RequestContextMiddleware(app)
        leave = asyncio.Event()
        sent: list[Message] = []
        asked = False

        async def receive() -> Message:
            nonlocal asked
            if not asked:
                asked = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await leave.wait()
            return {"type": "http.disconnect"}

        async def send(message: Message) -> None:
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/stream",
            "raw_path": b"/api/stream",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 1),
            "server": ("testserver", 80),
        }
        serving = asyncio.ensure_future(middleware(scope, receive, send))
        await _until_async(
            lambda: begun == ["reserved"] and any(m["type"] == "http.response.body" for m in sent), "a chunk"
        )
        held_while_streaming = middleware.budget.held
        leave.set()
        await asyncio.wait_for(serving, _HANG)
        await _until_async(lambda: middleware.budget.held == 0, "the rows given back")
        return held_while_streaming, middleware.budget.held, middleware.in_flight

    held_while_streaming, held_after, in_flight = asyncio.run(run())

    assert (held_while_streaming, held_after, in_flight) == (_BIG, 0, 0)


def test_the_budget_of_one_server_is_not_that_of_another() -> None:
    """Each middleware has its own, so that two apps in one process (a test, a worker) do not hold each other."""
    one, other = RequestContextMiddleware(PlainTextResponse("a")), RequestContextMiddleware(PlainTextResponse("b"))

    RowTicket(one.budget, None).reserve(_BIG, _limits())

    assert (one.budget.held, other.budget.held) == (_BIG, 0)


# --- what a request holds: `_rows_held` ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "held"),
    [
        # an answer of one body that chooses nothing holds all its rows (and `holds`, a `sort` alone, as well)
        ({"one_body": True, "chooses": False}, 90_000),
        # a stream and `statistics` read one station at a time
        ({"one_body": False, "chooses": False}, 30_000),
        ({"one_body": False, "chooses": True}, 30_000),
        # `first` and `filter` of one body: the largest station, and what is kept: all that a filter may keep up to
        # the limit of a body, only `first` rows a series where it is given, and `max_rows` where that is less
        ({"one_body": True, "chooses": True}, 90_000),
        ({"one_body": True, "chooses": True, "first": 1}, 30_000 + 3 * 2),
        ({"one_body": True, "chooses": True, "max_rows": 500}, 30_000 + 500),
        # groups that reach over stations (`by`) are not cut to the rows of a station: all that is read may be kept
        ({"one_body": True, "chooses": True, "first": 1, "per_station": False}, 90_000),
        ({"one_body": True, "chooses": True, "max_rows": 500, "per_station": False}, 90_000),
    ],
)
def test_what_a_request_holds_is_its_whole_answer_or_its_largest_station(
    monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, Any], held: int
) -> None:
    """Three stations of 30,000 rows with two parameters each (`first` counts the series, stations times parameters)."""
    monkeypatch.setattr(restapi, "estimate_rows", lambda _stations, **_kw: 90_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows", lambda _stations, **_kw: 30_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows_read", lambda _stations: 0)
    monkeypatch.setattr(restapi, "selected_station_count", lambda _stations: 3)

    class Stations:
        parameters = ("a", "b")

    # `first=1` of three stations with two parameters keeps 6 rows (ties aside)
    rows = restapi._rows_held(  # noqa: SLF001
        Stations(),  # ty: ignore[invalid-argument-type]
        _limits(max_rows=100_000),
        **{"first": None, "max_rows": None, **kwargs},
    )

    assert rows == held


def test_the_row_limit_of_a_body_holds_what_a_filter_keeps(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `filter` keeps at most the rows of one body (`rows`), so the rows held are the largest station and those."""
    monkeypatch.setattr(restapi, "estimate_rows", lambda _stations, **_kw: 900_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows", lambda _stations, **_kw: 30_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows_read", lambda _stations: 0)
    monkeypatch.setattr(restapi, "selected_station_count", lambda _stations: 30)

    class Stations:
        parameters = ("a",)

    rows = restapi._rows_held(  # noqa: SLF001
        Stations(),  # ty: ignore[invalid-argument-type]
        _limits(max_rows=100_000),
        one_body=True,
        chooses=True,
        first=None,
        max_rows=None,
    )

    assert rows == 130_000


def test_a_cap_of_zero_lets_the_requests_wait_as_far_as_the_pool_has_room() -> None:
    """`max_concurrent` 0 is no cap: up to the 32 requests the pool has room for wait, three here."""
    budget = RowBudget()
    holder = _ticket(budget)
    holder.reserve(_BIG, _limits())
    tickets = [_ticket(budget) for _ in range(3)]
    threads = [_in_thread(lambda ticket=ticket: ticket.reserve(_BIG, _limits(max_concurrent=0))) for ticket in tickets]

    _until(lambda: budget.waiting == 3, "three requests waiting")

    holder.release()
    for ticket, (thread, _) in zip(tickets, threads, strict=True):
        thread.join(_HANG)
        ticket.release()
    assert (budget.held, budget.waiting) == (0, 0)


def test_a_server_without_a_timeout_makes_a_request_wait_a_fixed_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """`WD_RESTAPI_TIMEOUT=0` has no half to wait: the wait is `WAIT_WITHOUT_TIMEOUT`, then a 503."""
    monkeypatch.setattr(row_budget, "WAIT_WITHOUT_TIMEOUT", 0.3)
    budget = RowBudget()
    holder, waiter = _ticket(budget), _ticket(budget)
    holder.reserve(_BIG, _limits())
    started = time.monotonic()
    thread, outcome = _in_thread(lambda: waiter.reserve(_BIG, _limits(timeout=0.0)))
    thread.join(_HANG)

    assert isinstance(outcome[0], ProblemError)
    assert 0.25 <= time.monotonic() - started < 5
    holder.release()


# --- the limit checks reserve ------------------------------------------------------------------------------------


def _held_by(check: Callable[[RowTicket], None]) -> int:
    """Run a limit check under the ticket of a request, and give the rows it took from the budget."""
    budget = RowBudget()
    ticket = _ticket(budget)
    with ticketed(ticket):
        check(ticket)
    return budget.held


def test_the_check_of_values_reserves_what_the_request_holds_by_its_format() -> None:
    """A body holds its whole answer, a stream and `statistics` the largest of two stations (a half of the answer)."""
    from tests.ui.test_operations import _long_running_stations  # noqa: PLC0415

    stations = _long_running_stations("recent")
    limits = _limits(max_rows=0, max_stream_rows=0)
    whole = 2 * 732 * 14

    body = _held_by(lambda _: restapi._check_values_limits(stations, limits, streamed=False, one_body=True))  # noqa: SLF001
    stream = _held_by(lambda _: restapi._check_values_limits(stations, limits, streamed=True))  # noqa: SLF001
    statistics = _held_by(
        lambda _: restapi._check_statistics_limits(stations, limits)  # noqa: SLF001
    )

    assert (body, stream, statistics) == (whole, whole // 2, whole // 2)


def test_the_check_of_values_refuses_before_it_reserves() -> None:
    """A request that is over the row limit is the 400 it was, and holds nothing of the budget."""
    from tests.ui.test_operations import _long_running_stations  # noqa: PLC0415

    stations = _long_running_stations("recent")
    budget = RowBudget()
    with ticketed(_ticket(budget)), pytest.raises(ProblemError) as refused:
        restapi._check_values_limits(  # noqa: SLF001
            stations, _limits(max_rows=1_000), streamed=False, one_body=True
        )

    assert refused.value.status_code == 400
    assert budget.held == 0


def _reached(n: int) -> Any:  # noqa: ANN401
    """Stand in for the stations in reach of a point, `n` of them."""
    from types import SimpleNamespace  # noqa: PLC0415

    df = pl.DataFrame({"station_id": [str(i) for i in range(n)]})
    return SimpleNamespace(df=df, request=SimpleNamespace(_reads_whole_files=False))


def test_the_checks_of_interpolate_and_summarize_reserve_the_rows_of_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The point routes read the stations around the point, as many rows as the window of the estimate has."""
    monkeypatch.setattr(restapi, "estimated_parameters", lambda _request, _kind: ())
    monkeypatch.setattr(restapi, "estimate_point_rows", lambda *_args: 70_000)
    monkeypatch.setattr(restapi, "estimate_point_rows_read", lambda *_args, **_kwargs: 0)
    limits = _limits(max_rows=100_000)
    pending: list[int] = []
    check = restapi._geo_limit_check(limits, "interpolation", pending)  # noqa: SLF001
    reach = restapi._geo_reach_check(limits, "estimate_radius", "interpolation", pending)  # noqa: SLF001

    def run(_: RowTicket) -> None:
        check(type("Request", (), {"start": None, "end": None})())  # ty: ignore[invalid-argument-type]
        reach(_reached(1))

    held = _held_by(run)

    assert held == 70_000


def test_a_budget_without_a_row_limit_still_holds_what_the_point_routes_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """With `WD_RESTAPI_MAX_ROWS=0` the budget is still kept: it bounds memory, which the row limit no longer does."""
    monkeypatch.setattr(restapi, "estimated_parameters", lambda _request, _kind: ())
    monkeypatch.setattr(restapi, "estimate_point_rows", lambda *_args: 70_000)
    monkeypatch.setattr(restapi, "estimate_point_rows_read", lambda *_args, **_kwargs: 0)
    limits = _limits(max_rows=0)
    pending: list[int] = []
    check = restapi._geo_limit_check(limits, "summary", pending)  # noqa: SLF001
    reach = restapi._geo_reach_check(limits, "estimate_radius", "summary", pending)  # noqa: SLF001

    def run(_: RowTicket) -> None:
        check(type("Request", (), {"start": None, "end": None})())  # ty: ignore[invalid-argument-type]
        reach(_reached(1))

    held = _held_by(run)

    assert held == 70_000


def test_a_point_request_is_refused_for_its_stations_before_it_waits_for_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows of `interpolate` are reserved once the stations in reach are counted: a 400 does not wait."""
    monkeypatch.setattr(restapi, "estimated_parameters", lambda _request, _kind: ())
    monkeypatch.setattr(restapi, "estimate_point_rows", lambda *_args: 70_000)
    monkeypatch.setattr(restapi, "estimate_point_rows_read", lambda *_args, **_kwargs: 0)
    pending: list[int] = []
    limits = _limits(max_rows=100_000, max_stations=2)
    check = restapi._geo_limit_check(limits, "interpolation", pending)  # noqa: SLF001
    reach = restapi._geo_reach_check(limits, "estimate_radius", "interpolation", pending)  # noqa: SLF001
    budget = RowBudget()
    ticket = _ticket(budget)

    with ticketed(ticket):
        check(type("Request", (), {"start": None, "end": None})())  # ty: ignore[invalid-argument-type]
        assert budget.held == 0
        with pytest.raises(ProblemError) as refused:
            reach(_reached(3))
        assert (refused.value.status_code, budget.held) == (400, 0)
        reach(_reached(2))

    assert budget.held == 70_000


def test_a_statistics_request_with_too_many_series_is_refused_before_it_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    """The series count is checked before the rows are reserved, so the 400 is answered at once and holds nothing."""
    from tests.ui.test_operations import _long_running_stations  # noqa: PLC0415

    monkeypatch.setattr(restapi, "MAX_REPORTED_SERIES", 1)
    budget = RowBudget()
    with ticketed(_ticket(budget)), pytest.raises(ProblemError) as refused:
        restapi._check_statistics_limits(_long_running_stations("recent"), _limits(max_rows=0, max_stream_rows=0))  # noqa: SLF001

    assert refused.value.status_code == 400
    assert budget.held == 0


@pytest.mark.parametrize(
    ("cap", "waiters"),
    [(1, 1), (8, 8), (20, 12), (31, 1), (32, 0), (39, 0), (0, 32)],
)
def test_the_requests_that_wait_leave_the_pool_room_for_the_others(cap: int, waiters: int) -> None:
    """Working and waiting requests each hold a thread of the pool of 40: the waiters are bounded by what is left."""
    assert row_budget.waiters_allowed(cap) == waiters


def test_a_wide_row_weighs_by_its_cells_for_the_budget_and_not_for_the_limit() -> None:
    """Fourteen parameters of a wide row hold about six rows of the long shape, which the row limit does not count."""
    from tests.ui.test_operations import _long_running_stations  # noqa: PLC0415
    from wetterdienst.ui.limits import estimate_rows  # noqa: PLC0415

    stations = _long_running_stations("recent")
    stations.request.options = stations.request.options.model_copy(update={"shape": "wide"})

    assert estimate_rows(stations) == 2 * 732
    assert estimate_rows(stations, held=True) == 2 * 732 * 6


def test_a_wide_filter_keeps_up_to_the_limit_in_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """The limit counts the rows of a frame, a wide row is one: what a filter keeps is weighed as the estimate is."""
    monkeypatch.setattr(restapi, "estimate_rows", lambda _stations, held=False: 600_000 if held else 100_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows", lambda _stations, **_kw: 10_000)
    monkeypatch.setattr(restapi, "estimate_largest_station_rows_read", lambda _stations: 0)
    monkeypatch.setattr(restapi, "selected_station_count", lambda _stations: 10)

    class Stations:
        parameters = ("a",)

    rows = restapi._rows_held(  # noqa: SLF001
        Stations(),  # ty: ignore[invalid-argument-type]
        _limits(max_rows=50_000),
        one_body=True,
        chooses=True,
        first=None,
        max_rows=None,
    )

    # 50,000 rows of the frame are six times as many rows of the budget
    assert rows == 10_000 + 300_000


@pytest.mark.parametrize(
    ("by", "sort", "has_station", "exact"),
    [
        (None, None, True, True),
        (None, "-value", True, False),
        (None, "-value,timestamp", True, True),
        ("station_id", "timestamp", True, True),
        ("station_id,year", None, True, False),
        ("year", None, False, False),
        ("none", None, False, False),
    ],
)
def test_a_first_is_a_bound_of_the_rows_kept_only_where_it_cannot_keep_ties(
    by: str | None,
    sort: str | None,
    has_station: bool,  # noqa: FBT001
    exact: bool,  # noqa: FBT001
) -> None:
    """`first` keeps the rows that tie with its last one, and counts in the groups of `by`: a bound where neither."""
    request = type("Request", (), {"by": by, "sort": sort})()

    assert restapi._by_has_station(by) is has_station  # noqa: SLF001
    assert restapi._first_is_exact(request) is exact  # ty: ignore[invalid-argument-type]  # noqa: SLF001


def test_the_station_of_a_geo_request_is_counted_in_reach_before_it_waits_for_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`interpolate` of a `station` is refused for the stations around it with the budget full, and does not wait."""
    monkeypatch.setattr(restapi, "estimated_parameters", lambda _request, _kind: ())
    monkeypatch.setattr(restapi, "estimate_point_rows", lambda *_args: 70_000)
    monkeypatch.setattr(restapi, "estimate_point_rows_read", lambda *_args, **_kwargs: 0)
    limits = _limits(max_rows=100_000, max_stations=2)
    budget = RowBudget()
    holder = _ticket(budget)
    holder.reserve(_BIG, limits)

    def get(**kwargs: Any) -> None:  # noqa: ANN401
        kwargs["check"](SimpleNamespace(start=None, end=None))
        kwargs["check_reach"](_reached(3))

    request = SimpleNamespace(latitude=None, longitude=None, station="01048")
    started = time.monotonic()
    with ticketed(_ticket(budget)), pytest.raises(ProblemError) as refused:
        restapi._geo_values(get, None, request, None, None, what="interpolation", limits=limits)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]  # noqa: SLF001

    assert refused.value.status_code == 400
    assert time.monotonic() - started < 5
    assert budget.held == _BIG


@pytest.mark.parametrize(
    ("params", "first", "per_station"),
    [
        ({}, None, True),
        ({"first": "1", "sort": "timestamp"}, 1, True),
        ({"first": "1", "sort": "-value"}, None, True),
        ({"first": "1", "sort": "-value,timestamp"}, 1, True),
        ({"first": "1", "by": "year", "sort": "timestamp"}, None, False),
        ({"first": "1", "by": "station_id,year", "sort": "timestamp"}, None, True),
    ],
)
def test_values_gives_the_limit_check_the_bounds_of_the_rows_it_keeps(
    monkeypatch: pytest.MonkeyPatch,
    params: dict[str, str],
    first: int | None,
    per_station: bool,  # noqa: FBT001
) -> None:
    """The route passes `first` only where it is a bound, and whether the groups of `by` are those of a station."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    seen: dict[str, Any] = {}

    def check(_stations: object, _limits: Limits, **kwargs: Any) -> None:  # noqa: ANN401
        seen.update(kwargs)

    def get_values(*, check: Callable[[Any], None], **_kwargs: object) -> None:
        check(object())
        msg = "stop"
        raise exceptions.RequestError(msg)

    monkeypatch.setattr(restapi, "_check_values_limits", check)
    monkeypatch.setattr(restapi, "get_values", get_values)

    TestClient(restapi.app, raise_server_exceptions=False).get(
        "/api/v1/values", params={**_OBSERVATION, "stations": "01048", **params}
    )

    assert (seen["first"], seen["per_station"]) == (first, per_station)


def test_a_listing_of_stations_as_one_body_reserves_twice_its_rows_and_a_stream_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Eight thousand stations as JSON are 16,000 rows of the budget; as ndjson they are not held."""
    from dataclasses import replace  # noqa: PLC0415

    from fastapi.testclient import TestClient  # noqa: PLC0415

    from tests.ui.test_operations import _selection_of, _values_result_of_shape  # noqa: PLC0415

    stations = replace(_values_result_of_shape("long").stations, df=_selection_of(8_000))
    monkeypatch.setattr(restapi, "get_stations", lambda **_kwargs: stations)
    reserved: list[int] = []
    monkeypatch.setattr(restapi, "hold_rows", lambda rows, _limits: reserved.append(rows))
    client = TestClient(restapi.app, raise_server_exceptions=False)
    query = {**_OBSERVATION, "all": "true"}

    assert client.get("/api/v1/stations", params=query).status_code == 200
    assert reserved == [16_000]
    reserved.clear()
    assert client.get("/api/v1/stations", params={**query, "format": "ndjson"}).status_code == 200
    assert reserved == []


def test_a_server_that_lets_no_request_wait_says_so() -> None:
    """From a cap of 32 up no request waits: the 503 does not count the waiting ones, there are none."""
    budget = RowBudget()
    holder = _ticket(budget)
    holder.reserve(_BIG, _limits(max_concurrent=32))

    with pytest.raises(ProblemError) as refused:
        _ticket(budget).reserve(_BIG, _limits(max_concurrent=32))

    assert refused.value.status_code == 503
    assert "lets no request wait" in refused.value.detail


def test_a_request_whose_work_was_told_to_stop_is_given_no_rows_even_where_there_is_room() -> None:
    """The ticket of a client that left or a cancelled call stays open until its thread has ended (GH-4936)."""
    budget = RowBudget()
    cancellation = Cancellation()
    cancellation.set("cancelled")
    ticket = _ticket(budget, cancellation)

    with pytest.raises(WorkAbandoned):
        ticket.reserve(_BIG, _limits())

    assert budget.held == 0


def _staged(budget: RowBudget, *, read: int, cancellation: Cancellation | None = None, **changes: Any) -> RowTicket:  # noqa: ANN401
    """Make the ticket of a request that holds what reading takes only while it reads."""
    ticket = _ticket(budget, cancellation)
    ticket.reserve(24, _limits(**changes), read=read)
    return ticket


def test_a_read_is_held_from_its_start_to_its_end_and_the_bodies_from_the_reservation() -> None:
    """The download holds the bodies only: a share of the read, `BODY_ROWS_AT_MOST` at most."""
    budget = RowBudget()
    ticket = _staged(budget, read=400_000, max_rows_in_flight=500_000)
    bodies = min(int(400_000 * row_budget.BODY_SHARE), row_budget.BODY_ROWS_AT_MOST)
    assert (ticket.held, ticket.planned, budget.held) == (bodies, 400_000 - bodies, bodies)

    ticket.start_reading()
    ticket.start_reading()
    assert budget.held == 400_000
    ticket.done_reading()
    ticket.done_reading()
    assert budget.held == bodies
    ticket.start_reading()
    ticket.release()
    assert budget.held == 0


def test_a_lone_read_is_not_held_back_though_it_passes_the_budget() -> None:
    """Where no other request reads, one reads whatever the room: it never waits for a request that waits for it."""
    budget = RowBudget()
    ticket = _staged(budget, read=_TOTAL)
    others = _ticket(budget)
    others.reserve(_TOTAL - ticket.held, _limits())

    ticket.start_reading()

    assert budget.held == _TOTAL + ticket.planned
    ticket.release()
    others.release()
    assert budget.held == 0


def test_reads_wait_their_turn_and_go_on_as_others_end() -> None:
    """Three reads that do not fit together: the first reads, the others follow in the order they came."""
    budget = RowBudget()
    tickets = [_staged(budget, read=_TOTAL) for _ in range(3)]
    order: list[int] = []
    tickets[0].start_reading()

    def read(index: int) -> None:
        tickets[index].start_reading()
        order.append(index)
        tickets[index].done_reading()

    threads = []
    for index in (1, 2):
        thread, _ = _in_thread(lambda index=index: read(index))
        threads.append(thread)
        _until(lambda index=index: len(budget._readers) == index, "reader in line")  # noqa: SLF001
    assert order == []

    tickets[0].done_reading()
    for thread in threads:
        thread.join(_HANG)

    assert order == [1, 2]
    for ticket in tickets:
        ticket.release()
    assert budget.held == 0


@pytest.mark.parametrize("ended", ["client-left", "released"])
def test_a_request_that_waits_to_read_is_ended_with_its_work(ended: str) -> None:
    """The client that left and the end of the request end the wait, and nothing is held for the read."""
    budget = RowBudget()
    cancellation = Cancellation()
    first = _staged(budget, read=_TOTAL)
    second = _staged(budget, read=_TOTAL, cancellation=cancellation)
    first.start_reading()

    thread, outcome = _in_thread(second.start_reading)
    _until(lambda: len(budget._readers) == 1, "reader in line")  # noqa: SLF001
    if ended == "released":
        second.release()
    else:
        cancellation.set(ended)
    thread.join(_HANG)

    assert [type(error) for error in outcome] == [WorkAbandoned]
    assert (second.reading, len(budget._readers)) == (0, 0)  # noqa: SLF001
    second.release()
    first.release()
    assert budget.held == 0


def test_a_claim_of_a_read_is_given_back_with_it_and_any_other_with_the_request() -> None:
    """What a reader that reads again claims is part of its read, and stays where the request plans no reads."""
    budget = RowBudget()
    staged = _staged(budget, read=100_000, max_rows_in_flight=500_000)
    staged.start_reading()
    staged.claim(170_000)
    assert budget.held == 170_000
    staged.done_reading()
    assert budget.held == 20_000
    staged.release()

    plain = _ticket(budget)
    plain.reserve(20_000, _limits())
    plain.claim(70_000)
    plain.done_reading()
    assert budget.held == 70_000
    plain.release()
    assert budget.held == 0


def test_a_request_that_reads_later_does_not_pass_those_that_wait() -> None:
    """Few rows until it reads, but it reads then: it waits its turn like any other."""
    budget = RowBudget()
    first = _ticket(budget)
    first.reserve(_BIG, _limits())
    second = _ticket(budget)
    thread, outcome = _in_thread(lambda: second.reserve(_BIG, _limits()))
    _until(lambda: budget.waiting == 1, "request in line")
    third = _ticket(budget)
    later, _ = _in_thread(lambda: third.reserve(24, _limits(), read=40_000))
    _until(lambda: budget.waiting == 2, "request in line")

    first.release()
    thread.join(_HANG)
    later.join(_HANG)

    assert outcome == [None]
    assert (second.held, third.held, third.planned) == (_BIG, 8_000, 32_000)
    second.release()
    third.release()
    assert budget.held == 0


class _Recorded:
    """Note what is claimed of the request, in order."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def claim(self, rows: int) -> None:  # noqa: ARG002
        self.calls.append("claim")

    def start_reading(self) -> None:
        self.calls.append("start")

    def done_reading(self) -> None:
        self.calls.append("done")


def test_the_walk_gives_back_what_a_station_took_to_read_before_it_hands_on_its_rows(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A client that takes its time over a chunk of a stream holds no file of the station any more."""
    from tests.ui.test_work_stops_at_timeout import STATIONS, SlowProvider  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    SlowProvider(monkeypatch, tmp_path)
    stations = DwdObservationRequest(parameters=[("daily", "climate_summary")]).filter_by_station_id(STATIONS[:2])
    recorded = _Recorded()
    at_each_result = []

    with claiming(recorded):
        at_each_result.extend(recorded.calls[-1] for _ in stations.values().query())

    assert at_each_result == ["done", "done"]
    assert recorded.calls[-1] == "done"


def test_a_download_gives_back_what_was_read_before(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """What a file took to read is not kept from others while the next file arrives, which may take long."""

    def no_filesystem(**_kwargs: object) -> None:
        msg = "nothing is downloaded here"
        raise OSError(msg)

    monkeypatch.setattr(network.NetworkFilesystemManager, "get", no_filesystem)
    recorded = _Recorded()
    with claiming(recorded), pytest.raises(OSError, match="nothing is downloaded"):
        network.download_file("https://example.invalid/file", cache_dir=tmp_path, ttl=network.CacheExpiry.NO_CACHE)
    assert recorded.calls == ["done"]
    recorded.calls.clear()
    with claiming(recorded):
        network.download_files([], cache_dir=tmp_path, ttl=network.CacheExpiry.NO_CACHE)
    assert recorded.calls == ["done"]


def test_a_request_that_waits_to_read_is_left_out_of_the_cap_as_far_as_requests_may_wait() -> None:
    """Those let in already can be more than may wait: the rest count, which keeps the threads within the pool."""
    budget = RowBudget()
    tickets = [_staged(budget, read=_TOTAL, max_concurrent=1) for _ in range(3)]
    tickets[0].start_reading()

    threads = [_in_thread(ticket.start_reading)[0] for ticket in tickets[1:]]
    _until(lambda: len(budget._readers) == 2, "readers in line")  # noqa: SLF001

    assert budget.waiting == row_budget.waiters_allowed(1) == 1
    assert budget.queued == 2
    for ticket in tickets:
        ticket.release()
    for thread in threads:
        thread.join(_HANG)


def test_a_request_whose_answer_in_part_is_due_reads_on_one_at_a_time() -> None:
    """It reaches its next station, where the walk ends with what it has, instead of waiting into a 504."""
    budget = RowBudget()
    cancellations = [Cancellation(), Cancellation()]
    first = _staged(budget, read=_TOTAL)
    due = [_staged(budget, read=_TOTAL, cancellation=cancellation) for cancellation in cancellations]
    first.start_reading()

    def read(index: int) -> None:
        cancellations[index].answer_within(0)
        with cancellable(cancellations[index]), partial_answers():
            due[index].start_reading()

    one, _ = _in_thread(lambda: read(0))
    one.join(_HANG)
    held = budget.held
    other, _ = _in_thread(lambda: read(1))
    _until(lambda: len(budget._readers) == 1, "reader in line")  # noqa: SLF001

    assert (due[0].reading, due[1].reading, budget.held) == (due[0].planned, 0, held)
    due[0].done_reading()
    other.join(_HANG)
    assert due[1].reading == due[1].planned
    for ticket in (first, *due):
        ticket.release()
    assert budget.held == 0


def test_a_request_that_has_waited_long_to_read_goes_on() -> None:
    """A wait may not end a request, or cut a stream that has begun: one at a time reads whatever the room."""
    budget = RowBudget()
    first = _staged(budget, read=_TOTAL)
    second = _staged(budget, read=_TOTAL, timeout=0.2)
    first.start_reading()

    thread, outcome = _in_thread(second.start_reading)
    thread.join(_HANG)

    assert outcome == [None]
    assert second.reading == second.planned
    first.release()
    second.release()
    assert budget.held == 0


def test_a_listing_gives_back_what_was_read_before() -> None:
    """A slow listing keeps nobody else from reading, as a slow download does not."""
    recorded = _Recorded()
    with claiming(recorded):
        network._list_with_retries(list, "https://example.invalid/")  # noqa: SLF001
    assert recorded.calls == ["done"]
