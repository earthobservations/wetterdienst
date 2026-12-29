# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The live progress bar: one line on stderr that moves in place and is gone when the work is done (GH-5212).

It is apart from the bars that are written into the log at INFO (`util.logging.TqdmToLogger`), which stay as they are.

Who sees it:

- the library where `Settings.progress` (`WD_PROGRESS`) is on,
- the command line in a terminal, which decides for itself (`command_line`),
- never a request of the REST API or of an MCP tool (`silenced_for_server`).

One line is all there is: a bar opened while another is shown (the download of a file within a walk over stations)
takes the line, and the other comes back when it is done. Log records and warnings written to the console in the
meantime go above it. In a notebook each bar is a widget (where `ipywidgets` is installed), and none of this applies.

tqdm is imported where a bar is made, so that the command line can import this for `--help` and a completion.
"""

from __future__ import annotations

import logging
import sys
import threading
import warnings
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, ClassVar
from weakref import WeakSet

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from wetterdienst.settings import Settings

#: set for a request of a server, whose stderr is nobody's to watch
_SERVER: ContextVar[bool] = ContextVar("wetterdienst.progress.server", default=False)
#: None outside the command line, where `Settings.progress` decides; else whether the running command shows a bar
_command_line: bool | None = None
#: the bars that are open, the last of which has the line. Compared by identity: tqdm's `==` compares positions
_bars: list[Any] = []
#: held while a bar is drawn and while something is written above it
_lock = threading.RLock()
#: gives back what was changed to write above the bar, while there is one
_restores: list[Callable[[], None]] = []
#: how many log records and warnings are being written where the bar was: none is drawn until the last is out
_writing = 0
#: set in a thread while it draws a bar
_drawing = threading.local()
_classes: dict[type, type] = {}


@contextmanager
def silenced_for_server() -> Generator[None]:
    """Show no bar in the block, a request of a server, and in the threads that copy its context."""
    token = _SERVER.set(True)
    try:
        yield
    finally:
        _SERVER.reset(token)


def command_line(*, live: bool) -> Callable[[], None]:
    """Have the command line decide whether there is a bar, whatever the settings say; give back what undoes it."""
    global _command_line  # noqa: PLW0603
    before = _command_line
    _command_line = live

    def restore() -> None:
        global _command_line  # noqa: PLW0603
        _command_line = before

    return restore


def _is_shown(settings: Settings) -> bool:
    # `pythonw` has no stderr, and a program may have closed it
    if _SERVER.get() or sys.stderr is None or getattr(sys.stderr, "closed", False):
        return False
    return settings.progress if _command_line is None else _command_line


def _bar_class() -> Any:  # noqa: ANN401
    """Give the bar of the environment (a widget in a notebook, a line elsewhere), drawn only while it is on top."""
    from tqdm.auto import tqdm as auto  # noqa: PLC0415
    from tqdm.utils import disp_trim  # noqa: PLC0415

    tqdm: Any = auto
    if tqdm not in _classes:
        notebook = any(base.__module__ == "tqdm.notebook" for base in tqdm.__mro__)

        class _Bar(tqdm):
            # a registry of its own: a bar here must not move the position of the bars of the log, whose lines would
            # then differ
            _instances: ClassVar = WeakSet()
            # no thread that redraws behind the back of the lock
            monitor_interval = 0
            is_notebook = notebook
            #: how many are writing where the bar was, which is off the line until the last is done (`_hide`)
            hidden_by = 0

            if not notebook:

                def display(self, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
                    with _lock:
                        if not _bars or _bars[-1] is not self or self.hidden_by or _writing:
                            return False
                        # a warning from inside the draw is written where it is: taking the line for it would draw,
                        # and warn, again
                        _drawing.now = True
                        try:
                            # a terminal that cannot be written to costs the bar, not the request
                            with suppress(OSError):
                                return super().display(*args, **kwargs)
                            return False
                        finally:
                            _drawing.now = False

                # tqdm releases its lock after a draw with no `finally`: Ctrl-C or a failing stderr in the draw would
                # leave it held, and every other thread waiting for it
                def refresh(self, *_args: Any, **_kwargs: Any) -> Any:  # noqa: ANN401
                    with _lock, suppress(OSError):
                        return super().refresh(nolock=True)

                def clear(self, *_args: Any, **_kwargs: Any) -> Any:  # noqa: ANN401
                    with _lock, suppress(OSError):
                        return super().clear(nolock=True)

                @staticmethod
                def format_meter(*args: Any, **kwargs: Any) -> str:  # noqa: ANN401
                    # a line wider than the terminal wraps and cannot be taken back; old releases of tqdm do not
                    # cut a line that has no bar in it
                    line = tqdm.format_meter(*args, **kwargs)
                    ncols = kwargs.get("ncols")
                    return disp_trim(line, ncols) if ncols else line

        _Bar.set_lock(_lock)
        _classes[tqdm] = _Bar
    return _classes[tqdm]


class ProgressBar:
    """A bar that is shown, or nothing where none is: every method is safe either way."""

    def __init__(self, bar: Any = None) -> None:  # noqa: ANN401
        """Wrap a tqdm bar, or none."""
        self._bar = bar
        #: whether the bar counts towards a total that is known
        self.has_total = bar is not None and bar.total is not None

    @property
    def shown(self) -> bool:
        """Tell whether there is a bar to count on."""
        return self._bar is not None

    def set_total(self, total: int | None) -> None:
        """Give the total once it is known, which is only before anything is counted."""
        if self._bar is not None and total is not None and not self._bar.n:
            self._bar.reset(total=total)

    def update(self, n: int = 1) -> None:
        """Count `n` more."""
        if self._bar is not None:
            self._bar.update(n)

    @contextmanager
    def hidden(self) -> Generator[None]:
        """Take the bar off the line while the block runs: for what the caller of a generator writes itself."""
        bar = self._bar
        if bar is None:
            yield
            return
        _hide(bar)
        # not drawn again where the block raises, which closes the bar
        yield
        _show(bar)


_NOTHING = ProgressBar()


@contextmanager
def progress_bar(
    settings: Settings,
    description: str,
    *,
    total: int | None = None,
    at_most: int | None = None,
    stations: bool = True,
    **kwargs: Any,  # noqa: ANN401
) -> Generator[ProgressBar]:
    """Show a bar for the length of the block, where one is shown at all.

    With `total` it counts stations towards it. With `at_most` it counts them without a percentage, the number that
    will be read not being known: the walk may end before the last of them. With `stations=False` the arguments go to
    tqdm as they are.
    """
    if not _is_shown(settings):
        yield _NOTHING
        return
    if stations:
        # one update a station: each is drawn, or a slow station stands under the count of one before it
        kwargs["mininterval"] = 0
    if stations and total is not None:
        kwargs["bar_format"] = "{desc}: {n_fmt}/{total_fmt} stations |{bar}| {percentage:3.0f}% [{remaining} left]"
    elif stations:
        kwargs["bar_format"] = "{desc}: {n_fmt} read, up to %d stations [{elapsed}]" % at_most  # noqa: UP031
    #: the bar once it is open: Ctrl-C anywhere from then on closes it
    held: list[Any] = []
    try:
        _open(held, description, total=total, **kwargs)
        yield ProgressBar(held[0]) if held else _NOTHING
    finally:
        if held:
            _close(held[0])


@contextmanager
def progress_status(settings: Settings, description: str) -> Generator[None]:
    """Say what is being done for the length of the block, where nothing can be counted."""
    with progress_bar(settings, description, stations=False, bar_format="{desc} ..."):
        yield


def _blank(bar: Any) -> None:  # noqa: ANN401
    """Take the line the bar is on for empty. Call with the lock held."""
    bar.clear()
    with suppress(OSError):
        bar.fp.flush()


def _hide(bar: Any) -> None:  # noqa: ANN401
    """Take a bar off the line until `_show`, for the caller of a walk to write."""
    with _lock:
        # only the bar that has the line is on it: clearing another would wipe that one
        if not bar.hidden_by and not _writing and _bars and _bars[-1] is bar:
            _blank(bar)
        bar.hidden_by += 1


def _show(bar: Any) -> None:  # noqa: ANN401
    """Draw a bar again once the last that hid it is done."""
    with _lock:
        bar.hidden_by -= 1
        bar.refresh()


def _open(held: list[Any], description: str, **kwargs: Any) -> None:  # noqa: ANN401
    """Open a bar and put it into `held`, for the caller to close; none where tqdm is switched off."""
    cls = _bar_class()
    try:
        bar = cls(
            desc=description,
            file=sys.stderr,
            leave=False,
            position=None if cls.is_notebook else 0,
            dynamic_ncols=True,
            # not what `TQDM_DELAY` and `TQDM_INITIAL` say: a bar closed within a delay would stay on the line
            delay=0,
            initial=0,
            miniters=1,
            **kwargs,
        )
    except OSError:
        # tqdm flushes stderr as it makes a bar, which fails once a write has (a terminal that is gone)
        return
    if bar.disable:
        # the environment has tqdm's bars off (`TQDM_DISABLE`), this one with them
        return
    with _lock:
        if not cls.is_notebook:
            _ignore_a_size_of_zero(bar)
            if not _bars:
                _restores.extend(_write_above_the_bar())
            elif not _writing and not _bars[-1].hidden_by:
                _blank(_bars[-1])
        held.append(bar)
        _bars.append(bar)
        bar.refresh()


def _ignore_a_size_of_zero(bar: Any) -> None:  # noqa: ANN401
    """Take a terminal that gives no size (0 by 0, as some pseudo-terminals do) for one of unknown size.

    tqdm would take it for one with no row to draw on, and show nothing.
    """
    measure = bar.dynamic_ncols
    if not callable(measure):
        return

    def measured(fp: Any) -> tuple[int | None, ...]:  # noqa: ANN401
        return tuple(size if size and size > 0 else None for size in measure(fp))

    bar.dynamic_ncols = measured
    bar.ncols, bar.nrows = measured(bar.fp)


def _close(bar: Any) -> None:  # noqa: ANN401
    """Take a bar off the line for good, give the line back to the one below it and undo what was wrapped."""
    with _lock:
        try:
            # asked of the bar: a walk left unfinished is closed as Python shuts down, when nothing can be imported
            if bar.is_notebook:
                # a widget that closes short of its total is painted as failed: a walk that had enough is not
                bar.total = None
            elif not bar.hidden_by and not _writing and _bars and _bars[-1] is bar:
                _wipe(bar)
            # tqdm writes the carriage return of a close outside of what is overridden here
            with suppress(OSError):
                bar.close()
        finally:
            # no loop in this block: CPython 3.13 does not release a lock where Ctrl-C comes as a loop turns
            _forget(bar)


def _wipe(bar: Any) -> None:  # noqa: ANN401
    """Blank the whole line: tqdm blanks what it last noted, which a draw cut short by Ctrl-C had not yet."""
    ncols = bar.dynamic_ncols(bar.fp)[0] if bar.dynamic_ncols else bar.ncols
    if ncols:
        with suppress(OSError):
            bar.fp.write("\r" + " " * ncols + "\r")


def _forget(bar: Any) -> None:  # noqa: ANN401
    """Drop a bar that is closed. Call with the lock held."""
    for index, other in enumerate(_bars):
        if other is bar:
            del _bars[index]
            break
    if _bars:
        _bars[-1].refresh()
        return
    while _restores:
        _restores.pop()()


@contextmanager
def _above() -> Generator[None]:
    """Take the line from whichever bar is on it, let the block write, and draw the bar again below.

    The lock is not held meanwhile: what writes may take a lock of its own, a log handler's, that another thread
    holds while it waits for this one.
    """
    if getattr(_drawing, "now", False):
        yield
        return
    taken: list[bool] = []
    try:
        _take_the_line(taken)
        yield
    finally:
        if taken:
            _give_the_line_back()


def _take_the_line(taken: list[bool]) -> None:
    global _writing  # noqa: PLW0603
    with _lock:
        if not _writing and _bars and not _bars[-1].hidden_by:
            _blank(_bars[-1])
        _writing += 1
        taken.append(True)


def _give_the_line_back() -> None:
    global _writing  # noqa: PLW0603
    with _lock:
        _writing -= 1
        if not _writing and _bars:
            _bars[-1].refresh()


def _writes_to_the_console(handler: logging.Handler) -> bool:
    if not isinstance(handler, logging.StreamHandler) or isinstance(handler, logging.FileHandler):
        return False
    stream = getattr(handler, "stream", None)
    if stream is None:
        return False
    if any(stream is console for console in (sys.stderr, sys.stdout, sys.__stderr__, sys.__stdout__)):
        return True
    isatty = getattr(stream, "isatty", None)
    try:
        return bool(isatty and isatty())
    except ValueError:  # closed
        return False


def _write_above_the_bar() -> list[Callable[[], None]]:
    """Have the console handlers of logging, and the warnings of Python, write above the bar."""
    loggers = [logging.root, *list(logging.Logger.manager.loggerDict.values())]
    handlers = {id(h): h for logger in loggers if isinstance(logger, logging.Logger) for h in logger.handlers}
    if logging.lastResort is not None:
        # what writes a warning where no handler is configured
        handlers[id(logging.lastResort)] = logging.lastResort
    restores = [_wrap(h, "emit") for h in handlers.values() if _writes_to_the_console(h)]
    restores.append(_wrap(warnings, "showwarning"))
    return restores


def _wrap(owner: Any, name: str) -> Callable[[], None]:  # noqa: ANN401
    had = name in vars(owner)
    original = getattr(owner, name)
    if getattr(original, "writes_above_the_bar", False):
        # one that was put back after its bar was gone, as `warnings.catch_warnings` does: it serves this bar as well
        return lambda: None

    def above(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        with _above():
            original(*args, **kwargs)

    # a function takes any attribute, which ty does not know
    above.writes_above_the_bar = True  # ty: ignore[missing-attribute]
    setattr(owner, name, above)

    def restore() -> None:
        # not where someone else has replaced it meanwhile
        if vars(owner).get(name) is not above:
            return
        if had:
            setattr(owner, name, original)
        else:
            delattr(owner, name)

    return restore
