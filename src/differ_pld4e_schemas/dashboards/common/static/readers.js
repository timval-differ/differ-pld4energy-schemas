// @ts-check
/*
 * Reading the exported data files the page plots (see charts.js), as the
 * schema reads them in Python: text exports and LA-EDS .sp0 spectra as
 * in_situ/, SE CompleteEASE exports as woollam.py.
 */

/*
 * The text of an exported file from its bytes, as in_situ.decode_export does:
 * UTF-8 or UTF-16 with a byte order mark, else UTF-8, else Windows-1252.
 * @param {ArrayBuffer | Uint8Array} data
 */
export function decodeExport(data) {
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  const starts = (...mark) => mark.every((b, i) => bytes[i] === b);
  if (starts(0xef, 0xbb, 0xbf)) return new TextDecoder('utf-8').decode(bytes.subarray(3));
  if (starts(0xff, 0xfe)) return new TextDecoder('utf-16le').decode(bytes.subarray(2));
  if (starts(0xfe, 0xff)) return new TextDecoder('utf-16be').decode(bytes.subarray(2));
  try {
    return new TextDecoder('utf-8', {fatal: true}).decode(bytes);
  } catch (e) {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

/* '1,5' or '1,5e3': a decimal comma (in a file not separated by commas). */
const DECIMAL_COMMA = /^[-+]?\d+,\d+(?:[eE][-+]?\d+)?$/;
const DECIMAL_POINT = /^[-+]?\d*\.\d+(?:[eE][-+]?\d+)?$/;

/* Header (or null) and columns of an exported text file, as in in_situ.read_columns. */
export function readColumns(text, delimiter) {
  let header = null;
  let columns = null;
  const lines = text.split(/\r\n|\r|\n/);
  const split = (line) => (delimiter ? line.split(delimiter).map((p) => p.trim()) : line.trim().split(/\s+/));
  // Decimal commas only in a file whose numbers have no decimal point (mirror in_situ.read_columns).
  const commas = delimiter !== ',' && !lines.some((line) => split(line).some((p) => DECIMAL_POINT.test(p)));
  for (let number = 1; number <= lines.length; number++) {
    const line = lines[number - 1];
    if (!line.trim()) continue;
    let parts = split(line);
    if (commas) parts = parts.map((p) => (DECIMAL_COMMA.test(p) ? p.replace(',', '.') : p));
    const values = parts.map((p) => (p === '' ? NaN : Number(p)));
    if (values.some(Number.isNaN)) {
      if (columns) throw new Error(`line ${number} is not numbers`);
      header = parts;
      continue;
    }
    if (!columns) columns = values.map(() => []);
    if (values.length !== columns.length) {
      throw new Error(`line ${number} has ${values.length} columns instead of ${columns.length}`);
    }
    values.forEach((v, i) => columns[i].push(v));
  }
  if (!columns || columns.length < 2) throw new Error('no columns of data found');
  return {header, columns};
}

/* A number of an .sp0 header line, or NaN. */
const sp0Number = (text) => (text.trim() === '' ? NaN : Number(text));

/*
 * Energy (keV) and counts of an Iridium .sp0 spectrum, read as laeds_tools'
 * parse_sp0_bytes and in_situ.LAEDSSpectrum.read do: after the two lines of
 * settings, "key",value lines (some in ***Block*** sections), then one count
 * per channel. E = CalZero + channel * CalGain, in eV.
 */
export function readSp0(text) {
  const lines = text.split(/\r\n|\r|\n/);
  if (!lines[0].startsWith('Iridium')) throw new Error('not an Iridium .sp0 file');
  const first = lines.findIndex((line) => line.startsWith('"'));
  if (first < 0 || first + 1 >= lines.length) throw new Error('settings rows not found');
  // Without prototypes: the keys come from the file (e.g. "***__proto__***").
  const blocks = Object.create(null);
  const parameters = Object.create(null);
  let block = null;
  let i = first + 2;
  for (; i < lines.length && lines[i].startsWith('"'); i++) {
    const [, key, value] = /^"([^"]*)",?(.*)$/.exec(lines[i]) || [];
    if (key === undefined) throw new Error(`line ${i + 1} is not "key",value`);
    if (key.startsWith('***End')) block = null;
    else if (key.startsWith('***')) block = blocks[key.replace(/\*/g, '')] ??= Object.create(null);
    else (block || parameters)[key] = sp0Number(value);
  }
  const counts = [];
  for (; i < lines.length; i++) {
    if (!lines[i].trim()) continue;
    if (!/^\s*[-+]?\d+\s*$/.test(lines[i])) throw new Error(`line ${i + 1} is not a count`);
    counts.push(Number(lines[i]));
  }
  if (!counts.length) throw new Error('no counts in the file');
  const channels = parameters['Number of Channels'];
  if (channels !== undefined && channels !== counts.length) {
    throw new Error(`header says ${channels} channels but found ${counts.length} counts`);
  }
  const calibration = blocks.EnergyCalibrationInformation || Object.create(null);
  const gain = 'CalGain' in calibration ? calibration.CalGain : parameters['eV per Channel'];
  if (!Number.isFinite(gain)) throw new Error('no energy calibration (CalGain) in the header');
  const zero = Number.isFinite(calibration.CalZero) ? calibration.CalZero : 0;
  return {
    header: ['Energy (keV)', 'Counts'],
    columns: [counts.map((_, channel) => (zero + channel * gain) / 1000), counts],
  };
}

/* The wavelength unit of a CompleteEASE export, in nm (as woollam._WAVELENGTH_UNITS). */
const WOOLLAM_UNITS = {nm: 1, angstroms: 0.1, angstrom: 0.1, um: 1000};
/* A byte order mark at the start of a line. */
const BOM = new RegExp('^' + String.fromCharCode(0xfeff));

/*
 * Wavelength (nm) and, per angle of incidence, Psi and Delta (degree) of a
 * J.A. Woollam CompleteEASE export (.dat), read as woollam.read_woollam_dat
 * does: a title, the VASEmethod[...] line, the wavelength unit, then tab
 * separated rows. Psi/Delta rows are tagged 'E' (CompleteEASE 6) or not
 * (CompleteEASE 4); other rows (dPolE, uR, ...) are not plotted.
 */
export function readWoollam(text) {
  const lines = text.split(/\r\n|\r|\n/);
  const method = lines.slice(0, 5).findIndex((line) => line.replace(BOM, '').trim().startsWith('VASEmethod['));
  if (method < 0) throw new Error('not a CompleteEASE export (no VASEmethod[...] line)');
  const unit = (lines[method + 1] || '').trim();
  const scale = WOOLLAM_UNITS[unit.toLowerCase()];
  if (scale === undefined) {
    throw new Error(`line ${method + 2}: spectral unit '${unit}' is not supported (nm, Angstroms or um)`);
  }
  const number = (p) => (p === '' ? NaN : Number(p));
  // Psi and Delta by wavelength, per angle, in the order of the file.
  const byAngle = new Map();
  for (let i = method + 2; i < lines.length; i++) {
    const parts = lines[i].split('\t').map((p) => p.trim());
    if (parts[0] === '') continue;
    if (parts[0] === 'E') parts.shift();
    else if (!Number.isFinite(number(parts[0]))) continue;
    const values = parts.slice(0, 6).map(number);
    if (values.length < 6 || !values.every(Number.isFinite)) throw new Error(`line ${i + 1}: expected 6 numbers`);
    const [wavelength, angle, psi, delta] = values;
    // As woollam._check_axes: spectra on such an axis could not be placed.
    if (wavelength <= 0) throw new Error(`line ${i + 1}: wavelength ${wavelength} is not positive`);
    if (!(angle > 0 && angle < 90)) {
      throw new Error(`line ${i + 1}: angle of incidence ${angle} degree is not between 0 and 90`);
    }
    if (!byAngle.has(angle)) byAngle.set(angle, new Map());
    const rows = byAngle.get(angle);
    if (rows.has(wavelength)) throw new Error(`the wavelength ${wavelength} appears twice at ${angle} degree`);
    rows.set(wavelength, [psi, delta]);
  }
  if (!byAngle.size) throw new Error('no Psi/Delta rows');
  const angles = [...byAngle.keys()].sort((a, b) => a - b);
  // The wavelengths in the order of the first angle; the others are matched to them.
  const wavelengths = [...byAngle.get(angles[0]).keys()];
  const header = ['Wavelength (nm)'];
  const columns = [wavelengths.map((w) => w * scale)];
  for (const angle of angles) {
    const rows = byAngle.get(angle);
    if (rows.size !== wavelengths.length || !wavelengths.every((w) => rows.has(w))) {
      throw new Error(`the angles ${angles[0]} and ${angle} degree do not have the same wavelengths`);
    }
    header.push(`Psi ${angle}° (°)`, `Delta ${angle}° (°)`);
    columns.push(wavelengths.map((w) => rows.get(w)[0]), wavelengths.map((w) => rows.get(w)[1]));
  }
  return {header, columns};
}

/* Header and columns of a file's text, in the chart's `format`. */
export function readChartData(chart, text) {
  if (chart.format === 'sp0') return readSp0(text);
  if (chart.format === 'woollam') return readWoollam(text);
  return readColumns(text, chart.delimiter);
}

/*
 * The quantity name of a TSST channel from its header, as tsst.format.column_key
 * does (mirror), e.g. 'Pressure: Main (setpoint)' -> 'pressure_main_setpoint';
 * `spelling` corrects TSST's spelling ({wrong: right}, from the chart).
 */
export function columnKey(header, spelling = {}) {
  let key = header.toLowerCase().replace(/[^0-9a-z]+/g, '_').replace(/^_+|_+$/g, '');
  for (const [wrong, right] of Object.entries(spelling)) key = key.replaceAll(wrong, right);
  return key;
}

/* The date and time that start a row of a TSST log: DD/MM/YYYY,HH:MM:SS.ffffff. */
const TSST_ROW = /^(\d{1,2})\/(\d{1,2})\/(\d{4}),(\d{1,2}):(\d{2}):(\d{2})\.(\d{1,6}),/;
/* Bytes decoded at a time: a log can be hundreds of MB, too long for one string. */
const TSST_CHUNK = 1 << 22;

/* The time of a row on the lab clock, as milliseconds (as values.runWindow); NaN if unreadable. */
function tsstClock(line) {
  const match = TSST_ROW.exec(line);
  if (!match) return NaN;
  const [day, month, year, hour, minute, second] = match.slice(1, 7).map(Number);
  return Date.UTC(year, month - 1, day, hour, minute, second) + Number(`0.${match[7]}`) * 1000;
}

/*
 * The channels of a TSST log the chart plots (`chart.channels`: by quantity
 * name, the scale and offset to the unit of its axis), within `window` (lab
 * clock milliseconds; null or a null end: open), as tsst.reader.read_tsst and
 * crop read it: rows whose time cannot be read are left out, values that are
 * not numbers are gaps. The time is in seconds from the first row read; the
 * events (`chart.event_column`) are {x: that time, clock, text}. Times
 * are compared on the lab clock: across a change of the clock, the times of
 * the page are an hour off those of the entry. `chunk`: the bytes decoded at a
 * time.
 */
export function readTsst(data, chart, window = null, chunk = TSST_CHUNK) {
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  const decoder = new TextDecoder('utf-8');
  let wanted = null; // [{index, scale, offset, values}] once the header is read
  let eventIndex = -1; // the column of the events, if the log has one
  const times = [];
  const events = [];
  const row = (line) => {
    if (!line.trim()) return;
    if (!wanted) {
      const header = line.split(',');
      if (header[0] !== 'Date' || header[1] !== 'Time') throw new Error('not a TSST log: it does not start with "Date,Time,"');
      wanted = Object.entries(chart.channels).map(([key, {scale, offset}]) => ({
        key, scale, offset, values: [], index: header.findIndex((h) => columnKey(h, chart.spelling) === key),
      })).filter(({index}) => index > 1);
      eventIndex = chart.event_column ? header.indexOf(chart.event_column) : -1;
      return;
    }
    const clock = tsstClock(line);
    if (Number.isNaN(clock) || (window && (clock < window.start || (window.end !== null && clock > window.end)))) return;
    const parts = line.split(',');
    times.push(clock);
    for (const channel of wanted) {
      const text = (parts[channel.index] ?? '').trim();
      channel.values.push(text === '' ? NaN : Number(text) * channel.scale + channel.offset);
    }
    // An event is free text: its commas split it over the columns that follow.
    const event = eventIndex > 1 ? parts.slice(eventIndex).join(',').trim() : '';
    if (event) events.push({clock, text: event});
  };
  let rest = '';
  for (let at = 0; at < bytes.length; at += chunk) {
    const lines = (rest + decoder.decode(bytes.subarray(at, at + chunk), {stream: true})).split(/\r\n|\r|\n/);
    rest = lines.pop();
    lines.forEach(row);
  }
  row(rest + decoder.decode());
  if (!wanted) throw new Error('the file is empty');
  if (!times.length) throw new Error(window ? 'no rows within the run' : 'no rows with a date and time');
  return {
    header: ['Time (s)', ...wanted.map(({key}) => key)],
    columns: [times.map((t) => (t - times[0]) / 1000), ...wanted.map(({values}) => values)],
    events: events.map((event) => ({...event, x: (event.clock - times[0]) / 1000})),
  };
}

/* Header and columns of a file's bytes, in the chart's `format`, within the run's `window` (TSST logs). */
export function readFileData(chart, bytes, window = null) {
  if (chart.format === 'tsst') return readTsst(bytes, chart, window);
  return readChartData(chart, decodeExport(bytes));
}
