"""Contract tests for :mod:`pluvioscope.shading`.

Scope
-----
The obstruction formulas were checked bit-for-bit against an independently
written transcription before they were moved into the module.  What lives in
this file is the fast, permanent half of that check: the formulas pinned with
independently written literals, so a later edit that changes the arithmetic
fails loudly instead of quietly.

Independence
------------
Several tests would be worthless if they recomputed the implementation's own
expression -- they would then agree with any edit.  They do not:

* the angle ramps are pinned as written-out float literals;
* the positional-ramp test compares two *different* count profiles, which can
  only agree if magnitude really is absent;
* the percentage test uses a mask whose height differs from its width, so
  normalising by the wrong axis produces visibly different numbers;
* ``test_ramp_matches_exact_rational_arithmetic`` uses an oracle built from
  :class:`~fractions.Fraction` and :func:`math.ulp`, which shares no code with
  the module.

Import convention
-----------------
The suite is meant to run from a source checkout.  A root ``conftest.py``
puts the repository root on ``sys.path``; this file repeats the patch so it
also works when it is run directly.
"""

from __future__ import annotations

import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

sys.path[:0] = [str(ROOT)]

from pluvioscope import shading  # noqa: E402


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------
# A 4-row by 8-column RGB mask.  Height deliberately differs from width so the
# cross-axis normalisation cannot be satisfied by accident.
#
#   row 0: columns 0, 1 black          -> 2
#   row 1: none                        -> 0
#   row 2: every column black          -> 8
#   row 3: column 7 black              -> 1
#
# 11 black pixels in total; both profiles must sum to that.
ROWS_BLACK = ((0, 1), (), tuple(range(8)), (7,))


def _fixture_mask() -> np.ndarray:
    image = np.full((4, 8, 3), 255, dtype=np.uint8)
    for row, columns in enumerate(ROWS_BLACK):
        for column in columns:
            image[row, column] = (0, 0, 0)
    return image


def _same_profile(left: shading.ObstructionProfile,
                  right: shading.ObstructionProfile) -> bool:
    """Field-by-field comparison, because ``==`` on a profile raises.

    ``ObstructionProfile`` is a frozen dataclass holding four numpy arrays, so
    its generated equality produces an array-valued result that cannot be
    resolved to a bool.  Comparing the fields directly is a different mechanism
    from the dataclass comparison, so a test using it is not the dataclass
    certifying itself.
    """
    return (np.array_equal(left.counts_row, right.counts_row)
            and np.array_equal(left.counts_column, right.counts_column)
            and list(left.angles_row) == list(right.angles_row)
            and list(left.angles_column) == list(right.angles_column)
            and np.array_equal(left.percent_row, right.percent_row)
            and np.array_equal(left.percent_column, right.percent_column))


@pytest.fixture
def mask() -> np.ndarray:
    return _fixture_mask()


@pytest.fixture
def prof(mask) -> shading.ObstructionProfile:
    return shading.profile(mask)


# Count profiles written out longhand, so the expected values below are literals
# rather than restatements of the implementation.
COUNTS_ROW = [2, 0, 8, 1]
COUNTS_COLUMN = [2, 2, 1, 1, 1, 1, 1, 2]

# n = 4, vertical range (90, -90):  90 - 180*(i+1)/5
ANGLES_ROW = [54.0, 18.0, -18.0, -54.0]

# n = 8, horizontal range (0, 360):  360*(i+1)/9
ANGLES_COLUMN = [40.0, 80.0, 120.0, 160.0, 200.0, 240.0, 280.0, 320.0]


# --------------------------------------------------------------------------
# counting
# --------------------------------------------------------------------------
def test_counts_row_matches_handwritten_profile(prof):
    assert list(prof.counts_row) == COUNTS_ROW


def test_counts_column_matches_handwritten_profile(prof):
    assert list(prof.counts_column) == COUNTS_COLUMN


def test_both_profiles_count_the_same_pixels(prof):
    """Rows and columns are two views of one set of black pixels."""
    expected = sum(len(columns) for columns in ROWS_BLACK)
    assert int(prof.counts_row.sum()) == expected
    assert int(prof.counts_column.sum()) == expected


def test_counts_are_length_of_their_own_axis(prof, mask):
    """A row profile has one entry per row, a column profile per column."""
    height, width = mask.shape[:2]
    assert len(prof.counts_row) == height
    assert len(prof.counts_column) == width


def test_obstruction_predicate_is_exact_black_only(mask):
    """A pixel 1 short of black is sky; there is no tolerance."""
    near = mask.copy()
    near[1, 0] = (1, 0, 0)
    assert list(shading.obstruction_per_row(near)) == COUNTS_ROW


# --------------------------------------------------------------------------
# angle ramps
# --------------------------------------------------------------------------
def test_vertical_ramp_is_the_written_literal(prof):
    assert prof.angles_row == pytest.approx(ANGLES_ROW, abs=0.0)


def test_horizontal_ramp_is_the_written_literal(prof):
    assert prof.angles_column == pytest.approx(ANGLES_COLUMN, abs=0.0)


def test_vertical_ramp_descends_from_the_top(prof):
    """First row is up: the range runs +90 down to -90."""
    assert prof.angles_row == sorted(prof.angles_row, reverse=True)
    assert shading.VERTICAL_ANGLES == (90.0, -90.0)
    assert shading.HORIZONTAL_ANGLES == (0.0, 360.0)


def test_ramp_stops_one_step_inside_the_bound(prof):
    """The bound itself is never emitted -- the ramp is cell-centred."""
    assert prof.angles_row[0] != shading.VERTICAL_ANGLES[0]
    assert prof.angles_row[-1] != shading.VERTICAL_ANGLES[1]
    assert prof.angles_column[0] != shading.HORIZONTAL_ANGLES[0]
    assert prof.angles_column[-1] != shading.HORIZONTAL_ANGLES[1]


def test_ramp_is_positional_not_weighted(prof):
    """Magnitudes never enter the angles: only the length and the degeneracy do."""
    other = shading.angle_ramp([100, 200, 300, 400], shading.VERTICAL_ANGLES)
    assert other == prof.angles_row


def test_uniform_counts_collapse_onto_the_upper_bound():
    """A constant profile cannot define a ramp, so every angle becomes `upper`."""
    assert shading.angle_ramp([3, 3, 3], shading.VERTICAL_ANGLES) == [-90.0] * 3
    assert shading.angle_ramp([7, 7], shading.HORIZONTAL_ANGLES) == [360.0] * 2


def test_ramp_accepts_array_and_list_identically():
    as_list = shading.angle_ramp([2, 0, 8, 1], shading.VERTICAL_ANGLES)
    as_array = shading.angle_ramp(np.array([2, 0, 8, 1]), shading.VERTICAL_ANGLES)
    assert as_array == as_list


def test_empty_profile_raises():
    """Inherited from the reference: max() of an empty sequence has no value.

    The message is matched against both CPython wordings: 3.12 reworded it to
    "iterable argument is empty", while 3.10 and 3.11 still say "arg is an empty
    sequence".  The contract under test is that an empty profile raises
    ValueError, not which interpreter phrase carries it.
    """
    # raw string: `\(` is an invalid escape in a plain string and would raise
    # a SyntaxWarning at collection time.
    with pytest.raises(
        ValueError, match=r"max\(\) (arg is an empty sequence|iterable argument is empty)"
    ):
        shading.angle_ramp([], shading.VERTICAL_ANGLES)


def test_ramp_is_bit_identical_to_the_reference_expression():
    """The reference expression, written here independently of the module.

    Measured over n = 2..400 -- 80,199 values -- the module and this expression
    agree bit for bit, with zero mismatches.  Bit-identity is the property that
    protects reproduction, so it is asserted exactly rather than within a
    tolerance.

    Single-element profiles are excluded.  With one element
    ``max(counts) == min(counts)`` holds trivially, so the module collapses onto
    ``upper`` and any plain ramp model predicts a value it never returns.  That
    case is pinned separately below.
    """
    lower, upper = shading.VERTICAL_ANGLES
    span = upper - lower
    checked = 0
    mismatch = None
    for n in range(2, 401):
        got = shading.angle_ramp(list(range(1, n + 1)), shading.VERTICAL_ANGLES)
        for i, value in enumerate(got):
            checked += 1
            reference = ((i + 1) / (n + 1)) * span + lower
            if value != reference:
                mismatch = (n, i, value, reference)
                break
        if mismatch is not None:
            break
    assert checked == 80_199
    assert mismatch is None, f"first mismatch (n, i, got, reference): {mismatch}"


def test_ramp_deviation_from_exact_arithmetic_is_bounded():
    """How far from correctly-rounded arithmetic, and why the bound is small.

    The reference expression multiplies, divides and then adds: three roundings,
    none of them correctly rounded as a whole.  Measured over the same sweep the
    worst absolute error is 2.842e-14 -- exactly two ulps of 90.0 -- at n = 36,
    i = 35.

    Against the *result* the worst case looks alarming: 565 ulps at n = 384,
    i = 192, where the module returns -0.23376623376621808 and the exact value
    is -0.23376623376623376.  That is the same 2.8e-14 measured in units of
    2.8e-17, near the zero crossing: cancellation inherits the operand's error
    and divides it by a shrinking unit.  The bound is therefore stated against
    the operand scale, which is what this computation actually carries.
    """
    lower, upper = shading.VERTICAL_ANGLES
    bound = 2 * math.ulp(lower)
    worst = (0.0, None, None)
    for n in range(2, 401):
        got = shading.angle_ramp(list(range(1, n + 1)), shading.VERTICAL_ANGLES)
        for i, value in enumerate(got):
            exact = float(Fraction((i + 1) * int(upper - lower), n + 1)
                          + Fraction(int(lower)))
            error = abs(value - exact)
            if error > worst[0]:
                worst = (error, n, i)
    assert worst[0] <= bound, f"n={worst[1]} i={worst[2]}: {worst[0]!r} > {bound!r}"


def test_single_element_profile_collapses_onto_the_upper_bound():
    """One element cannot ramp, so max() == min() and every angle is `upper`.

    Found by measurement rather than by reading: the sweep above found exactly
    one disagreement with a plain ramp expression out of 80,200 values, and it
    was this case.
    """
    assert shading.angle_ramp([1], shading.VERTICAL_ANGLES) == [-90.0]
    assert shading.angle_ramp([7], shading.VERTICAL_ANGLES) == [-90.0]
    assert shading.angle_ramp([42], shading.HORIZONTAL_ANGLES) == [360.0]


# --------------------------------------------------------------------------
# percentages
# --------------------------------------------------------------------------
def test_percent_row_divides_by_width(prof):
    """Row counts are normalised by the image *width* -- the other axis."""
    assert list(prof.percent_row) == [25.0, 0.0, 100.0, 12.5]


def test_percent_column_divides_by_height(prof):
    assert list(prof.percent_column) == [50.0, 50.0, 25.0, 25.0,
                                         25.0, 25.0, 25.0, 50.0]


def test_normalising_by_the_own_axis_would_differ(prof):
    """Guards the cross-axis choice: with a square mask this test is blind."""
    by_height = list(prof.counts_row / 4 * 100.0)
    assert by_height != list(prof.percent_row)


def test_percent_is_bounded_by_a_full_axis(prof):
    assert float(prof.percent_row.max()) == 100.0
    assert float(prof.percent_column.max()) == 50.0


# --------------------------------------------------------------------------
# profile object and mask loading
# --------------------------------------------------------------------------
def test_profile_reports_its_shape(prof, mask):
    assert prof.shape == mask.shape[:2]


def test_profile_is_immutable(prof):
    """A frozen dataclass: a silent reassignment would hide behind the return."""
    with pytest.raises(Exception):
        prof.counts_row = COUNTS_ROW  # type: ignore[misc]


def test_all_sky_and_all_obstruction(mask):
    sky = np.full_like(mask, 255)
    dark = np.zeros_like(mask)

    clear = shading.profile(sky)
    assert set(clear.counts_row.tolist()) == {0}
    assert set(clear.percent_row.tolist()) == {0.0}
    assert clear.angles_row == [-90.0] * mask.shape[0]

    blocked = shading.profile(dark)
    assert list(blocked.counts_row) == [mask.shape[1]] * mask.shape[0]
    assert list(blocked.percent_row) == [100.0] * mask.shape[0]


def test_load_mask_is_a_plain_read(tmp_path):
    """No resizing, no colour conversion, no thresholding on the way in.

    PNG rather than JPEG on purpose: the format is lossless, so the array read
    back must equal the array written.  A JPEG round trip would fail on the
    codec, not on this module.
    """
    path = tmp_path / "mask.png"
    Image.fromarray(_fixture_mask()).save(path)

    assert shading.load_mask(str(path)).tobytes() == _fixture_mask().tobytes()
    assert _same_profile(shading.profile_of_file(str(path)),
                         shading.profile(_fixture_mask()))


def test_profiles_compare_fieldwise_not_with_equality():
    """``==`` on an :class:`ObstructionProfile` raises.  This is a property of the type.

    It is a frozen dataclass, so equality compares field by field -- and four of
    its six fields are numpy arrays, whose truth value is ambiguous.  The first
    draft of this file hit that and reported it as a load failure; it is a trap
    for the next test writer too, so it is pinned here rather than left to be
    rediscovered.
    """
    profile = shading.profile(_fixture_mask())
    with pytest.raises(ValueError, match="truth value of an array"):
        profile == shading.profile(_fixture_mask())

    # the dataclass is still hashable-by-value through its own machinery: a
    # field-by-field comparison works, which is what the test above uses.
    assert _same_profile(profile, profile)


# --------------------------------------------------------------------------
# import cost
# --------------------------------------------------------------------------
def test_importing_the_package_pulls_nothing_heavy():
    """The package docstring promises this; a subprocess is the only way to see it.

    numpy is already imported in this session by every other test file, so an
    in-process check could never fail.
    """
    script = (
        "import sys\n"
        f"sys.path[:0] = [{str(ROOT)!r}]\n"
        "before = set(sys.modules)\n"
        "import pluvioscope\n"
        "heavy = {'numpy', 'PIL', 'pandas', 'matplotlib', 'scipy'}\n"
        "pulled = {m.split('.')[0] for m in set(sys.modules) - before}\n"
        "print(sorted(pulled & heavy))\n"
    )
    result = subprocess.run([sys.executable, "-c", script],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]", result.stdout
