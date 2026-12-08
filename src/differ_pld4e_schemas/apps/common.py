"""Shared parts of the search apps of the PLD lab."""

from collections.abc import Sequence

from nomad.config.models.ui import (
    Axis,
    Column,
    Format,
    Layout,
    Menu,
    MenuItemPeriodicTable,
    MenuItemTerms,
    ModeEnum,
    WidgetHistogram,
    WidgetPeriodicTable,
    WidgetTerms,
)

SCHEMA = 'differ_pld4e_schemas.schema_packages.schema_package'
CATEGORY = 'PLD lab'
ELEMENTS = 'results.material.elements'
METHODS = 'results.eln.methods'

# Paths in a logbook (PLD and SPS); `[*]` marks a repeating section.
DATETIME = 'datetime'
OPERATOR = 'operator_name'
TARGET_MATERIAL = 'targets[*].material'
SUBSTRATE_MATERIAL = 'samples[*].substrate_material'
FILM_MATERIAL = 'samples[*].layers[*].material'
SAMPLE_ID = 'samples[*].sample_id'
SUMMARY = 'deposition_summary[*].'
PRESSURE = SUMMARY + 'pressure'
GASES = SUMMARY + 'gases'

# Number formats of the results columns.
SCIENTIFIC = Format(decimals=2, mode=ModeEnum.SCIENTIFIC)
STANDARD = Format(decimals=1, mode=ModeEnum.STANDARD)


def section(name: str) -> str:
    """Qualified name of a section of this plugin."""
    return f'{SCHEMA}.{name}'


def quantity(path: str, section_name: str) -> str:
    """
    Search quantity of a section of this plugin, for a filter, menu item or
    widget, e.g. `targets[*].material` gives `data.targets.material#…`: NOMAD
    names quantities in repeating sections without `[*]`.

    A filter on it finds only the entries whose section is, or derives from,
    `section_name`: name a quantity shared by several entry types after their
    common base section (e.g. `PLDLogbook` for the SA-PLD and LA-PLD logbooks).
    """
    return f'data.{path.replace("[*]", "")}#{section(section_name)}'


def column(path: str, section_name: str) -> str:
    """
    The same quantity for a results column or a scatter-plot axis, which read
    the values with JMESPath: `[*]` takes every value of a repeating section.
    """
    return f'data.{path}#{section(section_name)}'


def layout(x: int, y: int, w: int, h: int) -> dict:
    """Widget place on the 24 columns of a large screen; NOMAD scales the rest."""
    return {'lg': Layout(x=x, y=y, w=w, h=h, minW=3, minH=3)}


def histogram(
    title: str, search_quantity: str, x: int, y: int, w: int, **axis
) -> WidgetHistogram:
    """
    A histogram widget, 4 rows high; `axis` sets e.g. its unit or scale.
    Histograms, not scatter plots: the v2 GUI's scatter plot fails the whole
    page when no entry of the search has the values (e.g. logbooks not yet
    reprocessed).
    """
    return WidgetHistogram(
        title=title,
        x=Axis(search_quantity=search_quantity, **axis),
        n_bins=30,
        layout=layout(x, y, w, 4),
    )


def run_columns(
    section_name: str,
    *,
    process: Sequence[Column],
    extra: Sequence[Column] = (),
    system: bool = False,
) -> list[Column]:
    """
    The results columns of a logbook app: who, when and what, the `process`
    columns, the samples, the `extra` columns and the base pressure. `system`
    adds the PVD system, for an app of several systems.
    """

    def run_column(path: str, title: str) -> Column:
        return Column(
            search_quantity=column(path, section_name), title=title, selected=True
        )

    return [
        Column(search_quantity='entry_name', title='Run', selected=True),
        Column(
            search_quantity=column(DATETIME, section_name),
            title='Start',
            format=Format(mode=ModeEnum.DATE),
            selected=True,
        ),
        *([run_column('pvd_system', 'System')] if system else []),
        run_column(OPERATOR, 'Operator'),
        run_column(TARGET_MATERIAL, 'Targets'),
        run_column(SUBSTRATE_MATERIAL, 'Substrates'),
        *process,
        Column(search_quantity=column(SAMPLE_ID, section_name), title='Samples'),
        *extra,
        Column(
            search_quantity=column('base_pressure', section_name),
            title='Base pressure',
            unit='mbar',
            format=SCIENTIFIC,
        ),
        Column(search_quantity=METHODS, title='Methods'),
        Column(search_quantity='upload_create_time', title='Uploaded'),
    ]


def materials_menu(section_name: str) -> Menu:
    """The materials of a logbook's runs: elements, targets, substrates, films."""
    return Menu(
        title='Materials',
        items=[
            MenuItemPeriodicTable(search_quantity=ELEMENTS),
            *[
                MenuItemTerms(search_quantity=quantity(path, section_name))
                for path in (TARGET_MATERIAL, SUBSTRATE_MATERIAL, FILM_MATERIAL)
            ],
        ],
    )


def in_situ_menu() -> Menu:
    """The in-situ techniques of the runs."""
    return Menu(
        title='In-situ',
        items=[MenuItemTerms(search_quantity=METHODS, show_input=False)],
    )


def material_widgets(section_name: str) -> list:
    """The elements and target materials of a logbook's runs, on the top row."""
    return [
        WidgetPeriodicTable(
            title='Elements', search_quantity=ELEMENTS, layout=layout(0, 0, 12, 8)
        ),
        WidgetTerms(
            title='Target materials',
            search_quantity=quantity(TARGET_MATERIAL, section_name),
            layout=layout(12, 0, 6, 8),
        ),
    ]
