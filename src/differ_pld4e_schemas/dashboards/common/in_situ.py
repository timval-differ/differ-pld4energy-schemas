"""
The in-situ measurements and system logfiles of a logbook, shared by the PLD
and sputter logbooks: the SPS shares its chamber, and so its in-situ
diagnostics, with the PLDs. Their form sections (`in_situ_section`,
`logfiles_section`) and the conversion of the measurements between the form
and the archive (`in_situ_to_archive`, `in_situ_to_form`), which
`LogbookConverter` uses for every dashboard whose form has these sections.

An in-situ measurement refers to its process steps by their position in the
logbook, e.g. `#/data/steps/2`; in the form it names them by their uid.
"""

from __future__ import annotations

import re
from typing import Any

from differ_pld4e_schemas.in_situ import (
    MIC_DECIMATION_METHODS,
    MIC_DERIVATION_METHODS,
    MIC_FILTER_METHODS,
    MIC_FILTERS,
    MIC_WAFER_MATERIALS,
    RHEED_COMPRESSIONS,
    RHEED_GUN_MAX_FILAMENT_CURRENT_A,
    RHEED_GUN_MAX_VOLTAGE_KV,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
    InSituTechniques,
)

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


def _mic_plot(title, column, unit):
    return {
        'title': title,
        'y_title': f'{title} ({unit})',
        'columns': [f'Sagittal {column}', f'Tangential {column}'],
        'names': ['Sagittal', 'Tangential'],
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
_TIME_AXIS = {'x_title': 'Time (s)', 'x_unit': 's'}
FILE_CHARTS = {
    'rheed_roi_intensity_export_files': {
        'format': 'columns',
        **_TIME_AXIS,
        'delimiter': None,
        'plots': [
            {
                'title': 'ROI intensity',
                'y_title': 'Intensity (a.u.)',
                'columns': None,
                'name': 'ROI {n}',
            }
        ],
    },
    'mic_export_files': {
        'format': 'columns',
        **_TIME_AXIS,
        'delimiter': ';',
        'plots': [
            _mic_plot('Stress x thickness', 'Stress x Thickness', 'GPa·nm'),
            _mic_plot('Curvature', 'Curvature', '1/km'),
        ],
    },
    'se_export_files': {
        'format': 'woollam',
        'x_title': 'Wavelength (nm)',
        'x_unit': 'nm',
        'plots': [
            {'title': 'SE Psi', 'y_title': 'Psi (°)', 'prefix': 'Psi', 'name': 'Psi'},
            {
                'title': 'SE Delta',
                'y_title': 'Delta (°)',
                'prefix': 'Delta',
                'name': 'Delta',
            },
        ],
    },
    'la_eds_sp0_files': {
        'format': 'sp0',
        'x_title': 'Energy (keV)',
        'x_unit': 'keV',
        'plots': [
            {
                'title': 'LA-EDS spectrum',
                'y_title': 'Intensity (counts)',
                'columns': None,
                'name': 'Counts',
            }
        ],
    },
}


def _settings(technique, section, settings):
    """
    Settings fields of a technique, stored in its `section` sub-section: each
    (name, label, kind, options or unit[, dict of other field keys]).
    """
    fields = []
    for name, label, kind, choices_or_unit, *rest in settings:
        other_keys = rest[0] if rest else {}
        kwargs = {'archive': f'{technique}.{section}.{name}', **other_keys}
        if kind == 'select':
            kwargs['options'] = list(choices_or_unit)
        elif kind == 'number':
            kwargs['unit'] = choices_or_unit
        fields.append(field(f'{technique}_{name}', label, kind, **kwargs))
    return fields


# The settings of a technique, entered by hand: (group, fields) per heading
# they are shown under, after the technique's data files and comments.
TECHNIQUE_SETTINGS = {
    'rheed': [
        (
            'RHEED camera: general',
            _settings(
                'rheed',
                'camera_settings',
                [('image_type', 'Image type', 'select', RHEED_IMAGE_TYPES)],
            ),
        ),
        (
            'RHEED camera: acquisition settings',
            _settings(
                'rheed',
                'camera_settings',
                [
                    ('exposure_time', 'Exposure time', 'number', 'ms'),
                    ('frames_averaged', 'Average (frames)', 'integer', None),
                    (
                        'background_subtraction',
                        'Background subtraction',
                        'number',
                        None,
                    ),
                    ('tracking', 'Tracking', 'select', RHEED_TRACKING),
                    ('delay', 'Delay', 'number', 's'),
                ],
            ),
        ),
        (
            'RHEED camera: image properties',
            _settings(
                'rheed',
                'camera_settings',
                [
                    ('width', 'Width (pixels)', 'integer', None),
                    ('height', 'Height (pixels)', 'integer', None),
                    ('mode', 'Mode', 'select', RHEED_IMAGE_MODES),
                    ('bit_depth', 'Bit depth', 'integer', None),
                    ('compression', 'Compression', 'select', RHEED_COMPRESSIONS),
                ],
            ),
        ),
        (
            'RHEED camera: time',
            _settings(
                'rheed',
                'camera_settings',
                [
                    (
                        'data_recorded',
                        'Data recorded',
                        'timestamp',
                        None,
                        {
                            'placeholder': TIMESTAMP_EXAMPLE,
                            'help': 'As KSA 400 shows it, on the lab clock.',
                        },
                    ),
                    ('elapsed_time', 'Elapsed time', 'number', 's'),
                ],
            ),
        ),
        (
            'RHEED gun',
            _settings(
                'rheed',
                'gun_settings',
                [
                    (
                        'voltage',
                        'Voltage',
                        'number',
                        'kV',
                        {'min': 0, 'max': RHEED_GUN_MAX_VOLTAGE_KV},
                    ),
                    (
                        'filament_current',
                        'Filament current',
                        'number',
                        'A',
                        {'min': 0, 'max': RHEED_GUN_MAX_FILAMENT_CURRENT_A},
                    ),
                ],
            ),
        ),
    ],
    'mic': [
        (
            'MIC: wafer parameters',
            _settings(
                'mic',
                'settings',
                [
                    (
                        'wafer_thickness',
                        'Thickness',
                        'number',
                        'um',
                        {'unit_label': 'µm'},
                    ),
                    ('wafer_diameter', 'Diameter', 'number', 'mm'),
                    ('wafer_material', 'Wafer material', 'select', MIC_WAFER_MATERIALS),
                    ('biaxial_modulus', 'Biaxial modulus', 'number', 'GPa'),
                    (
                        'initial_bow',
                        'Initial bow',
                        'number',
                        'um',
                        {'unit_label': 'µm'},
                    ),
                ],
            ),
        ),
        (
            'MIC: derivation parameters',
            _settings(
                'mic',
                'settings',
                [
                    ('process_noise_variance', 'Proc. n. variance', 'integer', None),
                    ('derivation_method', 'Method', 'select', MIC_DERIVATION_METHODS),
                    (
                        'polynomial_order',
                        'Polynomial order',
                        'integer',
                        None,
                        {'min': 1},
                    ),
                    ('window_length', 'Window length', 'integer', None),
                ],
            ),
        ),
        (
            'MIC: measurement filtering',
            _settings(
                'mic',
                'settings',
                [
                    ('filter_points', 'Number of points', 'integer', None),
                    ('filter_method', 'Method', 'select', MIC_FILTER_METHODS),
                    ('filter', 'Filter', 'select', MIC_FILTERS),
                ],
            ),
        ),
        (
            'MIC: decimation',
            _settings(
                'mic',
                'settings',
                [
                    ('decimation_points', 'Number of points', 'integer', None),
                    ('decimation_method', 'Method', 'select', MIC_DECIMATION_METHODS),
                ],
            ),
        ),
    ],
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
        for group, settings in TECHNIQUE_SETTINGS.get(technique, ()):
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


def logfiles_section(software: str) -> dict:
    """The logfiles of a run, as exported from the system's `software`."""
    return {
        'key': 'logfiles',
        'title': 'System logfiles',
        'kind': 'object',
        'intro': (
            f'The logfiles of the run, exported as .txt from the {software} '
            'software. Optional, and can be added later.'
        ),
        'fields': [
            field(
                'system_logfiles',
                f'{software} logfiles (.txt)',
                'files',
                accept='.txt',
            ),
        ],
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
