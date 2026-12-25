# pluvioscope

**Assess and optimise rain gauge placement from terrestrial laser scans.**

> Source code will follow soon. This README describes the design and the intended workflow.

![pluvioscope at a glance](assets/pluvioscope_overview.svg)

*Conceptual overview (placeholder — first draft, to be refined): the critical obstruction angle, the undercatch it causes, the WMO severity scale, and the virtual placement search.*

## What it is

Rain gauges are only as accurate as their exposure to the sky. Trees, buildings and terrain near a gauge deflect wind-driven rain, cause undercatch, and introduce systematic measurement error. International guidance (WMO) defines obstruction classes by critical elevation angle — but measuring those angles in the field is slow, subjective, and hard to reproduce.

pluvioscope automates the assessment: it takes a 3D point cloud of a gauge's surroundings (from terrestrial laser scanning or any other source), renders a full-sky panorama, derives the sky/object boundary column by column, grades the result against WMO obstruction thresholds, and writes the output as a GIS shapefile.

It also answers a practical follow-up question: *if the gauge were moved a few metres in any direction, would the obstruction improve?* A virtual-shift search explores a user-defined grid around the gauge and reports the position with the best sky visibility.

## How it works

```
Point cloud (LAS/LAZ/E57)
  -> Equirectangular panorama (zenith at centre, horizon at edge)
    -> Per-column sky/object segmentation
      -> Critical elevation angle per azimuth
        -> WMO obstruction class (3 thresholds)
          -> Shapefile + CSV for GIS and reporting
```

Each stage is a standalone module; the pipeline driver chains them or runs individual stages.

## Key features

- **Case-agnostic by design** — station identities, coordinates, CRS, and thresholds live in a single YAML file per study. No Python editing needed to onboard a new gauge network.
- **Virtual relocation search** — configurable shift grid (extent, step, height) finds the position that minimises obstruction.
- **WMO-grade output** — critical angles classified against configurable thresholds (default: 14°, 26.5°, 45°).
- **GIS-ready** — shapefiles for sky visibility polygons, scan regions, and graded obstruction zones.
- **Point classification** — three approaches (rule-based, RandomForest, PointNet-lite) for separating ground, vegetation, and structures.
- **Rainfall integration** — optional daily precipitation sums from hourly station data for context.

## Quick start

**Prerequisites:** Python 3.11+, pip.

```bash
# Install the package with its test and lint tools
# Dependencies are declared in pyproject.toml; there is no requirements file.
pip install -e ".[dev]"

# Select a case (default: the included template)
export HORIZONT_CASE=my_network

# List stations that have a scan on disk
python src/horizont.py stations

# Run the full pipeline for one station
python src/horizont.py all --station gauge_01 \
    --xmin -20 --xmax 20 --ymin -20 --ymax 20 --step 2 \
    --height 4096

# Run only specific stages (skip conversion and panorama if already done)
python src/horizont.py stages --station gauge_01 --skip-e57 --skip-pano
```

**Key options:**

| Flag | Meaning |
| --- | --- |
| `--station` | Station id, label, or alias (resolved via case file) |
| `--all-active` | Process all active stations |
| `--xmin/--xmax/--ymin/--ymax` | Virtual-shift grid extent in metres |
| `--step` | Grid step in metres (dominates runtime) |
| `--height` | Panorama height in pixels (width = 2 × height) |
| `--skip-e57` | Skip E57 → LAZ conversion |
| `--skip-pano` | Skip panorama rendering |
| `--json` | Write a machine-readable run summary |

## Setting up a new case

Copy the template and fill in the YAML:

```bash
cp -r cases/_template cases/my_network
$EDITOR cases/my_network/case.yaml
```

The case file declares:

- **Station identities** — `id` (slug for file names), `label` (display name), `aliases`, coordinates, and `active` flag
- **CRS** — any projected coordinate system
- **Analysis parameters** — voxel size, smoothing window, WMO thresholds, shift grid, panorama resolution
- **Paths** — where scans, results, and external data live

All of these are overridable at runtime via environment variables (`HORIZONT_CASE`, `HORIZONT_<KEY>_DIR`, `HORIZONT_CRS`).

## Project layout

```
src/            Pipeline modules (generic, case-agnostic)
config/         Settings adapter (reads case YAML)
cases/          One directory per study case
tools/          Verification and migration utilities
tests/          Contract and characterization tests
```

## License

GPL-3.0-only. See [LICENSE](LICENSE).
