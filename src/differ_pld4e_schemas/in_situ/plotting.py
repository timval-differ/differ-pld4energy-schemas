"""The figures of the in-situ data."""

from __future__ import annotations

from nomad.datamodel.metainfo.plot import PlotlyFigure

# The categorical colors of the dashboard's charts, in fixed order per series.
SERIES_COLORS = (
    '#2a78d6',
    '#eb6834',
    '#1baf7a',
    '#eda100',
    '#e87ba4',
    '#008300',
    '#6250d6',
    '#e34948',
)

# The axes of the in-situ figures, shared by the schema's figures and the
# dashboard's charts of the same files: (name, unit), the unit as pint reads
# it (the data are converted to it) or a plain label.
AXES = {
    'time': ('Time', 's'),
    'roi_intensity': ('Intensity', 'a.u.'),
    'stress_thickness': ('Stress x thickness', 'GPa*nm'),
    'curvature': ('Curvature', '1/km'),
    'wavelength': ('Wavelength', 'nm'),
    'psi': ('Psi', 'degree'),
    'delta': ('Delta', 'degree'),
    'energy': ('Energy', 'keV'),
    'counts': ('Intensity', 'counts'),
    # The system logs (TSST), in SI units.
    'temperature': ('Temperature', 'K'),
    'pressure': ('Pressure', 'Pa'),
    'gas_flow': ('Gas flow', 'm**3/s'),
    'repetition_rate': ('Repetition rate', 'Hz'),
    'pulses': ('Pulses', 'counts'),
}
_SYMBOLS = {'degree': '°', 'm**3/s': 'm³/s'}


def axis_unit(axis: str) -> str:
    """The unit of an axis as shown, e.g. 'GPa·nm' or '°'."""
    unit = AXES[axis][1]
    return _SYMBOLS.get(unit, unit.replace('*', '·'))


def axis_title(axis: str) -> str:
    """The title of an axis, e.g. 'Time (s)'."""
    return f'{AXES[axis][0]} ({axis_unit(axis)})'


def line_figure(label, lines, x_title, y_title, **layout) -> PlotlyFigure:
    """
    One line per (name, x, y) of `lines`, each in the next series colour.
    `layout` overrides the default legend and hover mode; None leaves one unset.
    """
    import plotly.graph_objects as go

    figure = go.Figure()
    for index, (name, x, y) in enumerate(lines):
        figure.add_trace(
            go.Scatter(
                x=x,
                y=y,
                name=name,
                mode='lines',
                line={'width': 2, 'color': SERIES_COLORS[index % len(SERIES_COLORS)]},
            )
        )
    layout = {'hovermode': 'x unified', 'showlegend': True, **layout}
    figure.update_layout(
        xaxis_title=x_title,
        yaxis_title=y_title,
        **{key: value for key, value in layout.items() if value is not None},
    )
    return PlotlyFigure(label=label, figure=figure.to_plotly_json())
