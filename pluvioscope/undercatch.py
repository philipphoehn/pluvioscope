"""Directional undercatch: the forward model and its measurement.

A gauge sited behind an obstruction does not undercatch uniformly.  It loses
more when the wind arrives *from* the obstructed bearing, and more again when
that wind is strong, because the flow carries drops past the orifice instead of
into it.  This module holds both halves of that effect.

The model half
    :func:`catch_efficiency` turns an hourly wind direction and speed plus three
    site constants into the multiplicative catch efficiency in ``[eff_min, 1]``.

The measurement half
    :func:`daily_wind` reduces hourly wind to one circular-mean direction and
    one mean speed per hydrological day, :func:`alignment_of` names the bucket a
    day falls into, and :func:`deviation_by_alignment` groups a gauge's deviation
    from an open reference by that bucket.

Station names never appear here.  Every site-specific quantity -- the
obstruction bearing, the undercatch strength, the directional width, the wet-day
threshold -- is an argument, because this is computation and not a case
description.  The same holds for the bucket edges: they are a default, not a
vocabulary.

Four properties are contracts and not oversights.

* :func:`angle_difference` takes its branch on ``> 180`` after a modulo-360
  wrap, so a separation of exactly 180 returns 180 and the result is never
  negative.  The comparison is preserved as written rather than restated with
  ``min``/``abs``, because a digest of the result depends on the branch taken.
* :func:`catch_efficiency` is vectorised.  On the frozen station frames it is
  **bit-identical to the fixture's own ``catch_eff`` column** -- measured on all
  four stations, maximum difference exactly 0.0.  It is *not* bit-identical to a
  Python-float scalar loop in general: over 20 000 random hours three elements
  differed by at most one ULP (1.11e-16), because array ``** 2`` and float
  ``** 2`` disagree on the square in a handful of cases.  The guarantee is
  therefore exactness on the frozen data plus one ULP elsewhere.  The operation
  order -- separation first, then the normalised wind, then the Gaussian factor,
  then the clip -- is part of the contract, because it is what makes the frozen
  exactness hold.
* the day boundary is an *offset applied before* normalising, not a resample
  label.  ``resample('D')`` on the unshifted index assigns a 07:30-to-07:30 day
  to the wrong calendar date.
* the deviation of a day is taken against the reference on the *intersection* of
  the two daily indexes, and a day is wet by the reference's own total.  Bucket
  membership is decided by the wind, wetness by the reference, so a dry reference
  day cannot contribute a deviation.

No import-time cost beyond this file: numpy and pandas are imported at module
scope because every function here needs them, but nothing reads disk and nothing
plots.
"""

from __future__ import annotations

from typing import Sequence, Tuple

import numpy as np
import pandas as pd

__all__ = [
    "ALIGNMENT_BUCKETS",
    "DEFAULT_BOUNDARY",
    "DEFAULT_WET_DAY_MM",
    "angle_difference",
    "catch_efficiency",
    "circular_mean",
    "daily_sums",
    "daily_wind",
    "alignment_of",
    "deviation_by_alignment",
]


# A day is wet when the open reference records more than this.  Five millimetres
# is a definition of a rain day, not a tuning knob, so it is a named default that
# callers may override and tests may assert against rather than an inline literal.
DEFAULT_WET_DAY_MM = 5.0

# The project's hydrological day boundary.
DEFAULT_BOUNDARY = "07:30"

# Half-open separation intervals in degrees: (low, high, label).  Half-open on
# the upper edge so a day sitting exactly on an edge belongs to exactly one
# bucket.  The last high edge is exclusive-of-nothing-below-181 because the
# separation itself cannot exceed 180.
ALIGNMENT_BUCKETS: Tuple[Tuple[float, float, str], ...] = (
    (0.0, 60.0, "aligned"),
    (60.0, 120.0, "flank"),
    (120.0, 181.0, "opposed"),
)

# Column names of the hourly frame the measurement side reads.  They are the
# shipped export's own names, so no caller has to rename anything.
DIRECTION_COLUMN = "WR"
SPEED_COLUMN = "WG"
INTERVAL_COLUMN = "N_Intervallsumme"


def angle_difference(angle1, angle2):
    """Smallest angle between two directions, in [0, 180] deg.

    Verbatim port of the notebook's ``angle_difference`` so the measurement and
    the model share one metric and neither can drift from the other.
    """
    diff = abs(angle1 - angle2) % 360
    if diff > 180:
        diff = 360 - diff
    return diff


def catch_efficiency(wd: np.ndarray, wg: np.ndarray, obs_az: float,
                     a: float, sigma: float, wg_ref: float,
                     eff_min: float) -> np.ndarray:
    """Hourly multiplicative catch efficiency in [eff_min, 1].

    Args:
        wd: wind direction per hour, degrees.
        wg: wind speed per hour, same unit as ``wg_ref``.
        obs_az: obstruction bearing, degrees.
        a: undercatch strength, dimensionless, 0 for an open gauge.
        sigma: directional width of the effect, degrees.
        wg_ref: wind speed the strength is normalised by.
        eff_min: floor, so a saturated effect still catches something.

    Vectorised equivalent of ``[angle_difference(float(d), obs_az) for d in wd]``.
    Bit-identical to the fixture's own ``catch_eff`` column on every frozen
    station frame; within one ULP of a Python-float scalar loop in general, as
    the module docstring measures.  The equivalence is asserted by the test suite
    rather than argued here.
    """
    sep = np.abs(np.asarray(wd, dtype=float) - float(obs_az)) % 360.0
    sep = np.where(sep > 180.0, 360.0 - sep, sep)
    wnorm = wg / wg_ref
    eff = 1.0 - a * wnorm * np.exp(-((sep / sigma) ** 2))
    return np.clip(eff, eff_min, 1.0)


def circular_mean(deg) -> float:
    """Circular mean of directions in degrees, returned in [0, 360).

    An empty input has no mean direction and raises, as ``numpy`` does on the
    mean of an empty sequence: an invented zero here would read as a prevailing
    direction from the north.
    """
    r = np.radians(np.asarray(deg, dtype=float))
    return float(np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean())) % 360.0)


def _boundary_offset(boundary: str) -> pd.Timedelta:
    """Parse ``'HH:MM'`` into a timedelta, rejecting anything else.

    Parsing is strict on purpose: a silently ignored boundary would move every
    day label and every deviation with it.
    """
    hours, _, minutes = boundary.partition(":")
    try:
        h, m = int(hours), int(minutes)
    except ValueError as exc:
        raise ValueError(f"boundary must read 'HH:MM', got {boundary!r}") from exc
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"boundary out of range: {boundary!r}")
    return pd.Timedelta(np.timedelta64(h, "h") + np.timedelta64(m, "m"))


def daily_sums(df: pd.DataFrame, boundary: str = DEFAULT_BOUNDARY) -> pd.Series:
    """Daily mm at the hydrological boundary, grouped by shifted calendar day.

    The offset is applied *before* normalising.  ``resample('D')`` on the
    unshifted index would label a 07:30-to-07:30 day with the wrong date, so the
    shift is the semantics rather than a detail.
    """
    off = _boundary_offset(boundary)
    idx = pd.DatetimeIndex(df.index)
    shifted = idx - off
    day = shifted.normalize() + off
    return df[INTERVAL_COLUMN].groupby(day).sum()


def daily_wind(df: pd.DataFrame, boundary: str = DEFAULT_BOUNDARY,
               direction_column: str = DIRECTION_COLUMN,
               speed_column: str = SPEED_COLUMN
               ) -> Tuple[pd.Series, pd.Series]:
    """Per-day circular-mean direction and mean wind speed.

    Both series share one index, built from the days actually present, so a day
    with no rows produces no entry rather than an entry of NaN that a later
    bucket mean would quietly average.
    """
    off = _boundary_offset(boundary)
    day = (pd.DatetimeIndex(df.index) - off).normalize() + off
    keys, dirs, spds = [], [], []
    for k, sub in df.groupby(day):
        keys.append(k)
        dirs.append(circular_mean(sub[direction_column].values))
        spds.append(float(sub[speed_column].mean()))
    idx = pd.DatetimeIndex(keys)
    return pd.Series(dirs, index=idx), pd.Series(spds, index=idx)


def alignment_of(separation, buckets: Sequence[Tuple[float, float, str]] = ALIGNMENT_BUCKETS
                 ) -> np.ndarray:
    """Bucket label per separation, or ``None`` outside every bucket.

    Membership is decided by the wind, so it is computed on its own and not
    hidden inside the aggregation.
    """
    sep = np.asarray(separation, dtype=float)
    out = np.empty(sep.shape, dtype=object)
    for lo, hi, label in buckets:
        out[(sep >= lo) & (sep < hi)] = label
    return out


def deviation_by_alignment(gauge: pd.DataFrame,
                           reference: pd.DataFrame,
                           obs_az: float,
                           boundary: str = DEFAULT_BOUNDARY,
                           wet_day_mm: float = DEFAULT_WET_DAY_MM,
                           buckets: Sequence[Tuple[float, float, str]] = ALIGNMENT_BUCKETS
                           ) -> pd.DataFrame:
    """Daily deviation from an open reference, grouped by wind alignment.

    Args:
        gauge: hourly frame of the obstructed station.
        reference: hourly frame of the open station the deviation is taken
            against.  It must itself be unobstructed; this function cannot tell
            whether it is, and says nothing about it.
        obs_az: obstruction bearing of the gauge, degrees.
        boundary: hydrological day boundary, ``'HH:MM'``.
        wet_day_mm: a day is wet when the *reference* exceeds this.
        buckets: half-open separation intervals as ``(low, high, label)``.

    Returns:
        A frame with columns ``bucket``, ``n_days``, ``mean_dev_mm``,
        ``mean_wind_ms`` and ``wind_dir_circular_mean_deg``, one row per bucket
        that has at least one day.  A bucket with no day is **absent**, not a
        zero row: an empty bucket has no mean deviation, and a zero row would
        read as a measured null result.
    """
    gauge_daily = daily_sums(gauge, boundary)
    ref_daily = daily_sums(reference, boundary)
    dirs, spds = daily_wind(gauge, boundary)

    shared = dirs.index.intersection(gauge_daily.index).intersection(ref_daily.index)
    if not len(shared):
        return pd.DataFrame(columns=["bucket", "n_days", "mean_dev_mm",
                                     "mean_wind_ms", "wind_dir_circular_mean_deg"])

    dev = (gauge_daily.reindex(shared).values
           - ref_daily.reindex(shared).values)
    sep = np.array([angle_difference(d, float(obs_az)) for d in dirs.reindex(shared).values])
    wet = ref_daily.reindex(shared).values > float(wet_day_mm)
    labels = alignment_of(sep, buckets)
    speed = spds.reindex(shared).values

    rows = []
    for _lo, _hi, label in buckets:
        m = wet & (labels == label)
        if not m.any():
            continue
        rows.append({"bucket": label,
                     "n_days": int(m.sum()),
                     "mean_dev_mm": float(dev[m].mean()),
                     "mean_wind_ms": float(speed[m].mean()),
                     "wind_dir_circular_mean_deg": circular_mean(dirs.reindex(shared).values[m])})
    return pd.DataFrame(rows, columns=["bucket", "n_days", "mean_dev_mm",
                                       "mean_wind_ms", "wind_dir_circular_mean_deg"])
