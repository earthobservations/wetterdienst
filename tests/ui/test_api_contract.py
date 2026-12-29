# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The REST API's contract (GH-2561): the version it is served under, and the one answer to a failure.

Offline: a reader is replaced by one raising a real exception of the library, and the request goes
through the app's routes and handlers.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient

from wetterdienst import exceptions
from wetterdienst.provider.knmi.observation import edr
from wetterdienst.ui import restapi
from wetterdienst.ui.problems import status_phrase
from wetterdienst.util import network

if TYPE_CHECKING:
    from collections.abc import Callable

#: both ways in: the current version and its alias
PREFIXES = ["/api/v1", "/api"]

_VALUES = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/kl/temperature_air_mean_2m",
    "stations": "01048",
}


_STATIONS = {"provider": "dwd", "network": "observation", "parameters": "daily/kl", "all": "true"}


@pytest.fixture
def client() -> TestClient:
    """Make a client that answers an unhandled exception as the server does, with its 500."""
    return TestClient(restapi.app, raise_server_exceptions=False)


def _without_ids(body: Any) -> Any:  # noqa: ANN401
    """Leave out the members that name the request, which differ between two requests to one path."""
    if isinstance(body, dict):
        return {key: value for key, value in body.items() if key not in ("instance", "request_id")}
    return body


def _raising(error: BaseException) -> Callable[..., None]:
    def raises(**_kwargs: object) -> None:
        raise error

    return raises


def _download_error(cause: BaseException | None = None) -> exceptions.DownloadError:
    error = exceptions.DownloadError("https://opendata.example.org/file.zip", "reason")
    error.__cause__ = cause
    return error


def _timeout() -> exceptions.DownloadError:
    return _download_error(TimeoutError())


# every status of the contract, by a real exception of the library: the reader raising it, the status
# the route answers, and the kind of problem it is (the last part of its `type`, GH-3065)
STATUS_TABLE = [
    pytest.param(exceptions.RequestError("the request cannot be served"), 400, "request-refused", id="400-request"),
    pytest.param(
        exceptions.InvalidParameterError("unknown parameter"), 400, "request-refused", id="400-invalid-parameter"
    ),
    pytest.param(OverflowError("date value out of range"), 400, "request-refused", id="400-overflow"),
    pytest.param(exceptions.StationNotFoundError("no such station"), 404, "not-found", id="404-station"),
    pytest.param(exceptions.ProviderNotFoundError("no such provider"), 404, "not-found", id="404-provider"),
    pytest.param(
        exceptions.CredentialMissingError("set WD_AUTH__X"), 501, "credential-missing", id="501-credential-missing"
    ),
    pytest.param(
        exceptions.CredentialRejectedError("WD_AUTH__X was rejected"),
        501,
        "credential-rejected",
        id="501-credential-rejected",
    ),
    pytest.param(exceptions.MissingDependencyError("pip install x"), 501, "dependency-missing", id="501-dependency"),
    pytest.param(exceptions.ConfigurationError("not set up"), 501, "not-configured", id="501-configuration"),
    pytest.param(
        NotImplementedError("History not implemented for X"), 501, "not-implemented", id="501-not-implemented"
    ),
    pytest.param(_download_error(), 502, "upstream-failed", id="502-download"),
    pytest.param(exceptions.MetaFileFormatError("not the layout"), 502, "upstream-failed", id="502-format"),
    pytest.param(
        exceptions.NoInternetError("No internet: could not reach https://x"),
        503,
        "upstream-unreachable",
        id="503-no-internet",
    ),
    pytest.param(
        exceptions.ProviderRateLimitError("https://api.example.org/", "KNMI's quota of the key is used up"),
        503,
        "upstream-quota-exhausted",
        id="503-quota-exhausted",
    ),
    pytest.param(_timeout(), 504, "upstream-timeout", id="504-timeout"),
    pytest.param(RuntimeError("/srv/secret/path"), 500, "internal-error", id="500-bug"),
    pytest.param(exceptions.WetterdienstError("unplaced"), 500, "internal-error", id="500-unplaced"),
]


def _is_a_problem(response: Any, status: int, kind: str | None = None) -> dict[str, Any]:  # noqa: ANN401
    """Assert the body RFC 9457 describes and return it, of the `kind` where one is given."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert {"type", "title", "status", "detail", "instance", "request_id"} <= set(body)
    assert body["type"].startswith("urn:wetterdienst:problem:")
    if kind is not None:
        assert body["type"] == f"urn:wetterdienst:problem:{kind}"
    assert body["instance"] == f"urn:wetterdienst:request:{body['request_id']}"
    assert response.headers["X-Request-ID"] == body["request_id"]
    assert ("Retry-After" in response.headers) == (status in (502, 503, 504))
    assert body["status"] == status
    assert body["title"] == status_phrase(status)
    assert isinstance(body["detail"], str)
    return body


# --- the version -------------------------------------------------------------------------------


@pytest.mark.parametrize("prefix", PREFIXES)
def test_the_version_reports_the_api_version(client: TestClient, prefix: str) -> None:
    """`/api/version` and `/api/v1/version` both report `api_version`, next to the package's version."""
    body = client.get(f"{prefix}/version").json()

    assert body["api_version"] == "1"
    assert body["version"]
    assert isinstance(body["mcp_enabled"], bool)


def _untimed(body: Any) -> Any:  # noqa: ANN401
    """Give an answer without the time its `metadata` says it was made at, which no two requests share."""
    if isinstance(body, dict) and isinstance(body.get("metadata"), dict):
        return {**body, "metadata": {**body["metadata"], "retrieved_at": ""}}
    return body


def test_every_documented_route_is_served_under_the_alias_too(client: TestClient) -> None:
    """Each path OpenAPI lists under `/api/v1` is answered under `/api` alike: one definition of a version.

    Asked without its parameters, a route answers a 422 or, where it needs none, its answer; the
    alias must not be a 404 or a 405, and gives the very body of the versioned route.
    """
    paths = [path for path in client.get("/openapi.json").json()["paths"] if path.startswith("/api/v1/")]

    assert {"/api/v1/version", "/api/v1/values", "/api/v1/stations", "/api/v1/alerts"} <= set(paths)
    for path in paths:
        if path.endswith(("/alerts", "/storm-cells", "/radar/frames")):
            # needs no parameter, and so goes to the feed
            continue
        versioned, alias = client.get(path), client.get(path.replace("/api/v1/", "/api/", 1))
        assert alias.status_code == versioned.status_code, path
        assert alias.status_code not in (404, 405), path
        assert _without_ids(_untimed(alias.json())) == _without_ids(_untimed(versioned.json())), path


def _without_time(answer: dict) -> dict:
    """Give an answer with a `metadata` block as it is but for the time it was made."""
    if "metadata" not in answer:
        return answer
    return {**answer, "metadata": {**answer["metadata"], "retrieved_at": None}}


@pytest.mark.parametrize(
    "path",
    ["/version", "/glossary?parameter=temperature_air_mean_2m", "/coverage?provider=dwd&network=observation"],
)
def test_both_prefixes_answer_alike(client: TestClient, path: str) -> None:
    """The alias is not another API: a request gives the same answer under both."""
    versioned, alias = client.get(f"/api/v1{path}"), client.get(f"/api{path}")

    assert versioned.status_code == alias.status_code == 200
    # the catalogues say when they were made, which two asks do not share
    assert _without_time(versioned.json()) == _without_time(alias.json())


def test_the_errors_are_the_same_under_both_prefixes(client: TestClient) -> None:
    """A failure is the same problem whichever way the request came in."""
    answers = [client.get(f"{prefix}/glossary", params={"limit": 0}) for prefix in PREFIXES]

    assert [answer.status_code for answer in answers] == [422, 422]
    assert _without_ids(answers[0].json()) == _without_ids(answers[1].json())


def test_the_openapi_document_describes_the_versioned_routes_alone(client: TestClient) -> None:
    """OpenAPI documents `/api/v1`; the alias is served and not listed, so a document has one path to each operation."""
    paths = client.get("/openapi.json").json()["paths"]
    api_paths = {path for path in paths if path.startswith("/api")}

    assert api_paths
    assert all(path.startswith("/api/v1/") for path in api_paths), api_paths
    assert "/api/v1/values" in api_paths
    assert "/api/values" not in paths


def test_the_operation_ids_do_not_carry_the_version(client: TestClient) -> None:
    """A client generated from the document, and an MCP tool, find an operation by an id without the version."""
    operations = {
        operation["operationId"]
        for path, item in client.get("/openapi.json").json()["paths"].items()
        if path.startswith("/api/")
        for operation in item.values()
    }

    assert "values_api_values_get" in operations
    assert "stations_api_stations_get" in operations
    assert not [operation for operation in operations if "v1" in operation]


def test_the_mcp_tools_are_the_endpoints_under_their_names() -> None:
    """The versioned paths give the same tools, one each, under the names agents call (GH-2561)."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def names() -> list[str]:
        async with Client(build_mcp_server(restapi.app)) as mcp_client:
            return [tool.name for tool in await mcp_client.list_tools()]

    tools = asyncio.run(names())

    assert sorted(tools) == sorted(
        [
            "alerts",
            "auth",
            "coverage",
            "glossary",
            "history",
            "interpolate",
            "issues",
            "kostra",
            "providers",
            "station_ids",
            "stations",
            "statistics",
            "storm_cells",
            "summarize",
            "values",
        ]
    )


@pytest.mark.parametrize("prefix", PREFIXES)
def test_the_providers_catalogue_has_a_request_id_and_refuses_with_a_problem(client: TestClient, prefix: str) -> None:
    """The catalogue has no row or station limit, but it is an endpoint of the API like the others (GH-3065, GH-2565).

    It answers with an `X-Request-ID` and the headers of a catalogue, and an unknown provider is the problem
    of any other 404, with the id in its body.
    """
    answer = client.get(f"{prefix}/providers", params={"provider": "dwd"})

    assert answer.status_code == 200, answer.text
    assert answer.headers["X-Request-ID"]
    assert answer.headers["X-Wetterdienst-API-Version"]
    _is_a_problem(client.get(f"{prefix}/providers", params={"provider": "nowhere"}), 404, "not-found")


def test_an_unknown_version_is_a_404_problem(client: TestClient) -> None:
    """A version that does not exist is not served as the current one."""
    _is_a_problem(client.get("/api/v2/version"), 404)


# --- the errors --------------------------------------------------------------------------------


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize(("error", "status", "kind"), STATUS_TABLE)
def test_a_failure_is_answered_with_the_status_of_its_place_in_the_hierarchy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, prefix: str, error: BaseException, status: int, kind: str
) -> None:
    """Every status of the contract, by a real exception raised where the values are read, under both prefixes."""
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))

    body = _is_a_problem(client.get(f"{prefix}/values", params=_VALUES), status, kind)

    if status in (400, 404, 501) and isinstance(error, NotImplementedError):
        assert body["detail"] == str(error)
    elif status in (400, 404):
        # the caller's to act on, so the sentence is the exception's
        assert body["detail"] == str(error)
    else:
        # the server's, the provider's or ours: the text is the log's, which names a setting, a path or a URL
        for secret in ("WD_AUTH", "pip install", "/srv/secret", "opendata.example.org", "No internet", "reason"):
            assert secret not in _text_of(body), secret


@pytest.mark.parametrize(("retry_after", "header"), [(1500, "1500"), (None, "600")], ids=["sent", "not-sent"])
def test_a_provider_quota_that_is_used_up_is_a_503_that_says_so_and_names_no_url_and_no_credential_problem(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, retry_after: int | None, header: str
) -> None:
    """KNMI's 403 `Quota exceeded` is the server's key used up, not a rejected one: a 503 with the reason (GH-4046).

    The sentence is the provider's quota and a retry later, the `Retry-After` is the wait the provider sent or the
    quota's default, the URL stays in the log and the kind is none of the credential's (a 501).
    """
    error = edr.quota_exceeded(
        "https://api.dataplatform.knmi.nl/edr/v1/collections/x", status=403, retry_after=retry_after
    )
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))

    response = client.get("/api/v1/values", params=_VALUES)
    body = _is_a_problem(response, 503, "upstream-quota-exhausted")

    assert body["detail"].startswith("KNMI's EDR API answered 403: the quota of 1,000 requests an hour")
    assert ".." not in body["detail"]
    assert body["detail"].lower().count("try again") == 1
    assert body["detail"].endswith(". The request was valid.")
    assert "dataplatform.knmi.nl" not in response.text
    assert "credential" not in response.text.lower()
    assert response.headers["Retry-After"] == header


def test_a_429_of_a_provider_is_a_503_that_asks_for_a_short_wait_and_promises_no_reset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """KNMI also limits the rate per second, so a 429 is not "the hour's quota": 60 seconds, no reset time (GH-4046)."""
    error = edr.rate_limited("https://api.dataplatform.knmi.nl/edr/v1/collections/x")
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))

    response = client.get("/api/v1/values", params=_VALUES)
    body = _is_a_problem(response, 503, "upstream-quota-exhausted")

    assert response.headers["Retry-After"] == "60"
    assert "hour has passed" not in body["detail"]
    assert "resets" not in body["detail"]
    assert ".." not in body["detail"]
    assert body["detail"].lower().count("try again") == 1


@pytest.mark.parametrize(("retry_after", "header"), [(121, "121"), (None, "60")], ids=["sent", "not-sent"])
def test_a_429_of_any_provider_is_a_503_with_the_wait_the_provider_sent_and_not_a_502(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, retry_after: int | None, header: str
) -> None:
    """A 429 of a provider that is not KNMI answers as the limit it is: 503 `upstream-quota-exhausted`, `Retry-After`.

    It was a 502 `upstream-failed`, which says the provider failed and not that the key or the client is limited
    (GH-4048). The sentence is neutral: it names no provider, no URL and no key.
    """
    error = network.rate_limited("https://opendata.example.org/api/x?api_key=SECRET", retry_after)
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))

    response = client.get("/api/v1/values", params=_VALUES)
    body = _is_a_problem(response, 503, "upstream-quota-exhausted")

    assert response.headers["Retry-After"] == header
    assert body["detail"].startswith("The provider answered 429: it limits how fast the key or client")
    assert body["detail"].endswith(". The request was valid.")
    assert ".." not in body["detail"]
    assert body["detail"].lower().count("try again") == 1
    assert ("asks for a wait" in body["detail"]) is (retry_after is not None)
    assert "opendata.example.org" not in response.text
    assert "SECRET" not in response.text


def _text_of(body: dict[str, Any]) -> str:
    """Give the text of a problem a caller reads."""
    return " ".join(str(value) for value in body.values())


def test_the_statuses_of_the_table_are_all_covered() -> None:
    """The table above is the contract's: 400, 404, 501, 502, 503, 504 and 500 each by an exception, and 422 below."""
    assert {param.values[1] for param in STATUS_TABLE} == {400, 404, 500, 501, 502, 503, 504}


@pytest.mark.parametrize(
    ("status", "phrase"),
    [(413, "Content Too Large"), (414, "URI Too Long"), (416, "Range Not Satisfiable"), (422, "Unprocessable Content")],
)
def test_the_title_of_a_renamed_status_is_the_same_on_every_python(status: int, phrase: str) -> None:
    """Python 3.11 and 3.12 say the old phrases, so the four RFC 9110 renamed are pinned (GH-4861)."""
    assert status_phrase(status) == phrase


def test_a_request_of_the_wrong_shape_is_a_422_problem_with_its_errors(client: TestClient) -> None:
    """A parameter that does not validate is a 422 problem: its lines in `detail`, the entries under `errors`."""
    body = _is_a_problem(client.get("/api/v1/glossary", params={"limit": 0}), 422)

    assert body["detail"] == "limit: Input should be greater than or equal to 1"
    assert [error["loc"] for error in body["errors"]] == [["query", "limit"]]


def test_a_path_that_does_not_exist_is_a_404_problem(client: TestClient) -> None:
    """Starlette's own 404 and 405 are problems too."""
    _is_a_problem(client.get("/api/v1/nope"), 404)
    _is_a_problem(client.post("/api/v1/version"), 405)


def test_an_unknown_provider_is_a_404_problem(client: TestClient) -> None:
    """A provider that does not exist is a 404 that points at the listing."""
    body = _is_a_problem(
        client.get(
            "/api/v1/stations", params={"provider": "nope", "network": "nope", "parameters": "x", "all": "true"}
        ),
        404,
    )

    assert "/api/providers" in body["detail"]


def test_a_problem_has_the_members_the_schema_declares(client: TestClient) -> None:
    """The members of every problem are the ones the OpenAPI `Problem` lists."""
    schema = client.get("/openapi.json").json()["components"]["schemas"]["Problem"]
    body = _is_a_problem(client.get("/api/v1/glossary", params={"limit": 0}), 422)

    assert set(body) <= set(schema["properties"])
    assert set(schema["required"]) <= set(body)


def test_an_unhandled_exception_is_the_fixed_500_over_http_and_through_mcp(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception no endpoint handled is a 500 naming its type; a tool error says the same, not its text (GH-2984)."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    monkeypatch.setattr("wetterdienst.ui.restapi.get_glossary", _raising(RuntimeError("/srv/secret/path")))
    sentence = "Internal server error (RuntimeError). The cause is in the server log."

    body = _is_a_problem(client.get("/api/v1/glossary"), 500)
    assert body["detail"] == sentence

    async def call() -> None:
        async with Client(build_mcp_server(restapi.app)) as mcp_client:
            await mcp_client.call_tool("glossary", {})

    with pytest.raises(ToolError) as error:
        asyncio.run(call())
    assert "HTTP error 500" in str(error.value)
    assert sentence in str(error.value)
    assert "/srv/secret/path" not in str(error.value)


# --- the endpoints that decided by themselves --------------------------------------------------


class _AlertsRaising:
    """Stand in for the alerts request, raising `error` where the snapshot is collected."""

    def __init__(self, error: BaseException) -> None:
        self.error = error

    def __call__(self, **_kwargs: object) -> _AlertsRaising:
        return self

    def query(self) -> None:
        raise self.error


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize(
    ("error", "status"),
    [
        pytest.param(exceptions.InvalidTimeIntervalError("before the window"), 400, id="interval"),
        pytest.param(exceptions.NotFoundError("no such thing"), 404, id="not-found"),
        pytest.param(exceptions.ConfigurationError("not set up"), 501, id="configuration"),
        pytest.param(_download_error(), 502, id="download"),
        pytest.param(_timeout(), 504, id="timeout"),
        pytest.param(exceptions.NoInternetError("No internet"), 503, id="no-internet"),
        # a `ValueError` from the provider is not the caller's mistake unless it says it is (GH-2985)
        pytest.param(ValueError("a defect of the parser"), 500, id="plain-value-error"),
    ],
)
def test_alerts_decides_by_the_hierarchy_too(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, prefix: str, error: BaseException, status: int
) -> None:
    """`alerts` asks the hierarchy like every endpoint, not a list of the exceptions it knew of (GH-2985)."""
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.DwdWeatherAlertRequest", _AlertsRaising(error))

    _is_a_problem(client.get(f"{prefix}/alerts"), status)


def test_alerts_a_date_that_does_not_parse_is_still_the_callers(client: TestClient) -> None:
    """The one refusal `alerts` made itself stays a 400 with the date in it, now by the hierarchy's `RequestError`."""
    body = _is_a_problem(client.get("/api/v1/alerts", params={"timestamp": "yesterday"}), 400)

    assert "yesterday" in body["detail"]


def test_stations_does_not_take_with_stations(client: TestClient) -> None:
    """A listing of stations is the stations, so `with_stations` is not offered nor read (GH-3034)."""
    parameters = {
        parameter["name"]
        for parameter in client.get("/openapi.json").json()["paths"]["/api/v1/stations"]["get"]["parameters"]
    }
    assert "with_stations" not in parameters
    assert "with_metadata" in parameters

    body = _is_a_problem(
        client.get("/api/v1/stations", params={**_STATIONS, "with_stations": "true"}),
        422,
    )
    assert "with_stations" in body["detail"]


# --- the errors in the OpenAPI document (GH-3129) ----------------------------------------------

#: every exception of the table above, which each route that reads from a provider is made to raise
_EACH_EXCEPTION = pytest.mark.parametrize("error", [pytest.param(case.values[0], id=case.id) for case in STATUS_TABLE])

_SERIES = {"provider": "dwd", "network": "observation", "parameters": "daily/kl/temperature_air_mean_2m"}
#: each route that reads from a provider: the path under `/api/v1`, what it asks for a reader to raise, its query
_READERS = [
    pytest.param("stations", "get_stations", _STATIONS, id="stations"),
    pytest.param("values", "get_values", _VALUES, id="values"),
    pytest.param("interpolate", "get_interpolate", {**_SERIES, "station": "01048", "timestamp": "2020-06-30"}, id="i"),
    pytest.param("summarize", "get_summarize", {**_SERIES, "station": "01048", "timestamp": "2020-06-30"}, id="s"),
    pytest.param("history", "get_stations", {**_SERIES, "stations": "01048"}, id="history"),
    pytest.param("issues", "get_issues", {"provider": "dwd", "network": "mosmix", "station": "10147"}, id="issues"),
]


def _declared(client: TestClient, route: str) -> dict[str, Any]:
    """Give the responses the OpenAPI document declares for a route under `/api/v1`."""
    return client.get("/openapi.json").json()["paths"][f"/api/v1/{route}"]["get"]["responses"]


def _is_declared(client: TestClient, route: str, status: int) -> bool:
    """Tell whether a route declares a status, as a problem that exists."""
    document = client.get("/openapi.json").json()
    response = _declared(client, route).get(str(status))
    if response is None:
        return False
    if "$ref" in response:
        response = document["components"]["responses"][response["$ref"].rsplit("/", 1)[1]]
    return "application/problem+json" in response["content"]


@_EACH_EXCEPTION
@pytest.mark.parametrize(("route", "reader", "query"), _READERS)
def test_a_route_declares_each_status_its_handler_answers(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    route: str,
    reader: str,
    query: dict[str, str],
    error: BaseException,
) -> None:
    """A status a failure is answered with is in the OpenAPI document of the route, by every exception of the table."""
    monkeypatch.setattr(f"wetterdienst.ui.restapi.{reader}", _raising(error))

    answered = client.get(f"/api/v1/{route}", params=query).status_code

    assert _is_declared(client, route, answered), f"{route} answers {answered} and does not declare it"


@_EACH_EXCEPTION
def test_alerts_declares_each_status_its_handler_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    """The same for `alerts`, which has the provider's request in place of a reader."""
    monkeypatch.setattr("wetterdienst.provider.dwd.alerts.DwdWeatherAlertRequest", _AlertsRaising(error))

    answered = client.get("/api/v1/alerts").status_code

    assert _is_declared(client, "alerts", answered)


_TAKING_SQL_ONCE = {
    "stations": ({**_STATIONS, "all": None}, ("sql",)),
    "values": (_VALUES, ("sql", "sql_values")),
    "interpolate": ({**_SERIES, "station": "01048", "timestamp": "2020-06-30"}, ("sql_values",)),
    "summarize": ({**_SERIES, "station": "01048", "timestamp": "2020-06-30"}, ("sql_values",)),
}


@pytest.mark.parametrize(
    ("route", "name"),
    [(route, name) for route, (_, names) in _TAKING_SQL_ONCE.items() for name in names],
)
def test_the_routes_that_took_sql_refuse_it_as_removed(client: TestClient, route: str, name: str) -> None:
    """A request that sends `sql` or `sql_values` is a 422 that says it was removed and what to do, on every route.

    The kind `sql-disabled` is gone from the document. The 403 that some of these routes declare is the one of the
    charts (`charts-disabled`, GH-4461), which names no SQL.
    """
    base, _ = _TAKING_SQL_ONCE[route]
    query = {key: value for key, value in base.items() if value is not None}

    for prefix in ("/api/v1", "/api"):
        body = _is_a_problem(
            client.get(f"{prefix}/{route}", params={**query, name: "value > 1"}), 422, "invalid-parameters"
        )
        assert f"{name}: {name} was removed: the REST API and the MCP tools no longer filter with SQL" in body["detail"]
        assert "filter the answer yourself" in body["detail"]
    assert "sql-disabled" not in client.get("/openapi.json").text


@pytest.mark.parametrize(
    ("route", "query", "status"),
    [
        pytest.param("coverage", {"provider": "dwd"}, 400, id="coverage-400"),
        pytest.param("coverage", {"provider": "nope", "network": "nope"}, 404, id="coverage-404"),
        pytest.param("auth", {"provider": "nope", "network": "nope"}, 404, id="auth-404"),
        pytest.param("providers", {"provider": "nope"}, 404, id="providers-404"),
        pytest.param("settings", {"unit_targets": '{"nope": "nope"}'}, 400, id="settings-400"),
    ],
)
def test_the_catalogue_and_the_settings_declare_what_they_refuse(
    client: TestClient, route: str, query: dict[str, str], status: int
) -> None:
    """The routes with no reader refuse by what they are asked, and say so."""
    _is_a_problem(client.get(f"/api/v1/{route}", params=query), status)

    assert _is_declared(client, route, status)


def test_every_route_declares_the_host_check_the_cap_the_timeout_and_the_defect(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The middleware answers every route under `/api/v1` with a 400 for its `Host`, and the 500, 503 and 504."""
    document = client.get("/openapi.json").json()
    routes = [path.removeprefix("/api/v1/") for path in document["paths"] if path.startswith("/api/v1/")]
    declared = {
        route: [status for status in (400, 500, 503, 504) if _is_declared(client, route, status)] for route in routes
    }
    monkeypatch.setenv("WD_RESTAPI_ALLOWED_HOSTS", "localhost")
    refused = TestClient(restapi.app, base_url="http://evil.example", raise_server_exceptions=False)

    assert routes
    for route in routes:
        _is_a_problem(refused.get(f"/api/v1/{route}"), 400, "host-not-allowed")
    assert all(statuses == [400, 500, 503, 504] for statuses in declared.values()), declared


def test_the_routes_of_the_document_are_the_routes_of_the_table_of_answers() -> None:
    """A route added to the API is given the statuses it can answer, or the document cannot be built."""
    paths = {path.removeprefix("/api/v1/") for path in restapi.app.openapi()["paths"] if path.startswith("/api/v1/")}

    assert paths == set(restapi._ROUTE_ANSWERS)  # noqa: SLF001


def test_a_status_with_a_retry_is_declared_with_its_header(client: TestClient) -> None:
    """The 502, 503 and 504 say after how long a request may be repeated, as they are answered."""
    components = client.get("/openapi.json").json()["components"]["responses"]

    for name in ("BadGateway", "Unavailable", "GatewayTimeout"):
        assert components[name]["headers"]["Retry-After"]["schema"] == {"type": "integer"}
    assert not any("headers" in components[name] for name in ("BadRequest", "NotFound", "InternalError"))
