"""pluvioscope -- obstruction and rainfall analysis for rain-gauge horizons.

The package holds computation only: array arithmetic and frame derivation.  It
does not plot, does not decide where data lives, and does not choose a chart.

Layout
------
``pluvioscope.shading``
    Obstruction geometry read off equirectangular segmentation masks: black
    pixels per row and column, the positional angle ramps, and the percentages
    that obstruction charts are built from.
``pluvioscope.frames``
    Hydrological-year interval-sum frames derived from hourly intensity exports
    in mm/h, with digests suitable for regression comparison.

Two contracts hold for every module in this package.

Numerical fidelity first.
    Formulas follow a reference implementation rather than a re-derivation from
    a description of it.  Where the reference looks wrong -- a *positional*
    angle ramp whose magnitudes never enter the angles, percentages normalised
    by the length of the **other** axis, an empty profile raising because
    ``max()`` of an empty sequence has no value -- the reference wins, because
    its own outputs are the accepted ones.  Such properties are recorded in the
    owning module docstring instead of being quietly repaired.

No import-time cost.
    Importing this package loads nothing but this file.  numpy, PIL, pandas and
    matplotlib belong to the submodules and are pulled in only when one is
    imported, so neither a script nor a test can be slowed or destabilised by
    ``import pluvioscope`` alone.

Submodules are imported explicitly::

    from pluvioscope import shading

There is deliberately no eager re-export and no ``__all__``: a ``__all__`` naming
submodules without a lazy accessor would be a claim that does not hold.
"""

from __future__ import annotations

__version__ = "0.1.0"
