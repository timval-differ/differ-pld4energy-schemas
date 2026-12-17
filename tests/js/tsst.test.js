// Tests of the TSST log charts (static/readers.js readTsst, static/charts.js),
// with the chart definition of the PLD logbook and the example log in
// tests/data/exports/TSST. Run with `npm test`.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {describe, test} from 'node:test';

import {
  blockMax, blockMean, chartPlots, yScale,
} from '../../src/differ_pld4e_schemas/dashboards/common/static/charts.js';
import {filePlots} from '../../src/differ_pld4e_schemas/dashboards/common/static/file-charts.js';
import {
  eventClock, eventParts, eventsNear, xRange,
} from '../../src/differ_pld4e_schemas/dashboards/common/static/chart-events.js';
import {makePdf} from '../../src/differ_pld4e_schemas/dashboards/common/static/pdf.js';
import {columnKey, readTsst} from '../../src/differ_pld4e_schemas/dashboards/common/static/readers.js';
import {runWindow} from '../../src/differ_pld4e_schemas/dashboards/common/static/values.js';

const parity = JSON.parse(readFileSync(new URL('./fixtures/parity.json', import.meta.url), 'utf8'));
const TSST_CHART = parity.pld.spec.sections.flatMap((s) => s.fields || []).find((f) => f.chart?.format === 'tsst').chart;
// 22/10/2026 09:00:00.231 to 11:00:00.231, a row every 30 s; at 10:30 the
// setpoint goes from 20 to 700 °C and the pressure from 1.9e-8 to 0.1 mbar.
const LOG = readFileSync(new URL('../data/exports/TSST/22102026', import.meta.url));
const bytes = (text) => new TextEncoder().encode(text);
const clock = (hour, minute) => Date.UTC(2026, 9, 22, hour, minute);
const RUN = {start: clock(9, 15), end: clock(10, 40)};
/* The columns of readTsst by name: the time, and the channels the log has. */
const byName = ({header, columns}) => Object.fromEntries(header.map((h, i) => [h, columns[i]]));

// Every channel TSST logs (the header of the full example log, as test_tsst.ALL_CHANNELS).
const ALL_CHANNELS = 'Date,Time,Temp: Output power,Temp: Main (setpoint),Temp: Main (reading),'
  + 'Pyro: Control,Pyro: Control emissivity,HX,HY,HZ,HT,Shutter,HS,TX,TY,TZ,TS,'
  + 'Pressure: Main,Pressure: Loadlock Main,Pressure: RHEED,Pressure: Foreline,'
  + 'Pressure: Process,Pressure: Loadlock foreline,Pressure: Main mode,'
  + 'Pressure: Main setpoint,MFC: N2 (setpoint),MFC: N2 (reading),'
  + 'MFC: Ar (setpoint),MFC: Ar (reading),MFC: O2 (setpoint),MFC: O2 (reading),'
  + 'Gas Valve 1,Gas Valve 2,Gas Valve 3,Gas Valve 4,Gas Valve 5,Gas Valve 6,'
  + 'Gas Valve 7,Transfer Valve,Turbo: Main current,Turbo: Main speed,'
  + 'Turbo: Loadlock speed,Turbo: Loadlock current,Turbo: RHEED speed,'
  + 'Turbo: RHEED current,Abblation laser on,Abblation laser pulse counter,'
  + 'Abblation laser repetition rate,In position,Safe to operate';

describe('reading TSST logs (as tsst.reader.read_tsst and crop)', () => {
  test('the rows within the run, in the units of the axes', () => {
    const read = readTsst(LOG, TSST_CHART, RUN);
    assert.equal(read.header[0], 'Time (s)');
    assert.deepEqual(read.header.slice(1).sort(), ['ablation_laser_repetition_rate', 'pressure_main', 'temp_main_setpoint']);
    const {
      'Time (s)': time, temp_main_setpoint: temperature, pressure_main: pressure, ablation_laser_repetition_rate: rate,
    } = byName(read);
    // 09:15:00.231 to 10:39:30.231: the row at 10:40:00.231 is after the end.
    assert.equal(time.length, 170);
    assert.equal(time[0], 0);
    assert.equal(time.at(-1), 169 * 30);
    assert.deepEqual([temperature[0], temperature.at(-1)], [293.15, 973.15]);
    assert.ok(Math.abs(pressure[0] - 1.9e-6) < 1e-18);
    assert.ok(Math.abs(pressure.at(-1) - 10) < 1e-9);
    assert.ok(rate.every((v) => v === 2));
  });

  test('the whole log without a run, and to its end without an end of the run', () => {
    assert.equal(readTsst(LOG, TSST_CHART).columns[0].length, 241);
    assert.equal(readTsst(LOG, TSST_CHART, {start: RUN.start, end: null}).columns[0].length, 241 - 30);
  });

  test('every channel the chart plots is named as in the header of the log', () => {
    const keys = ALL_CHANNELS.split(',').map((h) => columnKey(h, TSST_CHART.spelling));
    assert.deepEqual(Object.keys(TSST_CHART.channels).filter((key) => !keys.includes(key)), []);
    assert.equal(columnKey('Abblation laser pulse counter', TSST_CHART.spelling), 'ablation_laser_pulse_counter');
    assert.equal(columnKey('Pressure: Main (setpoint)'), 'pressure_main_setpoint');
  });

  test('a cut-off line or a value that is not a number does not lose the log', () => {
    const text = 'Date,Time,Temp: Main (setpoint),Pressure: Main\r\n'
      + '22/10/2026,09:00:00.000,20,1e-8\r\n'
      + '22/10/2026,09:00:01.000,,oops\r\n'
      + '22/10/2026,09:00:0';
    const {
      'Time (s)': time, temp_main_setpoint: temperature, pressure_main: pressure,
    } = byName(readTsst(bytes(text), TSST_CHART));
    assert.deepEqual(time, [0, 1]);
    assert.deepEqual(temperature, [293.15, NaN]);
    assert.ok(Number.isNaN(pressure[1]));
  });

  test('a line or a character split between the parts decoded is read whole', () => {
    // A CR at the end of one part and its LF at the start of the next; a ° split in two.
    const text = 'Date,Time,Temp: Main (setpoint) °,Pressure: Main\r\n'
      + '22/10/2026,09:00:00.000,20,1e-8\r\n22/10/2026,09:00:01.000,700,0.1\r\n';
    const whole = byName(readTsst(bytes(text), TSST_CHART));
    for (const chunk of [1, 7, 31, 32, 33, 49]) {
      assert.deepEqual(byName(readTsst(bytes(text), TSST_CHART, null, chunk)), whole, `chunk ${chunk}`);
    }
    assert.deepEqual(whole.temp_main_setpoint, [293.15, 973.15]);
    assert.deepEqual(whole.pressure_main, [1e-6, 10]);
  });

  test('another file, an empty one or one without rows in the run is refused', () => {
    assert.throws(() => readTsst(bytes('Time;ROI 1\n0;1\n'), TSST_CHART), /not a TSST log/);
    assert.throws(() => readTsst(bytes(''), TSST_CHART), /empty/);
    assert.throws(() => readTsst(bytes('Date,Time,HX\n2026-10-22,09:00:00.000,1\n'), TSST_CHART), /no rows with a date/);
    const later = {start: clock(12, 0), end: clock(13, 0)};
    assert.throws(() => readTsst(LOG, TSST_CHART, later), /no rows within the run/);
  });
});

describe('the run on the lab clock (values.runWindow)', () => {
  test('from the start of the run to the latest end of its steps', () => {
    const steps = [{start_time: '09:20', end_time: '10:00'}, {start_time: '10:05', end_time: '10:40'}, {}];
    assert.deepEqual(runWindow({run: {date: '2026-10-22', time: '09:15'}, steps}), RUN);
  });

  test('a step past midnight ends on the next day; without a step end, the end is open', () => {
    const night = runWindow({run: {date: '2026-10-22', time: '23:30'}, steps: [{start_time: '23:40', end_time: '00:10'}]});
    assert.equal(night.end, Date.UTC(2026, 9, 23, 0, 10));
    assert.deepEqual(runWindow({run: {date: '2026-10-22', time: '09:15'}}), {start: RUN.start, end: null});
    assert.equal(runWindow({run: {time: '09:15'}}), null);
    assert.equal(runWindow({}), null);
  });
});

describe('the TSST charts', () => {
  test('the plots of the log, pressure on a log axis', () => {
    const plots = chartPlots(TSST_CHART, readTsst(LOG, TSST_CHART, RUN));
    assert.deepEqual(plots.map(({title, yTitle, yLog}) => [title, yTitle, yLog]), [
      ['TSST temperature', 'Temperature (K)', false],
      ['TSST pressure', 'Pressure (Pa)', true],
      ['TSST laser repetition rate', 'Repetition rate (Hz)', false],
    ]);
    assert.deepEqual(plots[1].series.map((s) => s.name), ['Pressure main']);
  });

  test('a saved log is read once per run window, the rows of the run only', async () => {
    let reads = 0;
    const sources = (window) => ({
      pendingFiles: {}, uploadId: 'upload-tsst', runWindow: window, readRaw: async () => { reads += 1; return LOG; },
    });
    const [cropped, again] = await Promise.all([RUN, RUN].map((w) => filePlots(TSST_CHART, '22102026', sources(w))));
    assert.equal(cropped, again);
    assert.equal(reads, 1);
    const whole = await filePlots(TSST_CHART, '22102026', sources(null));
    assert.equal(reads, 2);
    assert.ok(whole[0].x.at(-1) > cropped[0].x.at(-1));
  });

  test('pulses keep their largest count, not a mean, when a block is reduced', () => {
    assert.deepEqual(blockMax([0, 0, 1, 0, NaN, NaN], 3), [0, 1, NaN]);
    assert.deepEqual(blockMean([0, 0, 1, 0], 2), [0, 0.5]);
    // As in_situ.block_mean: a gap does not blank its block.
    assert.deepEqual(blockMean([1, NaN, 3, NaN, NaN, 5], 3), [1, 3, 5]);
    assert.deepEqual(blockMean([NaN, NaN, 2, 4], 2), [NaN, 3]);
  });

  test('a log axis runs by decades and leaves out values that are not positive', () => {
    const scale = yScale({yLog: true, series: [{values: [2e-6, 0, -1, 30, NaN]}]});
    assert.deepEqual(scale.ticks, [1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1, 10, 100]);
    assert.equal(scale.at(1e-6), 0);
    assert.equal(scale.at(100), 1);
    assert.ok(Number.isNaN(scale.at(0)));
    // One decade at least, and a linear axis when nothing is positive.
    assert.deepEqual(yScale({yLog: true, series: [{values: [2, 3]}]}).ticks, [1, 10]);
    assert.ok(yScale({yLog: true, series: [{values: [0, -2]}]}).ticks.includes(0));
  });

  test('the PDF draws a log axis, broken where a value is not positive', async () => {
    const chart = {
      kind: 'chart', title: 'TSST pressure', caption: '22102026', xTitle: 'Time (s)', yTitle: 'Pressure (Pa)',
      yLog: true, x: [0, 1, 2, 3], series: [{name: 'Pressure main', values: [1e-6, 1e-5, 0, 10]}],
    };
    const pdf = await makePdf([chart], 'Logbook').text();
    assert.ok(!/NaN|Infinity|undefined/.test(pdf));
    const [, path] = /RG 0\.8 w 1 j 1 J\n([\s\S]*?)S/.exec(pdf);
    assert.deepEqual(path.trim().split('\n').map((op) => op.split(' ')[2]), ['m', 'l', 'm']);
    // The decades between 1e-6 and 10 are lines across the plot.
    assert.equal([...pdf.matchAll(/0\.88 G 0\.4 w /g)].length, 8);
  });
});

// A log with events (as the SPS logs): free text without quotes, its commas
// spread over more columns than the header has (as test_tsst.EVENT_ROWS).
const VALVE_EVENT = 'Valve control main  Control mode:1,Set point:0.00,Reading:0.00';
const EVENT_LOG = bytes('Date,Time,Pressure: Main,Event\n'
  + `22/10/2026,09:14:29.630,6.4e-3,${VALVE_EVENT}\n`
  + '22/10/2026,09:14:30.630,6.5e-3,\n'
  + '22/10/2026,09:14:31.630,6.6e-3, HS enable spin HS enable spin:1 \n'
  + '22/10/2026,09:14:32.630,6.7e-3,Venting\n');
const at = (second) => Date.UTC(2026, 9, 22, 9, 14, second, 630);

describe('the events of a TSST log (as tsst.sections.TSSTLog.events)', () => {
  test('are read whole, with their commas, at their times', () => {
    const {events, columns} = readTsst(EVENT_LOG, TSST_CHART);
    assert.equal(TSST_CHART.event_column, 'Event');
    assert.deepEqual(events, [
      {clock: at(29), text: VALVE_EVENT, x: 0},
      {clock: at(31), text: 'HS enable spin HS enable spin:1', x: 2},
      {clock: at(32), text: 'Venting', x: 3},
    ]);
    // The rows of events are rows of the channels as well.
    assert.deepEqual(columns[0], [0, 1, 2, 3]);
    const window = {start: at(30), end: at(31)};
    assert.deepEqual(readTsst(EVENT_LOG, TSST_CHART, window).events.map(({text}) => text), ['HS enable spin HS enable spin:1']);
    assert.deepEqual(readTsst(LOG, TSST_CHART).events, []);
  });

  test('are marked on every plot of the log', () => {
    const plots = chartPlots(TSST_CHART, readTsst(EVENT_LOG, TSST_CHART));
    assert.ok(plots.length);
    for (const plot of plots) {
      assert.deepEqual(plot.events.map(({x}) => x), [0, 2, 3]);
      assert.equal(plot.eventParts, TSST_CHART.event_parts_shown);
    }
  });

  test('of the first and last rows of a long log stay on its plots', () => {
    // More rows than a chart has points: the points are block means, inside the first and last row.
    const rows = Array.from({length: 5000}, (_, n) => {
      const time = new Date(Date.UTC(2026, 9, 22, 9, 0, n));
      const clockText = [time.getUTCHours(), time.getUTCMinutes(), time.getUTCSeconds()]
        .map((v) => String(v).padStart(2, '0')).join(':');
      const event = n === 0 ? 'Start' : n === 4999 ? 'Stop' : '';
      return `22/10/2026,${clockText}.000,1e-3,${event}`;
    });
    const [plot] = chartPlots(TSST_CHART, readTsst(bytes(`Date,Time,Pressure: Main,Event\n${rows.join('\n')}\n`), TSST_CHART));
    assert.ok(plot.x[0] > 0 && plot.x.at(-1) < 4999);
    assert.deepEqual(plot.events.map(({text}) => text), ['Start', 'Stop']);
    assert.deepEqual(xRange(plot), [0, 4999]);
  });

  test('close together show the first few in a tooltip, and how many more', () => {
    const events = [0, 1, 2, 3, 4, 100].map((x) => ({x, clock: at(29), text: `Event ${x}`}));
    const near = eventsNear(events, 2, (x) => x);
    assert.deepEqual(near.shown.map(({x}) => x), [0, 1, 2]);
    assert.equal(near.more, 2);
    assert.deepEqual(eventsNear(events, 50, (x) => x), {shown: [], more: 0});
  });

  test('show their time on the lab clock and their first parts, one a line', () => {
    const [event] = readTsst(EVENT_LOG, TSST_CHART).events;
    assert.equal(eventClock(event), '09:14:29');
    assert.deepEqual(eventParts(event, 8), ['Valve control main  Control mode:1', 'Set point:0.00', 'Reading:0.00']);
    const gases = Array.from({length: 16}, (_, n) => `Setpoint Gas ${n + 1}:0.00`);
    assert.deepEqual(eventParts({text: gases.join(',')}, 8), [...gases.slice(0, 8), '…']);
  });

  test('are drawn across the plot in the PDF', async () => {
    const chart = {
      kind: 'chart', title: 'TSST pressure', caption: 'sps', xTitle: 'Time (s)', yTitle: 'Pressure (Pa)',
      yLog: true, x: [0, 1, 2, 3], series: [{name: 'Pressure main', values: [1e-6, 1e-5, 1e-4, 1e-3]}],
      events: [{x: 1, clock: at(30), text: 'Venting'}, {x: 2, clock: at(31), text: 'Pumping'}],
    };
    const pdf = await makePdf([chart], 'Logbook').text();
    assert.ok(!/NaN|Infinity|undefined/.test(pdf));
    assert.equal([...pdf.matchAll(/0\.55 G 0\.5 w \[1\.5 2\] 0 d/g)].length, 2);
    const plain = await makePdf([{...chart, events: undefined}], 'Logbook').text();
    assert.ok(!plain.includes('[1.5 2] 0 d'));
  });
});
