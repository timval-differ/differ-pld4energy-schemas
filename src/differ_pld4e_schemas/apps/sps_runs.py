"""Search app of the SPS sputter runs (logbooks)."""

from nomad.config.models.ui import (
    App,
    Axis,
    Column,
    Dashboard,
    Format,
    Menu,
    MenuItemHistogram,
    MenuItemPeriodicTable,
    MenuItemTerms,
    ModeEnum,
    SearchQuantities,
    WidgetHistogram,
    WidgetPeriodicTable,
    WidgetTerms,
)

from differ_pld4e_schemas.apps.common import (
    CATEGORY,
    ELEMENTS,
    column,
    layout,
    quantity,
    section,
)

SPS = 'SPSLogbook'

# Paths in the logbook; `[*]` marks a repeating section.
DATETIME = 'datetime'
OPERATOR = 'operator_name'
TARGET_MATERIAL = 'targets[*].material'
SUBSTRATE_MATERIAL = 'samples[*].substrate_material'
FILM_MATERIAL = 'samples[*].layers[*].material'
SAMPLE_ID = 'samples[*].sample_id'
SUMMARY = 'deposition_summary[*].'
PLASMA_TYPE = SUMMARY + 'plasma_type'
POWER = SUMMARY + 'power'
PRESSURE = SUMMARY + 'pressure'
GASES = SUMMARY + 'gases'
SPUTTER_TIME = SUMMARY + 'sputter_time'
THICKNESS = SUMMARY + 'film_thickness'
METHODS = 'results.eln.methods'


def _q(path: str) -> str:
    """For a filter, menu item or widget."""
    return quantity(path, SPS)


def _c(path: str) -> str:
    """For a results column."""
    return column(path, SPS)


SCIENTIFIC = Format(decimals=2, mode=ModeEnum.SCIENTIFIC)
STANDARD = Format(decimals=1, mode=ModeEnum.STANDARD)

sps_runs = App(
    label='SPS runs',
    path='sps-runs',
    category=CATEGORY,
    description='SPS sputter runs by material, substrate and process window.',
    readme="""
    The logbooks of the SPS sputter system. Filter on the targets, substrates
    and films of a run, on the parameters of its sputtering steps (plasma type
    and power, pressure, gases, sputter time, film thickness) and on its in-situ
    techniques. The sputtering parameters are filled when a logbook is saved:
    logbooks saved before plugin version 0.12.0 need reprocessing. A run
    matches a range filter when any of its sputtering steps does.
    """,
    search_quantities=SearchQuantities(include=[f'*#{section(SPS)}']),
    filters_locked={'section_defs.definition_qualified_name': [section(SPS)]},
    columns=[
        Column(search_quantity='entry_name', title='Run', selected=True),
        Column(
            search_quantity=_c(DATETIME),
            title='Start',
            format=Format(mode=ModeEnum.DATE),
            selected=True,
        ),
        Column(search_quantity=_c(OPERATOR), title='Operator', selected=True),
        Column(search_quantity=_c(TARGET_MATERIAL), title='Targets', selected=True),
        Column(
            search_quantity=_c(SUBSTRATE_MATERIAL), title='Substrates', selected=True
        ),
        Column(search_quantity=_c(PLASMA_TYPE), title='Plasma', selected=True),
        Column(
            search_quantity=_c(POWER),
            title='Power',
            unit='W',
            format=STANDARD,
            selected=True,
        ),
        Column(
            search_quantity=_c(PRESSURE),
            title='Pressure',
            unit='mbar',
            format=SCIENTIFIC,
            selected=True,
        ),
        Column(search_quantity=_c(GASES), title='Gases', selected=True),
        Column(
            search_quantity=_c(SPUTTER_TIME),
            title='Sputter time',
            unit='minute',
            format=STANDARD,
            selected=True,
        ),
        Column(
            search_quantity=_c(THICKNESS),
            title='Thickness',
            unit='nm',
            format=STANDARD,
            selected=True,
        ),
        Column(search_quantity=_c(SAMPLE_ID), title='Samples'),
        Column(search_quantity=_c('substrate_carrier'), title='Carrier'),
        Column(search_quantity=_c('mask_type'), title='Mask'),
        Column(
            search_quantity=_c('base_pressure'),
            title='Base pressure',
            unit='mbar',
            format=SCIENTIFIC,
        ),
        Column(search_quantity=METHODS, title='Methods'),
        Column(search_quantity='upload_create_time', title='Uploaded'),
    ],
    menu=Menu(
        items=[
            Menu(
                title='Run',
                items=[
                    MenuItemHistogram(x=Axis(search_quantity=_q(DATETIME))),
                    MenuItemTerms(search_quantity=_q(OPERATOR)),
                    MenuItemTerms(
                        search_quantity=_q('substrate_carrier'), show_input=False
                    ),
                    MenuItemTerms(search_quantity=_q('mask_used'), show_input=False),
                    MenuItemTerms(search_quantity=_q(SAMPLE_ID)),
                ],
            ),
            Menu(
                title='Materials',
                items=[
                    MenuItemPeriodicTable(search_quantity=ELEMENTS),
                    MenuItemTerms(search_quantity=_q(TARGET_MATERIAL)),
                    MenuItemTerms(search_quantity=_q(SUBSTRATE_MATERIAL)),
                    MenuItemTerms(search_quantity=_q(FILM_MATERIAL)),
                ],
            ),
            Menu(
                title='Sputtering',
                items=[
                    MenuItemTerms(search_quantity=_q(PLASMA_TYPE), show_input=False),
                    MenuItemHistogram(x=Axis(search_quantity=_q(POWER), unit='W')),
                    MenuItemHistogram(
                        x=Axis(search_quantity=_q(PRESSURE), unit='mbar', scale='log')
                    ),
                    MenuItemTerms(search_quantity=_q(GASES), show_input=False),
                    MenuItemTerms(
                        search_quantity=_q(SUMMARY + 'atmosphere'), show_input=False
                    ),
                    MenuItemHistogram(
                        x=Axis(search_quantity=_q(SPUTTER_TIME), unit='minute')
                    ),
                    MenuItemHistogram(x=Axis(search_quantity=_q(THICKNESS), unit='nm')),
                    MenuItemTerms(search_quantity=_q(SUMMARY + 'target_material')),
                ],
            ),
            Menu(
                title='In-situ',
                items=[MenuItemTerms(search_quantity=METHODS, show_input=False)],
            ),
        ]
    ),
    dashboard=Dashboard(
        widgets=[
            WidgetPeriodicTable(
                title='Elements', search_quantity=ELEMENTS, layout=layout(0, 0, 12, 8)
            ),
            WidgetTerms(
                title='Target materials',
                search_quantity=_q(TARGET_MATERIAL),
                layout=layout(12, 0, 6, 8),
            ),
            WidgetTerms(
                title='Plasma types',
                search_quantity=_q(PLASMA_TYPE),
                layout=layout(18, 0, 6, 8),
            ),
            # Histograms, not a scatter plot: the v2 GUI's scatter plot fails
            # the whole page when no run of the search has the values.
            WidgetHistogram(
                title='Power',
                x=Axis(search_quantity=_q(POWER), unit='W'),
                n_bins=30,
                layout=layout(0, 8, 12, 4),
            ),
            WidgetHistogram(
                title='Pressure',
                x=Axis(search_quantity=_q(PRESSURE), unit='mbar', scale='log'),
                n_bins=30,
                layout=layout(12, 8, 12, 4),
            ),
            WidgetHistogram(
                title='Runs over time',
                x=Axis(search_quantity=_q(DATETIME)),
                n_bins=30,
                layout=layout(0, 12, 24, 4),
            ),
        ]
    ),
)
