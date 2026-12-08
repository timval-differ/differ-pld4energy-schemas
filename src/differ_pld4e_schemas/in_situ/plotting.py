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
