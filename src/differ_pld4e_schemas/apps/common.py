"""Shared parts of the search apps of the PLD lab."""

from nomad.config.models.ui import Layout

SCHEMA = 'differ_pld4e_schemas.schema_packages.schema_package'
CATEGORY = 'PLD lab'
ELEMENTS = 'results.material.elements'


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
