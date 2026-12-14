"""
Exported files read whatever their encoding, decimal mark and units, and
values that cannot be right are reported.
"""

import numpy as np
import pytest
from helpers import ENTRY_CREATE_TIME
from nomad.datamodel import EntryArchive, EntryMetadata
from nomad.units import ureg
from structlog.testing import CapturingLogger

from differ_pld4e_schemas.in_situ import (
    DATA_COMPLETE,
    LAEDS,
    CurvatureData,
    LAEDSSpectrum,
    RHEEDGunSettings,
    read_columns,
    split_header,
)
from differ_pld4e_schemas.laser import LaserCalibration


def _normalize(section):
    logger = CapturingLogger()
    section.normalize(
        EntryArchive(metadata=EntryMetadata(entry_create_time=ENTRY_CREATE_TIME)),
        logger,
    )
    return [(call[0], call[1][0]) for call in logger.calls]


def test_decimal_commas_in_columns():
    _, columns = read_columns(['0,5\t1,25e3', '1,5\t2'])
    assert np.allclose(columns, [[0.5, 1.5], [1250, 2]])
    # In a comma-separated file a comma separates the columns.
    _, columns = read_columns(['1,2', '3,4'], ',')
    assert np.allclose(columns, [[1, 3], [2, 4]])


def test_unit_of_a_header():
    assert split_header('Sagittal Bow (µm)') == ('Sagittal Bow', 'µm')
    assert split_header('Time') == ('Time', None)


def _mic(header, row):
    warned = []
    data = CurvatureData.read('x.csv', [header, row], warned.append)
    return data, warned


def test_mic_columns_are_converted_from_the_units_of_the_export():
    data, warned = _mic(
        'Time (ms);Sagittal Curvature (1/m);Sagittal Stress x Thickness (MPa·µm);'
        'Sagittal Bow (nm)',
        '1500;0,002;3;40',
    )
    assert data.time[0].to('s').magnitude == pytest.approx(1.5)
    assert data.sagittal_curvature[0].to('1/km').magnitude == pytest.approx(2)
    assert data.sagittal_stress_thickness[0].to('GPa*nm').magnitude == pytest.approx(3)
    assert data.sagittal_bow[0].to('um').magnitude == pytest.approx(0.04)
    assert warned == []


def test_mic_column_without_a_unit_is_read_in_the_default_unit_with_a_warning():
    data, warned = _mic('Time (s);Sagittal Bow', '1;2')
    assert data.sagittal_bow[0].to('um').magnitude == pytest.approx(2)
    assert len(warned) == 1
    assert 'Sagittal Bow' in warned[0]


def test_mic_column_in_a_unit_that_does_not_fit_is_refused():
    with pytest.raises(ValueError, match='not a unit of'):
        _mic('Time (s);Sagittal Bow (kg)', '1;2')


@pytest.mark.parametrize(
    'lines',
    [
        pytest.param(['1;2', '3;4'], id='no-header'),
        pytest.param(['Time (s)', '1;2'], id='fewer-names-than-columns'),
    ],
)
def test_mic_export_without_a_name_for_each_column_is_refused(lines):
    with pytest.raises(ValueError, match='no header naming each column'):
        CurvatureData.read('x.csv', lines)


def test_mic_export_without_a_time_column_is_refused():
    with pytest.raises(ValueError, match='no time column'):
        _mic('Sagittal Bow (um);Tangential Bow (um)', '1;2')


def test_la_eds_number_of_channels_follows_the_intensity():
    laeds = LAEDS(
        intensity=[1.0, 2.0, 3.0], number_of_channels=5, energy_per_channel=10
    )
    records = _normalize(laeds)
    assert laeds.number_of_channels == 3  # noqa: PLR2004
    assert len(laeds.energy) == 3  # noqa: PLR2004
    assert any('does not match' in message for _, message in records)


def test_la_eds_without_energy_per_channel_has_no_old_axis():
    laeds = LAEDS(intensity=[1.0, 2.0], energy=[0.0, 1.0])
    _normalize(laeds)
    assert laeds.energy is None
    assert not laeds.figures


def test_la_eds_spectra_by_hand_are_plotted_as_those_from_files():
    by_hand = LAEDS(intensity=[1.0, 2.0], energy_per_channel=10, energy_offset=5)
    _normalize(by_hand)
    spectrum = LAEDSSpectrum(file='a.sp0', energy=[5.0, 15.0], intensity=[1.0, 2.0])
    from_file = LAEDS(sp0_files=['a.sp0'], spectra=[spectrum])
    _normalize(from_file)

    def axis(laeds):
        (figure,) = laeds.figures
        layout = figure.figure['layout']
        return layout['xaxis']['title']['text'], figure.figure['data'][0]['x']

    assert axis(by_hand) == ('Energy (keV)', pytest.approx([0.005, 0.015]))
    assert axis(from_file) == axis(by_hand)


def test_la_eds_spectra_are_kept_without_the_files():
    # Without the upload's files (no context) the spectra read before stay.
    spectrum = LAEDSSpectrum(file='a.sp0', energy=[0.0, 5.0], intensity=[1.0, 2.0])
    laeds = LAEDS(sp0_files=['a.sp0'], spectra=[spectrum])
    records = _normalize(laeds)
    assert laeds.data_status == DATA_COMPLETE
    assert laeds.spectra == [spectrum]
    assert laeds.figures
    assert not records


def test_impossible_transmission_is_reported():
    calibration = LaserCalibration(energy_before_chamber=0.4, energy_after_chamber=0.5)
    records = _normalize(calibration)
    assert calibration.transmission_window_1 > 100  # noqa: PLR2004
    assert any(
        'cannot be' in message for level, message in records if level == 'warning'
    )


def test_transmission_that_can_no_longer_be_calculated_is_kept_as_entered():
    calibration = LaserCalibration(transmission_window_1=80.0)
    records = _normalize(calibration)
    assert calibration.transmission_window_1 == pytest.approx(80)
    assert calibration.transmission_window_1_manual is True
    assert any('kept as entered' in message for _, message in records)


def test_commas_in_a_file_with_decimal_points_are_not_decimal_commas():
    # A comma next to numbers with a decimal point may group thousands: not read
    # as 1.234 (the line is then not numbers, and the file is refused).
    with pytest.raises(ValueError):
        read_columns(['0.5\t1.0', '1,234\t2.0'])


def test_rheed_gun_settings_outside_the_range_of_the_gun_are_reported():
    within = RHEEDGunSettings(
        voltage=ureg.Quantity(30, 'kV'), filament_current=ureg.Quantity(0, 'A')
    )
    assert _normalize(within) == []
    outside = RHEEDGunSettings(
        voltage=ureg.Quantity(31, 'kV'), filament_current=ureg.Quantity(1.8, 'A')
    )
    assert _normalize(outside) == [
        (
            'warning',
            'RHEED gun voltage 31 kV is outside the range of the gun, 0-30 kV.',
        ),
        (
            'warning',
            'RHEED gun filament current 1.8 A is outside the range of the gun, '
            '0-1.7 A.',
        ),
    ]
    assert _normalize(RHEEDGunSettings(voltage=ureg.Quantity(-1, 'V'))) == [
        (
            'warning',
            'RHEED gun voltage -0.001 kV is outside the range of the gun, 0-30 kV.',
        )
    ]


def test_in_situ_settings_show_their_unit_with_the_display_annotation():
    # The ELN's defaultDisplayUnit is deprecated in NOMAD: `display` replaces it.
    from differ_pld4e_schemas.in_situ import MICSettings, RHEEDCameraSettings

    for section, name, unit in (
        (RHEEDCameraSettings, 'exposure_time', 'ms'),
        (MICSettings, 'wafer_thickness', 'µm'),
    ):
        quantity = section.m_def.all_quantities[name]
        assert quantity.m_annotations['display'].unit == unit
