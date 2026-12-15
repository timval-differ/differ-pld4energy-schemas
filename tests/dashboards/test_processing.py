"""
The files the dashboards write, processed as NOMAD processes an upload: parsed
by the archive parser and run through all normalizers, with the references to
the database and to other samples resolved.
"""

import copy
import json
import shutil
from pathlib import Path

import pytest
from helpers import pld_forms as pld
from helpers import sputter_forms as sputter
from helpers.database import database_uploads
from helpers.nomad_harness import assert_no_errors, process_file, warnings

from differ_pld4e_schemas.sample import Sample


def _with_existing_sample():
    data = copy.deepcopy(pld.FORM)
    data['samples'].append(
        {'uid': 'old', 'origin': 'Existing sample', 'sample': pld.EXISTING}
    )
    return data


SP0_EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / 'data/exports/LAEDS/t90s_d140cm_f1.65A_P1e-8_light-on.sp0'
)
SE_EXAMPLE = (
    Path(__file__).resolve().parents[1] / 'data/exports/SE/synthetic_completeease4.dat'
)
MIC_EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / 'data/exports/MIC/EZ-CURVE_dated_09_October_2026_timestamped_11h_51m_13s.csv'
)
# A TSST log of 09:00 to 11:00 on the day of the test forms' runs.
TSST_EXAMPLE = Path(__file__).resolve().parents[1] / 'data/exports/TSST/22102026'
# The test forms enter E0 and the energy per channel by hand, which differ
# from the calibration in the example spectrum.
SP0_CALIBRATION_DIFFERS = {
    'LA-EDS E0 100 eV differs from 0 eV in spectrum.sp0; the value in the file '
    'is used.',
    'LA-EDS energy per channel 10 eV differs from 5 eV in spectrum.sp0; the value '
    'in the file is used.',
}

FORMS = {
    'LA-PLD': (pld, pld.FORM),
    'SA-PLD': (pld, pld.sa_form()),
    'SA-PLD annealing only': (pld, pld.annealing_form()),
    'LA-PLD with an existing sample': (pld, _with_existing_sample()),
    'SPS': (sputter, sputter.FORM),
}


def _upload(directory, paths, example):
    for path in paths:
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example, directory / path)


def _write(directory, module, data):
    result = module.form_to_files(data, module.SPEC)
    assert not result.get('errors'), result.get('errors')
    for file in result['files']:
        (directory / file['file_name']).write_text(
            json.dumps(file['archive']), encoding='utf-8'
        )
    return result


@pytest.mark.parametrize('name', FORMS)
def test_dashboard_files_process_without_errors(tmp_path, name):
    module, data = FORMS[name]
    result = _write(tmp_path, module, data)
    # The LA-EDS spectrum, SE and MIC exports the PLD forms list, as uploaded by the
    # dashboard.
    for measurement in data.get('in_situ', []):
        for key, example in (
            ('la_eds_sp0_files', SP0_EXAMPLE),
            ('se_export_files', SE_EXAMPLE),
            ('mic_export_files', MIC_EXAMPLE),
        ):
            _upload(tmp_path, measurement.get(key, []), example)
    logfiles = (data.get('logfiles') or {}).get('system_logfiles', [])
    _upload(tmp_path, logfiles, TSST_EXAMPLE)
    archive, logs, context = process_file(
        tmp_path, result['logbook_file'], other_uploads=database_uploads()
    )
    assert_no_errors(logs)
    assert set(warnings(logs)) <= SP0_CALIBRATION_DIFFERS
    # The PLD logbooks read their TSST logs, within the run.
    if name != 'SPS':
        assert len(archive.data.system_logs) == len(logfiles)
    la_eds = [
        laeds
        for measurement in getattr(archive.data, 'in_situ_measurements', None) or []
        for laeds in measurement.la_eds
    ]
    # Each form that lists an LA-EDS spectrum has it read.
    listed = [m for m in data.get('in_situ', []) if m.get('la_eds_sp0_files')]
    assert len(la_eds) == len(listed)
    for laeds in la_eds:
        assert len(laeds.spectra) == len(laeds.sp0_files)
        labels = [figure.label for figure in archive.data.figures]
        assert any(label.endswith('LA-EDS spectra') for label in labels)
    se = [
        se
        for measurement in getattr(archive.data, 'in_situ_measurements', None) or []
        for se in measurement.se
    ]
    # Each form that lists an SE export has it read; the native files are kept.
    assert len(se) == len([m for m in data.get('in_situ', []) if m.get('se')])
    for technique in se:
        assert technique.data_status == 'complete'
        assert len(technique.se_data) == len(technique.export_files)
        assert technique.native_files
        labels = [figure.label for figure in archive.data.figures]
        assert any('SE Psi: ellipsometry.dat' in label for label in labels)
    assert archive.metadata.entry_type == type(archive.data).__name__
    # The dashboard writes the Sample files itself; the normalizer adds none.
    assert context.created == []

    made_here = [f for f in result['files'] if f['kind'] == 'sample']
    for file in made_here:
        sample_archive, sample_logs, _ = process_file(
            tmp_path, file['file_name'], other_uploads=database_uploads()
        )
        assert_no_errors(sample_logs)
        assert isinstance(sample_archive.data, Sample)

    for item in archive.data.samples:
        assert item.reference is not None, item.sample_id
        sample = item.reference
        if hasattr(sample, 'm_proxy_resolve'):  # not resolved by a normalizer
            sample = sample.m_proxy_resolve()
        assert isinstance(sample, Sample)
        assert sample.sample_id == item.sample_id


def test_harness_reports_normalizer_errors(tmp_path, monkeypatch):
    """A negative control: an exception in a normalizer is reported."""
    from differ_pld4e_schemas.pld_deposition import LAPLDLogbook

    def broken(self, archive, logger):
        raise ValueError('broken on purpose')

    monkeypatch.setattr(LAPLDLogbook, 'normalize', broken)
    result = _write(tmp_path, pld, pld.FORM)
    _, logs, _ = process_file(
        tmp_path, result['logbook_file'], other_uploads=database_uploads()
    )
    with pytest.raises(AssertionError, match='could not normalize section'):
        assert_no_errors(logs)
