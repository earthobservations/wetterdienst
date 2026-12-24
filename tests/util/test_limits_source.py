# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An argument beats the environment for the limits registered per cache directory (GH-4974).

`Settings(cache_max_bytes=...)` and `Settings(max_download_bytes=...)` of a script are not undone by the next plain
`Settings()` that reads `WD_CACHE_MAX_BYTES` / `WD_MAX_DOWNLOAD_BYTES`, as the official Docker image has them set.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from starlette.testclient import TestClient

from wetterdienst import Settings
from wetterdienst.ui import restapi
from wetterdienst.util import limits

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

GIB = 1024**3


@pytest.fixture(autouse=True)
def _no_registered_limits() -> Iterator[None]:
    limits.forget()
    yield
    limits.forget()


@pytest.fixture
def image_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set the environment of the Docker image: both limits and the cache directory."""
    monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("WD_CACHE_MAX_BYTES", "5GiB")
    monkeypatch.setenv("WD_MAX_DOWNLOAD_BYTES", "100MiB")
    return tmp_path


def _held_to(cache_dir: Path) -> tuple[int, int]:
    return limits.cache_limit(cache_dir), limits.download_ceiling("https://example.org/f", cache_dir)


def test_the_environment_alone_registers_its_values(image_environment: Path) -> None:
    """A process that has only the environment value behaves as before: the image's limit holds."""
    Settings()
    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)
    # and a later plain `Settings()` registers the same again
    Settings()
    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)


def test_an_argument_is_not_undone_by_a_plain_settings(image_environment: Path) -> None:
    """The case of the issue: `Settings(cache_max_bytes=0)` in a script, then any internal `Settings()`."""
    Settings(cache_dir=image_environment, cache_max_bytes=0, max_download_bytes=1000)
    assert _held_to(image_environment) == (0, 1000)
    Settings()
    Settings(cache_dir=image_environment)
    assert _held_to(image_environment) == (0, 1000)


def test_an_argument_that_equals_the_environment_is_still_an_argument(image_environment: Path) -> None:
    """The source of a value is not guessed from the value: 5 GiB passed is 5 GiB kept."""
    Settings(cache_dir=image_environment, cache_max_bytes="5GiB")
    Settings(cache_dir=image_environment, cache_max_bytes=0)
    assert limits.cache_limit(image_environment) == 0
    # the environment alone is not what the process is held to any more, for this directory
    Settings()
    assert limits.cache_limit(image_environment) == 0


def test_the_later_argument_replaces_the_earlier_one(image_environment: Path) -> None:
    """Two arguments for the same directory: the later wins, and the environment still does not."""
    Settings(cache_dir=image_environment, cache_max_bytes=1000, max_download_bytes=2000)
    Settings(cache_dir=image_environment, cache_max_bytes=3000, max_download_bytes=4000)
    Settings()
    assert _held_to(image_environment) == (3000, 4000)


def test_an_argument_replaces_what_the_environment_registered(image_environment: Path) -> None:
    """A plain `Settings()` first (the image's value), then the script's argument."""
    Settings()
    assert limits.cache_limit(image_environment) == 5 * GIB
    Settings(cache_dir=image_environment, cache_max_bytes=0)
    assert limits.cache_limit(image_environment) == 0


def test_an_argument_for_one_field_leaves_the_other_to_the_environment(image_environment: Path) -> None:
    """The source is kept per setting: an argument for the limit does not keep the ceiling from the environment."""
    Settings(cache_dir=image_environment, cache_max_bytes=0)
    Settings()
    assert _held_to(image_environment) == (0, 100 * 1024**2)


def test_an_argument_is_kept_for_its_directory_only(image_environment: Path, tmp_path: Path) -> None:
    """Another directory has its own entry, which the environment fills."""
    other = tmp_path / "other"
    Settings(cache_dir=image_environment, cache_max_bytes=0)
    Settings(cache_dir=other)
    assert limits.cache_limit(image_environment) == 0
    assert limits.cache_limit(other) == 5 * GIB


def test_an_assignment_is_an_argument(image_environment: Path) -> None:
    """`settings.cache_max_bytes = 0` is as good as the constructor, and a plain `Settings()` does not undo it."""
    settings = Settings()
    assert limits.cache_limit(image_environment) == 5 * GIB
    settings.cache_max_bytes = 0
    settings.max_download_bytes = 1000
    Settings()
    assert _held_to(image_environment) == (0, 1000)


def test_an_assignment_of_the_directory_carries_the_arguments_only(image_environment: Path, tmp_path: Path) -> None:
    """A settings object moved to another directory registers its argument there, the environment's value as such."""
    other = tmp_path / "moved"
    settings = Settings(cache_dir=image_environment, cache_max_bytes=0)
    settings.cache_dir = other
    assert limits.cache_limit(other) == 0
    assert limits.cache_limit(image_environment) == 0
    assert limits.download_ceiling("https://example.org/f", other) == 100 * 1024**2


@pytest.mark.usefixtures("image_environment")
def test_a_refused_assignment_counts_for_nothing(tmp_path: Path) -> None:
    """A value that fails validation leaves the source as it was: the setting is still the environment's."""
    settings = Settings()
    with pytest.raises(ValueError, match="cache_max_bytes"):
        settings.cache_max_bytes = "lots"  # ty: ignore[invalid-assignment]
    assert settings.cache_max_bytes == 5 * GIB
    # moved to another directory it registers the environment's value there, which an argument given since still beats
    settings.cache_dir = tmp_path / "moved"
    assert limits.cache_limit(tmp_path / "moved") == 5 * GIB
    Settings(cache_dir=tmp_path / "moved", cache_max_bytes=7)
    settings.cache_dir = tmp_path / "moved"
    assert limits.cache_limit(tmp_path / "moved") == 7


def test_a_dotenv_value_is_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A value of `.env` is no argument either."""
    env_file = tmp_path / ".env"
    env_file.write_text("WD_CACHE_MAX_BYTES=5GiB\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path / "cache"))
    Settings(cache_dir=tmp_path / "cache", cache_max_bytes=0)
    Settings()
    assert limits.cache_limit(tmp_path / "cache") == 0


def test_the_register_function_keeps_the_source_by_default(tmp_path: Path) -> None:
    """A direct call is an argument, and a value of the environment does not replace it."""
    limits.register(tmp_path, cache_max_bytes=10)
    limits.register(tmp_path, cache_max_bytes=99, argument=False)
    assert limits.cache_limit(tmp_path) == 10
    limits.forget()
    limits.register(tmp_path, cache_max_bytes=99, argument=False)
    limits.register(tmp_path, cache_max_bytes=98, argument=False)
    assert limits.cache_limit(tmp_path) == 98


def test_the_rest_servers_own_settings_do_not_undo_an_argument(image_environment: Path) -> None:
    """The server builds `Settings()` for its probes and requests: a script's argument in the same process stays."""
    Settings(cache_dir=image_environment, cache_max_bytes=0, max_download_bytes=1000)
    with TestClient(restapi.app) as client:
        assert client.get("/ready").status_code == 200
    assert _held_to(image_environment) == (0, 1000)


def test_the_rest_server_alone_is_held_to_the_environment(image_environment: Path) -> None:
    """Nothing was passed: the server's `Settings()` registers the image's values, as it did."""
    with TestClient(restapi.app) as client:
        assert client.get("/ready").status_code == 200
    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)


@pytest.mark.usefixtures("image_environment")
def test_a_failed_construction_leaves_no_arguments_for_the_next(tmp_path: Path) -> None:
    """The names a refused `Settings(...)` was given are not read by a settings object built without sources."""
    with pytest.raises(ValueError, match="max_download_bytes"):
        Settings(max_download_bytes=-1)
    constructed = Settings.model_construct(cache_max_bytes=0, cache_dir=tmp_path)
    assert constructed._arguments == {"cache_max_bytes", "cache_dir"}  # noqa: SLF001


@pytest.mark.usefixtures("image_environment")
def test_the_source_of_a_setting_is_no_part_of_the_settings_value(tmp_path: Path) -> None:
    """Two settings with the same values are equal, however each was filled."""
    assert Settings(cache_dir=tmp_path) == Settings()
    settings = Settings()
    settings.cache_dir = settings.cache_dir
    assert settings == Settings()
    assert Settings(cache_dir=tmp_path, cache_max_bytes=0) != Settings()
    assert Settings() != object()


@pytest.mark.parametrize("deep", [False, True])
def test_what_model_copy_updates_is_given_as_an_argument_is(image_environment: Path, *, deep: bool) -> None:
    """A copy's `update` was taken for the environment's once any field of the copy was assigned (GH-4994)."""
    original = Settings()
    copied = original.model_copy(update={"cache_max_bytes": 0, "max_download_bytes": 1000}, deep=deep)
    # the copy registers nothing by itself
    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)

    copied.fetch_ahead = 1
    assert _held_to(image_environment) == (0, 1000)
    Settings()
    assert _held_to(image_environment) == (0, 1000)

    # and the settings copied from are still the environment's
    limits.forget()
    original.fetch_ahead = 1
    Settings(cache_dir=image_environment)
    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)


def test_a_model_copy_without_an_update_keeps_what_was_given(image_environment: Path) -> None:
    """An argument of the original stays one in the copy, and the environment's stays the environment's."""
    copied = Settings(cache_max_bytes=0).model_copy()
    limits.forget()

    copied.fetch_ahead = 1
    Settings()

    assert _held_to(image_environment) == (0, 100 * 1024**2)


def test_a_size_written_with_its_unit_in_model_copy_is_registered_as_the_bytes_it_is(image_environment: Path) -> None:
    """`update` is not validated, and `"1GiB"` registered as it stands broke every download of the directory."""
    copied = Settings().model_copy(update={"cache_max_bytes": "1GiB", "max_download_bytes": "2GiB"})

    copied.fetch_ahead = 1

    assert _held_to(image_environment) == (GIB, 2 * GIB)


@pytest.mark.parametrize("size", [1e9, "1_000_000_000", "+1000000000"])
def test_a_size_the_field_takes_is_registered_whatever_it_is_written_as(image_environment: Path, size: object) -> None:
    """A float or a string of digits is a size to the field, and so to what is registered."""
    copied = Settings().model_copy(update={"cache_max_bytes": size, "max_download_bytes": size})

    copied.fetch_ahead = 1

    assert _held_to(image_environment) == (10**9, 10**9)


@pytest.mark.parametrize(
    "update",
    [{"cache_max_bytes": -5, "max_download_bytes": 0}, {"cache_max_bytes": "much", "max_download_bytes": None}],
)
def test_what_the_field_would_refuse_in_model_copy_is_not_registered(
    image_environment: Path, update: dict[str, object]
) -> None:
    """The directory keeps what it was held to."""
    copied = Settings().model_copy(update=update)

    copied.fetch_ahead = 1

    assert _held_to(image_environment) == (5 * GIB, 100 * 1024**2)
