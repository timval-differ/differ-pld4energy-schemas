"""
CompleteEASE ellipsometry exports (.dat) are read whatever the version wrote
them (tagged or untagged Psi/Delta rows, grouped or interleaved), for one or
several angles of incidence, into quantities shaped as in NXellipsometry.
"""

from pathlib import Path

import numpy as np
import pytest

from differ_pld4e_schemas.in_situ import SEData, SESettings, decode_export
from differ_pld4e_schemas.woollam import (
    is_woollam_export,
    parse_method,
    read_woollam_dat,
)

EXPORT = Path(__file__).resolve().parent / 'data/exports/SE/synthetic_completeease4.dat'
METHOD = 'VASEmethod[EllipsometerType=4, CompleteEASE=6.37, AcqTime=15.000, Enabled]'


def _lines(rows, unit='nm', title='title'):
    return [title, METHOD, unit, *rows]


def test_completeease_4_export_with_interleaved_rows():
    export = read_woollam_dat(decode_export(EXPORT.read_bytes()))
    assert export.title == 'Synthetic SE export (not measured data)'
    assert export.method['CompleteEASE'] == '4.12'
    assert export.method['Enabled'] == ''
    assert export.angles.tolist() == [60.0]
    assert export.wavelength.shape == (291,)
    assert export.wavelength[[0, -1]].tolist() == [250.0, 1700.0]
    assert export.psi.shape == (1, 291)
    assert export.psi[0, 0] == pytest.approx(37.5)
    assert export.delta[0, 0] == pytest.approx(145.0)
    assert export.psi_errors[0, 0] == pytest.approx(0.06)
    assert export.delta_errors[0, 0] == pytest.approx(0.09)
    assert export.depolarization[0, 0] == pytest.approx(30.0)
    # Kept as exported, though not physical (noise where the signal is weak).
    assert export.depolarization[0, -1] == pytest.approx(-20.0)
    assert export.u_r[0, 0] == pytest.approx(6.5)
    assert export.other_rows == []


def test_grouped_tagged_rows_of_several_angles_in_angstrom():
    rows = [
        # Psi/Delta of 70 degree first: the angles are ordered ascending.
        'E\t5000\t70\t30\t100\t0.1\t0.2',
        'E\t6000\t70\t31\t101\t0.1\t0.2',
        'E\t5000\t50\t20\t90\t0.3\t0.4',
        'E\t6000\t50\t21\t91\t0.3\t0.4',
        'dPolE\t6000\t50\t2\t1',
        'dPolE\t5000\t50\t1\t1',
        'dPolE\t5000\t70\t3\t1',
    ]
    export = read_woollam_dat(_lines(rows, 'Angstroms'))
    assert export.angles.tolist() == [50, 70]
    assert export.wavelength.tolist() == [500, 600]
    assert export.psi.tolist() == [[20, 21], [30, 31]]
    assert export.delta_errors.tolist() == [[0.4, 0.4], [0.2, 0.2]]
    # Matched by angle and wavelength; NaN where the file has no row.
    assert export.depolarization[0].tolist() == [1, 2]
    assert export.depolarization[1, 0] == pytest.approx(3)
    assert np.isnan(export.depolarization[1, 1])
    assert export.u_r is None


def test_rows_of_another_kind_are_listed():
    rows = ['500\t60\t20\t90\t0.1\t0.2', 'Tr\t500\t60\t0.5\t1']
    assert read_woollam_dat(_lines(rows)).other_rows == ['Tr']


def test_fields_after_the_expected_ones_are_ignored():
    rows = ['E\t400\t60\t1\t2\t3\t4\t5\t6\t7', '500\t60\t11\t12\t13\t14\t"x']
    export = read_woollam_dat(_lines(rows))
    assert export.wavelength.tolist() == [400, 500]
    assert export.psi.tolist() == [[1, 11]]


def test_angles_may_list_the_wavelengths_in_another_order():
    rows = [
        '500\t50\t20\t90\t0\t0',
        '600\t50\t21\t91\t0\t0',
        '600\t60\t31\t101\t0\t0',
        '500\t60\t30\t100\t0\t0',
    ]
    export = read_woollam_dat(_lines(rows))
    assert export.wavelength.tolist() == [500, 600]
    assert export.psi.tolist() == [[20, 21], [30, 31]]


@pytest.mark.parametrize(
    'extra, problem',
    [
        (['dPolE\t500\t60'], 'dPolE rows not read: line 6: expected 4 numbers'),
        (['uR\t500\t60\t1\t1', 'uR\t500\t60\t2\t1'], 'uR rows not read: a wavelength'),
        (['dPolE\t500\t60\t1\t1'], 'dPolE rows do not match the Psi/Delta points: 1 '),
        (
            ['dPolE\t500\t60\t1\t1', 'dPolE\t600\t60\t2\t1', 'dPolE\t500\t70\t3\t1'],
            '0 missing, 1 at other angles',
        ),
    ],
)
def test_extra_rows_that_cannot_be_read_are_reported_not_refused(extra, problem):
    rows = ['500\t60\t20\t90\t0\t0', '600\t60\t21\t91\t0\t0', *extra]
    export = read_woollam_dat(_lines(rows))
    assert export.psi.tolist() == [[20, 21]]
    assert len(export.problems) == 1
    assert problem in export.problems[0]


@pytest.mark.parametrize(
    'lines, message',
    [
        (['Time (s);x', '1;2'], 'not a CompleteEASE export'),
        (
            _lines(['500\t60\t20\t90\t0.1\t0.2'], 'eV'),
            r"line 3: spectral unit 'eV' is not supported \(nm, Angstroms or um\)",
        ),
        (['t', 'VASEmethod[A=1]'], "line 3: spectral unit ''"),
        (_lines(['500\t60\t20\t90\t0.1']), 'line 4: expected 6 numbers'),
        (_lines(['500\t60\tinf\t90\t0.1\t0.2']), 'line 4: expected 6 numbers'),
        (_lines(['500\t60\t20\t90\t"0.1\t0.2']), 'line 4: expected 6 numbers'),
        (
            _lines(['500\t60\t20\t90\t0\t0', '-5\t60\t20\t90\t0\t0']),
            'line 5: wavelength -5 is not positive',
        ),
        (_lines(['0\t60\t20\t90\t0\t0']), 'line 4: wavelength 0 is not positive'),
        (
            _lines(['500\t90\t20\t90\t0\t0']),
            'line 4: angle of incidence 90 degree is not between 0 and 90',
        ),
        (
            _lines(['500\t-60\t20\t90\t0\t0']),
            'line 4: angle of incidence -60 degree is not between 0 and 90',
        ),
        (_lines(['dPolE\t500\t60\t1\t1']), 'no Psi/Delta rows'),
        (
            _lines(['500\t50\t20\t90\t0.1\t0.2', '600\t60\t20\t90\t0.1\t0.2']),
            'do not have the same wavelengths',
        ),
        (
            _lines(['500\t60\t20\t90\t0.1\t0.2', '500\t60\t21\t91\t0.1\t0.2']),
            'appears twice',
        ),
    ],
)
def test_files_that_cannot_be_read_are_refused(lines, message):
    assert not is_woollam_export(lines) or message != 'not a CompleteEASE export'
    with pytest.raises(ValueError, match=message):
        read_woollam_dat(lines)


def test_acquisition_method():
    assert parse_method(METHOD) == {
        'EllipsometerType': '4',
        'CompleteEASE': '6.37',
        'AcqTime': '15.000',
        'Enabled': '',
    }


def test_settings_of_the_method_line_are_quantities():
    # Made-up calibration values, in the form CompleteEASE 4 writes them.
    method = parse_method(
        'VASEmethod[EllipsometerType=4, CompleteEASE=4.12, AcqTime=1.5, '
        'FixedPol=45.000, ZoneAve=1, OffsetMode=2, Offset1=-1.25, Offset2=0.5, '
        'Offset3=0.0, WinRet1=-1.1, WinDisp1=0.04, WinDisp2=-0.002, '
        'RotDisp1=-0.2, RotDisp2=0.01, WinRet2=-2.5, WinDisp1_2=-0.1, '
        'WinDisp2_2=0.008, RotDisp1_2=-0.18, RotDisp2_2=0.015, '
        'Acq. Parameters=DEFAULT.parms, Enabled]'
    )
    warned = []
    settings = SESettings.from_method(method, warned.append)
    assert warned == []
    # Unknown keys are kept; the version and the time are on the data.
    assert settings.m_to_dict() == {
        'ellipsometer_type': 4,
        'fixed_polarizer_angle': 45.0,  # degree
        'zone_averaging': 1,
        'offset_mode': 2,
        'offset_1': -1.25,
        'offset_2': 0.5,
        'offset_3': 0.0,
        'window_retardance_1': -1.1,
        'window_retardance_2': -2.5,
        'window_dispersion_1': 0.04,
        'window_dispersion_2': -0.002,
        'window_dispersion_1_2': -0.1,
        'window_dispersion_2_2': 0.008,
        'rotator_dispersion_1': -0.2,
        'rotator_dispersion_2': 0.01,
        'rotator_dispersion_1_2': -0.18,
        'rotator_dispersion_2_2': 0.015,
        'enabled': True,
        'other_settings': ['Acq. Parameters=DEFAULT.parms'],
    }


def test_a_setting_that_cannot_be_read_is_kept_as_text():
    warned = []
    method = {
        'ZoneAve': 'on',
        'OffsetMode': '2.5',
        'Offset2': 'nan',
        'Offset3': '',
        'Enabled': 'maybe',
    }
    settings = SESettings.from_method(method, warned.append)
    assert settings.m_to_dict() == {
        'other_settings': [
            'ZoneAve=on',
            'OffsetMode=2.5',
            'Offset2=nan',
            'Offset3=',
            'Enabled=maybe',
        ]
    }
    assert warned == [
        "ZoneAve 'on' is not a number; kept as text",
        "OffsetMode '2.5' is not a whole number; kept as text",
        "Offset2 'nan' is not a finite number; kept as text",
        "Offset3 '' has no value; kept as text",
        "Enabled 'maybe' is not 0 or 1; kept as text",
    ]


@pytest.mark.parametrize(
    'method, expected',
    [
        ({'EllipsometerType': '4.0', 'Offset1': '1'}, {'ellipsometer_type': 4}),
        ({'Enabled': '0'}, {'enabled': False}),
        ({'Enabled': '1'}, {'enabled': True}),
        ({'Enabled': ''}, {'enabled': True}),
    ],
)
def test_settings_read_as_their_type(method, expected):
    warned = []
    settings = SESettings.from_method(method, warned.append)
    assert warned == []
    assert {key: settings.m_to_dict()[key] for key in expected} == expected


def test_a_line_without_settings_gives_none():
    assert SESettings.from_method({'CompleteEASE': '6.37', 'AcqTime': '1'}) is None


def test_a_key_given_twice_keeps_the_first_value_and_is_reported():
    lines = [
        chr(0xFEFF) + 'VASEmethod[ZoneAve=1, ZoneAve=3, AcqTime=2]',
        'nm',
        '500\t60\t20\t90\t0.1\t0.2',
    ]
    export = read_woollam_dat(lines)
    assert export.method == {'ZoneAve': '1', 'AcqTime': '2'}
    assert export.problems == [
        'ZoneAve is given twice in the VASEmethod line; the first value is used'
    ]


def test_se_data_is_shaped_as_nxellipsometry():
    data = SEData.read('se/run.dat', EXPORT.read_bytes())
    assert data.data_type == 'Psi/Delta'
    assert data.data_software == 'CompleteEASE'
    assert data.data_software_version == '4.12'
    assert data.count_time.to('s').magnitude == pytest.approx(1.5)
    assert data.settings.m_to_dict() == {
        'ellipsometer_type': 4,
        'fixed_polarizer_angle': 45.0,
        'zone_averaging': 1,
        'offset_mode': 2,
        'enabled': True,
    }
    assert data.angle_of_incidence.to('degree').magnitude.tolist() == [60.0]
    assert data.wavelength_spectrum.to('nm').magnitude.shape == (291,)
    # [angle of incidence, (Psi, Delta), wavelength]
    measured = data.measured_data.to('degree').magnitude
    assert measured.shape == (1, 2, 291)
    assert measured[0, :, 0].tolist() == pytest.approx([37.5, 145.0])
    assert data.measured_data_errors.shape == (1, 2, 291)
    assert np.shape(data.depolarization) == (1, 1, 291)
    assert np.shape(data.u_r) == (1, 291)
    labels = [figure.label for figure in data.figures()]
    assert labels == ['SE Psi: run.dat', 'SE Delta: run.dat']


def test_what_is_not_kept_is_reported():
    warned = []
    lines = [
        't',
        'VASEmethod[AcqTime=fast]',
        'nm',
        '500\t60\t20\t90\t0.1\t0.2',
        'Tr\t500\t60\t0.5\t1',
    ]
    data = SEData.read('x.dat', '\n'.join(lines).encode(), warned.append)
    assert data.count_time is None
    # Not lost: the text is kept with the other settings.
    assert data.settings.other_settings == ['AcqTime=fast']
    assert warned == [
        "AcqTime 'fast' is not a number; kept as text",
        'rows of kind Tr are not read',
    ]


def test_values_that_cannot_be_right_are_reported_and_kept():
    warned = []
    lines = [
        't',
        'VASEmethod[AcqTime=-1]',
        'nm',
        '400\t60\t20\t90\t0.1\t0.2',
        '500\t60\t-1\t90\t-0.1\t0.2',
        '600\t60\t91\t-200\t0.1\t-0.2',
    ]
    data = SEData.read('x.dat', '\n'.join(lines).encode(), warned.append)
    assert warned == [
        "AcqTime '-1' is not positive; kept as exported",
        '2 rows have Psi outside 0 to 90 degree (first on line 5); kept as exported',
        '1 row has negative errors of Psi (first on line 5); kept as exported',
        '1 row has negative errors of Delta (first on line 6); kept as exported',
    ]
    assert data.count_time.to('s').magnitude == -1
    measured = data.measured_data.to('degree').magnitude
    # Delta is not checked: conventions allow negative values.
    assert measured[0, :, 1:].tolist() == [[-1, 91], [90, -200]]
    assert data.measured_data_errors.to('degree').magnitude[0, :, 1].tolist() == [
        -0.1,
        0.2,
    ]
