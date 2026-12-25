"""Rainfall interval frames derived from hourly intensity exports.

An export is a delimited file: ``Label;value`` metadata lines, then timestamped
rows of hourly intensity in mm/h.  This module rebuilds hydrological-year
interval-sum frames from those exports and depends on no cached frame written by
any driver.

Two details decide byte-exactness and are therefore part of the contract:

* the interval sum is ``N * (timedelta / 60)`` in that operation order, and the
  first row of a window has no predecessor, so it takes the modal interval;
* the hydrological window is parsed day-first.  ``pd.Timestamp('01.11.2016
  07:30:00')`` reads month-first, which shifts every year boundary by ten
  months.

Station names never appear in this module.  Each export states its own
``Station;`` and ``Stationsnummer;`` metadata, and resolution binds a requested
spelling to a file from that evidence.  Differently named export files therefore
need no lookup table, and the module stays free of case-specific vocabulary.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Dict, Iterable, Sequence, Tuple

import numpy as np
import pandas as pd

__all__ = [
    "HOURLY_SUFFIX",
    "EXPECTED_UNIT",
    "VALUE_COLUMN",
    "INTERVAL_COLUMN",
    "DATETIME_COLUMN",
    "ExportUnavailable",
    "normalise_name",
    "source_index",
    "count_header_lines",
    "read_metadata",
    "read_export",
    "window_bounds",
    "interval_sums",
    "frame_digests",
    "default_directory",
    "ExportStore",
]

# Markers used to find the project root when the caller does not name a path.
MARKERS = (".a0proj", "cases")

HOURLY_SUFFIX = ".niederschlag_mm_h.csv"

# The hourly exports report intensity in mm/h and the recipe multiplies by an
# interval fraction of an hour.  The derived daily exports report mm and must
# never reach this recipe, or millimetres get multiplied by hours again.
EXPECTED_UNIT = "mm/h"

VALUE_COLUMN = "N"
INTERVAL_COLUMN = "N_Intervallsumme"
DATETIME_COLUMN = "datetimes"

# German source timestamps, plus the ISO form a driver may cache.
DATE_RE = re.compile(r"^\s*(?:\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2})")
SOURCE_FORMAT = "%d.%m.%Y %H:%M:%S"

# Hydrological year boundary, in German convention.
YEAR_START_MONTH_DAY = "01.11"
BOUNDARY_TIME = "07:30:00"

# Used only when a window holds no repeatable interval at all.
FALLBACK_INTERVAL_MINUTES = 60.0

# The metadata block is six or seven lines in every delivered export.  The cap
# exists so a file with no timestamps fails fast instead of being scanned whole;
# it cannot change a result, because counting stops at the first data row.
MAX_HEADER_SCAN = 64


class ExportUnavailable(KeyError):
    """Requested station has no usable hourly export.

    Serving a different gauge for the requested one is a failure mode worth
    preventing, so an unknown station fails loudly instead of returning a
    plausible frame.
    """


def normalise_name(name: object) -> str:
    """Compare-tolerant station key: case-free, umlaut-free, punctuation-free.

    A gauge may be spelled several ways between files, so matching happens on
    stripped form rather than on literal strings.
    """
    return re.sub(r"[^a-z0-9]", "", str(name).strip().lower())


def count_header_lines(path: Path, max_scan: int = MAX_HEADER_SCAN) -> int:
    """Count the leading ``Label;value`` metadata lines of an export.

    Counting is driven by the data: scanning stops at the first line whose start
    looks like a timestamp, so a differing metadata block length in a future
    export cannot silently offset every row.  Reading rows by count with
    ``header=None`` then keeps a data row from being consumed as a header.
    """
    count = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            if DATE_RE.match(line):
                return count
            count += 1
            if count >= max_scan:
                break
    raise ExportUnavailable(f"no data row within {max_scan} lines: {path.name}")


def read_metadata(path: Path) -> Dict[str, str]:
    """The ``Label;value`` block of an export, as a dict.

    This block is what binds a station spelling to a file and what declares the
    unit, so it is read from the data rather than assumed.
    """
    meta: Dict[str, str] = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            if DATE_RE.match(line):
                break
            key, _, value = line.partition(";")
            key = key.strip()
            if key:
                meta.setdefault(key, value.strip())
    return meta


def source_index(directory: Path, suffix: str = HOURLY_SUFFIX) -> Dict[str, Path]:
    """Map every known spelling of a gauge to one export file.

    Each export declares ``Station;<display label>`` and
    ``Stationsnummer;<case id>`` in its metadata block, so the label, the id and
    the file stem all bind to the same path.  An earlier name wins, which makes
    the mapping stable across directory listings.
    """
    index: Dict[str, Path] = {}
    for path in sorted(directory.glob("*" + suffix)):
        stem = path.name[: -len(suffix)]
        meta = read_metadata(path)
        names = (meta.get("Station"), meta.get("Stationsnummer") or stem, stem)
        for name in names:
            if name:
                index.setdefault(normalise_name(name), path)
    if not index:
        raise ExportUnavailable(f"no {suffix} exports under {directory}")
    return index


def read_export(path: Path, require_unit: bool = True) -> pd.DataFrame:
    """One raw hourly export: index named ``datetimes``, sorted, one value column.

    The comma decimal separator and the positional column naming are part of the
    accepted read: the exports have no header row, and letting pandas infer one
    consumes the first data row.  Timestamps are tried in the German source
    format first and fall back to ISO, which a driver may cache.
    """
    if require_unit:
        meta = read_metadata(path)
        unit = meta.get("Einheit")
        if unit is not None and unit != EXPECTED_UNIT:
            raise ExportUnavailable(
                f"{path.name} declares unit {unit!r}, expected {EXPECTED_UNIT!r}; "
                "daily exports carry mm and must not be integrated as mm/h"
            )

    skip = count_header_lines(path)
    frame = pd.read_csv(
        path,
        sep=";",
        skiprows=skip,
        decimal=",",
        skipinitialspace=True,
        header=None,
        engine="c",
    )
    frame.columns = [DATETIME_COLUMN] + [f"value_{k}" for k in range(1, frame.shape[1])]
    frame.columns = [str(column).strip() for column in frame.columns]

    first = frame.columns[0]
    parsed = pd.to_datetime(frame[first], format=SOURCE_FORMAT, errors="coerce")
    frame[first] = parsed if parsed.notna().any() else pd.to_datetime(frame[first], errors="coerce")
    frame = frame.dropna(subset=[first]).set_index(first)
    frame = frame.apply(pd.to_numeric, errors="coerce")
    return frame.sort_index()


def window_bounds(year: int) -> Tuple[pd.Timestamp, pd.Timestamp]:
    """The hydrological window ``[start, end]`` for a labelled year.

    Both bounds are inclusive and both are parsed day-first, which is the
    difference between the intended November-to-November window and one shifted
    by ten months.
    """
    start = pd.to_datetime(
        f"{YEAR_START_MONTH_DAY}.{int(year) - 1} {BOUNDARY_TIME}", dayfirst=True
    )
    end = pd.to_datetime(f"{YEAR_START_MONTH_DAY}.{int(year)} {BOUNDARY_TIME}", dayfirst=True)
    return start, end


def interval_sums(window: pd.DataFrame) -> pd.DataFrame:
    """Derive the interval-sum frame from a window of one export.

    Columns come out as ``[datetimes, N_Intervallsumme]``, which is the shape
    the regression tests pin.  The first row of the window has no predecessor, so its
    gap is NaN and it takes the modal interval; a window with no repeatable
    interval falls back to a whole hour.  An empty window yields an empty frame
    whose digest is content-free, so row count is the guard there.
    """
    out = window.iloc[:, :1].copy()
    out.columns = [VALUE_COLUMN]
    index = out.index

    minutes = index.to_series().diff().dt.total_seconds() / 60.0
    mode = minutes.mode()
    fill = float(mode.iloc[0]) if len(mode) else FALLBACK_INTERVAL_MINUTES

    out["timedelta"] = minutes.fillna(fill)
    out[DATETIME_COLUMN] = index
    interval_fraction = np.divide(out["timedelta"], 60.0)
    out[INTERVAL_COLUMN] = np.multiply(out[VALUE_COLUMN], interval_fraction)
    return out.drop(columns=[VALUE_COLUMN, "timedelta"])


def frame_digests(frame: pd.DataFrame) -> Tuple[str, str, int, int]:
    """Value digest, index digest, row count and NaN count, in row order.

    The digests are the regression comparison keys: sha256 over the little-endian
    float64 value bytes and over the little-endian datetime64[ns] index bytes.
    """
    values = frame[INTERVAL_COLUMN].to_numpy(dtype="<f8")
    index = frame.index.to_numpy(dtype="<M8[ns]")
    return (
        hashlib.sha256(values.tobytes()).hexdigest(),
        hashlib.sha256(index.tobytes()).hexdigest(),
        int(values.size),
        int(np.isnan(values).sum()),
    )


def default_directory(root: Path | None = None, suffix: str = HOURLY_SUFFIX) -> Path:
    """The hourly export directory of the project layout, if the caller is silent.

    The root is found by walking up to a project marker, so the module works
    from any working directory.  Callers with their own configuration should pass
    an explicit path instead of relying on this layout.
    """
    if root is None:
        root = Path(__file__).resolve()
        for candidate in [root, *root.parents]:
            if any((candidate / marker).exists() for marker in MARKERS):
                root = candidate
                break
    return root / "data" / "external" / "precipitation" / "hourly"


class ExportStore:
    """Loads each hourly export at most once and answers window requests.

    Parsing is the expensive part, so a store caches the parsed frame and
    slices every year window out of it.  That
    is the whole speed difference against re-exporting per frame.
    """

    def __init__(
        self,
        directory: Path | str | None = None,
        suffix: str = HOURLY_SUFFIX,
        require_unit: bool = True,
    ) -> None:
        self.directory = Path(directory) if directory is not None else default_directory(suffix=suffix)
        self.suffix = suffix
        self.require_unit = require_unit
        self._index: Dict[str, Path] | None = None
        self._frames: Dict[Path, pd.DataFrame] = {}

    @property
    def index(self) -> Dict[str, Path]:
        if self._index is None:
            self._index = source_index(self.directory, self.suffix)
        return self._index

    def path_for(self, station: str) -> Path:
        """The export file backing a requested station spelling."""
        hit = self.index.get(normalise_name(station))
        if hit is None:
            available = sorted({path.name[: -len(self.suffix)] for path in self.index.values()})
            listed = ", ".join(available)
            raise ExportUnavailable(
                f"no export for station {station!r}; available: {listed}"
            )
        return hit

    def export(self, station: str) -> pd.DataFrame:
        """The full parsed export, cached per file and shared across spellings."""
        path = self.path_for(station)
        if path not in self._frames:
            self._frames[path] = read_export(path, require_unit=self.require_unit)
        return self._frames[path]

    def frame(self, station: str, year: int) -> pd.DataFrame:
        """One windowed, interval-summed frame, with the columns as pinned."""
        series = self.export(station)
        start, end = window_bounds(year)
        window = series[(series.index >= start) & (series.index <= end)]
        return interval_sums(window)

    def frames(
        self,
        years: Sequence[int],
        stations: Iterable[str],
    ) -> Dict[Tuple[int, str], pd.DataFrame]:
        """Frames keyed by the *requested* spelling, so baseline keys line up.

        Keying by the requested name rather than by a canonical id keeps the
        result comparable with a baseline built from the same spellings.
        """
        out: Dict[Tuple[int, str], pd.DataFrame] = {}
        for station in stations:
            for year in years:
                out[(int(year), str(station))] = self.frame(station, year)
        return out

    def clear(self) -> None:
        """Drop cached frames; the resolution index is kept."""
        self._frames.clear()
