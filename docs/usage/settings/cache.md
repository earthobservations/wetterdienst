# Cache and downloads

Downloaded files are kept in a folder named `wetterdienst` in your user's cache directory, so a second request for the
same data does not download it again. `wetterdienst cache`, or `Settings().cache_dir` in Python, says where it is; the
[usual places](../python-api/exceptions.md#cache) differ by system.

| You want to | Set |
| --- | --- |
| move the folder | `WD_CACHE_DIR=/path/to/folder` |
| download every file every time | `WD_CACHE_DISABLE=true` |
| keep it to a size | `WD_CACHE_MAX_BYTES=5GiB` |

If the folder cannot be written, a temporary one is used for that process, with one warning. A full disk does not fail
a request: the data comes from the source and is not kept, and the log says so.

## When a file is asked for again

A copy is served for a time that depends on the file: minutes for current values, 12 hours for most station lists,
for good for closed archives. After that the source is asked whether the file has changed, with the `ETag` and
`Last-Modified` it sent. An unchanged file is not downloaded again, and its copy is good for another term.

- A source that sends neither is asked for the whole file, as before.
- A copy whose download is more than a day old is downloaded in full when its time is up, whatever the source says
  about it. For a file that is kept longer than half a day, the limit is twice that time instead.
- Closed archives, which are kept for good, are not asked about.
- For this, an expired copy stays in the folder a while longer. `WD_CACHE_MAX_BYTES` still holds the size.

## Cache size

`cache_max_bytes` limits what the downloaded files take together. It is `0`, no limit, for the library and the command
line; the [Docker image](../../web-app/run-your-own.md#what-the-cache-needs-on-disk) sets `5GiB`. A size is a number of
bytes, or a text such as `500MB` or `5GiB`.

- Over the limit, the files used least recently go first, down to about 90 % of it, and are fetched again when needed.
- The cache can be above the limit for a while: by about a tenth of it, plus everything used in the last 5 minutes,
  which is never removed, and what other processes add to the folder.
- There is no background job: a download makes room. An idle server stays above its limit until the next request.
- The limit belongs to the folder. Every `Settings` that names the folder shares it, and the last one that was given a
  limit as an argument decides.
- The database of directory listings, a few megabytes, is not counted.

## Large files

A single download may be at most `max_download_bytes`, 256 MiB by default. A larger file fails with a `DownloadError`
whose message names the limit. Raise it with `WD_MAX_DOWNLOAD_BYTES`. A download that takes longer than an hour fails as
well.

<details>
<summary>Files with a ceiling of their own</summary>

The hourly record of one NOAA GHCN station may be 3 GiB and a month of DWD RADOLAN grids 2 GiB. The setting can raise these ceilings but not lower them. Directory pages, the answers of
POST requests and the KML runs of `dwd/mosmix` and `dwd/dmo` stay at the default whatever the setting says.

</details>

## Proxy and certificates

Downloads use fsspec and aiohttp. To use the proxy of your environment (`HTTPS_PROXY`), let the client trust it:

```python
from wetterdienst import Settings

settings = Settings(fsspec_client_kwargs={"trust_env": True})
```

or set `WD_FSSPEC_CLIENT_KWARGS='{"trust_env": true}'`. What you give is added to the defaults, a User-Agent header and
a `timeout` of 30, and your value wins for the same key. `headers` is added header by header: your own header is sent
beside the User-Agent, and only a `User-Agent` of your own, in any capitalisation, replaces it.

If certificates fail to verify, try `use_certifi=True` (`WD_USE_CERTIFI=true`), which uses the certificates of
[certifi](https://pypi.org/project/certifi/).

<details>
<summary>What the timeout measures</summary>

It is the seconds a request may wait: for a connection, for the first byte, or between two bytes. A download that keeps
arriving is not cut off for being slow. `"timeout": None` (`null` in the variable) uses aiohttp's own default: five
minutes for the whole request, 30 seconds to connect.

</details>

## Fetching ahead

While one station is read, the files of the next `fetch_ahead` stations are fetched, for `dwd/observation`,
`dwd/derived`, `chmi`, `hungaromet`, `imgw/meteorology` and `smhi`. `0` reads one station after the other. It needs the
cache, and `summarize` does not use it (`interpolate` does). A host sees at most 8 such connections from one process.

## Files that cannot be read

A cached file that cannot be read, such as a cut download or an error page the provider answered with a success code, is
dropped, and the next request fetches it again. So a broken file does not stay for as long as the cache would keep it.
Which failures count, and where this does not apply, is in the
[architecture notes](../../contribution/architecture.md#the-network-layer).
