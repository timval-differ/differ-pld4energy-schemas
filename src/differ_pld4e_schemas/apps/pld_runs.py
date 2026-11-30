"""Search app of the SA-PLD and LA-PLD runs (logbooks)."""

from nomad.config.models.ui import (
    App,
    Axis,
    AxisLimitedScale,
    Column,
    Dashboard,
    Format,
    Markers,
    Menu,
    MenuItemHistogram,
    MenuItemPeriodicTable,
    MenuItemTerms,
    ModeEnum,
    SearchQuantities,
    WidgetHistogram,
    WidgetPeriodicTable,
    WidgetScatterPlot,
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

SA, LA = 'SAPLDLogbook', 'LAPLDLogbook'
# The base of both logbooks: its quantities match SA-PLD and LA-PLD runs.
BOTH = 'PLDLogbook'

# Paths in the logbook; `[*]` marks a repeating section.
SYSTEM = 'pvd_system'
DATETIME = 'datetime'
OPERATOR = 'operator_name'
TARGET_MATERIAL = 'targets[*].material'
SUBSTRATE_MATERIAL = 'samples[*].substrate_material'
FILM_MATERIAL = 'samples[*].layers[*].material'
SAMPLE_ID = 'samples[*].sample_id'
SUMMARY = 'deposition_summary[*].'
TEMPERATURE = SUMMARY + 'substrate_temperature'
PRESSURE = SUMMARY + 'pressure'
FLUENCE = SUMMARY + 'laser_fluence'
FREQUENCY = SUMMARY + 'laser_frequency'
PULSES = SUMMARY + 'number_of_laser_pulses'
GASES = SUMMARY + 'gases'
METHODS = 'results.eln.methods'


def _q(path: str) -> str:
    """For a filter, menu item or widget."""
    return quantity(path, BOTH)


def _c(path: str) -> str:
    """For a results column or a scatter-plot axis."""
    return column(path, BOTH)


SCIENTIFIC = Format(decimals=2, mode=ModeEnum.SCIENTIFIC)
STANDARD = Format(decimals=1, mode=ModeEnum.STANDARD)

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
    columns=[
        Column(search_quantity='entry_name', title='Run', selected=True),
        Column(
            search_quantity=_c(DATETIME),
            title='Start',
            format=Format(mode=ModeEnum.DATE),
            selected=True,
        ),
        Column(search_quantity=_c(SYSTEM), title='System', selected=True),
        Column(search_quantity=_c(OPERATOR), title='Operator', selected=True),
        Column(search_quantity=_c(TARGET_MATERIAL), title='Targets', selected=True),
        Column(
            search_quantity=_c(SUBSTRATE_MATERIAL), title='Substrates', selected=True
        ),
        Column(
            search_quantity=_c(TEMPERATURE),
            title='Substrate T',
            unit='celsius',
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
        Column(search_quantity=_c(SAMPLE_ID), title='Samples'),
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
                title='Deposition',
                items=[
                    MenuItemHistogram(
                        x=Axis(search_quantity=_q(TEMPERATURE), unit='celsius')
                    ),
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
                title='Operators',
                search_quantity=_q(OPERATOR),
                layout=layout(18, 0, 6, 8),
            ),
            # One point per deposition step: the axes read every value.
            WidgetScatterPlot(
                title='Process window',
                x=AxisLimitedScale(
                    search_quantity=_c(PRESSURE),
                    unit='mbar',
                    scale='log',
                    title='Pressure',
                ),
                y=AxisLimitedScale(
                    search_quantity=_c(TEMPERATURE),
                    unit='celsius',
                    title='Substrate temperature',
                ),
                markers=Markers(color=Axis(search_quantity=_c(SYSTEM))),
                layout=layout(0, 8, 12, 8),
            ),
            WidgetHistogram(
                title='Laser fluence',
                x=Axis(search_quantity=_q(FLUENCE), unit='J/cm^2'),
                n_bins=30,
                layout=layout(12, 8, 12, 4),
            ),
            WidgetHistogram(
                title='Runs over time',
                x=Axis(search_quantity=_q(DATETIME)),
                n_bins=30,
                layout=layout(12, 12, 12, 4),
            ),
        ]
    ),
)
