# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""CEDA authentication for the Met Office MIDAS Open archive.

MIDAS Open files are only reachable with a bearer token (confirmed live: browsing
``data.ceda.ac.uk`` is anonymous, but downloading from ``dap.ceda.ac.uk`` 302-redirects to a login
page without one, and plain HTTP Basic auth against the download host does *not* work either --
CEDA requires the token exchange below). The token is minted from the user's CEDA username/password
(``Settings(auth={"ceda": "username:password"})`` / ``WD_AUTH__CEDA=username:password``) via
CEDA's token API and is a Keycloak-issued JWT, confirmed 3 days validity for both browser- and
API-issued tokens -- there is no refresh endpoint, so an expired token is simply replaced by
minting a new one.

The minted token is cached in-process (keyed by credentials) until shortly before its own ``exp``
claim, so a values query spanning many stations reuses one token instead of hitting CEDA's token
endpoint once per station (which is slow and risks rate-limiting the free account).
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import logging
import threading
import time
from typing import TYPE_CHECKING

from wetterdienst.exceptions import CredentialMissingError, DownloadError, NoInternetError
from wetterdienst.util.network import CREDENTIAL_REJECTED_STATUSES, as_outage, post_file, raise_if_credential_rejected

if TYPE_CHECKING:
    from pydantic import SecretStr

    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

_TOKEN_URL = "https://services.ceda.ac.uk/api/token/create/"  # noqa: S105 -- URL, not a credential

# re-mint this many seconds before the token's own expiry, to avoid handing out a token that expires
# mid-request.
_EXPIRY_MARGIN_SECONDS = 300
# used only if the token's ``exp`` claim can't be read; comfortably under the ~3-day real lifetime.
_FALLBACK_TTL_SECONDS = 3600

# in-process cache: the credentials -> (token, epoch seconds after which it must be re-minted).
# Keyed by the secrets themselves rather than by what they hold, so that the cache does not become
# somewhere the credentials sit in plain text for a debugger or a dump to find.
_TOKEN_CACHE: dict[tuple[SecretStr, SecretStr], tuple[str, float]] = {}
# serialises the check-then-mint so concurrent callers (e.g. the REST API's thread pool) don't each
# mint a redundant token on a cold cache.
_TOKEN_LOCK = threading.Lock()


def _token_valid_until(token: str) -> float:
    """Return the epoch second up to which ``token`` may be reused (its ``exp`` minus a margin).

    Reads the ``exp`` claim from the JWT payload without verifying the signature (the token is used
    as an opaque bearer; CEDA is the authority on validity). Falls back to a short TTL if the token
    is not a readable JWT.
    """
    # TypeError covers a payload that is valid JSON but not a dict (e.g. ``null``/list/number)
    with contextlib.suppress(IndexError, ValueError, TypeError, binascii.Error, json.JSONDecodeError, KeyError):
        payload_b64 = token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)  # restore base64 padding
        exp = json.loads(base64.urlsafe_b64decode(payload_b64))["exp"]
        return float(exp) - _EXPIRY_MARGIN_SECONDS
    return time.time() + _FALLBACK_TTL_SECONDS


def raise_if_ceda_rejected(file: File, settings: Settings) -> None:
    """Raise `CredentialRejectedError` for a download CEDA answered with a 401 or a 403, and forget the token (GH-3018).

    A download that was sent the bearer token. The token stays in the cache for its three days otherwise,
    and a long-running process (the REST API) would answer every request with the refusal of a token
    that was only revoked, though the account is fine.
    """
    if isinstance(file.content, Exception) and file.status in CREDENTIAL_REJECTED_STATUSES and settings.auth.ceda:
        _TOKEN_CACHE.pop(settings.auth.ceda, None)
    raise_if_credential_rejected(file, "CEDA", "CEDA", "username and password")


def require_ceda_credentials(settings: Settings) -> tuple[SecretStr, SecretStr]:
    """Give the configured CEDA username and password, a `CredentialMissingError` where there are none (GH-5313)."""
    if not settings.auth.ceda:
        msg = (
            "The Met Office's MIDAS Open archive needs a CEDA account. Register one for free at "
            "https://services.ceda.ac.uk and set WD_AUTH__CEDA=<username>:<password> (env var) "
            "or Settings(auth={'ceda': '<username>:<password>'}) (Python)."
        )
        raise CredentialMissingError(msg)
    return settings.auth.ceda


def get_ceda_token(settings: Settings) -> str:
    """Return a valid CEDA bearer token for the configured (username, password) credentials.

    A cached token is reused while it is still valid; otherwise a fresh one is minted from the
    credentials and cached. Raises `CredentialMissingError` if no credentials are configured,
    `NoInternetError` if CEDA cannot be reached, `CredentialRejectedError` if it refuses the username
    and password (HTTP 401 or 403), and `DownloadError` if it did not answer (a timeout, a dropped
    connection, a 5xx, a TLS failure; GH-3022) or answered with something that is no token (GH-5312):
    an empty Met Office result would not be told from a network without data.
    """
    credentials = require_ceda_credentials(settings)
    cached = _TOKEN_CACHE.get(credentials)
    if cached is not None and cached[1] > time.time():
        return cached[0]
    username, password = (part.get_secret_value() for part in credentials)
    with _TOKEN_LOCK:
        # re-check under the lock: another thread may have minted while we waited
        cached = _TOKEN_CACHE.get(credentials)
        if cached is not None and cached[1] > time.time():
            return cached[0]
        file = post_file(
            _TOKEN_URL,
            auth=(username, password),
            client_kwargs=settings.fsspec_client_kwargs,
            use_certifi=settings.use_certifi,
        )
        if isinstance(file.content, NoInternetError):
            # raised rather than answered with no token: every request of this provider starts here,
            # and an offline one would end as an empty result with a warning (GH-2640)
            raise file.content
        # CEDA refusing the username and password is not a token that failed to arrive: whoever runs the
        # process has to replace them, and the data requests that follow would only be sent to a login
        # page, see GH-3018
        raise_if_credential_rejected(file, "CEDA", "CEDA", "username and password")
        if isinstance(file.content, Exception):
            # CEDA that did not answer -- a timeout, a dropped connection, a body cut short, a 5xx, a
            # TLS failure -- is an outage, and not a missing token: every request of this provider
            # starts here, and one that went on would end as an empty Met Office result (GH-3022)
            failure = as_outage(file.content, _TOKEN_URL)
            if isinstance(failure, DownloadError):
                raise failure
            raise DownloadError(_TOKEN_URL, f"CEDA refused the token request with {file.status}") from file.content
        if file.status != 200:
            # a redirect, which post_file does not follow: CEDA answering the token request with
            # anything but a token, most likely its login page
            raise DownloadError(_TOKEN_URL, f"CEDA answered the token request with {file.status}, not with a token")
        try:
            # a 200 with a non-JSON body (e.g. an HTML login/error page) or a JSON body missing the
            # access_token field is an exchange failure, not data
            token = json.loads(file.content.getvalue())["access_token"]
        except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError) as error:
            raise DownloadError(_TOKEN_URL, "CEDA answered the token request with no token") from error
        if not isinstance(token, str) or not token:
            raise DownloadError(_TOKEN_URL, "CEDA answered the token request with no token")
        _TOKEN_CACHE[credentials] = (token, _token_valid_until(token))
        return token
