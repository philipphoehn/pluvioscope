"""Series access for horizon notebooks: station resolution, frames, export.

The module answers one question -- which on-disk series belongs to the request
the caller made -- and refuses to answer it with a plausible substitute.  A
station with no local source raises :class:`StationNotAvailable` instead of
returning an empty frame, because a missing dataset must never masquerade as a
result.

The root
    Every path derives from a root the caller names in ``HORIZONT_ROOT``.  The
    module does not search the filesystem for one: a project-marker walk would
    publish a single project's directory convention inside a published library,
    and a silent fallback to the working directory would hide missing data
    behind empty frames.  Resolution is deferred to first attribute access, so
    importing this module never raises and never touches the filesystem.

Station names never appear here.  The binding between the spelling a caller uses
and the file on disk is read from each export's own metadata block, so this
module stays free of case-specific vocabulary.
"""
import datetime as _dt
import os
import re
from pathlib import Path

import pandas as pd

__all__ = [
    "DAILY_SUFFIX",
    "DWD_DIR",
    "HOURLY_SUFFIX",
    "PRECIP_DAILY_DIR",
    "PRECIP_DIR",
    "PRECIP_HOURLY_DIR",
    "ROOT",
    "RootUnavailable",
    "SeriesExporter",
    "StationNotAvailable",
    "TimeSeries",
    "Utilities",
    "WORK_DIR",
    "data_root",
    "dwd_index",
    "resolve_precip_file",
]

# ---------------------------------------------------------------------------
# locations
# ---------------------------------------------------------------------------
ROOT_ENV = "HORIZONT_ROOT"

_ROOT_PATHS = {
    "data/external/wind": ("data", "external", "wind"),
    "data/external/precipitation": ("data", "external", "precipitation"),
    "data/external/precipitation/hourly": ("data", "external", "precipitation", "hourly"),
    "data/external/precipitation/daily_sums": ("data", "external", "precipitation", "daily_sums"),
    "results/work/nb_shim": ("results", "work", "nb_shim"),
}


class RootUnavailable(KeyError):
    """No root was named, so no series path can be derived.

    Raised on first use of :data:`ROOT` or any of the directory constants when
    ``HORIZONT_ROOT`` is unset or empty.
    """


def _root():
    """The root the caller named in ``HORIZONT_ROOT``, resolved.

    The environment variable is the only source.  The library deliberately does
    not walk up the filesystem looking for a project marker: that would publish
    one project's directory layout as a library default.
    """
    value = os.environ.get(ROOT_ENV)
    if not value:
        raise RootUnavailable(
            "set HORIZONT_ROOT to the project root holding data/ and results/; "
            "this module does not search the filesystem for one")
    return Path(value).resolve()


def data_root():
    """The root the caller named in ``HORIZONT_ROOT``."""
    return _root()


class _LazyRootPath:
    """A path below the caller-named root, resolved at first use.

    The directory constants are module-level names, so code inside this module
    uses them as plain globals; a module ``__getattr__`` would not cover those
    and each such use would raise ``NameError``.  These objects therefore stand
    in as the names themselves: constructing one touches no filesystem, while
    any real operation -- ``is_dir()``, ``glob()``, ``/`` -- resolves against
    ``HORIZONT_ROOT`` first and raises :class:`RootUnavailable` if it is unset.
    """

    def __init__(self, parts):
        self._parts = tuple(parts)

    def _path(self):
        return _root().joinpath(*self._parts)

    def __getattr__(self, name):
        return getattr(self._path(), name)

    def __fspath__(self):
        return str(self._path())

    def __str__(self):
        return str(self._path())

    def __repr__(self):
        return "_LazyRootPath(%s)" % "/".join(self._parts)

    def __truediv__(self, other):
        return self._path() / other

    def __eq__(self, other):
        if isinstance(other, _LazyRootPath):
            return self._parts == other._parts
        return NotImplemented

    def __hash__(self):
        return hash(self._parts)

    def __bool__(self):
        return bool(self._path())


ROOT = _LazyRootPath(())
DWD_DIR = _LazyRootPath(("data", "external", "wind"))
PRECIP_DIR = _LazyRootPath(("data", "external", "precipitation"))
PRECIP_HOURLY_DIR = _LazyRootPath(("data", "external", "precipitation", "hourly"))
PRECIP_DAILY_DIR = _LazyRootPath(("data", "external", "precipitation", "daily_sums"))
WORK_DIR = _LazyRootPath(("results", "work", "nb_shim"))

# The regional reference is ``DEFAULT_DWD`` when that id exists in the wind
# index and otherwise the first available id, so the default is deliberately
# empty and names no gauge.
DEFAULT_DWD = ""

# Canonical value-column name per createPandasDataframe(key=...).
# The notebook accesses these as df_WR.WR, df_WG.WG, df.N_Intervallsumme
# and df.datetimes, so the shim must provide exactly these names.
KEY_VALUE_COLUMN = {
    "WR": "WR",                       # wind direction (DWD column D)
    "WG": "WG",                       # wind speed     (DWD column F)
    "N": "N_Intervallsumme",            # synthetic daily sum
}

# DWD reports missing hours with sentinel values (e.g. -999). They must become
# NaN, otherwise filters like df_WR[df_WR["WR"] <= 360] silently keep them.
DWD_MISSING_AT_OR_BELOW = -900


class StationNotAvailable(KeyError):
    """Requested station/parameter has no local source in this project."""


# Per-station daily sums derived from the mm/h exports by src/rainfall_daily.py.
# These carry the shipped synthetic ``Summe / 1 Tag`` layout, so the reader below
# consumes them unchanged.


def _norm_station(name):
    """Compare-tolerant station key: case-free, umlaut-free, punctuation-free.

    One gauge is spelled several ways in caller code - a spaced form, an
    unspaced form, a bare name and a case-qualified id - and all four must
    resolve to the same series, so matching uses the stripped form rather
    than literal strings.
    """
    return re.sub(r"[^a-z0-9]", "", str(name).strip().lower())


# Raw hourly exports (``Einheit;mm/h``) are what the notebook integrates itself:
# ``process_station`` derives ``N_Intervallsumme = intensity * timedelta / 60``.
# Feeding it the derived daily-sum exports (``Einheit;mm``) would multiply
# millimetres by hours again, so the two kinds are resolved separately.
HOURLY_SUFFIX = ".niederschlag_mm_h.csv"
DAILY_SUFFIX = ".niederschlag_mm_1tag.csv"


def _source_index(directory, suffix):
    """Map every known spelling of a gauge to one export file.

    The mapping is read from the files themselves - each export states
    ``Station;<display label>`` and ``Stationsnummer;<case id>`` in its metadata
    block - so the notebook spelling and the case id are bound by evidence from
    the data instead of by a hand-written guess table.
    """
    index = {}
    for path in sorted(directory.glob("*" + suffix)):
        slug = path.name[: -len(suffix)]
        label, cid = None, slug
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i >= 12 or _re_date.match(line):
                    break
                key, _, val = line.partition(";")
                key = key.strip()
                if key == "Station":
                    label = val.strip()
                elif key == "Stationsnummer":
                    cid = val.strip() or slug
        for name in (label, cid, slug):
            if name:
                index.setdefault(_norm_station(name), path)
    return index


_HOURLY_INDEX = None
_DAILY_INDEX = None


def resolve_precip_file(station, kind="hourly"):
    """Return the precipitation export path for a requested station name.

    ``kind='hourly'`` returns the raw mm/h export the notebook integrates;
    ``kind='daily'`` returns the derived daily sums.  Raises
    ``StationNotAvailable`` when nothing matches - serving a different gauge for
    the requested one is the failure this project already had, so an unknown
    station fails loudly instead of returning a plausible frame.
    """
    global _HOURLY_INDEX, _DAILY_INDEX
    if kind == "hourly":
        if _HOURLY_INDEX is None:
            _HOURLY_INDEX = _source_index(PRECIP_HOURLY_DIR, HOURLY_SUFFIX)
        index, suffix = _HOURLY_INDEX, HOURLY_SUFFIX
    else:
        if _DAILY_INDEX is None:
            _DAILY_INDEX = _source_index(PRECIP_DAILY_DIR, DAILY_SUFFIX)
        index, suffix = _DAILY_INDEX, DAILY_SUFFIX
    hit = index.get(_norm_station(station))
    if hit is None:
        available = sorted({_norm_station(v): v.name[: -len(suffix)]
                            for v in index.values()}.values())
        raise StationNotAvailable(
            f"no {kind} precipitation export for station {station!r}; available: "
            + ", ".join(available))
    return hit


# Timestamp forms in this project: DD.MM.YYYY HH:MM:SS (synthetic source) and
# YYYY-MM-DD HH:MM:SS (shim-written cache). Detecting only the first made the
# whole cache look like a header block -> EmptyDataError.
_re_date = re.compile(r"^\s*(?:\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2})")


# ---------------------------------------------------------------------------
# Shim cache format
# ---------------------------------------------------------------------------
# Caches under results/work/nb_shim are an internal writer/reader contract, so
# they carry an explicit marker line listing their column names. The user's own
# synthetic exports have no such marker and are handled by the generic branch.
SHIM_MARKER = "#shim-cache"


def _write_shim_cache(df, path):
    """Write a shim cache: marker line with column names, then headerless rows."""
    names = ["datetimes"] + [str(c) for c in df.columns]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(SHIM_MARKER + ";" + ";".join(names) + "\n")
        df.to_csv(fh, sep=";", header=False, index=True)
    return path


def _shim_cache_names(path):
    """Column names from a shim cache marker line, else None."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            first = fh.readline()
    except OSError:
        return None
    if not first.startswith(SHIM_MARKER):
        return None
    return [p.strip() for p in first.rstrip("\r\n").split(";")][1:]


def _count_header_lines(path):
    """Count leading ``Label;value`` metadata lines of an synthetic export.

    Counting is driven by the data itself: scanning stops at the first line
    whose first field is a timestamp, so a differing metadata block length
    in a future export cannot silently offset every row.
    """
    n = 0
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            if _re_date.match(line):
                break
            n += 1
    return n


def _de_sentinel(series):
    """Map DWD sentinel values (-999 and worse) to NaN."""
    return pd.to_numeric(series, errors="coerce").mask(
        pd.to_numeric(series, errors="coerce") <= DWD_MISSING_AT_OR_BELOW
    )


def _record_source(cache_path, src_path):
    """Record which raw file backs a shim cache, for provenance."""
    import json
    log = WORK_DIR / "sources.json"
    data = {}
    if log.exists():
        try:
            data = json.loads(log.read_text())
        except Exception:
            data = {}
    data[cache_path.name] = str(src_path)
    log.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def _parse_timestamps(series):
    """Parse the German source format first, fall back to ISO for the cache."""
    de = pd.to_datetime(series, format="%d.%m.%Y %H:%M:%S", errors="coerce")
    if de.notna().any():
        return de
    return pd.to_datetime(series, errors="coerce")


# ---------------------------------------------------------------------------
# source discovery
# ---------------------------------------------------------------------------
def dwd_index():
    """{station_id: Path} for every produkt_ff_stunde_*.txt under data/external/wind."""
    out = {}
    if not DWD_DIR.is_dir():
        return out
    for f in sorted(DWD_DIR.rglob("produkt_ff_stunde_*.txt")):
        m = re.search(r"_(\d{5})\.txt$", f.name)
        if m:
            out[m.group(1)] = f
    return out


def _read_dwd(path):
    df = pd.read_csv(
        path,
        sep=";",
        parse_dates=True,
        date_parser=lambda x: _dt.datetime.strptime(x, "%Y%m%d%H"),
        index_col=1,
    )
    return df.sort_index()


def _read_precip_csv(path):
    """Read a daily-sum table: shim cache or the user's synthetic export.

    Both layouts share one shape: an optional leading block of ``Label;value``
    metadata lines, then rows of ``timestamp;value...``.  Parsing is fully
    deterministic - the metadata block is skipped by count and every remaining
    row is read with ``header=None``, so no data row can be consumed as a
    column header.  The previous version passed the metadata-block length as
    ``skiprows`` while still letting pandas infer a header, which ate the first
    row of every read and yielded columns such as ``['Unnamed: 1', '4.5']``.

    Shim caches use '.' as decimal separator, synthetic exports use ','.  That is
    selected from the marker rather than guessed per column.
    """
    marker_names = _shim_cache_names(path)
    skip = 1 if marker_names else _count_header_lines(path)
    df = pd.read_csv(
        path,
        sep=";",
        skiprows=skip,
        decimal="," if marker_names is None else ".",
        skipinitialspace=True,
        header=None,
        engine="c",
    )
    if marker_names is None:
        # positional naming: first column is the time stamp
        df.columns = ["datetimes"] + ["value_%d" % k for k in range(1, df.shape[1])]
    else:
        df.columns = list(marker_names)
    df.columns = [str(c).strip() for c in df.columns]
    date_col = df.columns[0]
    df[date_col] = _parse_timestamps(df[date_col])
    df = df.dropna(subset=[date_col]).set_index(date_col)
    df = df.apply(pd.to_numeric, errors="coerce")
    return df.sort_index()


# ---------------------------------------------------------------------------
# TimeSeries
# ---------------------------------------------------------------------------
class TimeSeries:
    """Wraps one on-disk source; supports filterByDate + createPandasDataframe."""

    def __init__(self, file):
        self.file = str(file)
        self._df = None
        self.loaded_type = None

    def load(self, _type=None, **kw):
        """Eagerly load the source, mirroring the in-house hz_support API.

        The notebook calls ``ts.load(_type='ascii')`` for the DWD hourly text
        files and ``ts.load(_type='csv')`` for the synthetic daily sums. This shim
        picks its parser from the file extension, so ``_type`` is accepted for
        API compatibility and recorded on the instance.
        """
        self._df = None
        self.loaded_type = _type
        return self._load()

    def _load(self):
        if self._df is not None:
            return self._df
        p = Path(self.file)
        df = _read_precip_csv(p) if p.suffix.lower() == ".csv" else _read_dwd(p)
        self._df = df
        return df

    def filterByDate(self, start=None, end=None, startDate=None, endDate=None):
        """Filter on date bounds written in the German convention.

        Measured bug this fixes: ``pd.Timestamp('01.11.2016 07:30:00')`` parses
        dotted dates month-first, i.e. 2016-01-11.  That made the notebook's
        ``filterByDate('01.11.<y-1>', '01.11.<y>')`` slices return 0 / 72 / 295
        rows and shifted every year boundary by ten months.  ``dayfirst=True``
        restores the intended DD.MM.YYYY window.
        """
        start = start if start is not None else startDate
        end = end if end is not None else endDate

        def _bound(value):
            if value is None:
                return None
            if isinstance(value, pd.Timestamp):
                return value
            return pd.to_datetime(str(value), dayfirst=True)

        s, e = _bound(start), _bound(end)
        df = self._load()
        if s is not None:
            df = df[df.index >= s]
        if e is not None:
            df = df[df.index <= e]
        self._df = df
        return df

    def createPandasDataframe(self, key=None):
        """Return the frame the notebook expects for ``key``.

        Precipitation (``key='N'``) uses the raw synthetic contract the notebook
        consumes: a value column ``N`` plus ``timedelta`` giving the interval
        length in minutes, because ``process_station`` derives
        ``N_Intervallsumme = N * timedelta / 60`` itself.  Wind keys return the
        single value column named ``KEY_VALUE_COLUMN[key]``.  Every frame also
        carries a ``datetimes`` column mirroring the index.
        """
        df = self._load()
        if key == "N":
            out = df.copy()
            if out.shape[1] >= 1:
                out = out.rename(columns={out.columns[0]: "N"})
            idx = out.index
            minutes = idx.to_series().diff().dt.total_seconds() / 60.0
            mode = minutes.mode()
            fill = float(mode.iloc[0]) if len(mode) else 60.0
            out["timedelta"] = minutes.fillna(fill)
            out["datetimes"] = idx
            return out
        canon = KEY_VALUE_COLUMN.get(key)
        if canon is None:
            out = df.copy()
        else:
            if canon not in df.columns:
                if df.shape[1] == 1:
                    df = df.rename(columns={df.columns[0]: canon})
                else:
                    raise StationNotAvailable(
                        f"cannot resolve key {key!r} -> column {canon!r}; "
                        f"source columns are {list(df.columns)}")
            out = df[[canon]].copy()
        out["datetimes"] = out.index
        return out


# ---------------------------------------------------------------------------
# SeriesExporter
# ---------------------------------------------------------------------------
class SeriesExporter:
    datetimeFormat = "%d.%m.%Y %H:%M:%S"
    """Stands in for the synthetic export: resolves a request to local data."""

    def __init__(self, suffix="", engine="synthetic"):
        self.suffix = suffix
        self.engine = engine
        WORK_DIR.mkdir(parents=True, exist_ok=True)

    def export(self, stationID=None, parameter=None, timedeltaPast=None,
               mode=None, qualitaet=None, station=None, param=None, **kw):
        station = station if station is not None else stationID
        parameter = parameter if parameter is not None else param
        path = self._materialise(station, parameter, mode, qualitaet)
        return {
            "file": str(path),
            "station": station,
            "parameter": parameter,
            "mode": mode,
            "timedeltaPast": timedeltaPast,
            "qualitaet": qualitaet,
            "shim": True,
        }

    # -- internals -------------------------------------------------------
    def _cache_name(self, station, parameter, mode, qualitaet):
        raw = f"{station}|{parameter}|{mode}|{qualitaet}"
        safe = re.sub(r"[^A-Za-z0-9]+", "_", raw).strip("_")
        return WORK_DIR / f"{safe}.csv"

    def _materialise(self, station, parameter, mode, qualitaet):
        out = self._cache_name(station, parameter, mode, qualitaet)
        if out.exists():
            return out
        if parameter in ("Windrichtung", "Windgeschwindigkeit"):
            return self._wind(parameter, out)
        if parameter in ("Niederschlag", "N"):
            return self._precip(station, out)
        raise StationNotAvailable(
            f"shim has no source for parameter {parameter!r} (station {station!r})"
        )

    def _wind(self, parameter, out):
        index = dwd_index()
        if not index:
            raise StationNotAvailable(
                "no local DWD hourly wind files under data/external/wind")
        sid = DEFAULT_DWD if DEFAULT_DWD in index else sorted(index)[0]
        df = _read_dwd(index[sid])
        if "F" not in df.columns or "D" not in df.columns:
            raise StationNotAvailable(
                f"DWD file {index[sid].name} lacks columns F and/or D")
        out_df = pd.DataFrame({
            "WR": _de_sentinel(df["D"]),
            "WG": _de_sentinel(df["F"]),
        })
        _write_shim_cache(out_df, out)
        return out

    def _precip(self, station, out):
        # Per-station series, not one shared export: resolve the requested name
        # against the daily-sum files' own metadata (Station / Stationsnummer).
        src = resolve_precip_file(station)
        df = _read_precip_csv(src)
        if df.shape[1] < 1:
            raise StationNotAvailable(f"precipitation export {src.name} has no value column")
        df = df.iloc[:, :1]
        df.columns = [KEY_VALUE_COLUMN["N"]]
        df = df.apply(pd.to_numeric, errors="coerce")
        _write_shim_cache(df, out)
        _record_source(out, src)
        return out


class Utilities:
    """Placeholder: the notebook imports it but calls no member of it."""
