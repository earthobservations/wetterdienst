# Known Issues

These are issues of running wetterdienst that may depend on your environment and are likely not fixable on our side,
besides those listed on the repository. What an error of the library means, whatever the machine, is in
[Troubleshooting](usage/troubleshooting.md).

## Cache runs stale

If you run into an unexplainable error with empty result sets, as in
[this issue](https://github.com/earthobservations/wetterdienst/issues/678), try dropping the cache entirely. This
command prints the path of the cache folder (`wetterdienst info` shows it among other details):

```bash
wetterdienst cache
```

<details>
<summary>About the cache</summary>

We are quite happy with our [FSSPEC](https://github.com/fsspec/filesystem_spec) backed caching system, but from time to
time it can lead to such errors.

</details>

## SSL Certificate Verification Issues

In corporate environments with custom certificates, or with outdated system certificates, downloads can fail with
`SSLError: [SSL: CERTIFICATE_VERIFY_FAILED]`. Enabling the certifi certificate bundle can resolve it:

```python
from wetterdienst import Settings

settings = Settings(use_certifi=True)
# Use this settings object with your requests
```

Or via environment variable:

```bash
export WD_USE_CERTIFI=true
```

<details>
<summary>What this changes</summary>

It uses Mozilla's curated collection of root certificates instead of your system certificates. The errors may also show
as connection failures when downloading data. For more information, see the [settings documentation](usage/settings.md).

</details>

## BUFR without the ecCodes library (uv)

On Linux and macOS, after `uv add "wetterdienst[bufr]"` you have the `eccodes` bindings but not the compiled ecCodes library, so a request
for DWD road weather fails unless the system has one. Add the library in your project:

```bash
uv add "eccodeslib; sys_platform != 'win32'"
```

| Where | How to get the library |
| --- | --- |
| Linux x86-64 or arm64 (glibc 2.28+), macOS 15+ | the `eccodeslib` wheel (command above) |
| elsewhere, or with any installer | your system's ecCodes |
| Windows | the `eccodes` wheels carry it |

<details>
<summary>Which platforms the wheels cover</summary>

The `eccodeslib` wheels exist for x86-64 and arm64 Linux with glibc 2.28 or newer and for macOS 15 or newer, CPython
3.11 to 3.15, not free-threaded. Elsewhere, and for any installer, install your system's ecCodes
(`sudo apt install libeccodes0 libeccodes-data`, `brew install eccodes`).

The command `uv add "eccodeslib; sys_platform != 'win32'"` makes the wheel a requirement of your project on Linux and
macOS (Windows' `eccodes` wheels carry the library). `findlibs` loads the wheel's library ahead of a system one.

</details>

<details>
<summary>Why uv leaves the library out</summary>

DWD road weather is published as BUFR and read with the `eccodes` bindings, which need the compiled ecCodes library. pip
installs it with `eccodes` 2.43 or newer, as the `eccodeslib` wheel, where one exists, and so does `uv pip`.

The lock of uv (`uv add`, `uv sync`) does not: it locks `eccodes` for all platforms at once and so takes the
dependencies of one of its wheels, which does not ask for `eccodeslib` (the Windows wheels carry their own library;
[ecmwf/eccodes-python#150](https://github.com/ecmwf/eccodes-python/issues/150)).

So after `uv add "wetterdienst[bufr]"` the environment has the bindings and no library, and a request for road weather
data fails, telling you so, unless the system has one. In a checkout of wetterdienst the same holds for
`uv sync --extra bufr`: see the contributor setup, which has a dependency group for it.

</details>

## Crash at exit with ecCodes and pyproj on Linux

This applies to `findlibs` older than 0.1.4 only. The `bufr` and `eccodes` extras require 0.1.4 or newer from the
release after 0.183.0 on, so an install through them is not affected. Check your version, and upgrade it if it is older:

```bash
python -c "import importlib.metadata as m; print(m.version('findlibs'))"
pip install --upgrade "findlibs>=0.1.4"
```

<details>
<summary>What crashes, and why</summary>

On Linux, installing `eccodes` 2.43 or newer with pip, `uv pip` or another installer that reads its wheel's dependencies
pulls in the `eccodeslib` and `eckitlib` wheels, and `eckitlib` bundles its own copy of PROJ. `findlibs` 0.1.3 and older
loaded that library globally.

So a process that loaded `eccodes` and then imported `pyproj` (which the `radarplus` extra brings, as do geopandas or
cartopy) crashed at interpreter exit with `double free or corruption`, `free(): invalid pointer` or a segmentation
fault, exit status 134 or 139. Files your code wrote and closed are complete, but the exit status fails scripts and CI
jobs.

It was seen with `eckitlib` 2.3.0 and 2.5.0, not with 2.0.1. This was the upstream bug
[ecmwf/eckit#354](https://github.com/ecmwf/eckit/issues/354), fixed by `findlibs` 0.1.4
([ecmwf/findlibs#30](https://github.com/ecmwf/findlibs/pull/30)), which loads the library locally; see also
[#2441](https://github.com/earthobservations/wetterdienst/issues/2441).

</details>

<details>
<summary>When you can still meet it</summary>

You can still meet the crash of `findlibs` 0.1.3 and older where `eccodes` was installed without the `bufr` or `eccodes`
extra and the environment keeps an older `findlibs` (pip does not upgrade a package that already satisfies `eccodes`'
own requirement, which names no version), or where a constraint pins one.

Wetterdienst no longer imports `pyproj` ahead of `eccodes` for you, so code that reads DWD road BUFR and then imports
`pyproj` is affected too.

</details>

<details>
<summary>If you cannot upgrade findlibs</summary>

Import `pyproj` first, as the crash needs the other order:

```bash
python -c "import eccodes; import pyproj"; echo $?   # 134, with findlibs 0.1.3
python -c "import pyproj; import eccodes"; echo $?   # 0
```

Or install your distribution's ecCodes library and set `FINDLIBS_DISABLE_PACKAGE=yes` for the command that runs your
code, so that `findlibs` loads that library instead of the `eccodeslib` wheel's (on Debian 13,
`sudo apt-get install libeccodes0 libeccodes-data`). Both are needed: with the variable and no system library, `eccodes`
does not load at all.

The variable applies to every library `findlibs` looks up, so another package that relies on it to find a library in its
wheel no longer finds it. Scope it to the one command, as in `FINDLIBS_DISABLE_PACKAGE=yes python my_script.py`.

</details>

<details>
<summary>Which installs were never affected</summary>

An install that follows this project's `uv.lock` with a plain `uv sync` does not get the `eckitlib` wheel, since the
lock holds it only in its `eccodes-library` group, and uses a system library, so it was never affected by the crash.

Installs without the `eckitlib` wheel were never affected: where
`python -c "import importlib.metadata as m; print(m.version('eckitlib'))"` raises `PackageNotFoundError`, yours is not.
The Docker image does not install it.

</details>

## Raspberry Pi / Linux ARM

On a Raspberry Pi, **numpy** and **lxml** have to be in place before wetterdienst is installed:

```bash
# not all of these may be required to get lxml running
sudo apt-get install gfortran
sudo apt-get install libopenblas-base
sudo apt-get install libopenblas-dev
sudo apt-get install libatlas-base-dev
sudo apt-get install python3-lxml
```

Expanding the swap to 2048 MB may be required as well, via the swap file:

```bash
sudo nano /etc/dphys-swapfile
```

Thanks [chr-sto](https://github.com/chr-sto) for reporting back to us!