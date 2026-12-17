"""
The search apps name search quantities as strings, which NOMAD only checks in
the browser: an unknown one leaves a filter or column empty. These tests check
each against the quantities NOMAD registers for the plugin's sections.
"""

import importlib
import re
import tomllib
from fnmatch import fnmatch
from pathlib import Path

import pytest
from nomad.config.models.plugins import AppEntryPoint
from nomad.config.models.ui import WidgetScatterPlot
from nomad.datamodel import EntryArchive
from nomad.metainfo.elasticsearch_extension import (
    entry_type,
    find_base_classes,
    schema_separator,
)
from nomad.units import ureg
from pydantic import BaseModel

from differ_pld4e_schemas import apps, m_package
from differ_pld4e_schemas.apps.common import section

PYPROJECT = Path(__file__).parents[2] / 'pyproject.toml'
ENTRY_POINTS = [
    apps.pld_runs_app,
    apps.pld_samples_app,
    apps.pld_targets_app,
    apps.sputter_targets_app,
    apps.pld_substrates_app,
    apps.sps_runs_app,
]
APPS = [pytest.param(e.app, id=e.app.path) for e in ENTRY_POINTS]


@pytest.fixture(scope='module')
def registered():
    # NOMAD's own quantities are registered with the search index mapping.
    if not entry_type.mapping:
        entry_type.create_mapping(EntryArchive.m_def)
    entry_type.reload_quantities_dynamic()
    return entry_type.quantities


def _axes(model):
    """(search quantity, unit) of every column, menu item, widget and axis."""
    if isinstance(model, BaseModel):
        name = getattr(model, 'search_quantity', None)
        if isinstance(name, str):
            yield name, getattr(model, 'unit', None)
        for field, info in type(model).model_fields.items():
            if not info.deprecated and field != 'search_quantities':
                yield from _axes(getattr(model, field))
    elif isinstance(model, list | tuple):
        for item in model:
            yield from _axes(item)
    elif isinstance(model, dict):
        for item in model.values():
            yield from _axes(item)


def _key(name):
    """The name NOMAD registers a quantity under: without `[*]`."""
    return re.sub(r'\[\*\]', '', name)


def _read_with_jmespath(app):
    """Columns and scatter-plot axes: NOMAD reads them with JMESPath."""
    scatter = [w for w in app.dashboard.widgets if isinstance(w, WidgetScatterPlot)]
    return {name for name, _ in _axes([app.columns, scatter])}


def _named_exactly(app):
    """Menu items, the other widgets and the locked filters: registered names."""
    widgets = [w for w in app.dashboard.widgets if not isinstance(w, WidgetScatterPlot)]
    names = {name for name, _ in _axes([app.menu, widgets])}
    return names | (
        set(app.filters_locked) - {'section_defs.definition_qualified_name'}
    )


def test_apps_are_registered_in_pyproject():
    with PYPROJECT.open('rb') as file:
        plugins = tomllib.load(file)['project']['entry-points']['nomad.plugin']
    found = []
    for value in plugins.values():
        module, attribute = value.split(':')
        entry_point = getattr(importlib.import_module(module), attribute)
        if isinstance(entry_point, AppEntryPoint):
            found.append(entry_point)
    assert sorted(e.app.path for e in found) == sorted(e.app.path for e in ENTRY_POINTS)


def test_app_paths_are_unique():
    paths = [e.app.path for e in ENTRY_POINTS]
    assert len(set(paths)) == len(paths)


@pytest.mark.parametrize('app', APPS)
def test_search_quantities_are_named_as_nomad_serves_them(app, registered):
    """
    The rule of NOMAD's app API (`_build_app_response`): menu items, widgets
    and locked filters need a registered name, so no `[*]`; columns and
    scatter-plot axes are read with JMESPath and may use `[*]`. Breaking it is
    an HTTP 422 in the browser.
    """
    exact = _named_exactly(app)
    assert exact, 'the app has no filters'
    assert sorted(name for name in exact if name not in registered) == []
    jmespath = _read_with_jmespath(app)
    assert sorted(name for name in jmespath if _key(name) not in registered) == []


@pytest.mark.parametrize('app', APPS)
def test_nomad_serves_the_app(app, registered):
    """
    The same with NOMAD's own check. It needs NOMAD's server (the
    `infrastructure` extra), as in nomad-distro-dev; the plugin's CI installs
    NOMAD without it.
    """
    routers = pytest.importorskip(
        'nomad.app.v1.routers.apps',
        reason="needs NOMAD's server dependencies",
        exc_type=ImportError,
    )
    routers._initialize_search_quantities()
    assert routers._build_app_response(app)['search_quantities']


@pytest.mark.parametrize('app', APPS)
def test_search_quantities_are_loaded_by_the_app(app):
    """A plugin quantity is only offered in the app if it is included."""
    include = app.search_quantities.include
    for name, _ in _axes(app):
        if schema_separator in name:
            assert any(fnmatch(_key(name), pattern) for pattern in include), name


@pytest.mark.parametrize('app', APPS)
def test_filters_find_every_entry_type_of_the_app(app, registered):
    """
    A filter on `data.<path>#<Section>` finds an entry only if `Section` is the
    entry's section or one of its bases (NOMAD indexes the bases of the entry's
    section, `find_base_classes`). So every entry type of the app that has a
    path must be found by a filter on it: one named after a base they share,
    or one per entry type (e.g. the carrier of the SA-PLD and of the LA-PLD,
    which have different options). Otherwise filters, statistics and sorting
    leave some of the entries out.
    """
    classes = {s.qualified_name(): s.section_cls for s in m_package.section_definitions}
    locked = app.filters_locked['section_defs.definition_qualified_name']
    bases = {
        entry: {d.qualified_name() for d in find_base_classes(classes[entry])}
        for entry in locked
    }
    schemas = {}
    for name, _ in _axes(app):
        if schema_separator in name:
            path, schema = _key(name).split(schema_separator)
            schemas.setdefault(path, set()).add(schema)
    for path, used in schemas.items():
        for entry in locked:
            if f'{path}{schema_separator}{entry}' in registered:
                assert used & bases[entry], f'no filter on {path} finds {entry}'


@pytest.mark.parametrize('app', APPS)
def test_display_units_fit_the_quantities(app, registered):
    for name, unit in _axes(app):
        if unit is None:
            continue
        stored = registered[_key(name)].definition.unit
        assert stored is not None, f'{name} has no unit to convert'
        assert ureg.Unit(unit).dimensionality == stored.dimensionality, name


@pytest.mark.parametrize('app', APPS)
def test_display_units_need_no_offset(app, registered):
    # The v2 GUI fails the whole page on a conversion with an offset (e.g.
    # kelvin to celsius): its mathjs units have no value, not a null one.
    for name, unit in _axes(app):
        if unit is None:
            continue
        stored = registered[_key(name)].definition.unit
        zero = ureg.Quantity(0, stored).to(unit).magnitude
        assert zero == 0, f'{name}: {stored} to {unit} has an offset'


def test_sputter_target_diameter_is_shown_in_inch():
    # As in the sputter target entry (`SputterTarget.diameter` displays inch).
    app = apps.sputter_targets_app.app
    units = {name: unit for name, unit in _axes(app) if 'diameter' in name}
    assert units
    assert set(units.values()) == {'inch'}


@pytest.mark.parametrize('app', APPS)
def test_app_shows_only_this_plugins_entries(app):
    locked = app.filters_locked['section_defs.definition_qualified_name']
    assert locked
    assert all(name.startswith(section('')) for name in locked)
