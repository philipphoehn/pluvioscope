"""Contract tests for :mod:`pluvioscope.frames` on synthetic exports.

Every export used here is written by the test itself, so the suite needs no
dataset and runs anywhere.  The file suffix and the station labels are invented;
nothing depends on a particular project layout.

Format under test
-----------------
An export is a delimited file with no header row:

* a leading block of ``Label;value`` metadata lines declaring the station
  (``Station;``), its identifier (``Stationsnummer;``) and the unit
  (``Einheit;``);
* then rows of ``timestamp;intensity``, one per hour, comma as decimal separator.

The metadata block is read from the data, so tests vary its length freely.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from pluvioscope import frames as F  # noqa: E402

SUFFIX = ".hourly_mm_h.csv"


def write_export(
    directory: Path,
    name: str,
    *,
    station: str,
    number: str,
    unit: str | None = F.EXPECTED_UNIT,
    extra: dict | None = None,
    rows: list[str] | None = None,
) -> Path:
    """Write one synthetic export and return its path."""
    lines = [f"Station;{station}", f"Stationsnummer;{number}"]
    if unit is not None:
        lines.append(f"Einheit;{unit}")
    for key, value in (extra or {}).items():
        lines.append(f"{key};{value}")
    lines.extend(rows or [])
    path = directory / (name + SUFFIX)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def hourly_rows(start: pd.Timestamp, periods: int, freq: str, values: list[float]) -> list[str]:
    """Render rows in the source timestamp format, comma as decimal separator.

    The separator swap is applied to the value only; the timestamp itself is made
    of dots and must not pass through it.
    """
    stamps = pd.date_range(start, periods=periods, freq=freq)
    out = []
    for stamp, value in zip(stamps, values):
        out.append(f"{stamp:%d.%m.%Y %H:%M:%S};" + f"{value:.1f}".replace(".", ","))
    return out


@pytest.fixture
def exports(tmp_path):
    """A store over two invented gauges with two hourly rows each."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 07:30:00"), 2, "h", [1.0, 2.0])
    write_export(tmp_path, "north", station="North Ridge", number="NR-1", rows=rows)
    write_export(tmp_path, "south", station="South Basin", number="SB-2", rows=rows)
    return F.ExportStore(tmp_path, suffix=SUFFIX)


# --- which copy is under test ------------------------------------------------


def test_the_package_under_test_is_this_checkout():
    """A green run means nothing if another installed copy was imported."""
    assert Path(F.__file__).resolve().parent == ROOT / "pluvioscope"


# --- name handling -----------------------------------------------------------


def test_normalisation_strips_instead_of_transliterating():
    """Matching happens on stripped form; a non-ASCII letter is removed, not expanded."""
    assert F.normalise_name("  North Ridge ") == "northridge"
    assert F.normalise_name("North-Ridge") == F.normalise_name("north ridge")
    assert F.normalise_name("NR-1") == "nr1"
    assert F.normalise_name("Grün") == "grn"
    assert F.normalise_name("Grün") != F.normalise_name("Gruen")


# --- metadata block ----------------------------------------------------------


def test_metadata_block_is_read_from_the_data(tmp_path):
    """A longer block must not offset the rows, because counting is data-driven."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 07:30:00"), 3, "h", [1.0, 2.0, 3.0])
    short = write_export(tmp_path, "a", station="North Ridge", number="NR-1", rows=rows)
    long = write_export(
        tmp_path,
        "b",
        station="South Basin",
        number="SB-2",
        extra={"Quelle": "synthetic", "Stand": "2020-01-01"},
        rows=rows,
    )

    assert F.count_header_lines(short) == 3
    assert F.count_header_lines(long) == 5

    meta = F.read_metadata(long)
    assert meta["Station"] == "South Basin"
    assert meta["Stationsnummer"] == "SB-2"
    assert meta["Einheit"] == F.EXPECTED_UNIT
    assert meta["Quelle"] == "synthetic"

    # the offset claim: two files with different block lengths give the same rows
    assert [float(v) for v in F.read_export(short)["value_1"]] == [1.0, 2.0, 3.0]
    assert [float(v) for v in F.read_export(long)["value_1"]] == [1.0, 2.0, 3.0]


def test_a_file_without_any_timestamp_fails_fast(tmp_path):
    """The scan cap stops a metadata-only file from reading as empty data."""
    path = tmp_path / ("bare" + SUFFIX)
    path.write_text("Station;North Ridge\nStationsnummer;NR-1\n", encoding="utf-8")
    with pytest.raises(F.ExportUnavailable, match="no data row"):
        F.read_export(path)


# --- resolution --------------------------------------------------------------


def test_source_index_binds_label_identifier_and_stem(tmp_path):
    """One file answers to three spellings, and different files stay separate."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 07:30:00"), 2, "h", [1.0, 2.0])
    north = write_export(tmp_path, "north", station="North Ridge", number="NR-1", rows=rows)
    south = write_export(tmp_path, "south", station="South Basin", number="SB-2", rows=rows)

    index = F.source_index(tmp_path, suffix=SUFFIX)
    for spelling in ("North Ridge", "north-ridge", "NR-1", "north"):
        assert index[F.normalise_name(spelling)] == north
    for spelling in ("South Basin", "south-basin", "SB-2", "south"):
        assert index[F.normalise_name(spelling)] == south
    assert north != south


def test_an_empty_directory_is_refused_on_first_access_not_at_construction(tmp_path):
    """Construction is cheap; the refusal happens when the index is needed."""
    store = F.ExportStore(tmp_path, suffix=SUFFIX)
    assert store.directory == tmp_path
    with pytest.raises(F.ExportUnavailable, match="exports under"):
        store.index


# --- reading -----------------------------------------------------------------


def test_read_export_returns_sorted_rows_and_one_value_column(tmp_path):
    """Input order must not survive, and no row may be consumed as a header."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 09:30:00"), 3, "h", [1.5, 2.0, 3.0])
    shuffled = [rows[2], rows[0], rows[1]]
    path = write_export(tmp_path, "north", station="North Ridge", number="NR-1", rows=shuffled)

    frame = F.read_export(path)
    assert frame.index.name == F.DATETIME_COLUMN
    assert list(frame.columns) == ["value_1"]
    assert frame.index.is_monotonic_increasing
    assert [float(v) for v in frame["value_1"]] == [1.5, 2.0, 3.0]
    # 1.5 is only reachable if the comma decimal separator was honoured
    assert float(frame["value_1"].iloc[0]) == 1.5


def test_a_daily_export_is_refused_because_mm_is_not_a_rate(tmp_path):
    """Millimetres multiplied by an interval fraction would be wrong twice over."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 07:30:00"), 3, "h", [1.0, 2.0, 3.0])
    path = write_export(
        tmp_path, "north", station="North Ridge", number="NR-1", unit="mm", rows=rows
    )

    with pytest.raises(F.ExportUnavailable, match="mm/h"):
        F.read_export(path)
    # the same file is readable when the caller states it is not an intensity export
    assert len(F.read_export(path, require_unit=False)) == 3


def test_a_missing_unit_declaration_is_accepted(tmp_path):
    """Only a *conflicting* unit is fatal; an absent one is not."""
    rows = hourly_rows(pd.Timestamp("2019-11-01 07:30:00"), 3, "h", [1.0, 2.0, 3.0])
    path = write_export(tmp_path, "north", station="North Ridge", number="NR-1", unit=None, rows=rows)

    assert "Einheit" not in F.read_metadata(path)
    assert len(F.read_export(path)) == 3


# --- windows and arithmetic --------------------------------------------------


def test_window_bounds_are_day_first_and_inclusive():
    """Day-first parsing is the difference between November and January."""
    start, end = F.window_bounds(2001)
    assert (start.year, start.month, start.day, start.hour, start.minute) == (2000, 11, 1, 7, 30)
    assert (end.year, end.month, end.day, end.hour, end.minute) == (2001, 11, 1, 7, 30)
    assert start == pd.Timestamp(2000, 11, 1, 7, 30)
    assert start != pd.Timestamp(2000, 1, 11, 7, 30)


def test_interval_sums_columns_are_pinned_and_hourly_rows_pass_through():
    """A full hour is a fraction of one, so intensity passes through unchanged."""
    index = pd.date_range("2019-11-01 07:30:00", periods=4, freq="h")
    window = pd.DataFrame({"intensity": [6.0, 12.0, 3.0, 0.0]}, index=index)

    out = F.interval_sums(window)
    assert list(out.columns) == [F.DATETIME_COLUMN, F.INTERVAL_COLUMN]
    assert [float(v) for v in out[F.INTERVAL_COLUMN]] == [6.0, 12.0, 3.0, 0.0]
    assert list(out[F.DATETIME_COLUMN]) == list(index)


def test_the_first_row_uses_the_modal_gap_not_the_mean():
    """The first row has no predecessor, so its gap is inferred from the rest."""
    index = pd.to_datetime(
        ["2019-11-01 07:30:00", "2019-11-01 08:00:00", "2019-11-01 08:30:00", "2019-11-01 10:00:00"]
    )
    window = pd.DataFrame({"intensity": [10.0, 4.0, 2.0, 1.0]}, index=index)

    out = F.interval_sums(window)
    assert float(out[F.INTERVAL_COLUMN].iloc[0]) == 5.0  # 10.0 over a 30-minute gap
    assert float(out[F.INTERVAL_COLUMN].iloc[1]) == 2.0
    assert float(out[F.INTERVAL_COLUMN].iloc[3]) == 1.5  # 1.0 over a 90-minute gap
    # the mean gap here would be 50 minutes, which is not what the first row uses
    assert float(out[F.INTERVAL_COLUMN].iloc[0]) != 10.0 * 50 / 60


def test_an_empty_window_survives_the_digest_path():
    """A year with no rows must not raise; row count is the guard, not the digest."""
    index = pd.date_range("2019-11-01 07:30:00", periods=1)
    window = pd.DataFrame({"intensity": [1.0]}, index=index).iloc[0:0]

    out = F.interval_sums(window)
    values, stamps, rows, nans = F.frame_digests(out)
    assert rows == 0
    assert nans == 0
    assert len(values) == 64
    assert len(stamps) == 64


def test_digests_are_order_sensitive():
    """Same values in a different row order must produce a different digest."""
    index = pd.date_range("2019-11-01 07:30:00", periods=3, freq="h")
    out = F.interval_sums(pd.DataFrame({"intensity": [1.0, 2.0, 3.0]}, index=index))

    forward = F.frame_digests(out)
    backward = F.frame_digests(out.iloc[::-1])
    assert forward[2] == backward[2] == 3
    assert forward[0] != backward[0]
    assert forward[1] != backward[1]


# --- the store ---------------------------------------------------------------


def test_a_store_parses_each_file_once_across_spellings(exports):
    """The cache is per file, so two spellings of one gauge share one frame."""
    first = exports.export("North Ridge")
    second = exports.export("north-ridge")
    assert first is second
    assert exports.path_for("North Ridge") == exports.path_for("NR-1")


def test_an_unknown_station_is_refused_and_names_what_exists(exports):
    """Serving a different gauge for the requested one is the failure to prevent."""
    with pytest.raises(F.ExportUnavailable) as caught:
        exports.path_for("Nowhere")
    message = str(caught.value)
    assert "Nowhere" in message
    assert "north" in message
    assert "south" in message


def test_clear_drops_frames_but_keeps_the_resolution(exports):
    """Clearing re-parses data but must not re-scan the directory."""
    index = exports.index
    path = exports.path_for("North Ridge")
    before = exports.export("North Ridge")

    exports.clear()
    assert exports.export("North Ridge") is not before
    assert exports.index is index
    assert exports.path_for("North Ridge") == path


def test_frames_are_keyed_by_the_requested_spelling(exports):
    """Keying by the request keeps a result comparable with its own baseline."""
    result = exports.frames(years=[2020], stations=["North Ridge", "north-ridge"])
    assert set(result) == {(2020, "North Ridge"), (2020, "north-ridge")}
    assert len(result) == 2
    pd.testing.assert_frame_equal(result[(2020, "North Ridge")], result[(2020, "north-ridge")])


def test_both_window_bounds_are_inclusive(tmp_path):
    """The rows sitting exactly on either boundary must be inside the window."""
    rows = [
        "31.10.2019 07:30:00;1,0",  # one hour before the start
        "01.11.2019 07:30:00;2,0",  # the start itself
        "01.11.2020 07:30:00;3,0",  # the end itself
        "01.11.2020 08:30:00;4,0",  # one hour after the end
    ]
    write_export(tmp_path, "north", station="North Ridge", number="NR-1", rows=rows)
    store = F.ExportStore(tmp_path, suffix=SUFFIX)

    frame = store.frame("North Ridge", 2020)
    assert list(frame.index) == [
        pd.Timestamp("2019-11-01 07:30:00"),
        pd.Timestamp("2020-11-01 07:30:00"),
    ]
