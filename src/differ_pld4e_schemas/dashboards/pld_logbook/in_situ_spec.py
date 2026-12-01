"""
The in-situ measurements of the PLD logbook form: the techniques, their data
files and how the page plots them, and the settings entered by hand. Part of
the form definition, see `spec`.
"""

from __future__ import annotations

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
)

from ..common.fields import field, number
from ..common.values import TIMESTAMP_EXAMPLE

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
