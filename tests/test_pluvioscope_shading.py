"""Contract tests for :mod:`pluvioscope.shading`.

Provenance
----------
The obstruction formulas were transcribed from the accepted reproduction
notebook and verified **bit-for-bit** against its own helper cell (cell 15 of
``notebooks/exec/test_Horizontpruefung_exec_done.ipynb``) by
``/a0/usr/workdir/probe_shading_equivalence.py``: 21 masks, 952,214,283 pixels,
299,984 float64 values, 0 mismatches, plus matching ``ValueError`` on an empty
profile.

That probe is deliberately **not** part of this suite.  Decoding 21 masks of
9524x4761 twice each costs roughly 150 s, and the whole suite currently runs in
about 13 s.  What lives here instead is the fast, permanent half: the formulas
pinned with independently written literals, so a later edit that changes the
arithmetic fails loudly.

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
Following every other test file here: an explicit ``sys.path`` patch rather than
packaging metadata, of which this project has none.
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
    """Inherited from the reference: max() of an empty sequence has no value."""
    # raw string: `\(` is an invalid escape in a plain string and would raise
    # a SyntaxWarning at collection time.
    with pytest.raises(ValueError, match=r"max\(\) iterable argument is empty"):
        shading.angle_ramp([], shading.VERTICAL_ANGLES)


def test_ramp_is_bit_identical_to_the_reference_expression():
    """The notebook expression, written here independently of the module.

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
# pixel orientation
# --------------------------------------------------------------------------
# Provenance
# ----------
# ``pixel_orientation`` was transcribed from the reproduction notebook's
# ``get_orientation`` and verified bit-for-bit against it on the delivered
# masks: 27 masks, 2 distinct shapes, 243 coordinate pairs, 0 mismatches, with
# the 134 out-of-bounds pairs returning ``None`` in both implementations.
#
# Independence
# ------------
# * the exact literals below are values readable off the geometry (a 180 degree
#   span over three row steps is 60 degrees per step), not outputs of the code;
# * ``test_pixel_values_never_reach_the_result`` changes the pixels and holds
#   the coordinates, which only passes if the shape really is the whole input;
# * the conflict test compares two *different* functions, so it cannot be
#   satisfied by an edit to either one alone.


def test_pixel_orientation_endpoints_are_the_geometry():
    """Row 0 is -90, the last row is +90, and the step is 60 degrees.

    The fixture is 4 rows by 8 columns and the vertical span is 180 degrees, so
    the step is ``180 / 3 = 60`` exactly -- one of the few quotients that is
    representable without rounding, which is why these are written as literals.
    """
    mask = _fixture_mask()
    assert mask.shape[:2] == (4, 8)

    assert shading.pixel_orientation(mask, 0, 0) == (-90.0, 0.0)
    assert shading.pixel_orientation(mask, 0, 1) == (-30.0, 0.0)
    assert shading.pixel_orientation(mask, 0, 3) == (90.0, 0.0)


def test_horizontal_literals_on_an_exactly_divisible_width():
    """A width of 10 gives ``360 / 9 = 40`` degrees per column, exactly.

    The module fixture is 8 columns wide, so its step is ``360 / 7``, which is
    not representable; pinning literals there would encode the last bit of that
    division rather than the geometry.  This mask avoids the question.
    """
    image = np.full((4, 10, 3), 255, dtype=np.uint8)
    expected = [float(40 * column) for column in range(10)]
    got = [shading.pixel_orientation(image, column, 0)[1]
           for column in range(10)]
    assert got == expected


def test_pixel_orientation_is_within_two_ulps_of_exact_arithmetic():
    """The irrational case, checked against a :class:`Fraction` oracle.

    ``360 / 7`` is not representable, so the horizontal result cannot be pinned
    as a literal.  Two roundings happen -- the per-column step and the ``-90``
    shift -- so the bound is two ULP rather than one; that bound comes from
    counting the operations, not from observing this implementation.
    """
    mask = _fixture_mask()
    rows, cols = mask.shape[:2]
    for x, y in [(0, 0), (3, 1), (7, 2), (7, 3), (5, 3)]:
        vertical, horizontal = shading.pixel_orientation(mask, x, y)
        exact_v = Fraction(y) * Fraction(180, rows - 1) - 90
        exact_h = Fraction(x) * Fraction(360, cols - 1)
        for got, exact in ((vertical, exact_v), (horizontal, exact_h)):
            deviation = abs(Fraction(got) - exact)
            bound = 2 * math.ulp(abs(float(exact))) if exact else math.ulp(1.0)
            assert deviation <= Fraction(bound), (x, y, got, float(exact))


def test_pixel_values_never_reach_the_result():
    """Same coordinates, opposite pixels, identical angles.

    Only the array's shape enters the answer, so a caller cannot use this to
    ask whether a pixel is sky or obstruction.
    """
    sky = np.full((4, 8, 3), 255, dtype=np.uint8)
    obstruction = np.zeros((4, 8, 3), dtype=np.uint8)
    for x, y in [(0, 0), (7, 3), (4, 1)]:
        assert (shading.pixel_orientation(sky, x, y)
                == shading.pixel_orientation(obstruction, x, y))


def test_out_of_bounds_returns_none():
    """Every direction off the array, including both negative edges."""
    mask = _fixture_mask()
    assert shading.pixel_orientation(mask, -1, 0) is None
    assert shading.pixel_orientation(mask, 0, -1) is None
    assert shading.pixel_orientation(mask, 8, 0) is None
    assert shading.pixel_orientation(mask, 0, 4) is None


def test_single_row_and_column_have_no_step():
    """The degenerate *axis* has a step of zero; the other axis still steps.

    A 1-row mask has no row step, so the vertical angle is the ``-90`` bound for
    every column.  It does not follow that the horizontal angle is also zero:
    the columns still divide 360 degrees over 19 steps, so column 3 is 56.84
    degrees.  Only the single-row axis is frozen.
    """
    one_row = np.full((1, 20, 3), 255, dtype=np.uint8)
    assert [shading.pixel_orientation(one_row, x, 0)[0] for x in (0, 3, 19)] \
        == [-90.0, -90.0, -90.0]
    # the non-degenerate axis still spans the range
    assert shading.pixel_orientation(one_row, 0, 0)[1] == 0.0
    assert shading.pixel_orientation(one_row, 19, 0)[1] == 360.0

    # a 1-column mask freezes the horizontal axis and keeps the vertical one
    one_column = np.full((10, 1, 3), 255, dtype=np.uint8)
    assert [shading.pixel_orientation(one_column, 0, y)[1] for y in (0, 4, 9)] \
        == [0.0, 0.0, 0.0]
    # 180 degrees over 9 row steps is 20 per step, so row 4 is 80 - 90
    assert shading.pixel_orientation(one_column, 0, 0)[0] == -90.0
    assert shading.pixel_orientation(one_column, 0, 4)[0] == -10.0
    assert shading.pixel_orientation(one_column, 0, 9)[0] == 90.0


def test_vertical_axis_conflicts_with_the_angle_ramp():
    """The two vertical conventions in this module disagree, on purpose.

    :func:`pixel_orientation` puts row 0 at ``-90``; :func:`angle_ramp` with
    :data:`VERTICAL_ANGLES` puts its first entry near ``+90``.  Both are the
    reference's, they are opposite, and a caller that mixes them gets mirrored
    elevations.  This test locks the disagreement so that resolving it in either
    direction is a visible change rather than a silent one.
    """
    image = np.zeros((10, 20, 3), dtype=np.uint8)
    assert shading.pixel_orientation(image, 0, 0)[0] == -90.0
    assert shading.pixel_orientation(image, 0, 9)[0] == 90.0

    counts = np.arange(10, dtype=float) * 2.0 + 1.0
    ramp = shading.angle_ramp(counts, shading.VERTICAL_ANGLES)
    assert ramp[0] > 0.0, "the ramp's first entry must still point up"
    assert ramp[-1] < 0.0, "the ramp's last entry must still point down"

    # the actual contradiction: opposite sign at the same end of the image
    assert shading.pixel_orientation(image, 0, 0)[0] * ramp[0] < 0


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
