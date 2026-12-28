# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Helper class to support ``IoAccessor.export()``."""

import os
import re
from urllib.parse import parse_qs, unquote, unquote_plus, urlparse

from wetterdienst.exceptions import ExportRefusedError

# targets that name a file rather than a server, and so carry no credentials before a host; a Windows path
# such as `file://C:/data@x.csv` would otherwise read as user `C` with a password. Matched
# exactly: a dialect such as `sqlite+pysqlcipher` takes its passphrase from the password slot
_PATH_SCHEMES = frozenset({"file", "duckdb", "sqlite"})

# the query arguments whose value is a secret, by their decoded name in lower case: `password`, libpq's `sslpassword`,
# ODBC's `PWD`, `access_token`, `client_secret`, `api_key` and so on. `odbc_connect` is a whole ODBC connection
# string, password included
_SECRET_NAME = re.compile(
    r"password|passwd|passphrase|passcode|pwd|secret|token|credential|(account|api|access|encryption|private)[_-]?key"
    r"|scram_(client|server)_key|pass$|^(key|odbc_connect)$"
)
# a query argument. `&` is what separates them; `;` and `#` are read before a name too, for an address that writes
# them. The value runs to the next `&` that a name and `=` follow: SQLAlchemy reads a `;` or a `#` as part of it, and
# what follows an unencoded `&` of a password names no argument. It is read ahead, not consumed, so that an argument
# after a `;` inside another's value is found too
_ARGUMENT = re.compile(r"(?<=[?&;#])(?P<name>[^?&;#=]*)=(?=(?P<value>(?:[^&]|&(?![\w.%+-]+=))*))")


def _userinfo_password(rest: str) -> tuple[int, int] | None:
    """Find the password before the host in what follows `://` (see `redact_password`)."""
    username, colon, _ = rest.partition(":")
    if not colon or "/" in username:
        return None
    start = len(username) + 1
    host_end = min((i for i in (rest.find(c) for c in "/?#") if i != -1), default=len(rest))
    end = max(rest.find("@", start), rest.rfind("@", start, host_end))
    return None if end == -1 else (start, end)


def _query_secrets(rest: str) -> list[tuple[int, int]]:
    """Find the values of the query arguments that carry a secret in what follows `://`."""
    return [
        match.span("value")
        for match in _ARGUMENT.finditer(rest)
        if match["value"] and _SECRET_NAME.search(unquote_plus(match["name"]).strip().lower())
    ]


def _encoded_secret(rest: str, hidden: list[tuple[int, int]]) -> tuple[int, int] | None:
    """Find a secret of a `duckdb://` target that only shows once it is percent-decoded.

    The path of such a target and its `database` are decoded before DuckDB sees them, and MotherDuck reads a query in
    what results, `motherduck_token=` included, however its `?`, `=` and `&` were written. Where the decoded text
    still holds a secret with `hidden` hidden, everything from the first `?` or `%3F` is given.
    """
    mark = re.search(r"\?|%3f", rest, re.IGNORECASE)
    if mark is None:
        return None
    for start, end in sorted(hidden, reverse=True):
        rest = f"{rest[:start]}***{rest[end:]}"
    decoded = unquote(rest)
    if all(decoded[start:end] == "***" for start, end in _query_secrets(decoded)):
        return None
    return mark.end(), len(mark.string)  # the string as given, not as hidden


def redact_password(url: str) -> str:
    """Give back a connection string with its passwords replaced by ``***``, for a log line.

    The password slot before the host is where a SQL or CrateDB target carries its password and
    where the InfluxDB 2 and 3 targets carry their API token, and SQLAlchemy and libpq also take
    a password as an argument of the query (`?password=`). The CLI logs at INFO by default, so a
    target printed verbatim lands in cron mail, journald or a CI log. The username stays: it says
    which account was used and is no secret. The rest comes back as given.

    Every sink reads the target as SQLAlchemy does (`ConnectionString`), but ``urlparse``, the
    other common reading, disagrees with it on an unencoded ``@``, ``/``, ``#`` or ``?``, so
    whatever either reads as the password is hidden. Both start it after the first ``:``,
    provided no ``/`` comes before it. SQLAlchemy ends it at the first ``@`` after that, so a
    password holding a ``/`` is still found and an Azure-style username such as ``user@server``
    is kept; ``urlparse`` ends it at the last ``@`` before the host part ends at a ``/``, ``?``
    or ``#``, so a password holding an ``@`` is found.
    A target with no password but a ``host:port`` followed by an ``@`` in its path or query is cut
    at that ``@``, as SQLAlchemy reads it.

    In the query, the value of every argument whose name says it is a secret (`_SECRET_NAME`, in
    any case, percent-encoded or not) is hidden, up to the next ``&`` that starts another
    argument. An unencoded ``&`` with a ``name=`` after it cannot be told from one, so write it
    ``%26``. The query of a ``duckdb://`` or ``sqlite://`` target is read the same; a ``file://``
    target has none, and is given back as it is. Where a ``duckdb://`` target holds a secret
    percent-encoded, everything after its first ``?`` is hidden (`_encoded_secret`). Nothing here
    raises, so a log line naming a malformed target still prints.
    """
    scheme, separator, rest = url.partition("://")
    if not separator or scheme.lower() == "file":
        return url
    spans = _query_secrets(rest)
    if scheme.lower() not in _PATH_SCHEMES and (userinfo := _userinfo_password(rest)):
        spans.append(userinfo)
    if scheme.lower() == "duckdb" and (encoded := _encoded_secret(rest, spans)):
        spans.append(encoded)
    if not spans:
        return url
    # the two readings can overlap, as with an `@` in a password of the query: what either hides stays hidden
    spans.sort()
    merged = [spans[0]]
    for start, end in spans[1:]:
        if start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        rest = f"{rest[:start]}***{rest[end:]}"
    return f"{scheme}://{rest}"


# the pattern SQLAlchemy's `make_url` reads a URL with (`sqlalchemy/engine/url.py`), so that
# the sinks that do not connect through SQLAlchemy read a target as the ones that do. The
# password runs to the first `@`, so it may hold a `/`, `?`, `#` or `:` unencoded
_URL_PATTERN = re.compile(
    r"""
        (?P<name>[\w\+]+)://
        (?:
            (?P<username>[^:/]*)
            (?::(?P<password>[^@]*))?
        @)?
        (?:
            (?:
                \[(?P<ipv6host>[^/\?]+)\] |
                (?P<ipv4host>[^/:\?]+)
            )?
            (?::(?P<port>[^/\?]*))?
        )?
        (?:/(?P<database>[^\?]*))?
        (?:\?(?P<query>.*))?
    """,
    re.VERBOSE,
)

# whether a drive letter is a thing a path starts with; a variable so a test can read a target as Windows does
_WINDOWS = os.name == "nt"
_DRIVE_LETTER = re.compile(r"^/(?=[A-Za-z]:(?:[/\\]|$))")


def _refuse_nul(path: str) -> None:
    """Refuse a path with a NUL in it: no file name holds one, and a writer that is handed one fails in its own way.

    Python's `open` raises a `ValueError` for it, polars an `OSError`, and the NetCDF library stops at the NUL and
    writes the file whose name is the text before it. A target can carry one as `%00`.

    Raises:
        ExportRefusedError: The path holds a NUL character.

    """
    if "\x00" in path:
        # names no part of the target: it may carry a token or a password in its query or its credentials
        msg = "The target's path holds a NUL character (written %00), which no file name does."
        raise ExportRefusedError(msg)


def file_target_path(target: str) -> str:
    """Give the path a ``--target`` names, reading ``file://`` as a URI and anything else as a path.

    Everything after ``file://`` is the path, so ``file://out/data.csv`` stays relative and
    ``file:///data/out.csv`` is absolute. That text is percent-decoded, as the path of a URI
    ``Path.as_uri()`` or a browser gives is, so ``file:///home/me/my%20data/kl.csv`` names the
    directory ``my data``. On Windows the ``/`` the URI puts before a drive letter is dropped, so
    ``file:///C:/data/obs.csv`` names ``C:/data/obs.csv``; elsewhere a path starting ``/C:/`` is a
    directory of the root and is left. A target without the scheme is a plain path and is returned
    as given, ``%`` included.

    Raises:
        ExportRefusedError: The path holds a NUL character, which a target writes as ``%00``.

    """
    if not target.startswith("file://"):
        _refuse_nul(target)
        return target
    path = unquote(target.removeprefix("file://"))
    _refuse_nul(path)
    return _DRIVE_LETTER.sub("", path, count=1) if _WINDOWS else path


# a file sink is addressed by a path, not read with SQLAlchemy's pattern: a Windows path
# such as `duckdb:///C:\data\dwd.duckdb` would give it a host `C`
_FILE_PREFIXES = ("file://", "duckdb://")


class ConnectionString:
    """Read an export target, once, for every sink.

    A server target is read as SQLAlchemy reads it, whichever sink it is for: InfluxDB and
    CrateDB read it with `urlparse` before, which ends the host part at the first `/`, `?` or
    `#`, so a password holding one was split and its pieces became the port and database, and
    from there a log line. The username, password and database are percent-decoded, as
    SQLAlchemy decodes them. A DuckDB target is a path, and is read with `urlparse`: its path
    is a URI path, percent-decoded as a file target's is, so `duckdb:////home/me/my%20data/obs.duckdb`
    opens `/home/me/my data/obs.duckdb`, and a literal `%` followed by two hex digits is written
    `%25`. The path ends at a `?` or `#`, which are written `%3F` and `%23` in it. The slash after
    `duckdb://` separates the host from the path, so `duckdb:///obs.duckdb` is relative and
    `duckdb:////data/obs.duckdb` absolute; with no slash there (`duckdb://obs.duckdb`, `duckdb://dir/obs.duckdb`)
    everything after `duckdb://` is the relative file, as it is after `file://` (GH-4856). A file target's path is
    everything after `file://`, percent-decoded (`file_target_path`), so `file://out/data.csv` is relative and
    `file:///data/out.csv` absolute.

    Raises:
        ExportRefusedError: The target is not a URL, names a port that is not a number, or its
            password holds an unencoded `@`. SQLAlchemy ends the password at the first `@`, so
            the rest of it would be read as the host and port; that is told apart from a real
            host by the `@` left in it. The message names no part of the target. A password
            holding an `@` and, after it, a `/` or `?` reads as a shorter password, a host and
            a database or query, and a target with no password but a `host:port` and an `@` in
            its path or query reads as one with a password; no reading of the string can tell
            either from a target that means just that, so such an `@` is written `%40`.
            The path of a file or DuckDB target holds a NUL character (`%00`), as does the
            database of any other, written in its path or as the `database` or `bucket` of its
            query, which no file name has; the message does not repeat the target. (A `table`
            with one is not refused here.)

    """

    def __init__(self, url: str) -> None:
        """Initialize a ConnectionString object.

        Args:
            url: The URL to parse.

        """
        self.url_raw = url
        if url.startswith(_FILE_PREFIXES):
            self._host = self._port = self._username = self._password = None
            if url.startswith("file://"):
                # everything after `file://` is the path, as `alerts` and `history` read it:
                # `urlparse` takes the first segment of `file://out/data.csv` as a host and leaves
                # `/data.csv`, so the relative path would land at the root
                self._name, self._database, self._query = "file", None, ""
                self._path = file_target_path(url)
                return
            parsed = urlparse(url)
            self._name = parsed.scheme
            self._query = parsed.query
            if parsed.netloc:
                # `duckdb://weather.duckdb` and `duckdb://dir/obs.duckdb`: the file is everything after the two slashes,
                # as for `file://`, where the host is no host. It was taken for one (`urlparse` ends it at the first
                # `/`), so the `dir` of the second was dropped and the first fell back to a file named `dwd` (GH-4856)
                self._path = unquote(parsed.netloc + parsed.path)
                _refuse_nul(self._path)
                self._database = self._path
                return
            # the path is a URI path, percent-decoded as a `file://` one is
            self._path = unquote(parsed.path)
            _refuse_nul(self._path)
            self._database = self._path[1:] if parsed.path.startswith("/") else None
            return
        match = _URL_PATTERN.match(url)
        if match is None:
            msg = "The target is not a URL of the form scheme://[user[:password]@]host[:port][/database][?query]."
            raise ExportRefusedError(msg)
        parts = match.groupdict()
        host = parts["ipv4host"] or parts["ipv6host"]
        port = parts["port"] or None
        if "@" in (host or "") or "@" in (port or ""):
            msg = (
                "The target's password holds an '@' that is not percent-encoded, which ends it "
                "early, so the rest of it would be read as the host and port. Write it as %40."
            )
            raise ExportRefusedError(msg)
        # `int` reads digits such as `²` that a port is not made of, and names them when it fails
        if port is not None and not (port.isascii() and port.isdigit()):
            msg = "The target's port is not a number."
            raise ExportRefusedError(msg)
        self._name: str = parts["name"]
        self._host: str | None = host
        self._port: int | None = None if port is None else int(port)
        self._username: str | None = None if parts["username"] is None else unquote(parts["username"])
        self._password: str | None = None if parts["password"] is None else unquote(parts["password"])
        self._database: str | None = None if parts["database"] is None else unquote(parts["database"])
        self._query: str = parts["query"] or ""
        # `sqlite:///x%00.sqlite` names a file, and the database of a server has no NUL either, written in the path or
        # in the `database` or `bucket` of the query, where InfluxDB takes it
        for database in (self._database, self.get_query_param("database"), self.get_query_param("bucket")):
            _refuse_nul(database or "")
        self._path: str = self._database or ""

    @property
    def protocol(self) -> str:
        """Get the protocol from the URL."""
        return self._name.lower()

    @property
    def host(self) -> str | None:
        """Get the host from the URL."""
        return self._host

    @property
    def port(self) -> int | None:
        """Get the port from the URL."""
        return self._port

    @property
    def username(self) -> str | None:
        """Get the username from the URL, percent-decoded."""
        return self._username

    @property
    def password(self) -> str | None:
        """Get the password from the URL, percent-decoded."""
        return self._password

    @property
    def database(self) -> str:
        """Get the database name from the URL."""
        # Try to get database name from query parameter, then from the URL path.
        return self.get_query_param("database") or self.get_query_param("bucket") or self._database or "dwd"

    @property
    def table(self) -> str:
        """Get the table name from the URL."""
        return self.get_query_param("table") or "weather"

    @property
    def path(self) -> str:
        """Get the path from the URL."""
        return self._path

    def get_query_param(self, name: str) -> str | None:
        """Get a query parameter from the URL."""
        query = parse_qs(self._query)
        try:
            return query[name][0]
        except (KeyError, IndexError):
            return None
