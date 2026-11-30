"""Search app of the samples made or processed in the PLD lab."""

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

SAMPLE = 'Sample'


def _q(path: str) -> str:
    return quantity(path, SAMPLE)


SAMPLE_ID = _q('sample_id')
SYSTEM = _q('system')
DATETIME = _q('datetime')
SUBSTRATE = _q('substrate_material')
FILM_MATERIAL = _q('layers[*].material')
FILM_THICKNESS = _q('layers[*].thickness')
# The columns show the values of every film.
FILM_MATERIALS = column('layers[*].material', SAMPLE)
FILM_THICKNESSES = column('layers[*].thickness', SAMPLE)

samples = App(
    label='PLD samples',
    path='pld-samples',
    category=CATEGORY,
    description='Samples of the PLD lab by substrate, films and system.',
    readme="""
    The samples made or processed in the SA-PLD and LA-PLD. Filter on the
    substrate, on the material and thickness of the films, and on the system
    and date of the run that made the sample.
    """,
    search_quantities=SearchQuantities(include=[f'*#{section(SAMPLE)}']),
    filters_locked={'section_defs.definition_qualified_name': [section(SAMPLE)]},
    columns=[
        Column(search_quantity=SAMPLE_ID, title='Sample ID', selected=True),
        Column(
            search_quantity=DATETIME,
            title='Made',
            format=Format(mode=ModeEnum.DATE),
            selected=True,
        ),
        Column(search_quantity=SYSTEM, title='System', selected=True),
        Column(search_quantity=SUBSTRATE, title='Substrate', selected=True),
        Column(search_quantity=FILM_MATERIALS, title='Films', selected=True),
        Column(
            search_quantity=FILM_THICKNESSES,
            title='Film thickness',
            unit='nm',
            format=Format(decimals=1, mode=ModeEnum.STANDARD),
            selected=True,
        ),
        Column(search_quantity=_q('substrate_size'), title='Substrate size'),
        Column(search_quantity=_q('origin'), title='Origin'),
        Column(search_quantity=_q('made_in'), title='Made in'),
        Column(search_quantity='upload_create_time', title='Uploaded'),
    ],
    menu=Menu(
        items=[
            Menu(
                title='Sample',
                items=[
                    MenuItemTerms(search_quantity=SAMPLE_ID),
                    MenuItemTerms(search_quantity=SYSTEM, show_input=False),
                    MenuItemTerms(search_quantity=_q('made_in')),
                    MenuItemTerms(search_quantity=_q('origin'), show_input=False),
                    MenuItemHistogram(x=Axis(search_quantity=DATETIME)),
                ],
            ),
            Menu(
                title='Substrate and films',
                items=[
                    MenuItemPeriodicTable(search_quantity=ELEMENTS),
                    MenuItemTerms(search_quantity=SUBSTRATE),
                    MenuItemTerms(search_quantity=_q('substrate_size')),
                    MenuItemTerms(search_quantity=FILM_MATERIAL),
                    MenuItemHistogram(
                        x=Axis(search_quantity=FILM_THICKNESS, unit='nm')
                    ),
                ],
            ),
        ]
    ),
    dashboard=Dashboard(
        widgets=[
            WidgetPeriodicTable(
                title='Elements', search_quantity=ELEMENTS, layout=layout(0, 0, 12, 8)
            ),
            WidgetTerms(
                title='Substrates',
                search_quantity=SUBSTRATE,
                layout=layout(12, 0, 6, 8),
            ),
            WidgetTerms(
                title='Films', search_quantity=FILM_MATERIAL, layout=layout(18, 0, 6, 8)
            ),
            WidgetHistogram(
                title='Samples over time',
                x=Axis(search_quantity=DATETIME),
                n_bins=30,
                layout=layout(0, 8, 24, 4),
            ),
        ]
    ),
)
