"""
Mapping form values to archive quantities and back.

Values are entered in lab units (mbar, mJ, °C, ...) and stored in the units of
the schema quantities (SI), using the `unit` of each form field.
"""

from __future__ import annotations

import copy
import math
import re
from datetime import date, datetime, time
from typing import Any

from nomad.units import ureg
from pint.errors import PintError

from differ_pld4e_schemas.time_zone import lab_instant, lab_wall_time

from .values import (
    format_timestamp,
    is_empty,
    parse_timestamp,
    to_number,
    visible_fields,
)

# Kinds whose value the converter of each dashboard handles itself.
SKIPPED_KINDS = (
    'computed',
    'reference',
    'sample_choice',
    'sample_mask',
    'step_choice',
)


def file_name_for(text: str) -> str:
    return re.sub(r'[^\w.-]', '_', text) + '.archive.json'


def mainfile_reference(file_name: str) -> str:
    return f'../upload/archive/mainfile/{file_name}#data'


def is_mainfile_reference(reference) -> bool:
    """Whether a reference points to a file in the same upload by its name."""
    return isinstance(reference, str) and reference.startswith(
        '../upload/archive/mainfile/'
    )


def normalize_reference(reference):
    """Write references to entry data in one form, so they can be compared."""
    if not isinstance(reference, str):
        return reference
    return re.sub(r'#data$', '#/data', reference)


def sub_section_class(section_cls, path: str):
    m_def = section_cls.m_def
    for sub_section in path.split('.'):
        m_def = m_def.all_sub_sections[sub_section].sub_section
    return m_def.section_cls


def quantity_of(section_cls, path: str):
    *sub_sections, name = path.split('.')
    m_def = section_cls.m_def
    if sub_sections:
        m_def = sub_section_class(section_cls, '.'.join(sub_sections)).m_def
    return m_def.all_quantities[name]


def set_path(target: dict, path: str, value) -> None:
    *parents, name = path.split('.')
    for parent in parents:
        target = target.setdefault(parent, {})
    target[name] = value


def get_path(source: dict, path: str) -> Any:
    value: Any = source
    for part in path.split('.'):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


class SpecError(RuntimeError):
    """
    The form definition does not fit the schema, e.g. a field's unit cannot be
    converted to its quantity's unit. A bug in the plugin, not a bad request:
    the value would be stored wrongly scaled.
    """


def _convert(number, source, target, field):
    """`number` in unit `source` converted to `target`; both or neither set."""
    if bool(source) != (target is not None):
        raise SpecError(
            f'{field.get("key")}: field unit {source!r}, schema unit {target}'
        )
    if not source:
        return number
    try:
        return ureg.Quantity(number, source).to(target).magnitude
    # PintError covers e.g. DimensionalityError and UndefinedUnitError; a number
    # pint cannot take raises TypeError or ValueError.
    except (PintError, TypeError, ValueError) as error:
        raise SpecError(f'{field.get("key")}: {source} -> {target}: {error}') from error


# Values NOMAD derives when it processes an entry, and writes into the raw file
# when an entry is saved in its editor: not kept from an earlier version.
DERIVED_KEYS = frozenset({'figures', 'deposition_summary'})


def merge_onto(existing: dict | None, generated: dict, owned) -> dict:
    """
    `generated` (what the form makes) on top of `existing` (the file as it is
    in the upload): the keys in `owned` come from the form only, so a value
    cleared in the form is removed; every other key of `existing` is kept,
    e.g. a description or tags added in NOMAD's entry editor.
    """
    if not isinstance(existing, dict):
        return generated
    merged = {
        key: copy.deepcopy(value)
        for key, value in existing.items()
        if key not in owned and key not in DERIVED_KEYS
    }
    merged.update(generated)
    return merged


def to_archive_value(value, field: dict, quantity):
    kind = field['kind']
    if kind == 'bool':
        return bool(value)
    if kind in ('number', 'integer'):
        number = to_number(value) * field.get('scale', 1)
        number = _convert(number, field.get('unit'), quantity.unit, field)
        if not math.isfinite(number):
            # JSON has no infinity, so the archive could not be written.
            raise ValueError(f'{field.get("key", "A number")} is too large.')
        return int(round(number)) if kind == 'integer' else number
    if kind == 'target_choice':
        return value
    if kind == 'timestamp':
        # Validated before: entered on the lab's clock, stored as an instant.
        moment = parse_timestamp(value)
        return lab_instant(moment.date(), moment.time()).isoformat()
    if kind == 'files':
        # A string would otherwise become a list of its characters.
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('Files must be a list of file names.')
        return list(value)
    return str(value)


def _timestamp_form_value(value):
    """
    A stored date and time as KSA 400 shows it, on the lab's clock. A date
    without a time (e.g. from a hand-written YAML file) is midnight on the lab's
    clock; a text that is not a date is kept, for validation to report.
    """
    if isinstance(value, date) and not isinstance(value, datetime):
        return format_timestamp(datetime.combine(value, time()))
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if not isinstance(value, datetime):
        return value
    return format_timestamp(lab_wall_time(value).replace(tzinfo=None))


def to_form_value(value, field: dict, quantity):
    kind = field['kind']
    if kind in ('number', 'integer') and value is not None:
        unit = None if quantity.unit is None else str(quantity.unit)
        value = _convert(value, unit, field.get('unit'), field)
        value /= field.get('scale', 1)
        value = int(round(value)) if kind == 'integer' else float(f'{value:.12g}')
    if kind == 'target_choice':
        return normalize_reference(value)
    if kind == 'timestamp' and value is not None:
        return _timestamp_form_value(value)
    return value


def _row_values(row: dict, columns: list, row_cls) -> dict:
    values = {}
    for column in columns:
        value = row.get(column['key'])
        if is_empty(value):
            continue
        quantity = quantity_of(row_cls, column['archive'])
        values[column['archive']] = to_archive_value(value, column, quantity)
    return values


def fill(target: dict, section_cls, fields, local, root) -> None:
    """Write the visible, filled-in fields of `local` into the archive `target`."""
    for field in visible_fields(fields, local, root):
        if field['archive'] is None or field['kind'] in SKIPPED_KINDS:
            continue
        if 'gas' in field:
            continue
        value = local.get(field['key'])
        if field['kind'] == 'rows':
            row_cls = sub_section_class(section_cls, field['archive'])
            rows = [_row_values(row, field['columns'], row_cls) for row in value or []]
            rows = [row for row in rows if row]
            if rows:
                set_path(target, field['archive'], rows)
            continue
        if is_empty(value) and field['kind'] != 'bool':
            continue
        quantity = quantity_of(section_cls, field['archive'])
        set_path(target, field['archive'], to_archive_value(value, field, quantity))


def read(source: dict, section_cls, fields) -> dict:
    """Form values of `fields` from the archive section `source`."""
    form = {}
    for field in fields:
        if field['archive'] is None or field['kind'] in SKIPPED_KINDS:
            continue
        if 'gas' in field:
            continue
        value = get_path(source, field['archive'])
        if value is None:
            continue
        if field['kind'] == 'rows':
            row_cls = sub_section_class(section_cls, field['archive'])
            form[field['key']] = [
                {
                    column['key']: to_form_value(
                        row[column['archive']],
                        column,
                        quantity_of(row_cls, column['archive']),
                    )
                    for column in field['columns']
                    if row.get(column['archive']) is not None
                }
                for row in value
            ]
            continue
        quantity = quantity_of(section_cls, field['archive'])
        form[field['key']] = to_form_value(value, field, quantity)
    return form
