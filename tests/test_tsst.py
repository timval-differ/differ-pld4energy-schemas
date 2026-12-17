"""
TSST logs: read with their lab-clock times, stored in SI units, cropped to the
run of a PLD logbook, and parsed as entries of their own.
"""

import io
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from helpers.nomad_harness import LocalUpload, process_file, warnings
from nomad.datamodel import EntryArchive, EntryMetadata
from nomad.units import ureg
from nomad.utils import generate_entry_id
from structlog.testing import CapturingLogger

from differ_pld4e_schemas.dashboards.common.logfiles_form import logfiles_section
from differ_pld4e_schemas.dashboards.common.tsst_chart import tsst_chart
from differ_pld4e_schemas.dashboards.pld_logbook.spec import form_spec as pld_form_spec
from differ_pld4e_schemas.dashboards.sputter_logbook.spec import (
    form_spec as sps_form_spec,
)
from differ_pld4e_schemas.in_situ import MAX_POINTS, block_max, block_size
from differ_pld4e_schemas.logbook import Logbook
from differ_pld4e_schemas.parsers import tsst_parser_entry_point
from differ_pld4e_schemas.pld_deposition import SAPLDCoolDownStep, SAPLDLogbook

# Names the sections as archives refer to them, also when this module runs alone.
from differ_pld4e_schemas.schema_packages import schema_package  # noqa: F401
from differ_pld4e_schemas.sps_deposition import SPSCoolDownStep, SPSLogbook
from differ_pld4e_schemas.tsst import TSST, TSST_FILES, TSST_HEADER_RE, column_key
from differ_pld4e_schemas.tsst.channels import reducer_name
from differ_pld4e_schemas.tsst.format import EVENT_COLUMN
from differ_pld4e_schemas.tsst.parser import TSSTLogEntry
from differ_pld4e_schemas.tsst.reader import INSTANT, NotATSSTLog, crop, read_tsst
from differ_pld4e_schemas.tsst.sections import (
    CROP_NOTE,
    EVENT_PARTS_SHOWN,
    FIGURES,
    WHOLE_LOG_PATH,
    TSSTLog,
    TSSTLogs,
    channel_groups,
    channel_homes,
    event_hover_text,
    figure_channels,
)

# The headers of the two example logs (tests/data/raw_data/TSST logs): every
# channel TSST logs, and a typical log.
ALL_CHANNELS = (
    'Date,Time,Temp: Output power,Temp: Main (setpoint),Temp: Main (reading),'
    'Pyro: Control,Pyro: Control emissivity,HX,HY,HZ,HT,Shutter,HS,TX,TY,TZ,TS,'
    'Pressure: Main,Pressure: Loadlock Main,Pressure: RHEED,Pressure: Foreline,'
    'Pressure: Process,Pressure: Loadlock foreline,Pressure: Main mode,'
    'Pressure: Main setpoint,MFC: N2 (setpoint),MFC: N2 (reading),'
    'MFC: Ar (setpoint),MFC: Ar (reading),MFC: O2 (setpoint),MFC: O2 (reading),'
    'Gas Valve 1,Gas Valve 2,Gas Valve 3,Gas Valve 4,Gas Valve 5,Gas Valve 6,'
    'Gas Valve 7,Transfer Valve,Turbo: Main current,Turbo: Main speed,'
    'Turbo: Loadlock speed,Turbo: Loadlock current,Turbo: RHEED speed,'
    'Turbo: RHEED current,Abblation laser on,Abblation laser pulse counter,'
    'Abblation laser repetition rate,In position,Safe to operate'
)
TYPICAL = (
    'Date,Time,Temp: Output power,Temp: Main (setpoint),Pressure: Main,'
    'Abblation laser repetition rate,In position,Safe to operate'
)
RAW_LOGS = Path(__file__).parent / 'data' / 'raw_data' / 'TSST logs'
REFERENCE = Path(__file__).parents[1] / 'docs' / 'reference' / 'references.md'

# The units a channel may be stored in: SI, or a plain number.
SI_UNITS = {
    None,
    *(
        ureg.Unit(unit)
        for unit in ('K', 'Pa', 'm**3/s', 'm', 'Hz', 'A', 'degree', 'percent')
    ),
}


def _log(header, rows) -> bytes:
    return '\n'.join([header, *rows]).encode()


def _read(header, rows):
    return read_tsst(io.BytesIO(_log(header, rows)))


def _minutes(day, hour, minutes, *values):
    """One row a minute from `hour`:00 on `day` (DD/MM/YYYY), each with `values`."""
    joined = ','.join(str(value) for value in values)
    return [f'{day},{hour:02d}:{minute:02d}:00.000,{joined}' for minute in minutes]


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


# Channels


def test_every_channel_tsst_logs_is_read_into_one_quantity():
    headers = ALL_CHANNELS.split(',')[2:]
    keys = [column_key(header) for header in headers]
    assert len(set(keys)) == len(headers)
    assert set(keys) <= set(channel_homes())
    # No quantity name is used by two groups: it would read only into one.
    names = [
        name
        for sub_section in channel_groups()
        for name in sub_section.section_def.all_quantities
    ]
    assert len(names) == len(set(names)) == len(channel_homes())
    assert 'events' not in {sub_section.name for sub_section in channel_groups()}


def test_tsst_spelling_of_ablation_is_corrected():
    assert column_key('Abblation laser pulse counter') == 'ablation_laser_pulse_counter'
    assert column_key('Pressure: Main (setpoint)') == 'pressure_main_setpoint'


def test_channels_are_stored_in_si_units():
    units = {quantity.unit for _, quantity in channel_homes().values()}
    assert units <= SI_UNITS


def test_channels_are_converted_from_the_units_tsst_logs_in():
    frame = _read(
        'Date,Time,Temp: Main (reading),Pressure: Main,MFC: O2 (reading),HX',
        ['30/11/2026,10:00:00.000,180.72,1.49e-8,1,-71.2'],
    )
    log = TSSTLog.of('log', frame)
    assert log.heater.temp_main_reading[0].to('K').magnitude == pytest.approx(453.87)
    assert log.pressures.pressure_main[0].to('Pa').magnitude == pytest.approx(1.49e-6)
    assert log.gas_flows.mfc_o2_reading[0].to('m**3/s').magnitude == pytest.approx(
        1e-6 / 60
    )
    assert log.manipulator.hx[0].to('m').magnitude == pytest.approx(-0.0712)


def test_unknown_channels_are_reported_once():
    warned = []
    frame = _read(
        'Date,Time,Pressure: Main,Spare 1,Spare 2',
        _minutes('30/11/2026', 10, [0], 1e-8, 0, 0),
    )
    log = TSSTLog.of('log', frame, warned.append)
    assert warned == ['channels that are not read: Spare 1, Spare 2']
    assert log.pressures.pressure_main is not None


# Reading


def test_lab_clock_times_are_read_as_utc():
    winter = _read(TYPICAL, ['30/11/2026,10:00:00.231,0,0,1e-8,2,0,0'])
    assert winter[INSTANT].iloc[0] == _utc(2026, 11, 30, 9, 0, 0, 231000)
    summer = _read(TYPICAL, ['01/07/2026,10:00:00.000,0,0,1e-8,2,0,0'])
    assert summer[INSTANT].iloc[0] == _utc(2026, 7, 1, 8)


def test_the_repeated_hour_follows_the_order_of_the_rows():
    # The clock goes back from 03:00 to 02:00 on 25/10/2026.
    rows = [
        f'25/10/2026,{clock},0,0,1e-8,2,0,0'
        for clock in ('02:30:00.000', '02:59:59.000', '02:00:00.000', '02:30:00.000')
    ]
    instants = list(_read(TYPICAL, rows)[INSTANT])
    assert instants == [
        _utc(2026, 10, 25, 0, 30),
        _utc(2026, 10, 25, 0, 59, 59),
        _utc(2026, 10, 25, 1, 0),
        _utc(2026, 10, 25, 1, 30),
    ]


@pytest.mark.parametrize(
    ('content', 'message'),
    [
        (_log('Time (ms);Sagittal Curvature (1/m)', ['1;2']), 'not a TSST log'),
        (_log(TYPICAL, []), 'no rows'),
        (_log(TYPICAL, ['2026-11-30,10:00:00.000,0,0,1e-8,2,0,0']), 'date and time'),
    ],
    ids=['other file', 'no rows', 'no readable date'],
)
def test_unreadable_logs_are_refused(content, message):
    with pytest.raises(ValueError, match=message):
        read_tsst(io.BytesIO(content))


def test_a_cut_off_line_or_a_bad_value_does_not_lose_the_log():
    warned = []
    frame = read_tsst(
        io.BytesIO(
            _log(
                TYPICAL,
                [
                    '30/11/2026,10:00:00.000,0,0,1e-8,2,0,0',
                    '30/11/2026,10:00:01.000,0,0,high,2,0,0',
                    '30/11/2026,10:0',  # still being written
                ],
            )
        ),
        warned.append,
    )
    assert warned == ['1 rows without a readable date and time are left out']
    log = TSSTLog.of('log', frame, warned.append)
    assert np.isnan(log.pressures.pressure_main[1].magnitude)
    assert warned[-1] == 'values missing or not numbers in: Pressure: Main'


def test_an_event_with_commas_does_not_lose_the_log():
    # SPS logs end in a column of events, free text written without quotes:
    # an event with commas makes its row longer than the header.
    warned = []
    # A long first row too: pandas would take it for one with an index.
    rows = [
        '10/12/2026,09:14:29.630,6.4e-3,Valve control main  Control mode:1,'
        'Set point:0.00,Reading:0.00',
        '10/12/2026,09:14:30.630,6.5e-3,',
        '10/12/2026,09:14:31.630,6.6e-3,HS enable spin HS enable spin:1',
    ]
    frame = _read('Date,Time,Pressure: Main,Event', rows)
    log = TSSTLog.of('log', frame, warned.append)
    assert not warned
    assert len(frame) == len(rows)
    assert frame[INSTANT].iloc[0] == _utc(2026, 12, 10, 8, 14, 29, 630000)
    pressures = log.pressures.pressure_main.to('mbar').magnitude
    assert pressures == pytest.approx([6.4e-3, 6.5e-3, 6.6e-3])


# Events

EVENT_LOG = 'Date,Time,Pressure: Main,Event'
VALVE_EVENT = 'Valve control main  Control mode:1,Set point:0.00,Reading:0.00'
EVENT_ROWS = [
    f'10/12/2026,09:14:29.630,6.4e-3,{VALVE_EVENT}',
    '10/12/2026,09:14:30.630,6.5e-3,',
    '10/12/2026,09:14:31.630,6.6e-3, HS enable spin HS enable spin:1 ',
    '10/12/2026,09:14:32.630,6.7e-3,Note "quoted, <b>text',
]


def _events(log):
    return [(event.time, event.description) for event in log.events]


class _Stream(io.BytesIO):
    """A stream that cannot seek, as a file read from an archive may be."""

    def seekable(self):
        return False


@pytest.mark.parametrize('stream', [io.BytesIO, _Stream], ids=['file', 'stream'])
def test_events_are_read_whole_with_their_commas_and_times(stream):
    warned = []
    frame = read_tsst(stream(_log(EVENT_LOG, EVENT_ROWS)), warned.append)
    log = TSSTLog.of('log', frame, warned.append)
    assert not warned
    assert _events(log) == [
        (_utc(2026, 12, 10, 8, 14, 29, 630000), VALVE_EVENT),
        (_utc(2026, 12, 10, 8, 14, 31, 630000), 'HS enable spin HS enable spin:1'),
        (_utc(2026, 12, 10, 8, 14, 32, 630000), 'Note "quoted, <b>text'),
    ]
    # The rows of events are rows of the channels as well.
    assert len(log.pressures.pressure_main) == len(EVENT_ROWS)


def test_events_keep_their_rows_with_crlf_a_bom_blank_and_cut_off_lines():
    warned = []
    lines = [EVENT_LOG, *EVENT_ROWS[:2], '', *EVENT_ROWS[2:], '10/12/2026,09:1']
    content = ('﻿' + '\r\n'.join(lines)).encode()
    log = TSSTLog.of('log', read_tsst(io.BytesIO(content), warned.append))
    assert warned == ['1 rows without a readable date and time are left out']
    assert [text for _, text in _events(log)] == [
        VALVE_EVENT,
        'HS enable spin HS enable spin:1',
        'Note "quoted, <b>text',
    ]


@pytest.mark.parametrize('stream', [io.BytesIO, _Stream], ids=['file', 'stream'])
def test_a_log_without_events_is_read_once_and_has_none(monkeypatch, stream):
    reads = []
    read_csv = pd.read_csv

    def counted(*args, **kwargs):
        reads.append(kwargs.get('sep'))
        return read_csv(*args, **kwargs)

    monkeypatch.setattr(pd, 'read_csv', counted)
    rows = [
        '30/11/2026,10:00:00.000,0,0,1e-8,2,0,0',
        '30/11/2026,10:00:01.000,0,0,2e-8,2,0,0',
    ]
    frame = read_tsst(stream(_log(TYPICAL, rows)))
    log = TSSTLog.of('log', frame)
    assert len(reads) == 1
    assert not log.events
    assert len(log.pressures.pressure_main) == len(rows)


def test_events_are_marked_on_every_figure_with_their_text_on_hover():
    log = TSSTLog.of('log', _read(EVENT_LOG, EVENT_ROWS))
    figures = log.figures()
    assert figures
    for figure in figures:
        lines, marks = figure.figure['data'][-2:]
        assert lines['yaxis'] == marks['yaxis'] == 'y2'
        assert marks['name'] == 'Events'
        assert lines['legendgroup'] == marks['legendgroup'] == 'Events'
        assert lines['hoverinfo'] == 'skip'
        assert list(marks['x']) == pytest.approx([0, 2, 3])
        # The time on the lab clock, then the parts of the event one a line;
        # the text is escaped, not read as HTML.
        assert marks['text'][0] == (
            '<b>09:14:29</b><br>Valve control main  Control mode:1<br>'
            'Set point:0.00<br>Reading:0.00'
        )
        assert marks['text'][2].endswith('Note "quoted<br>&lt;b&gt;text')
        axis = figure.figure['layout']['yaxis2']
        assert axis['overlaying'] == 'y'
        assert axis['visible'] is False
    plain = TSSTLog.of(
        'log', _read(TYPICAL, ['30/11/2026,10:00:00.000,0,0,1e-8,2,0,0'])
    )
    for figure in plain.figures():
        assert all(trace.get('name') != 'Events' for trace in figure.figure['data'])


def test_a_long_event_shows_its_first_parts_on_hover():
    parts = [f'Setpoint Gas {n}:0.00' for n in range(1, 17)]
    log = TSSTLog.of(
        'log', _read(EVENT_LOG, [f'10/12/2026,09:00:00.000,1e-3,{",".join(parts)}'])
    )
    assert log.events[0].description == ','.join(parts)
    text = event_hover_text(log.events[0])
    assert text.split('<br>')[1:] == [*parts[:EVENT_PARTS_SHOWN], '…']


def test_the_first_of_a_repeated_hour_when_the_order_cannot_tell():
    # A single row in the hour repeated on 25/10/2026: taken as summer time,
    # as `time_zone.lab_instant` does.
    frame = _read(TYPICAL, ['25/10/2026,02:30:00.000,0,0,1e-8,2,0,0'])
    assert frame[INSTANT].iloc[0] == _utc(2026, 10, 25, 0, 30)


def test_another_file_is_not_taken_for_a_tsst_log():
    with pytest.raises(NotATSSTLog):
        read_tsst(io.BytesIO(b'wavelength\tpsi\tdelta\n500\t1\t2\n'))


# Long logs


def test_states_keep_a_short_pulse_when_averaged():
    pulse = np.zeros(10)
    pulse[9] = 1  # in the last, shorter block
    assert list(block_max(pulse, 4)) == [0, 0, 1]
    seconds, pulse_at = 12000, 7
    rows = [
        f'30/11/2026,{10 + second // 3600:02d}:{second // 60 % 60:02d}:'
        f'{second % 60:02d}.000,{1 if second == pulse_at else 0},2'
        for second in range(seconds)
    ]
    log = TSSTLog.of(
        'log',
        _read('Date,Time,Abblation laser on,Abblation laser repetition rate', rows),
    )
    assert log.averaged_samples == block_size(seconds) > 1
    assert len(log.time) == seconds // log.averaged_samples
    assert np.max(log.status.ablation_laser_on) == 1
    assert np.sum(log.status.ablation_laser_on) == 1
    # A rate is averaged, not a state.
    assert log.laser.ablation_laser_repetition_rate[0].to('Hz').magnitude == (
        pytest.approx(2)
    )


# Cropping


def test_a_log_is_cropped_to_the_run():
    frame = _read(TYPICAL, _minutes('30/11/2026', 10, range(5), 0, 0, 1e-8, 2, 0, 0))

    # 10:01 to 10:03 on the lab clock (UTC+1).
    def minutes(start, end):
        return list(crop(frame, start, end)[INSTANT].dt.minute)

    assert minutes(_utc(2026, 11, 30, 9, 1), _utc(2026, 11, 30, 9, 3)) == [1, 2, 3]
    assert minutes(None, _utc(2026, 11, 30, 9, 1)) == [0, 1]
    assert minutes(_utc(2026, 11, 30, 9, 3), None) == [3, 4]
    assert minutes(_utc(2026, 12, 1), None) == []
    # Naive datetimes are UTC, as NOMAD stores them.
    assert minutes(datetime(2026, 11, 30, 9, 4), None) == [4]


# Figures


def _axes(figure):
    layout = figure.figure['layout']
    return layout['xaxis']['title']['text'], layout['yaxis']['title']['text']


def test_figures_show_the_channels_in_si_units():
    frame = _read(ALL_CHANNELS, _minutes('30/11/2026', 10, range(3), *[1] * 48))
    figures = {
        figure.label: figure for figure in TSSTLog.of('run/log', frame).figures()
    }
    assert {label: _axes(figure) for label, figure in figures.items()} == {
        'TSST temperature: log': ('Time (s)', 'Temperature (K)'),
        'TSST pressure: log': ('Time (s)', 'Pressure (Pa)'),
        'TSST gas flow: log': ('Time (s)', 'Gas flow (m³/s)'),
        'TSST laser repetition rate: log': ('Time (s)', 'Repetition rate (Hz)'),
        'TSST laser pulses: log': ('Time (s)', 'Pulses (counts)'),
    }
    pressure = figures['TSST pressure: log'].figure
    assert pressure['layout']['yaxis']['type'] == 'log'
    assert pressure['data'][0]['y'][0] == pytest.approx(100)  # 1 mbar
    temperature = figures['TSST temperature: log'].figure
    # Only the temperatures, not the output power or emissivity.
    assert [trace['name'] for trace in temperature['data']] == [
        'Temp main setpoint',
        'Temp main reading',
        'Pyro control',
    ]
    assert temperature['data'][0]['y'][0] == pytest.approx(274.15)


def test_the_dashboard_charts_the_figures_of_the_entry():
    # Every channel logged as 1: the page converts it as the entry does.
    frame = _read(ALL_CHANNELS, _minutes('30/11/2026', 10, range(3), *[1] * 48))
    figures = TSSTLog.of('run/log', frame).figures()
    chart = tsst_chart()
    assert [plot['title'] for plot in chart['plots']] == [
        figure.label.removesuffix(': log') for figure in figures
    ]
    for plot, figure in zip(chart['plots'], figures, strict=True):
        _, y_title = _axes(figure)
        traces = figure.figure['data']
        assert plot['y_title'] == y_title
        assert plot['names'] == [trace['name'] for trace in traces]
        assert plot['y_log'] == (figure.figure['layout']['yaxis'].get('type') == 'log')
        for column, trace in zip(plot['columns'], traces, strict=True):
            conversion = chart['channels'][column]
            plotted = conversion['scale'] + conversion['offset']
            assert plotted == pytest.approx(trace['y'][0]), column
    # The chart's names of the channels are those of the log's header.
    keys = {column_key(header) for header in ALL_CHANNELS.split(',')}
    assert set(chart['channels']) <= keys
    assert chart['spelling'] == {'abblation': 'ablation'}
    # A plot reduces all its channels alike, as the entry reduces each of them.
    for _, group, axis, _ in FIGURES:
        assert len({reducer_name(q) for _, q in figure_channels(group, axis)}) == 1
    pulses = chart['plots'][-1]
    assert pulses['columns'] == ['ablation_laser_pulse_counter']
    assert pulses['reduce'] == 'max'


@pytest.mark.parametrize('form_spec', [pld_form_spec, sps_form_spec])
def test_the_dashboards_chart_their_tsst_logs(form_spec):
    charts = [
        field.get('chart')
        for section in form_spec()['sections']
        for field in section.get('fields', [])
        if field.get('label') == 'TSST logfiles'
    ]
    assert charts == [tsst_chart()]


def test_every_group_of_channels_is_in_the_reference():
    reference = REFERENCE.read_text(encoding='utf-8')
    for name in TSSTLog.m_def.all_sub_sections:
        assert f'| `{name}` |' in reference, name


# A PLD or SPS logbook

# The logbooks that read their system logfiles as TSST logs.
LOGBOOKS = [SAPLDLogbook, SPSLogbook]


def _logbook_upload(directory, files, logbook_class=SAPLDLogbook, **run):
    """A logbook (SA-PLD unless given) with `files` ({path: bytes}) as its
    system logfiles."""
    for path, content in files.items():
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        (directory / path).write_bytes(content)
    logbook = logbook_class(system_logfiles=list(files), **run)
    (directory / 'run.archive.json').write_text(
        json.dumps({'data': logbook.m_to_dict(with_root_def=True)}), encoding='utf-8'
    )
    archive, logs, _ = process_file(directory, 'run.archive.json')
    return archive.data, logs


# 10:00 to 10:59 on the lab clock of 30/11/2026.
_HOUR_LOG = _log(TYPICAL, _minutes('30/11/2026', 10, range(60), 0, 0, 1e-8, 2, 0, 0))


@pytest.mark.parametrize('logbook_class', LOGBOOKS)
def test_a_logbook_reads_its_tsst_logs_within_the_run(tmp_path, logbook_class):
    logbook, logs = _logbook_upload(
        tmp_path,
        {'logs/tsst': _HOUR_LOG, 'logs/notes.txt': b'Pumped down overnight.\n'},
        logbook_class,
        datetime=_utc(2026, 11, 30, 9, 15),
        end_time=_utc(2026, 11, 30, 9, 44),
    )
    assert len(logbook.system_logs) == 1
    log = logbook.system_logs[0]
    assert log.file == 'logs/tsst'
    assert log.start_time == _utc(2026, 11, 30, 9, 15)
    assert log.time[-1].to('s').magnitude == pytest.approx(29 * 60)
    events = [entry['event'] for entry in logs]
    assert (
        'TSST log logs/tsst: read 2026-11-30 10:15 to 2026-11-30 10:44, the part '
        'within the run (2026-11-30 10:15 to 2026-11-30 10:44).' in events
    )
    assert 'logs/notes.txt is not a TSST log: it is kept, not read.' in events
    assert not warnings(logs)
    labels = [figure.label for figure in logbook.figures]
    assert 'TSST pressure: tsst' in labels


@pytest.mark.parametrize('logbook_class', LOGBOOKS)
def test_a_logbook_keeps_the_events_within_its_run(tmp_path, logbook_class):
    rows = _minutes('30/11/2026', 10, range(60), 1e-8)
    rows[5] += ',Pumping down'  # 10:05, before the run
    rows[20] += f',{VALVE_EVENT}'  # 10:20
    rows[50] += ',Venting'  # 10:50, after the run
    logbook, logs = _logbook_upload(
        tmp_path,
        {'logs/tsst': _log('Date,Time,Pressure: Main,Event', rows)},
        logbook_class,
        datetime=_utc(2026, 11, 30, 9, 15),
        end_time=_utc(2026, 11, 30, 9, 44),
    )
    assert not warnings(logs)
    assert _events(logbook.system_logs[0]) == [(_utc(2026, 11, 30, 9, 20), VALVE_EVENT)]
    pressure = next(f for f in logbook.figures if f.label == 'TSST pressure: tsst')
    assert pressure.figure['data'][-1]['x'] == [5 * 60]


class _UploadWithLogs(LocalUpload):
    """An upload whose TSST logs are entries of the parser, as on NOMAD."""

    def load_raw_file(self, path, upload_id, installation_url, url=None):
        if path.endswith('.archive.json'):
            return super().load_raw_file(path, upload_id, installation_url, url)
        archive = EntryArchive(
            m_context=self,
            metadata=EntryMetadata(
                upload_id=self.upload_id,
                mainfile=path,
                entry_id=generate_entry_id(self.upload_id, path),
            ),
        )
        parser = tsst_parser_entry_point.load()
        parser.parse(str(self.directory / path), archive, CapturingLogger())
        return archive


@pytest.mark.parametrize('logbook_class', LOGBOOKS)
def test_a_logbook_log_refers_to_the_entry_of_the_whole_log(tmp_path, logbook_class):
    logbook, _ = _logbook_upload(
        tmp_path,
        {'pld_files/run/logfiles/system_logfiles/tsst log': _HOUR_LOG},
        logbook_class,
        datetime=_utc(2026, 11, 30, 9, 15),
        end_time=_utc(2026, 11, 30, 9, 44),
    )
    (log,) = logbook.system_logs
    assert log.whole_log.m_proxy_value == (
        '../upload/archive/mainfile/pld_files/run/logfiles/system_logfiles/'
        'tsst log#/data/log'
    )
    # Resolved as NOMAD resolves it: the log of the file's own entry, whole.
    stored = logbook.m_root().m_to_dict(with_root_def=True)
    context = _UploadWithLogs(tmp_path)
    read_back = EntryArchive.m_from_dict(stored, m_context=context)
    whole = read_back.data.system_logs[0].whole_log.m_proxy_resolve()
    assert isinstance(whole, TSSTLog)
    assert whole.time[-1].to('s').magnitude == pytest.approx(59 * 60)
    assert log.time[-1].to('s').magnitude == pytest.approx(29 * 60)


def test_a_log_whose_name_cannot_be_in_a_reference_is_not_linked(tmp_path):
    logbook, logs = _logbook_upload(
        tmp_path,
        {'logs/run #3': _HOUR_LOG},
        datetime=_utc(2026, 11, 30, 9, 15),
        end_time=_utc(2026, 11, 30, 9, 44),
    )
    (log,) = logbook.system_logs
    assert log.whole_log is None
    assert log.time[-1].to('s').magnitude == pytest.approx(29 * 60)
    events = [entry['event'] for entry in logs]
    assert (
        'TSST log logs/run #3: not linked to the entry of the whole log, as its '
        'name has one of # % ?.' in events
    )


def test_the_link_leads_to_the_log_of_a_tsst_log_entry():
    data, log = WHOLE_LOG_PATH.strip('/').split('/')
    assert data == 'data'
    assert TSSTLogEntry.m_def.all_sub_sections[log].section_def is TSSTLog.m_def


def test_a_log_outside_the_run_is_reported(tmp_path):
    logbook, logs = _logbook_upload(
        tmp_path,
        {'tsst': _HOUR_LOG},
        datetime=_utc(2026, 12, 1, 9),
        end_time=_utc(2026, 12, 1, 10),
    )
    assert not logbook.system_logs
    assert any('has no rows within the run' in event for event in warnings(logs))


def test_a_run_without_an_end_reads_its_logs_to_their_end(tmp_path):
    logbook, logs = _logbook_upload(
        tmp_path, {'tsst': _HOUR_LOG}, datetime=_utc(2026, 11, 30, 9, 30)
    )
    assert logbook.system_logs[0].time[-1].to('s').magnitude == pytest.approx(29 * 60)
    assert any('the run has no end time' in event for event in warnings(logs))


@pytest.mark.parametrize(
    ('logbook_class', 'step_class'),
    [(SAPLDLogbook, SAPLDCoolDownStep), (SPSLogbook, SPSCoolDownStep)],
)
def test_a_run_without_an_end_time_ends_with_its_last_step(
    tmp_path, logbook_class, step_class
):
    # As the dashboard saves it: the steps are timed, the run is not.
    steps = [
        step_class(end_time=_utc(2026, 11, 30, 9, 44)),
        step_class(end_time=_utc(2026, 11, 30, 9, 30)),
    ]
    logbook, logs = _logbook_upload(
        tmp_path,
        {'tsst': _HOUR_LOG},
        logbook_class,
        datetime=_utc(2026, 11, 30, 9, 15),
        steps=steps,
    )
    assert logbook.system_logs[0].time[-1].to('s').magnitude == pytest.approx(29 * 60)
    assert not warnings(logs)


@pytest.mark.parametrize('logbook_class', LOGBOOKS)
def test_the_logbook_reads_its_logs_before_its_own_empty_reading(logbook_class):
    # `TSSTLogs` must come before `Logbook`, whose reading of the logs is none.
    bases = logbook_class.__mro__
    assert bases.index(TSSTLogs) < bases.index(Logbook)
    assert 'system_logs' in logbook_class.m_def.m_annotations['display'].order


def test_an_unreadable_log_is_reported(tmp_path):
    bad = _log(TYPICAL, ['2026-11-30,10:00:00.000,0,0,1e-8,2,0,0'])
    logbook, logs = _logbook_upload(
        tmp_path,
        {'tsst': bad},
        datetime=_utc(2026, 11, 30, 9),
        end_time=_utc(2026, 11, 30, 10),
    )
    assert not logbook.system_logs
    assert any(
        event.startswith('TSST log: could not read tsst:') for event in warnings(logs)
    )


# A log on its own


def _logfiles(spec):
    (section,) = [s for s in spec['sections'] if s['key'] == 'logfiles']
    return section


@pytest.mark.parametrize('form_spec', [pld_form_spec, sps_form_spec])
def test_the_dashboard_offers_tsst_logs_of_any_name_and_says_they_are_cropped(
    form_spec,
):
    section = _logfiles(form_spec())
    assert section == logfiles_section()
    (logfiles,) = section['fields']
    assert 'accept' not in logfiles
    assert logfiles['label'] == f'{TSST} logfiles'
    assert logfiles['chart']['format'] == 'tsst'
    # Said to be CSV files, not .txt; and cropped to the run.
    assert TSST_FILES in section['intro']
    assert '.txt' not in section['intro']
    assert section['intro'].endswith(CROP_NOTE)


def test_the_parser_entry_point_imports_no_schema():
    # Read when NOMAD loads its configuration, before the schemas.
    loaded = subprocess.run(
        [
            sys.executable,
            '-c',
            'import sys, differ_pld4e_schemas.parsers; '
            "print('nomad.datamodel' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert loaded.stdout.strip() == 'False'


def test_entries_of_the_parser_name_their_sections_by_the_schema_package():
    # NOMAD may load the parser before any schema; archives must still name
    # the sections as the schema package does, where they are resolved.
    names = subprocess.run(
        [
            sys.executable,
            '-c',
            'from differ_pld4e_schemas.parsers import tsst_parser_entry_point as e; '
            'e.load(); '
            'from differ_pld4e_schemas.tsst.parser import TSSTLogEntry; '
            'from differ_pld4e_schemas.tsst.channels import GasFlows; '
            'print(TSSTLogEntry.m_def.qualified_name(), GasFlows.m_def.qualified_name())',
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    package = 'differ_pld4e_schemas.schema_packages.schema_package'
    assert names.stdout.split() == [f'{package}.TSSTLogEntry', f'{package}.GasFlows']


def test_the_parser_matches_tsst_logs_only():
    assert re.search(TSST_HEADER_RE, ALL_CHANNELS)
    assert re.search(TSST_HEADER_RE, TYPICAL)
    assert not re.search(TSST_HEADER_RE, 'Time (ms);Sagittal Curvature (1/m)')
    assert not re.search(TSST_HEADER_RE, 'Note\nDate,Time,Pressure: Main')
    assert tsst_parser_entry_point.mainfile_contents_re == TSST_HEADER_RE


def test_a_log_on_its_own_is_an_entry_with_the_whole_log(tmp_path):
    (tmp_path / '30112026').write_bytes(_HOUR_LOG)
    archive = EntryArchive(metadata=EntryMetadata(mainfile='30112026'))
    logger = CapturingLogger()
    tsst_parser_entry_point.load().parse(str(tmp_path / '30112026'), archive, logger)
    archive.data.normalize(archive, logger)
    assert isinstance(archive.data, TSSTLogEntry)
    assert archive.data.log.file == '30112026'
    assert archive.data.log.time[-1].to('s').magnitude == pytest.approx(59 * 60)
    assert [figure.label for figure in archive.data.figures] == [
        'TSST temperature: 30112026',
        'TSST pressure: 30112026',
        'TSST laser repetition rate: 30112026',
    ]


# The example logs, when they are there (not in the repository: too large)


@pytest.mark.skipif(not RAW_LOGS.is_dir(), reason='example TSST logs not present')
@pytest.mark.parametrize(
    ('name', 'channels', 'events'),
    [('30112026', 6, 0), ('test log file Tim', 48, 0), ('test-SPS.csv', 9, 94)],
)
def test_example_logs_are_read_whole(name, channels, events):
    if not (RAW_LOGS / name).is_file():
        pytest.skip(f'example TSST log {name} not present')
    warned = []
    with (RAW_LOGS / name).open('rb') as binary:
        frame = read_tsst(binary)
    log = TSSTLog.of(name, frame, warned.append)
    assert not warned
    assert len(frame.columns.drop([INSTANT, EVENT_COLUMN], errors='ignore')) == channels
    assert len(log.events) == events
    assert len(log.time) <= MAX_POINTS
    assert frame[INSTANT].is_monotonic_increasing
