"""Search app of the SA-PLD and LA-PLD runs (logbooks)."""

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

SA, LA = 'SAPLDLogbook', 'LAPLDLogbook'
# The base of both logbooks: its quantities match SA-PLD and LA-PLD runs.
BOTH = 'PLDLogbook'

# Paths in the logbook (see `apps.common` for those of every logbook).
SYSTEM = 'pvd_system'
TEMPERATURE = SUMMARY + 'substrate_temperature'
FLUENCE = SUMMARY + 'laser_fluence'
FREQUENCY = SUMMARY + 'laser_frequency'
PULSES = SUMMARY + 'number_of_laser_pulses'

_q = partial(quantity, section_name=BOTH)  # for a filter, menu item or widget
_c = partial(column, section_name=BOTH)  # for a results column

pld_runs = App(
    label='PLD runs',
    path='pld-runs',
    category=CATEGORY,
    description='SA-PLD and LA-PLD runs by material, substrate and process window.',
    readme="""
    The logbooks of the SA-PLD and LA-PLD. Filter on the targets, substrates
    and films of a run, on the parameters of its deposition steps (substrate
    temperature, pressure, laser fluence and frequency, pulses, gases) and on
    its in-situ techniques. The deposition parameters are filled when a logbook
    is saved: logbooks saved before plugin version 0.9.0 need reprocessing.
    A run matches a range filter when any of its deposition steps does.
    """,
    search_quantities=SearchQuantities(
        include=[f'*#{section(name)}' for name in (BOTH, SA, LA)],
    ),
    filters_locked={
        'section_defs.definition_qualified_name': [section(SA), section(LA)]
    },
    columns=run_columns(
        BOTH,
        process=[
            # In kelvin, the stored unit: the v2 GUI fails the whole page on a
            # conversion with an offset, such as kelvin to celsius.
            Column(
                search_quantity=_c(TEMPERATURE),
                title='Substrate T',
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
            Column(
                search_quantity=_c(FLUENCE),
                title='Fluence',
                unit='J/cm^2',
                format=STANDARD,
            ),
            Column(
                search_quantity=_c(FREQUENCY),
                title='Frequency',
                unit='Hz',
                format=STANDARD,
            ),
            Column(search_quantity=_c(PULSES), title='Pulses'),
            Column(search_quantity=_c(GASES), title='Gases'),
        ],
        system=True,
    ),
    menu=Menu(
        items=[
            Menu(
                title='Run',
                items=[
                    MenuItemTerms(search_quantity=_q(SYSTEM), show_input=False),
                    MenuItemHistogram(x=Axis(search_quantity=_q(DATETIME))),
                    MenuItemTerms(search_quantity=_q(OPERATOR)),
                    # Two carriers: SA-PLD and LA-PLD have different options.
                    MenuItemTerms(
                        title='SA-PLD carrier',
                        search_quantity=quantity('substrate_carrier', SA),
                    ),
                    MenuItemTerms(
                        title='LA-PLD carrier',
                        search_quantity=quantity('substrate_carrier', LA),
                    ),
                    MenuItemTerms(
                        search_quantity=quantity('particle_reduction_plate', LA),
                        show_input=False,
                    ),
                    MenuItemTerms(search_quantity=_q(SAMPLE_ID)),
                ],
            ),
            materials_menu(BOTH),
            Menu(
                title='Deposition',
                items=[
                    MenuItemHistogram(x=Axis(search_quantity=_q(TEMPERATURE))),
                    MenuItemHistogram(
                        x=Axis(search_quantity=_q(PRESSURE), unit='mbar', scale='log')
                    ),
                    MenuItemHistogram(
                        x=Axis(search_quantity=_q(FLUENCE), unit='J/cm^2')
                    ),
                    MenuItemHistogram(x=Axis(search_quantity=_q(FREQUENCY), unit='Hz')),
                    MenuItemHistogram(x=Axis(search_quantity=_q(PULSES))),
                    MenuItemTerms(search_quantity=_q(GASES), show_input=False),
                    MenuItemTerms(
                        search_quantity=_q(SUMMARY + 'atmosphere'), show_input=False
                    ),
                    MenuItemTerms(search_quantity=_q(SUMMARY + 'target_material')),
                ],
            ),
            in_situ_menu(),
        ]
    ),
    dashboard=Dashboard(
        widgets=[
            *material_widgets(BOTH),
            WidgetTerms(
                title='Operators',
                search_quantity=_q(OPERATOR),
                layout=layout(18, 0, 6, 8),
            ),
            histogram('Substrate temperature', _q(TEMPERATURE), 0, 8, 12),
            histogram('Pressure', _q(PRESSURE), 0, 12, 12, unit='mbar', scale='log'),
            histogram('Laser fluence', _q(FLUENCE), 12, 8, 12, unit='J/cm^2'),
            histogram('Runs over time', _q(DATETIME), 12, 12, 12),
        ]
    ),
)
