"""Search app of the SPS sputter runs (logbooks)."""

from functools import partial

from nomad.config.models.ui import (
    App,
    Axis,
    Column,
    Dashboard,
    Menu,
    MenuItemHistogram,
    MenuItemTerms,
    SearchQuantities,
    WidgetTerms,
)

from differ_pld4e_schemas.apps.common import (
    CATEGORY,
    DATETIME,
    GASES,
    OPERATOR,
    PRESSURE,
    SAMPLE_ID,
    SCIENTIFIC,
    STANDARD,
    SUMMARY,
    column,
    histogram,
    in_situ_menu,
    layout,
    material_widgets,
    materials_menu,
    quantity,
    run_columns,
    section,
)

SPS = 'SPSLogbook'

# Paths in the logbook (see `apps.common` for those of every logbook).
PLASMA_TYPE = SUMMARY + 'plasma_type'
POWER = SUMMARY + 'power'
SPUTTER_TIME = SUMMARY + 'sputter_time'
THICKNESS = SUMMARY + 'film_thickness'

_q = partial(quantity, section_name=SPS)  # for a filter, menu item or widget
_c = partial(column, section_name=SPS)  # for a results column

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
    columns=run_columns(
        SPS,
        process=[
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
        ],
        extra=[
            Column(search_quantity=_c('substrate_carrier'), title='Carrier'),
            Column(search_quantity=_c('mask_type'), title='Mask'),
        ],
    ),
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
            materials_menu(SPS),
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
            in_situ_menu(),
        ]
    ),
    dashboard=Dashboard(
        widgets=[
            *material_widgets(SPS),
            WidgetTerms(
                title='Plasma types',
                search_quantity=_q(PLASMA_TYPE),
                layout=layout(18, 0, 6, 8),
            ),
            histogram('Power', _q(POWER), 0, 8, 12, unit='W'),
            histogram('Pressure', _q(PRESSURE), 12, 8, 12, unit='mbar', scale='log'),
            histogram('Runs over time', _q(DATETIME), 0, 12, 24),
        ]
    ),
)
