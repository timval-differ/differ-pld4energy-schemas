"""
Search apps of the lab's stock: the PLD targets, the sputter targets and the
substrate types. Targets and substrate types share no base section that NOMAD
searches on, so a filter of one would leave out the other. PLD and sputter
targets share the `Target` base, but they are separate databases and differ in
what is shown (the shape of a PLD target; the diameter in mm for PLD targets,
in inch for sputter targets), so they get an app each.
"""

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
    WidgetPeriodicTable,
    WidgetTerms,
)

from differ_pld4e_schemas.apps.common import (
    CATEGORY,
    ELEMENTS,
    STANDARD,
    layout,
    quantity,
    section,
)

TARGET, SUBSTRATE = 'PLDTarget', 'SubstrateType'
SPUTTER_TARGET = 'SputterTarget'


def _stock_app(  # noqa: PLR0913
    name, *, label, path, description, columns, menu_items
) -> App:
    """An app of one entry type, with the columns and filters all stock has."""

    def q(field):
        return quantity(field, name)

    return App(
        label=label,
        path=path,
        category=CATEGORY,
        description=description,
        search_quantities=SearchQuantities(include=[f'*#{section(name)}']),
        filters_locked={'section_defs.definition_qualified_name': [section(name)]},
        columns=[
            Column(search_quantity=q('name'), title='Name', selected=True),
            Column(search_quantity=q('lab_id'), title='Lab ID', selected=True),
            Column(search_quantity=q('material'), title='Material', selected=True),
            Column(
                search_quantity=q('chemical_formula'), title='Formula', selected=True
            ),
            Column(search_quantity=q('in_stock'), title='In stock', selected=True),
            *columns,
        ],
        menu=Menu(
            items=[
                Menu(
                    title='Material',
                    items=[
                        MenuItemTerms(search_quantity=q('in_stock'), show_input=False),
                        MenuItemPeriodicTable(search_quantity=ELEMENTS),
                        MenuItemTerms(search_quantity=q('material')),
                        MenuItemTerms(search_quantity=q('chemical_formula')),
                    ],
                ),
                Menu(title=label, items=menu_items),
            ]
        ),
        dashboard=Dashboard(
            widgets=[
                WidgetTerms(
                    title='In stock',
                    search_quantity=q('in_stock'),
                    layout=layout(0, 0, 6, 8),
                ),
                WidgetPeriodicTable(
                    title='Elements',
                    search_quantity=ELEMENTS,
                    layout=layout(6, 0, 12, 8),
                ),
                WidgetTerms(
                    title='Materials',
                    search_quantity=q('material'),
                    layout=layout(18, 0, 6, 8),
                ),
            ]
        ),
    )


def _target(field: str) -> str:
    return quantity(field, TARGET)


def _substrate(field: str) -> str:
    return quantity(field, SUBSTRATE)


def _sputter_target(field: str) -> str:
    return quantity(field, SPUTTER_TARGET)


targets = _stock_app(
    TARGET,
    label='PLD targets',
    path='pld-targets',
    description='The PLD targets of the lab, by material and stock.',
    columns=[
        Column(search_quantity=_target('manufacturer'), title='Manufacturer'),
        Column(search_quantity=_target('purity'), title='Purity'),
        Column(
            search_quantity=_target('purchase_date'),
            title='Purchased',
            format=Format(mode=ModeEnum.DATE),
        ),
        Column(
            search_quantity=_target('diameter'),
            title='Diameter',
            unit='mm',
            format=STANDARD,
        ),
    ],
    menu_items=[
        MenuItemTerms(search_quantity=_target('manufacturer')),
        MenuItemTerms(search_quantity=_target('purity')),
        MenuItemTerms(search_quantity=_target('shape'), show_input=False),
        MenuItemHistogram(x=Axis(search_quantity=_target('purchase_date'))),
        MenuItemHistogram(x=Axis(search_quantity=_target('diameter'), unit='mm')),
    ],
)

sputter_targets = _stock_app(
    SPUTTER_TARGET,
    label='Sputter targets',
    path='sputter-targets',
    description='The sputter targets of the lab, by material and stock.',
    columns=[
        Column(search_quantity=_sputter_target('manufacturer'), title='Manufacturer'),
        Column(search_quantity=_sputter_target('purity'), title='Purity'),
        Column(
            search_quantity=_sputter_target('purchase_date'),
            title='Purchased',
            format=Format(mode=ModeEnum.DATE),
        ),
        Column(
            search_quantity=_sputter_target('diameter'),
            title='Diameter',
            unit='inch',
            format=STANDARD,
        ),
    ],
    menu_items=[
        MenuItemTerms(search_quantity=_sputter_target('manufacturer')),
        MenuItemTerms(search_quantity=_sputter_target('purity')),
        MenuItemHistogram(x=Axis(search_quantity=_sputter_target('purchase_date'))),
        MenuItemHistogram(
            x=Axis(search_quantity=_sputter_target('diameter'), unit='inch')
        ),
    ],
)

substrates = _stock_app(
    SUBSTRATE,
    label='Substrate types',
    path='pld-substrates',
    description='The substrate types of the PLD lab, by material and stock.',
    columns=[
        Column(search_quantity=_substrate('supplier'), title='Supplier'),
        Column(search_quantity=_substrate('size'), title='Size'),
    ],
    menu_items=[
        MenuItemTerms(search_quantity=_substrate('supplier')),
        MenuItemTerms(search_quantity=_substrate('size')),
    ],
)
