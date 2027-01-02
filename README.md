# pluvioscope

Obstruction and rainfall arithmetic for rain-gauge horizons.

Two independent computation modules. No plotting, no configuration loading, no
dataset shipped with the package.

| Module | Holds |
| --- | --- |
| `pluvioscope.shading` | Obstruction geometry read off equirectangular segmentation masks: black pixels per row and column, positional angle ramps, and the percentages obstruction charts are built from |
| `pluvioscope.frames` | Hydrological-year interval-sum frames derived from hourly intensity exports in mm/h, with digests suitable for regression comparison |
| `pluvioscope.sources` | Series access for the hourly and daily rainfall and wind exports: root resolution, station-name tolerant matching, and interval-sum frames |
| `pluvioscope.plots` | Segmentation-mask plots, polar wind diagrams and shading charts used by the examples |

Importing the package loads nothing but its own `__init__.py`. numpy, pandas and
pillow belong to the submodules and are pulled in only when one is imported, so
`import pluvioscope` alone is free.

![pluvioscope overview](figures/pluvioscope_overview.svg)

*One gauge, one scan: obstruction quantification and optimal placement with wind-driven rain.*

## Install

```bash
python -m pip install -e ".[dev]"     # package, plus pytest and ruff
```

Requires Python 3.10 or newer. The runtime dependencies `numpy`, `pandas` and
`pillow` are declared once, in `pyproject.toml`. There is no requirements file,
so there is nothing that can fall out of step with the published metadata.

Because the declarations are unpinned, what matters is which versions the suite
has actually run against. CI installs from PyPI on every push, and run 51816403052
at commit b820bac produced:

| Python | numpy | pandas | pillow | Result |
| --- | --- | --- | --- | --- |
| 3.10 | 2.2.6 | 2.3.3 | 12.3.0 | 45 passed |
| 3.11 | 2.4.6 | 3.1.2 | 13.0.0 | 45 passed |
| 3.12 | 2.5.5 | 3.1.2 | 13.0.0 | 45 passed |
| 3.13 | 2.5.5 | 3.1.2 | 13.0.0 | 45 passed |

## Obstruction geometry

A segmentation mask is an image whose black pixels mark obstruction. The module
counts them per axis and converts a count profile into the angles charts use.

```python
from pluvioscope import shading

mask = shading.load_mask("segmentation.png")     # black = obstruction
per_row = shading.obstruction_per_row(mask)
per_column = shading.obstruction_per_column(mask)

# a count profile expressed as elevation angles over the covered span
angles = shading.angle_ramp(per_row, shading.VERTICAL_ANGLES)

# percentages normalised by the length of the *other* axis
percent = shading.obstruction_percent(per_row, mask.shape[1])
```

`shading.profile(...)` packages a whole mask into an `ObstructionProfile`, and
`shading.profile_of_file(...)` does the same from a path.

Three properties of the formulas look odd and are deliberate. A *positional*
angle ramp ignores the magnitudes of the counts it is given; percentages are
normalised by the other axis; an empty profile raises, because `max()` of an
empty sequence has no value. These are recorded in the module docstring rather
than quietly repaired, because the outputs they produce are the accepted ones.

## Rainfall interval frames

An input export is a delimited file with no header row: a leading block of
`Label;value` metadata lines that declares the gauge and its unit, followed by
`timestamp;intensity` rows of hourly intensity in mm/h.

```python
from pluvioscope import frames

store = frames.ExportStore("path/to/exports")   # explicit path, no layout implied
frame = store.frame("Gauge A", 2020)            # windowed and interval-summed

values, stamps, rows, nans = frames.frame_digests(frame)
```

`ExportStore` parses each file at most once, so many spellings of one gauge
share a single parsed frame. A requested gauge that has no export raises
`ExportUnavailable` and names what is available, rather than serving a different
gauge. `frames.default_directory()` exists for callers that share one layout: it
walks up to a project root marker (`frames.MARKERS`) and appends the export
directory. Any other caller should pass an explicit path.

Two details decide byte-exactness and are part of the contract. The interval sum
is `value * (gap / 60)` in that operation order, and the first row of a window
has no predecessor so it takes the *modal* gap rather than the mean. The
hydrological window is parsed day-first; reading the same string month-first
shifts every year boundary by ten months.

Digests are sha256 over the little-endian float64 value bytes and over the
little-endian `datetime64[ns]` index bytes, in row order, so reordering rows
changes the digest.

## Examples

See [examples/](examples/) for a worked horizon analysis notebook, with its figures
recorded and the data root supplied through `HORIZONT_ROOT`.

## Tests

```bash
python -m pytest
```

The suite ships no data: every export a test needs is written to a temporary
directory by the test itself, with invented gauge names. It runs anywhere and
needs no configuration.

## License

GNU GPL v3.0 only. See [LICENSE](LICENSE).
