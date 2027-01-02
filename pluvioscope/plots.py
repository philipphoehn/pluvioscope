"""The standard charts of a horizon analysis.

Six figures the horizon notebooks share: per-station shading profiles, the
combined and per-station radial obstruction plots, segmentation sensitivity, a
wind time series and a deviation histogram.  Each is a thin matplotlib
composition over arrays the caller already holds.

Presentation only: no data resolution and no filesystem access beyond the
``save_path`` arguments handed in.  Importing this module pulls in matplotlib,
which is why it is an optional extra (``pluvioscope[plots]``) and why the
package root never imports it.
"""
from __future__ import annotations

import math
import os

import matplotlib.pyplot as plt
import numpy as np  # noqa: F401  (kept for callers that pass arrays in)

__all__ = [
    "plot_all_station_shading",
    "plot_differenzen_histogram",
    "plot_polar_radial_combined",
    "plot_polar_radial_per_station",
    "plot_segmentation_sensitivity",
    "plot_wind_time_series",
]


__all__ = [
    "plot_all_station_shading",
    "plot_polar_radial_combined",
    "plot_polar_radial_per_station",
    "plot_segmentation_sensitivity",
    "plot_wind_time_series",
    "plot_differenzen_histogram",
]


def _station_style(station, red_stations, orange_stations):
    """Colour and zorder for one gauge, matching the notebook's class rules."""
    if station in red_stations:
        return "red", 3
    if station in orange_stations:
        return "orange", 2
    return "blue", 1


def plot_all_station_shading(
    stations,
    rows_by_station,
    cols_by_station,
    red_stations=(),
    orange_stations=(),
    labels=None,
    linestyles=None,
    vert_ylim=(0., 110.),
    horiz_ylim=(0., 110.),
    legend_loc="lower left",
    save_path=None,
    dpi=500,
):
    """Vertical and horizontal shading profile of every gauge in one figure.

    ``rows_by_station``/``cols_by_station`` map a station to a dict with
    ``angles`` and ``values`` (obstruction percent). The vertical axis is
    cropped to the upper hemisphere by default: below 0 deg the mask is
    obstruction by construction, i.e. ground, not shading.
    """
    labels = labels or {}
    linestyles = linestyles or {}
    red_stations = set(red_stations)
    orange_stations = set(orange_stations)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6))
    for station in stations:
        rows = rows_by_station.get(station)
        cols = cols_by_station.get(station)
        if rows is None or cols is None:
            continue
        color, zorder = _station_style(station, red_stations, orange_stations)
        label = labels.get(station, "")
        ls = linestyles.get(station, "-")
        ax1.plot(rows["angles"], rows["values"], color=color, zorder=zorder,
                 label=label, linestyle=ls)
        ax2.plot(cols["angles"], cols["values"], color=color, zorder=zorder,
                 label=label, linestyle=ls)

    ax1.set_xlim(0., 90.)
    ax1.set_ylim(*vert_ylim)
    ax2.set_xlim(0., 360.)
    ax2.set_ylim(*horiz_ylim)
    ax1.set_xlabel('Vertikalwinkel [\u00b0]')
    ax1.set_ylabel('Abschattung [%]')
    ax2.set_xlabel('Horizontalwinkel [\u00b0]')
    ax2.set_ylabel('Abschattung [%]')
    ax1.axvline(45., color='red', zorder=10)
    ax1.axvline(22.5, color='yellow', zorder=10)
    ax1.axvline(0., color='green', zorder=10)
    ax2.axhline(75., color='red', zorder=10)
    ax2.axhline(62.5, color='yellow', zorder=10)
    ax2.axhline(50., color='green', zorder=10)
    ax1.legend(frameon=False, loc=legend_loc)
    ax2.legend(frameon=False, loc=legend_loc)
    plt.tight_layout()
    if save_path is not None:
        plt.savefig(save_path, dpi=dpi)
    plt.show()
    return fig


def plot_polar_radial_combined(stations, cols_by_station, red_stations=(),
                               orange_stations=(), save_path=None, dpi=500):
    """All gauges overlaid on one polar obstruction plot, 50..100 % radial."""
    red_stations = set(red_stations)
    orange_stations = set(orange_stations)
    fig, ax1 = plt.subplots(1, 1, figsize=(5, 8),
                            subplot_kw={'projection': 'polar'},
                            layout='constrained')
    for station in stations:
        cols = cols_by_station.get(station)
        if cols is None:
            continue
        _, zorder = _station_style(station, red_stations, orange_stations)
        angles_polar = [math.radians(z) for z in cols["angles"]]
        values = cols["values"]
        if station in red_stations:
            ax1.plot(angles_polar, values, color='red', zorder=zorder,
                     label='auff\u00e4llig')
        ax1.plot(angles_polar, [75. for z in angles_polar], color='red', zorder=10)
        ax1.plot(angles_polar, [62.5 for z in angles_polar], color='yellow', zorder=10)
        ax1.plot(angles_polar, [50. for z in angles_polar], color='green', zorder=10)
    ax1.set_rmin(50)
    ax1.set_rmax(100)
    ax1.set_theta_direction(direction='clockwise')
    ax1.set_theta_zero_location('N')
    ax1.set_rlabel_position(-22.5)
    ax1.set_rgrids([])
    ax1.legend(frameon=False, loc='lower center')
    plt.tight_layout()
    if save_path is not None:
        plt.savefig(save_path, dpi=dpi)
    plt.show()
    return fig


def plot_polar_radial_per_station(stations, cols_by_station, save_dir=None,
                                  dpi=500):
    """One filled polar obstruction plot per station (the 20-figure family).

    A gauge with no data gets no figure at all. The inline cell created the
    subplot before its data check and kept ``savefig`` and ``show`` inside it,
    so a missing mask emitted nothing; the frozen figure count depends on that.
    Figure lifecycle is reproduced in the same order, not merely the same
    drawing calls.
    """
    for station in stations:
        fig, ax1 = plt.subplots(1, 1, figsize=(5, 8),
                                subplot_kw={'projection': 'polar'},
                                layout='constrained')
        cols = cols_by_station.get(station)
        if cols is None:
            continue
        angles_polar = [math.radians(z) for z in cols["angles"]]
        values = cols["values"]
        ax1.plot(angles_polar, [100. for z in angles_polar], color='white',
                 zorder=10, alpha=0.01)
        ax1.fill_between(angles_polar, [50.1 for z in angles_polar],
                         [v if v <= 62.5 else 62.5 for v in values],
                         color='green', zorder=3)
        ax1.fill_between(angles_polar, [50.1 for z in angles_polar],
                         [v if v <= 75.0 else 75.0 for v in values],
                         color='yellow', zorder=2)
        ax1.fill_between(angles_polar, [50.1 for z in angles_polar], values,
                         color='red', zorder=1)
        ax1.set_rmin(50)
        ax1.set_rmax(100)
        ax1.set_theta_direction(direction='clockwise')
        ax1.set_theta_zero_location('N')
        ax1.set_rlabel_position(-22.5)
        ax1.set_rgrids([])
        ax1.grid(False)
        ax1.set_xticklabels([])
        ax1.set_yticklabels([])
        ax1.spines['polar'].set_visible(False)
        plt.tight_layout()
        if save_dir is not None:
            plt.savefig(os.path.join(save_dir,
                        'Abschattung_radial_' + station + '.png'),
                        dpi=dpi, transparent=True)
        plt.show()


def plot_segmentation_sensitivity(series_list, labels, colors, save_path=None,
                                   dpi=500):
    """Two segmentation methods of one gauge compared on vert/horiz axes.

    ``series_list`` holds one entry per method: a dict with ``rows_angles``,
    ``rows_pct``, ``cols_angles`` and ``cols_pct``, or ``None`` when that
    method's mask file is missing (the caller prints and passes None).
    """
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6))
    for i, data in enumerate(series_list):
        if data is None:
            continue
        label = labels[i]
        color = colors[i]
        ax1.plot(data["rows_angles"], data["rows_pct"], color=color, label=label)
        ax2.plot(data["cols_angles"], data["cols_pct"], color=color, label=label)
    ax1.set_xlim(0., 90.)
    ax1.set_ylim(-10., 110.)
    ax2.set_xlim(0., 360.)
    ax2.set_ylim(40., 110.)
    ax1.set_xlabel('Vertikalwinkel [\u00b0]')
    ax1.set_ylabel('Abschattung [%]')
    ax2.set_xlabel('Horizontalwinkel [\u00b0]')
    ax2.set_ylabel('Abschattung [%]')
    ax1.legend(frameon=False)
    ax2.legend(frameon=False)
    plt.tight_layout()
    if save_path is not None:
        plt.savefig(save_path, dpi=dpi)
    plt.show()
    return fig


def plot_wind_time_series(wr_datetimes, wr_values, wg_datetimes, wg_values,
                          start, end, save_path=None, dpi=500):
    """Wind direction and speed time series over one window."""
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(15, 8))
    ax1.plot(wr_datetimes, wr_values)
    ax2.plot(wg_datetimes, wg_values)
    ax1.set_ylabel('Windrichtung\n[\u00b0]')
    ax2.set_ylabel('Windgeschwindigkeit\n[Meter pro Sekunde]')
    ax1.set_xlim(start, end)
    ax2.set_xlim(start, end)
    plt.tight_layout()
    if save_path is not None:
        plt.savefig(save_path, dpi=dpi)
    plt.show()
    return fig


def plot_differenzen_histogram(diffs, save_path=None, dpi=500):
    """Histogram of daily-precipitation differences (comparison - reference)."""
    plt.hist(diffs, bins=100)
    plt.axvline(0.)
    plt.xlabel('Differenzen des Tagesniederschlags [mm]\n(Vergleichsstation - Referenzstation)')
    plt.tight_layout()
    if save_path is not None:
        plt.savefig(save_path, dpi=dpi)
    plt.show()
