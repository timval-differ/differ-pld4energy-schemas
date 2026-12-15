"""
The in-situ measurements of a logbook, shared by the PLD and sputter
logbooks: the SPS shares its chamber, and so its in-situ diagnostics, with the
PLDs. Their form section (`in_situ_section`) and the conversion of the
measurements between the form and the archive (`in_situ_to_archive`, `in_situ_to_form`), which
`LogbookConverter` uses for every dashboard whose form has these sections.

An in-situ measurement refers to its process steps by their position in the
logbook, e.g. `#/data/steps/2`; in the form it names them by their uid.
"""

from __future__ import annotations

import re
from typing import Any

from differ_pld4e_schemas.in_situ import (
    MIC_COLUMNS,
    MIC_DECIMATION_METHODS,
    MIC_DERIVATION_METHODS,
    MIC_FILTER_METHODS,
    MIC_FILTERS,
    MIC_WAFER_MATERIALS,
    RHEED_COMPRESSIONS,
    RHEED_GUN_LIMITS,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
    InSituTechniques,
)
from differ_pld4e_schemas.in_situ.plotting import AXES, axis_title, axis_unit

from .archive import fill, get_path, normalize_reference, quantity_of, to_form_value
from .fields import field, number
from .values import TIMESTAMP_EXAMPLE

IN_SITU_TECHNIQUES = {
    'rheed': (
        'RHEED (KSA 400)',
        [
            ('pattern_native_files', 'Pattern captures, native (.img)', '.img'),
            ('pattern_export_files', 'Pattern captures, exported (.png)', '.png'),
            ('roi_intensity_native_files', 'ROI intensity maps, native (.kdt)', '.kdt'),
            (
                'roi_intensity_export_files',
                'ROI intensity maps, exported (.txt)',
                '.txt',
            ),
        ],
    ),
    'mic': (
        'MIC (EZ-Curve)',
        [
            ('native_files', 'Native files (.ezc)', '.ezc'),
            ('export_files', 'Exported files (.csv)', '.csv'),
        ],
    ),
    'se': (
        'SE (CompleteEASE)',
        [
            ('native_files', 'Native files (.SE, .iSE)', '.SE,.iSE'),
            ('export_files', 'Exported data (.dat)', '.dat'),
        ],
    ),
    'la_eds': ('LA-EDS (RSX1000)', [('sp0_files', 'Spectra (.sp0)', '.sp0')]),
    'oes': ('OES', [('files', 'Data files', '')]),
    'shg': ('SHG', [('files', 'Data files', '')]),
}


def x_axis(axis: str) -> dict:
    """The x axis of a chart (see `AXES`)."""
    return {'x_title': axis_title(axis), 'x_unit': axis_unit(axis)}


def _mic_plot(axis: str) -> dict:
    """The sagittal and tangential columns of a MIC quantity, e.g. curvature."""
    column_of = {key: name for name, key in MIC_COLUMNS.items()}
    sides = ('Sagittal', 'Tangential')
    return {
        'title': AXES[axis][0],
        'y_title': axis_title(axis),
        'columns': [column_of[f'{side.lower()}_{axis}'] for side in sides],
        'names': list(sides),
    }


# Exported data files the page plots when they are added, and puts in the PDF
# report. A text export (`format` 'columns') has its columns separated by
# `delimiter` (None: white space), the first being the x axis; an Iridium .sp0
# spectrum (`format` 'sp0') is read as energy and counts, as in in_situ.LAEDS;
# a CompleteEASE export (`format` 'woollam') as the wavelength and a Psi and a
# Delta column per angle of incidence, as in in_situ.SE.
# `x_title` and `x_unit` describe the x axis. A plot shows the `columns` named
# in the file's header, or all others if None, or those whose name starts with
# `prefix` (named after the rest of their name, e.g. the angle).
FILE_CHARTS = {
    'rheed_roi_intensity_export_files': {
        'format': 'columns',
        **x_axis('time'),
        'delimiter': None,
        'plots': [
            {
                'title': 'ROI intensity',
                'y_title': axis_title('roi_intensity'),
                'columns': None,
                'name': 'ROI {n}',
            }
        ],
    },
    'mic_export_files': {
        'format': 'columns',
        **x_axis('time'),
        'delimiter': ';',
        'plots': [_mic_plot('stress_thickness'), _mic_plot('curvature')],
    },
    'se_export_files': {
        'format': 'woollam',
        **x_axis('wavelength'),
        'plots': [
            # One series per angle of incidence: columns 'Psi 65°', ...
            {
                'title': f'SE {name}',
                'y_title': axis_title(axis),
                'prefix': name,
                'name': name,
            }
            for axis, name in (('psi', AXES['psi'][0]), ('delta', AXES['delta'][0]))
        ],
    },
    'la_eds_sp0_files': {
        'format': 'sp0',
        **x_axis('energy'),
        'plots': [
            {
                'title': 'LA-EDS spectrum',
                'y_title': axis_title('counts'),
                'columns': None,
                'name': 'Counts',
            }
        ],
    },
}


def _dashboard_unit(quantity) -> dict:
    """
    The unit a setting is entered in: its display unit in NOMAD, else its
    unit. A unit written with µ is entered as 'u' and labelled with µ.
    """
    display = quantity.m_annotations.get('display')
    unit = getattr(display, 'unit', None) or f'{quantity.unit:~}'
    if 'µ' in unit:
        return {'unit': unit.replace('µ', 'u'), 'unit_label': unit}
    return {'unit': unit}


def _setting_field(technique: str, section: str, name: str, label: str, **keys):
    """
    The field of the setting `name` of a technique's `section`: its kind and
    unit come from the schema quantity, `keys` add what only the dashboard has
    (e.g. min and max, a placeholder). A dropdown's `options` are given in
    `keys`, in the order shown (the schema keeps them sorted), and must be the
    choices of the schema.
    """
    sub_section = _technique_class(technique).m_def.all_sub_sections[section]
    quantity = sub_section.sub_section.all_quantities[name]
    kwargs: dict[str, Any] = {'archive': f'{technique}.{section}.{name}', **keys}
    kind = _setting_kind(quantity.type.standard_type())
    if (kind == 'select') != ('options' in kwargs):
        raise ValueError(f'{name}: only a dropdown has options, and it needs them')
    if kind == 'select':
        choices = quantity.type.serialize_self()['type_data']
        if sorted(kwargs['options']) != sorted(choices):
            raise ValueError(f'{name}: the options are not those of the schema')
    if quantity.unit is not None and kind != 'number':
        raise ValueError(f'{name}: only a number setting can have a unit')
    if kind == 'number':
        kwargs.update(
            _dashboard_unit(quantity) if quantity.unit is not None else {'unit': None}
        )
    return field(f'{technique}_{name}', label, kind, **kwargs)


def _setting_kind(type_: str) -> str:
    """The field kind of a setting of the schema type `type_` (standard_type())."""
    if type_ == 'enum':
        return 'select'
    if type_ == 'datetime':
        return 'timestamp'
    if type_.startswith('int'):
        return 'integer'
    if type_.startswith('float'):
        return 'number'
    if type_ == 'str':
        return 'text'
    raise ValueError(f'No setting field for the type {type_}')


def _options(choices) -> dict:
    return {'options': list(choices)}


def _gun_limits(name: str) -> dict:
    return {'min': 0, 'max': RHEED_GUN_LIMITS[name][0]}


# A video is not recorded in every run: its fields may stay empty.
OPTIONAL_SETTING = {'required': False}


# The settings of a technique, entered by hand: per technique the headings
# they are shown under (after its data files and comments), each with the
# sub-section the settings are stored in and (name, label[, other field keys]).
SETTINGS_LAYOUT: dict[str, list[tuple[str, str, list[tuple]]]] = {
    'rheed': [
        (
            'RHEED camera: general',
            'camera_settings',
            [('image_type', 'Image type', _options(RHEED_IMAGE_TYPES))],
        ),
        (
            'RHEED camera: acquisition settings',
            'camera_settings',
            [
                ('exposure_time', 'Exposure time'),
                ('frames_averaged', 'Average (frames)'),
                ('background_subtraction', 'Background subtraction'),
                ('tracking', 'Tracking', _options(RHEED_TRACKING)),
                ('delay', 'Delay'),
            ],
        ),
        (
            'RHEED camera: image properties',
            'camera_settings',
            [
                ('width', 'Width (pixels)'),
                ('height', 'Height (pixels)'),
                ('mode', 'Mode', _options(RHEED_IMAGE_MODES)),
                ('bit_depth', 'Bit depth'),
                ('compression', 'Compression', _options(RHEED_COMPRESSIONS)),
            ],
        ),
        (
            'RHEED camera: time',
            'camera_settings',
            [
                (
                    'data_recorded',
                    'Data recorded',
                    {
                        'placeholder': TIMESTAMP_EXAMPLE,
                        'help': 'As KSA 400 shows it, on the lab clock.',
                    },
                ),
                ('elapsed_time', 'Elapsed time'),
            ],
        ),
        (
            'RHEED gun',
            'gun_settings',
            [
                ('voltage', 'Voltage', _gun_limits('voltage')),
                (
                    'filament_current',
                    'Filament current',
                    _gun_limits('filament_current'),
                ),
            ],
        ),
        (
            'RHEED video (not uploaded)',
            'video',
            [
                ('file_name', 'File name (.avi, .imm)', OPTIONAL_SETTING),
                (
                    'location',
                    'Location',
                    {
                        **OPTIONAL_SETTING,
                        'help': 'Where the video is kept, e.g. a path on the lab '
                        'storage or a link. Leave empty if it is not kept.',
                    },
                ),
                ('file_size', 'File size', OPTIONAL_SETTING),
                ('frame_rate', 'Frame rate', OPTIONAL_SETTING),
                ('duration', 'Duration', OPTIONAL_SETTING),
            ],
        ),
    ],
    'mic': [
        (
            'MIC: wafer parameters',
            'settings',
            [
                ('wafer_thickness', 'Thickness'),
                ('wafer_diameter', 'Diameter'),
                ('wafer_material', 'Wafer material', _options(MIC_WAFER_MATERIALS)),
                ('biaxial_modulus', 'Biaxial modulus'),
                ('initial_bow', 'Initial bow'),
            ],
        ),
        (
            'MIC: derivation parameters',
            'settings',
            [
                ('process_noise_variance', 'Proc. n. variance'),
                ('derivation_method', 'Method', _options(MIC_DERIVATION_METHODS)),
                ('polynomial_order', 'Polynomial order', {'min': 1}),
                ('window_length', 'Window length'),
            ],
        ),
        (
            'MIC: measurement filtering',
            'settings',
            [
                ('filter_points', 'Number of points'),
                ('filter_method', 'Method', _options(MIC_FILTER_METHODS)),
                ('filter', 'Filter', _options(MIC_FILTERS)),
            ],
        ),
        (
            'MIC: decimation',
            'settings',
            [
                ('decimation_points', 'Number of points'),
                ('decimation_method', 'Method', _options(MIC_DECIMATION_METHODS)),
            ],
        ),
    ],
}


def _row_field(technique: str, section: str, row: tuple) -> dict:
    name, label, *keys = row
    return _setting_field(technique, section, name, label, **(keys[0] if keys else {}))


def technique_settings() -> dict:
    """The settings fields of each technique, as (group, fields) per heading."""
    return {
        technique: [
            (group, [_row_field(technique, section, row) for row in rows])
            for group, section, rows in layout
        ]
        for technique, layout in SETTINGS_LAYOUT.items()
    }


def in_situ_fields():
    """
    The fields of one in-situ measurement: the sample and the process steps it
    was taken during, then the techniques used. Data files are optional: they
    are often collected from other computers after the run, and a technique
    without files is marked as awaiting data. A file field takes several files
    of its format, e.g. a series of RHEED images.
    """
    group = 'Sample and process steps'
    fields = [
        field('sample', 'Sample', 'sample_choice', archive=None, group=group),
        field(
            'steps',
            'Process steps',
            'step_choice',
            archive=None,
            help='The steps the measurement was taken during.',
            group=group,
        ),
    ]
    settings_of = technique_settings()
    for technique, (label, files) in IN_SITU_TECHNIQUES.items():
        on = {'key': technique, 'equals': True}
        fields.append(
            field(technique, f'{label} used', 'bool', archive=None, group=label)
        )
        for name, file_label, accept in files:
            fields.append(
                field(
                    f'{technique}_{name}',
                    file_label,
                    'files',
                    accept=accept,
                    archive=f'{technique}.{name}',
                    visible_if=on,
                    group=label,
                    technique=technique,
                    chart=FILE_CHARTS.get(f'{technique}_{name}'),
                )
            )
        if technique == 'la_eds':
            fields += [
                number(
                    'la_eds_energy_offset',
                    'Energy offset E0',
                    'eV',
                    required=False,
                    archive='la_eds.energy_offset',
                    visible_if=on,
                    group=label,
                ),
                number(
                    'la_eds_energy_per_channel',
                    'Energy per channel',
                    'eV',
                    required=False,
                    archive='la_eds.energy_per_channel',
                    visible_if=on,
                    group=label,
                ),
            ]
        fields.append(
            field(
                f'{technique}_comments',
                'Comments',
                'textarea',
                archive=f'{technique}.comments',
                visible_if=on,
                group=label,
            )
        )
        for group, settings in settings_of.get(technique, ()):
            fields += [
                dict(setting, visible_if=on, group=group) for setting in settings
            ]
    return fields


def in_situ_section() -> dict:
    """The in-situ measurements of a run, each on one sample."""
    return {
        'key': 'in_situ',
        'title': 'In-situ techniques',
        'kind': 'list',
        'item_label': 'Measurement',
        'min_items': 0,
        'intro': (
            'Add a measurement, choose the sample and the process steps '
            'it was taken during, then tick the techniques you used. Their '
            'data files can be added now or later, e.g. once they are '
            'collected from the other computers: open the saved logbook '
            'and add them.'
        ),
        'fields': in_situ_fields(),
    }


def _technique_fields(in_situ_fields: list, technique: str) -> list:
    """The fields of one in-situ technique, with paths relative to its section."""
    return [
        dict(f, archive=f['archive'].split('.', 1)[1], form_key=f['key'])
        for f in in_situ_fields
        if f['archive'] and f['archive'].startswith(f'{technique}.')
    ]


def _technique_class(technique: str):
    return InSituTechniques.m_def.all_sub_sections[technique].sub_section.section_cls


def _techniques(in_situ_fields: list) -> list:
    # A technique is ticked with a toggle that is not stored itself.
    return [
        f['key'] for f in in_situ_fields if f['kind'] == 'bool' and f['archive'] is None
    ]


STEP_REFERENCE = re.compile(r'/data/steps/(\d+)$')


def _measurement_to_archive(item: dict, data: dict, fields: list, references):
    measurement: dict[str, Any] = {}
    if item.get('sample'):
        # The native measured samples; a measurement has one.
        sample = references.get(item['sample'], item['sample'])
        measurement['samples'] = [{'reference': sample}]
    # The first step with an ID counts (validation refuses copies), as for
    # samples in rules.sample_choice.
    positions: dict[str, int] = {}
    for i, step in enumerate(data.get('steps') or []):
        positions.setdefault(step.get('uid'), i)
    steps = [
        f'#/data/steps/{positions[uid]}'
        for uid in item.get('steps') or []
        if uid in positions
    ]
    if steps:
        measurement['process_steps'] = steps
    for technique in _techniques(fields):
        if not item.get(technique):
            continue
        entry: dict[str, Any] = {}
        fill(
            entry,
            _technique_class(technique),
            _technique_fields(fields, technique),
            item,
            data,
        )
        # Written even without files: the technique then awaits its data.
        measurement[technique] = [entry]
    return measurement


def _techniques_to_form(entry: dict, fields: list) -> dict:
    """The techniques of one measurement section."""
    item = {}
    for technique in _techniques(fields):
        if not entry.get(technique):
            continue
        item[technique] = True
        technique_cls = _technique_class(technique)
        values = entry[technique][0]
        for setting in _technique_fields(fields, technique):
            value = get_path(values, setting['archive'])  # settings are nested
            if value is not None:
                item[setting['form_key']] = to_form_value(
                    value, setting, quantity_of(technique_cls, setting['archive'])
                )
    return item


def _measurement_to_form(entry: dict, fields: list, form: dict, by_reference, new_uid):
    item = {'uid': new_uid(), **_techniques_to_form(entry, fields)}
    samples = entry.get('samples') or [{}]
    sample = normalize_reference(samples[0].get('reference'))
    if sample:
        item['sample'] = by_reference.get(sample, sample)
    uids = {step['archive_index']: step['uid'] for step in form['steps']}
    steps = []
    for reference in entry.get('process_steps') or []:
        match = STEP_REFERENCE.search(str(reference))
        if match and int(match.group(1)) in uids:
            steps.append(uids[int(match.group(1))])
    item['steps'] = steps
    return item


def in_situ_to_archive(data: dict, sections: dict, references: dict) -> list:
    fields = sections['in_situ']['fields']
    return [
        _measurement_to_archive(item, data, fields, references)
        for item in data.get('in_situ') or []
    ]


def in_situ_to_form(
    data: dict, sections: dict, form: dict, by_reference, new_uid
) -> list:
    fields = sections['in_situ']['fields']
    return [
        _measurement_to_form(entry, fields, form, by_reference, new_uid)
        for entry in data.get('in_situ_measurements') or []
    ]
