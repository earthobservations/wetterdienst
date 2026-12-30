# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The errors of the REST API as RFC 9457 problems with a `type` of their own, and the request id they carry (GH-3065).

Every error body of the API is a problem. Its `type` names the kind of error and stays: a client
branches on it, where the `detail` is a sentence that may improve. The kinds are the table `PROBLEMS`, which the
page `docs/usage/restapi/errors.md` lists and a test holds to it. The types are URNs, `urn:wetterdienst:problem:<kind>`,
which name a kind and are not addresses to fetch.

`instance` is the request the problem answers, `urn:wetterdienst:request:<id>`, and the id is also sent as the
`X-Request-ID` header of every response, the client's own where it sends one that is plain text, else made here.
`request_id` repeats the id as a member for a client that does not want to parse the URN.

`code` names the finer kind of a problem: an unknown parameter, a reversed window and a point out of range are all a
`request-refused`, and their `code`s are `invalid-parameter`, `reversed-time-interval` and `location-out-of-range`
(GH-4897). It is the `code` of the exception the library raised (`wetterdienst.exceptions`), or one of
`REST_CODES` where the API itself refuses; a problem that is a kind of its own (`limit-exceeded`, `charts-disabled`,
`server-busy`) has none, and a `request-refused` or a `not-found` that has no finer kind has the one that
`FALLBACK_CODES` gives. The page `docs/usage/restapi/errors.md` lists every code and
`tests/ui/test_problem_codes.py` holds the page, and every exception class, to them.

`ProblemError` is an `HTTPException` that says the kind and the members beyond the standard ones, so that the
handlers which already raise one keep working; one that names no kind has the kind its status stands for.
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException
from starlette.responses import JSONResponse, PlainTextResponse, Response

from wetterdienst.util.logging import get_one_line_logger

if TYPE_CHECKING:
    from collections.abc import Mapping

    from starlette.exceptions import HTTPException as StarletteHTTPException
    from starlette.types import Scope

log = get_one_line_logger(__name__)

#: the header a request id is sent in, and read from
REQUEST_ID_HEADER = "X-Request-ID"
#: the header and value that tell a browser to take an answer for the media type it is sent as, sent with every answer
#: (GH-3349): a JSON or CSV body is never read as HTML, nor an image as a script
CONTENT_TYPE_OPTIONS_HEADER = "X-Content-Type-Options"
NOSNIFF = "nosniff"
#: a request id from a client that is let through: plain, short text; anything else is replaced by one made here
_REQUEST_ID = re.compile(r"[A-Za-z0-9._~-]{1,128}")
#: seconds a `Retry-After` of a 502, 503 or 504 says. A retry is worth making once the provider is back, and
#: the work of a request that timed out has gone on, so that its cache is warm: not a promise, a place to begin
RETRY_AFTER_SECONDS = 30
#: seconds a `Retry-After` of `upstream-quota-exhausted` says where the error holds none (a quota, an hour's, so
#: a retry within the half minute of the others is a wasted request; a 429 holds its own, a minute where the provider
#: names none)
QUOTA_RETRY_AFTER_SECONDS = 600
#: the statuses whose problem carries `Retry-After`: the request was valid and the same one can succeed later.
#: There is no 429: the server limits no rate, which is for the proxy in front of it
RETRY_AFTER_STATUSES = frozenset({502, 503, 504})

#: the id of the request being served, for the problems and the log lines of its handlers
_CURRENT_REQUEST_ID: ContextVar[str | None] = ContextVar("wetterdienst_request_id", default=None)


class ProblemKind(StrEnum):
    """The kinds of error the API answers, each the last part of a `type` URN."""

    INVALID_PARAMETERS = "invalid-parameters"
    REQUEST_REFUSED = "request-refused"
    LIMIT_EXCEEDED = "limit-exceeded"
    IMAGE_TOO_LARGE = "image-too-large"
    CHARTS_DISABLED = "charts-disabled"
    HOST_NOT_ALLOWED = "host-not-allowed"
    ORIGIN_NOT_ALLOWED = "origin-not-allowed"
    NOT_FOUND = "not-found"
    UNKNOWN_NETWORK = "unknown-network"
    METHOD_NOT_ALLOWED = "method-not-allowed"
    NOT_IMPLEMENTED = "not-implemented"
    DEPENDENCY_MISSING = "dependency-missing"
    CREDENTIAL_MISSING = "credential-missing"
    CREDENTIAL_REJECTED = "credential-rejected"
    NOT_CONFIGURED = "not-configured"
    UPSTREAM_FAILED = "upstream-failed"
    SERVER_BUSY = "server-busy"
    NOT_READY = "not-ready"
    UPSTREAM_UNREACHABLE = "upstream-unreachable"
    UPSTREAM_TIMEOUT = "upstream-timeout"
    UPSTREAM_QUOTA_EXHAUSTED = "upstream-quota-exhausted"
    REQUEST_TIMEOUT = "request-timeout"
    INTERNAL_ERROR = "internal-error"


@dataclass(frozen=True)
class ProblemSpec:
    """What a kind of problem is: the status it is answered with and when."""

    status: int
    description: str


#: every kind, in the order the docs list them. The status is the one the kind is answered with
PROBLEMS: dict[ProblemKind, ProblemSpec] = {
    ProblemKind.INVALID_PARAMETERS: ProblemSpec(
        422,
        "A query parameter is unknown, malformed or invalid, or a selection that needs exactly one of several does "
        "not. `errors` has an entry for each invalid parameter.",
    ),
    ProblemKind.REQUEST_REFUSED: ProblemSpec(
        400,
        "The request is understood and cannot be served as phrased: a window that ends before it starts, a "
        "parameter the network does not have, a point out of range.",
    ),
    ProblemKind.LIMIT_EXCEEDED: ProblemSpec(
        400,
        "The request would return more than the server allows. `limit` names the limit (`stations`, `rows`, "
        "`stream_rows`, `files`, `groups`, `series` or `image_points`), `maximum` its value and `requested` what "
        "the request comes to; `detail` says how to narrow it. A refusal of `files` also has `fits_days`, the days "
        "of the longest window that would fit, where one does.",
    ),
    ProblemKind.IMAGE_TOO_LARGE: ProblemSpec(400, "A chart would be longer than 8192 px on a side."),
    ProblemKind.CHARTS_DISABLED: ProblemSpec(
        403,
        "The request asks for a chart (`html`, `png`, `jpg`, `svg` or `pdf`) and this server draws none "
        "(`WD_RESTAPI_PLOTTING`, off by default). Nothing was read. Ask for one of the data formats `detail` names, "
        "or ask whoever runs the server to switch charts on.",
    ),
    ProblemKind.HOST_NOT_ALLOWED: ProblemSpec(
        400,
        "The `Host` of the request is not one the server answers to (`WD_RESTAPI_ALLOWED_HOSTS`). Reach the server "
        "by a name it lists.",
    ),
    ProblemKind.ORIGIN_NOT_ALLOWED: ProblemSpec(
        400,
        "The `Origin` of a request to the MCP endpoint is not a host the server answers to "
        "(`WD_RESTAPI_ALLOWED_HOSTS`). A page of another origin cannot use the endpoint.",
    ),
    ProblemKind.NOT_FOUND: ProblemSpec(
        404, "What the request names does not exist: a station, a forecast run, a resolution or dataset, or a path."
    ),
    ProblemKind.UNKNOWN_NETWORK: ProblemSpec(
        404, "The provider and network are not served, or have no stations or values to request."
    ),
    ProblemKind.METHOD_NOT_ALLOWED: ProblemSpec(405, "The method is not allowed for the path."),
    ProblemKind.NOT_IMPLEMENTED: ProblemSpec(
        501, "The server does not implement what the request asks for, such as the station history of a network."
    ),
    ProblemKind.DEPENDENCY_MISSING: ProblemSpec(
        501, "The server lacks an optional package the request needs. Whoever runs it has to install it."
    ),
    ProblemKind.CREDENTIAL_MISSING: ProblemSpec(501, "The provider needs a credential and the server has none."),
    ProblemKind.CREDENTIAL_REJECTED: ProblemSpec(501, "The provider rejected the credential of the server."),
    ProblemKind.NOT_CONFIGURED: ProblemSpec(501, "The server is not configured to serve the request."),
    ProblemKind.UPSTREAM_FAILED: ProblemSpec(
        502, "The data provider failed or sent an answer the server cannot read. The request was valid; retry it."
    ),
    ProblemKind.SERVER_BUSY: ProblemSpec(
        503,
        "The server is working on as many requests as it allows at once (`WD_RESTAPI_MAX_CONCURRENT`), or the answers "
        "it is building hold as many rows as it allows (`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`) and there was no room for "
        "this request in time. The request was not started; retry it after `Retry-After`.",
    ),
    ProblemKind.NOT_READY: ProblemSpec(
        503,
        "The server is running but cannot serve data: its settings are invalid, or neither its cache directory nor "
        "the temporary directory can be written to. Only `GET /ready` answers it; the server still answers `/health`. "
        "`checks` names what failed.",
    ),
    ProblemKind.UPSTREAM_UNREACHABLE: ProblemSpec(
        503, "The server could not reach the data provider (no connection). The request was valid; retry it."
    ),
    ProblemKind.UPSTREAM_QUOTA_EXHAUSTED: ProblemSpec(
        503,
        "The data provider refused the request because the quota or the rate limit of the key this server uses is used "
        "up for now. The key is accepted and the request was valid; retry it after `Retry-After`.",
    ),
    ProblemKind.UPSTREAM_TIMEOUT: ProblemSpec(
        504, "The data provider did not answer in time. The request was valid; retry it."
    ),
    ProblemKind.REQUEST_TIMEOUT: ProblemSpec(
        504,
        "The server did not answer within its request timeout. Narrow the request, or retry it: what the server "
        "had fetched is cached.",
    ),
    ProblemKind.INTERNAL_ERROR: ProblemSpec(500, "The server's own error, a defect. The cause is in the server log."),
}

#: the codes of what is refused where no exception of `wetterdienst.exceptions` says which kind it is: a refusal the API
#: makes itself, a `NotImplementedError` and an `OverflowError`. The codes of the exceptions are on their classes
REST_CODES: tuple[str, ...] = (
    "network-required",
    "invalid-option",
    "ndjson-refused",
    "date-out-of-range",
    "not-implemented",
)

#: the code of a problem of a kind that has no finer kind to name, where the error that was raised names none: a
#: Starlette's own 404 or 405, a refusal made in a handler
FALLBACK_CODES: dict[ProblemKind, str] = {
    ProblemKind.REQUEST_REFUSED: "invalid-request",
    ProblemKind.NOT_FOUND: "not-found",
    ProblemKind.NOT_IMPLEMENTED: "not-implemented",
}

_BY_STATUS: dict[int, ProblemKind] = {
    400: ProblemKind.REQUEST_REFUSED,
    403: ProblemKind.REQUEST_REFUSED,
    404: ProblemKind.NOT_FOUND,
    405: ProblemKind.METHOD_NOT_ALLOWED,
    422: ProblemKind.INVALID_PARAMETERS,
    500: ProblemKind.INTERNAL_ERROR,
    501: ProblemKind.NOT_IMPLEMENTED,
    502: ProblemKind.UPSTREAM_FAILED,
    503: ProblemKind.UPSTREAM_UNREACHABLE,
    504: ProblemKind.UPSTREAM_TIMEOUT,
}


def problem_type(kind: ProblemKind) -> str:
    """Give the `type` URN of a kind."""
    return f"urn:wetterdienst:problem:{kind.value}"


def default_kind(status_code: int) -> ProblemKind:
    """Give the kind a status stands for where the code that raised it names none: a 4xx refuses, a 5xx is our error."""
    if status_code in _BY_STATUS:
        return _BY_STATUS[status_code]
    return ProblemKind.REQUEST_REFUSED if status_code < 500 else ProblemKind.INTERNAL_ERROR


#: the phrases RFC 9110 renamed, which `HTTPStatus` of Python 3.11 and 3.12 still has the old way: pinned, so that the
#: `title` of a problem is the same on every Python
_PHRASES = {413: "Content Too Large", 414: "URI Too Long", 416: "Range Not Satisfiable", 422: "Unprocessable Content"}


def status_phrase(status_code: int) -> str:
    """Give the phrase of a status, as RFC 9457 asks of the `title` of a problem."""
    if status_code in _PHRASES:
        return _PHRASES[status_code]
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "Error"


class ProblemError(HTTPException):
    """An `HTTPException` that says which kind of problem it is, its `code` and the members beyond the standard ones."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        kind: ProblemKind | None = None,
        *,
        extra: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        tool_detail: str | None = None,
        code: str | None = None,
    ) -> None:
        """Raise a problem of `kind` (the one `status_code` stands for if none), with `extra` as members.

        `code` is the finer kind, see the module's text; None for a kind that has none.

        `tool_detail` is the `detail` for an MCP tool's request, where the advice of `detail` does not hold: the text
        an assistant is told, which is all of the problem it gets.
        """
        super().__init__(status_code=status_code, detail=detail, headers=dict(headers) if headers else None)
        self.kind = kind or default_kind(status_code)
        self.extra = dict(extra or {})
        self.tool_detail = tool_detail
        self.code = code


def kind_of(exc: StarletteHTTPException) -> ProblemKind:
    """Give the kind of an `HTTPException`: its own where it is a `ProblemError`, else the one its status stands for."""
    return exc.kind if isinstance(exc, ProblemError) else default_kind(exc.status_code)


def code_of(exc: StarletteHTTPException) -> str | None:
    """Give the `code` of an `HTTPException`: its own where it is a `ProblemError` that has one, else its kind's."""
    code = exc.code if isinstance(exc, ProblemError) else None
    return code or FALLBACK_CODES.get(kind_of(exc))


def new_request_id() -> str:
    """Make a request id."""
    return uuid.uuid4().hex


def request_id_from(header: str | None) -> str:
    """Take the id a client sent, if it is plain text of a sane length, else make one."""
    if header and _REQUEST_ID.fullmatch(header):
        return header
    return new_request_id()


def set_request_id(request_id: str) -> None:
    """Remember the id of the request being served, for the thread that serves it and the log."""
    _CURRENT_REQUEST_ID.set(request_id)


def current_request_id() -> str | None:
    """Give the id of the request being served, None outside one."""
    return _CURRENT_REQUEST_ID.get()


def problem_body(
    status_code: int,
    detail: str,
    kind: ProblemKind,
    request_id: str,
    *,
    errors: list[Any] | None = None,
    extra: Mapping[str, Any] | None = None,
    code: str | None = None,
) -> dict[str, Any]:
    """Build the body of a problem: the members of RFC 9457, `request_id`, `code`, `errors` and the kind's own."""
    problem: dict[str, Any] = {
        "type": problem_type(kind),
        "title": status_phrase(status_code),
        "status": status_code,
        "detail": detail,
        "instance": f"urn:wetterdienst:request:{request_id}",
        "request_id": request_id,
    }
    if code:
        problem["code"] = code
    if errors:
        problem["errors"] = errors
    if extra:
        problem.update(extra)
    return problem


def problem_headers(status_code: int, request_id: str, headers: Mapping[str, str] | None = None) -> dict[str, str]:
    """Give the headers of a problem: those it was raised with, the request id, `nosniff` and a `Retry-After`.

    A problem is sent past the middleware that adds the headers of the other answers where the middleware answers it
    itself (a refused host, the cap, the timeout) or Starlette's outermost one does (a 500): it carries its own.
    """
    given = dict(headers or {})
    lowered = {name.lower() for name in given}
    if CONTENT_TYPE_OPTIONS_HEADER.lower() not in lowered:
        given[CONTENT_TYPE_OPTIONS_HEADER] = NOSNIFF
    if REQUEST_ID_HEADER.lower() not in lowered:
        given[REQUEST_ID_HEADER] = request_id
    if status_code in RETRY_AFTER_STATUSES and "retry-after" not in lowered:
        given["Retry-After"] = str(RETRY_AFTER_SECONDS)
    return given


#: the media type of every error body, RFC 9457
PROBLEM_MEDIA_TYPE = "application/problem+json"


def problem_response(
    scope: Scope,
    status_code: int,
    detail: str,
    kind: ProblemKind | None = None,
    *,
    errors: list[Any] | None = None,
    extra: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    code: str | None = None,
) -> Response:
    """Answer a failure with the problem of this API, for the request whose ASGI `scope` this is.

    An MCP tool's request is answered with the text alone, as `text/plain`: FastMCP puts the body of a failed call
    into the tool error. Before 4.1.5 it wrote a body that is JSON as Python does (a dict as its repr); from 4.1.5 it
    writes it with `json.dumps`, so a JSON string would read with quotes and escapes for its line breaks, and a body
    that merely parses as JSON is rewritten (`1.50` comes out `1.5`). A body that is no JSON is appended as it is.
    The text of a 500 ends with the request id (`Request id: <id>`), which the problem of another request carries as
    `request_id`: the cause is in the server log, and the user has the id to quote to the operator (GH-4469).
    """
    from wetterdienst.ui.mcp import is_tool_request  # noqa: PLC0415

    request_id = (scope.get("state") or {}).get("request_id") or current_request_id() or new_request_id()
    # for the metrics, which count a request by the kind of its problem (`ui.metrics`)
    scope.setdefault("state", {})["problem"] = (kind or default_kind(status_code)).value
    given = problem_headers(status_code, request_id, headers)
    if status_code >= 500:
        # the id is what ties the log to the answer a caller reports
        log.warning(f"Request {request_id} failed with a {status_code}: {(kind or default_kind(status_code)).value}.")
    if is_tool_request(scope):
        # the id is in the problem a REST client gets (`request_id`) and in the log; a tool's text has no field for it,
        # so a 500, whose cause only the log has, ends with it, for the user to quote to the operator (GH-4469)
        text = f"{detail} Request id: {request_id}" if status_code == 500 else detail
        if code := code or FALLBACK_CODES.get(kind or default_kind(status_code)):
            # the tool's error is this text alone, so the code is its last words (GH-4897)
            text = f"{text} (code: {code})"
        return PlainTextResponse(text, status_code=status_code, headers=given)
    kind = kind or default_kind(status_code)
    body = problem_body(
        status_code, detail, kind, request_id, errors=errors, extra=extra, code=code or FALLBACK_CODES.get(kind)
    )
    return JSONResponse(body, status_code=status_code, headers=given, media_type=PROBLEM_MEDIA_TYPE)
