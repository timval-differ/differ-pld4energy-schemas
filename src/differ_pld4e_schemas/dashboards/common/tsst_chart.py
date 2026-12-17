"""
The chart of the TSST logs, on the page and in the PDF report (`chart` of a
files field, read by static/readers.js `readTsst`). It shows the figures of the
schema (`tsst.sections.FIGURES`), each channel converted from the unit TSST logs
it in to the unit of its axis, cropped to the run: as the entry stores and plots
them, so nothing of it is written out here.
"""

from __future__ import annotations

from nomad.units import ureg

from differ_pld4e_schemas.in_situ.plotting import AXES, axis_title
from differ_pld4e_schemas.tsst import TSST
from differ_pld4e_schemas.tsst.channels import reducer_name, tsst_unit
from differ_pld4e_schemas.tsst.format import EVENT_COLUMN, SPELLING
from differ_pld4e_schemas.tsst.sections import (
    EVENT_PARTS_SHOWN,
    FIGURES,
    channel_label,
    figure_channels,
)

from .in_situ_form import x_axis


def _conversion(unit: str | None, axis: str) -> dict:
    """value_in_axis_unit = value * scale + offset, e.g. °C -> K: 1, 273.15."""
    if unit is None:
        return {'scale': 1.0, 'offset': 0.0}
    target = AXES[axis][1]
    zero = ureg.Quantity(0.0, unit).to(target).magnitude
    one = ureg.Quantity(1.0, unit).to(target).magnitude
    return {'scale': one - zero, 'offset': zero}


def _plot(title: str, group: str, axis: str, layout: dict) -> dict:
    channels = figure_channels(group, axis)
    reducers = {reducer_name(quantity) for _, quantity in channels}
    return {
        'title': f'{TSST} {title}',
        'y_title': axis_title(axis),
        'columns': [name for name, _ in channels],
        'names': [channel_label(name) for name, _ in channels],
        'y_log': layout.get('yaxis_type') == 'log',
        # States and counters keep their largest values, as in the entry.
        'reduce': 'max' if reducers == {'max'} else 'mean',
    }


def tsst_chart() -> dict:
    """The chart definition of the TSST logfiles field."""
    return {
        'format': 'tsst',
        'crop_to_run': True,
        **x_axis('time'),
        'spelling': SPELLING,
        # The events, marked on every plot as in the entry's figures.
        'event_column': EVENT_COLUMN,
        'event_parts_shown': EVENT_PARTS_SHOWN,
        'channels': {
            name: _conversion(tsst_unit(quantity), axis)
            for _, group, axis, _ in FIGURES
            for name, quantity in figure_channels(group, axis)
        },
        'plots': [_plot(*figure) for figure in FIGURES],
    }
