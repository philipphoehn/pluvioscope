"""Obstruction geometry of a horizon segmentation mask.

A gauge horizon is read off its segmentation mask: an equirectangular image in
which white is sky and black is obstruction.  This module turns such a mask into
the arrays obstruction charts are built from.

It is deliberately pure -- array arithmetic only, no file access, no plotting --
so the results can be regression-tested independently of matplotlib and of
whichever data vintage happens to be on disk.

Three properties look like mistakes and are kept anyway, because the reference
outputs are defined by them:

* :func:`angle_ramp` is a *positional* ramp.  The counts decide only whether the
  degenerate branch is taken; their magnitudes never enter the angles.
* percentages are normalised by the length of the **other** axis: a row profile
  is divided by the image width, a column profile by the image height.
* the vertical ramp runs from +90 down to -90, so the first row is up, and it
  begins one step *inside* the bound -- ``90 - 180/(n+1)`` -- not at the bound.

Expression order is preserved verbatim, not merely the algebra.  ``span`` is
multiplied by the ratio before ``lower`` is added; a mathematically equivalent
regrouping is not guaranteed to be bit-identical, and a digest of the result
depends on the last bit.

An empty count profile raises, as the reference does: ``max()`` of an empty
sequence has no value.  That is a property of the reference, recorded rather
than papered over with an invented empty return.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
from PIL import Image

#: ``(lower, upper)`` for the vertical profile.  Intentionally descending:
#: +90 degrees is the top row, -90 the bottom.
VERTICAL_ANGLES: tuple[float, float] = (90.0, -90.0)

#: ``(lower, upper)`` for the horizontal profile: 0..360 degrees, ascending.
HORIZONTAL_ANGLES: tuple[float, float] = (0.0, 360.0)

#: An obstruction pixel is exactly this RGB triple.  No tolerance is applied --
#: the segmentation masks are binary, and a tolerance would change the counts.
BLACK: tuple[int, int, int] = (0, 0, 0)


@dataclass(frozen=True)
class ObstructionProfile:
    """Per-axis obstruction of one segmentation mask.

    Attributes
    ----------
    counts_row:
        Black pixels per row, length = image height.
    counts_column:
        Black pixels per column, length = image width.
    angles_row:
        Positional angle ramp for the vertical axis, in degrees.
    angles_column:
        Positional angle ramp for the horizontal axis, in degrees.
    percent_row:
        Obstruction in percent, normalised by the image **width**.
    percent_column:
        Obstruction in percent, normalised by the image **height**.
    """

    counts_row: np.ndarray
    counts_column: np.ndarray
    angles_row: list[float]
    angles_column: list[float]
    percent_row: np.ndarray
    percent_column: np.ndarray

    @property
    def shape(self) -> tuple[int, int]:
        """``(height, width)`` of the mask this profile came from."""
        return len(self.counts_row), len(self.counts_column)


def obstruction_mask(image: np.ndarray) -> np.ndarray:
    """Boolean mask of the obstruction pixels of an RGB array."""
    return np.all(image == BLACK, axis=2)


def obstruction_per_row(image: np.ndarray) -> np.ndarray:
    """Black pixels per row; length = image height."""
    return np.sum(obstruction_mask(image), axis=1)


def obstruction_per_column(image: np.ndarray) -> np.ndarray:
    """Black pixels per column; length = image width."""
    return np.sum(obstruction_mask(image), axis=0)


def angle_ramp(counts: Sequence[float] | np.ndarray,
               angle_range: tuple[float, float] = VERTICAL_ANGLES,
               ) -> list[float]:
    """Positional angle ramp for a count profile.

    The counts influence the result only through the degenerate test.  When every
    entry is equal the whole profile collapses onto ``upper``; otherwise the
    ramp is uniform and independent of magnitude.

    Raises
    ------
    ValueError
        If ``counts`` is empty -- ``max()`` of an empty sequence.  Inherited
        from the reference; not repaired here.
    """
    lower, upper = angle_range
    n = len(counts)
    if max(counts) == min(counts):
        return [upper] * n
    span = upper - lower
    return [((i + 1) / (n + 1)) * span + lower for i in range(n)]


def obstruction_percent(counts: np.ndarray, other_length: int) -> np.ndarray:
    """Obstruction in percent, normalised by the length of the *other* axis.

    Passing the length of the reported axis instead would be the intuitive
    choice and would produce a different curve.  The reference divides a row
    profile by the image width, and that is what is kept.
    """
    return np.multiply(np.divide(counts, other_length), 100.0)


def profile(image: np.ndarray,
            vertical: tuple[float, float] = VERTICAL_ANGLES,
            horizontal: tuple[float, float] = HORIZONTAL_ANGLES,
            ) -> ObstructionProfile:
    """Full obstruction profile of one segmentation mask."""
    counts_row = obstruction_per_row(image)
    counts_column = obstruction_per_column(image)
    return ObstructionProfile(
        counts_row=counts_row,
        counts_column=counts_column,
        angles_row=angle_ramp(counts_row, vertical),
        angles_column=angle_ramp(counts_column, horizontal),
        percent_row=obstruction_percent(counts_row, len(counts_column)),
        percent_column=obstruction_percent(counts_column, len(counts_row)),
    )


def load_mask(path: str) -> np.ndarray:
    """Read a segmentation mask into an array.

    No resizing, no colour conversion, no thresholding: charts count pixels in
    the file as delivered.
    """
    return np.array(Image.open(path))


def profile_of_file(path: str,
                    vertical: tuple[float, float] = VERTICAL_ANGLES,
                    horizontal: tuple[float, float] = HORIZONTAL_ANGLES,
                    ) -> ObstructionProfile:
    """Obstruction profile read straight from a segmentation mask on disk."""
    return profile(load_mask(path), vertical=vertical, horizontal=horizontal)
