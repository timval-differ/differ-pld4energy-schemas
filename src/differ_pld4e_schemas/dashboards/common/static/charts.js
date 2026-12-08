// @ts-check
import {displayName, parsePending} from './files.js';
import {el} from './dom.js';
import {formatNumber} from './util.js';

/*
 * Exported data files (e.g. RHEED ROI intensities, MIC curvature, LA-EDS
 * spectra) are plotted as soon as they are added, from the file in the browser;
 * once saved, from NOMAD on request. The field's `chart` (FILE_CHARTS in
 * common/in_situ_form.py) says how to read the file and what to plot. The NOMAD entry plots
 * the same data, and the PDF report (pdf.js) draws the same plots.
 */
export const SERIES_COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
export const CHART_POINTS = 1000;
const SVG = 'http://www.w3.org/2000/svg';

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

/* The mean of each block of samples, keeping at most `points`. */
export function blockMean(values, points) {
  const size = Math.ceil(values.length / points);
  if (size <= 1) return values;
  const means = [];
  for (let start = 0; start < values.length; start += size) {
    const block = values.slice(start, start + size);
    means.push(block.reduce((a, b) => a + b, 0) / block.length);
  }
  return means;
}

/* The plots of a chart definition: [{title, xTitle, xUnit, yTitle, x, series: [{name, values}]}]. */
export function chartPlots(chart, {header, columns}) {
  const name = (column) => column.split('(')[0].trim().toLowerCase();
  const x = blockMean(columns[0], CHART_POINTS);
  const plots = chart.plots.map((plot) => {
    let series;
    if (plot.prefix) {
      // One series per column named '<prefix> <rest>', e.g. 'Psi 60°' per angle.
      const prefix = `${plot.prefix.toLowerCase()} `;
      const matching = (header || []).map((h, index) => ({rest: name(h), index}))
        .filter(({rest}) => rest.startsWith(prefix))
        .map(({index}) => ({rest: header[index].split('(')[0].trim().slice(prefix.length), index}));
      series = matching.map(({rest, index}) => ({
        name: matching.length > 1 ? `${plot.name}, ${rest}` : plot.name, values: columns[index],
      }));
    } else if (plot.columns === null) {
      series = columns.slice(1).map((values, i) => ({name: plot.name.replace('{n}', i + 1), values}));
    } else {
      series = plot.columns.map((column, i) => {
        const index = (header || []).findIndex((h) => name(h) === column.toLowerCase());
        return index < 0 ? null : {name: plot.names[i], values: columns[index]};
      }).filter(Boolean);
    }
    // A series without a single number has nothing to draw.
    series = series.filter((s) => s.values.some(Number.isFinite))
      .map((s) => ({...s, values: blockMean(s.values, CHART_POINTS)}));
    return {title: plot.title, xTitle: chart.x_title, xUnit: chart.x_unit, yTitle: plot.y_title, x, series};
  }).filter((plot) => plot.series.length);
  if (!plots.length) throw new Error('none of the expected columns found');
  return plots;
}

function svgEl(tag, attrs, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
  node.append(...children);
  return node;
}

/* About `count` round tick values within min..max, or (outward) around it. */
export function niceTicks(min, max, count = 5, outward = false) {
  if (!(max > min)) return [min];
  const raw = (max - min) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((f) => f * power).find((s) => s >= raw);
  const ticks = [];
  const first = (outward ? Math.floor(min / step) : Math.ceil(min / step)) * step;
  const last = outward ? Math.ceil(max / step) * step : max;
  for (let v = first; v <= last + step * 1e-9; v += step) {
    ticks.push(Number(v.toPrecision(12)));
  }
  return ticks;
}

/*
 * A line chart of one plot (against the time, or the energy), with a crosshair tooltip. It is
 * drawn at the width it gets (and redrawn when that changes), so that its text
 * keeps the size of the page's text instead of being scaled with the chart.
 */
export function lineChart(plot, fileName) {
  const H = 300;
  const m = {left: 72, right: 20, top: 12, bottom: 52};
  const {x, series} = plot;
  const color = (i) => SERIES_COLORS[i % SERIES_COLORS.length];
  const all = series.flatMap((s) => s.values).filter(Number.isFinite);
  let [yMin, yMax] = [Math.min(...all), Math.max(...all)];
  if (yMin === yMax) [yMin, yMax] = [yMin - 1, yMax + 1];
  const yTicks = niceTicks(yMin, yMax, 5, true);
  [yMin, yMax] = [yTicks[0], yTicks[yTicks.length - 1]];
  const [xMin, xMax] = [x[0], x[x.length - 1]];
  const sy = (v) => H - m.bottom - ((v - yMin) / (yMax - yMin)) * (H - m.top - m.bottom);
  const tooltip = el('div', {class: 'chart-tooltip', hidden: true});

  const draw = (W) => {
    const sx = (v) => m.left + ((v - xMin) / (xMax - xMin || 1)) * (W - m.left - m.right);
    const svg = svgEl('svg', {width: W, height: H, viewBox: `0 0 ${W} ${H}`, class: 'chart-svg', role: 'img',
      'aria-label': `${plot.title} against ${plot.xTitle}, ${fileName}`});
    for (const t of yTicks) {
      svg.append(svgEl('line', {x1: m.left, x2: W - m.right, y1: sy(t), y2: sy(t), class: 'chart-grid'}),
        svgEl('text', {x: m.left - 8, y: sy(t), class: 'chart-tick', 'text-anchor': 'end', 'dominant-baseline': 'middle'},
          formatNumber(t)));
    }
    // About one x tick per 110 px.
    for (const t of niceTicks(xMin, xMax, Math.max(2, Math.floor((W - m.left - m.right) / 110)))) {
      svg.append(svgEl('line', {x1: sx(t), x2: sx(t), y1: H - m.bottom, y2: H - m.bottom + 5, class: 'chart-axis'}),
        svgEl('text', {x: sx(t), y: H - m.bottom + 20, class: 'chart-tick', 'text-anchor': 'middle'}, formatNumber(t)));
    }
    const middle = (m.top + H - m.bottom) / 2;
    svg.append(
      svgEl('line', {x1: m.left, x2: W - m.right, y1: H - m.bottom, y2: H - m.bottom, class: 'chart-axis'}),
      svgEl('text', {x: (m.left + W - m.right) / 2, y: H - 8, class: 'chart-label', 'text-anchor': 'middle'}, plot.xTitle),
      svgEl('text', {x: 16, y: middle, class: 'chart-label', 'text-anchor': 'middle',
        transform: `rotate(-90 16 ${middle})`}, plot.yTitle));
    series.forEach((s, i) => {
      let d = '';
      let pen = 'M';
      s.values.forEach((v, j) => {
        if (!Number.isFinite(v)) { pen = 'M'; return; }
        d += `${pen}${sx(x[j]).toFixed(1)} ${sy(v).toFixed(1)}`;
        pen = 'L';
      });
      svg.append(svgEl('path', {d, class: 'chart-line', stroke: color(i)}));
    });

    // Hover: a crosshair at the nearest time, a dot per series, and a tooltip.
    const cross = svgEl('line', {y1: m.top, y2: H - m.bottom, class: 'chart-cross', visibility: 'hidden'});
    const dots = series.map((s, i) => svgEl('circle', {r: 4, class: 'chart-dot', fill: color(i), visibility: 'hidden'}));
    const hit = svgEl('rect', {x: m.left, y: m.top, width: W - m.left - m.right, height: H - m.top - m.bottom,
      fill: 'transparent'});
    svg.append(cross, ...dots, hit);
    hit.addEventListener('pointerleave', () => {
      tooltip.hidden = true;
      for (const node of [cross, ...dots]) node.setAttribute('visibility', 'hidden');
    });
    hit.addEventListener('pointermove', (e) => {
      const px = e.clientX - svg.getBoundingClientRect().left;
      const time = xMin + ((px - m.left) / (W - m.left - m.right)) * (xMax - xMin);
      let j = x.findIndex((v) => v >= time);
      if (j < 0) j = x.length - 1;
      if (j > 0 && time - x[j - 1] < x[j] - time) j -= 1;
      cross.setAttribute('x1', sx(x[j]));
      cross.setAttribute('x2', sx(x[j]));
      cross.setAttribute('visibility', 'visible');
      series.forEach((s, i) => {
        const shown = Number.isFinite(s.values[j]);
        dots[i].setAttribute('visibility', shown ? 'visible' : 'hidden');
        if (shown) { dots[i].setAttribute('cx', sx(x[j])); dots[i].setAttribute('cy', sy(s.values[j])); }
      });
      tooltip.replaceChildren(el('div', {class: 'chart-tooltip-time'}, `${formatNumber(x[j])} ${plot.xUnit}`),
        ...series.map((s, i) => el('div', {class: 'chart-tooltip-row'},
          el('span', {class: 'chart-swatch', style: `background:${color(i)}`}),
          el('span', {}, s.name), el('span', {class: 'chart-tooltip-value'}, formatNumber(s.values[j])))));
      tooltip.hidden = false;
      tooltip.style.left = `${sx(x[j])}px`;
      tooltip.classList.toggle('flip', sx(x[j]) > W / 2);
    });
    return svg;
  };

  let width = 0;
  const frame = el('div', {class: 'chart-frame'}, draw(720), tooltip);
  new ResizeObserver(() => {
    const now = Math.round(frame.clientWidth);
    if (!now || now === width) return;
    width = now;
    tooltip.hidden = true;
    frame.firstChild.replaceWith(draw(Math.max(now, 320)));
  }).observe(frame);

  const legend = series.length > 1 ? el('div', {class: 'chart-legend'}, ...series.map((s, i) => el('span', {class: 'chart-key'},
    el('span', {class: 'chart-swatch', style: `background:${color(i)}`}), s.name))) : null;
  return el('figure', {class: 'chart'},
    el('figcaption', {}, el('span', {class: 'chart-title'}, plot.title), el('span', {class: 'muted small'}, fileName)),
    legend, frame);
}

/* Parsed plots by File (added here) or by path (saved in NOMAD), read once. */
const chartCache = new Map();

/*
 * Where a file of the form is read from: a file still to be uploaded
 * (`pendingFiles`, by id; see files.js) from the browser; a saved one from
 * NOMAD with `readRaw` (giving the file's bytes), from the upload the form's
 * files are in (`uploadId`). Null if neither has it.
 */
function fileSource(name, {pendingFiles, uploadId, readRaw}) {
  const token = parsePending(name);
  const file = token ? pendingFiles[token.id] : undefined;
  if (file) return {key: file, read: () => file.arrayBuffer()};
  if (uploadId) return {key: `${uploadId}/${name}`, read: () => readRaw(uploadId, name)};
  return null;
}

function cachedPlots(chart, {key, read}) {
  if (!chartCache.has(key)) {
    // Let a message show before a large file is parsed.
    const plots = new Promise((resolve) => setTimeout(resolve)).then(read)
      .then((bytes) => chartPlots(chart, readChartData(chart, decodeExport(bytes))));
    // A file that could not be read is tried again next time; the error
    // itself goes to whoever awaits the plots.
    plots.catch(() => chartCache.delete(key));
    chartCache.set(key, plots);
  }
  return chartCache.get(key);
}

/* The plots of one file of a field with a `chart`, read once (see fileSource for `sources`). */
export function filePlots(chart, name, sources) {
  const source = fileSource(name, sources);
  if (!source) return Promise.reject(new Error('the file is neither in this browser nor saved in NOMAD'));
  return cachedPlots(chart, source);
}

async function plotFile(box, chart, source, fileName) {
  box.replaceChildren(el('span', {class: 'muted small'}, `Reading ${fileName}…`));
  try {
    const plots = await cachedPlots(chart, source);
    box.replaceChildren(...plots.map((plot) => lineChart(plot, fileName)));
  } catch (error) {
    box.replaceChildren(el('span', {class: 'chart-error'}, `Could not plot ${fileName}: ${error.message}`));
  }
}

/*
 * The charts of the files of a field, redrawn only when its files change. A
 * file still to be uploaded is plotted straight away; a saved one on request
 * (see fileSource for `sources`).
 */
export function renderFileCharts(r, value, sources) {
  const files = value || [];
  const pending = files.map((name) => {
    const token = parsePending(name);
    return token ? sources.pendingFiles[token.id] : undefined;
  });
  const key = files.join('|') + '|' + pending.map(Boolean).join();
  if (r.charts.dataset.key === key) return;
  r.charts.dataset.key = key;
  r.charts.replaceChildren(...files.map((name, index) => {
    const fileName = displayName(name);
    const box = el('div', {class: 'file-chart'});
    const source = fileSource(name, sources);
    if (!source) return box;
    const plot = () => plotFile(box, r.field.chart, source, fileName);
    if (pending[index] || chartCache.has(source.key)) plot();
    else box.append(el('button', {type: 'button', class: 'btn btn-text', onclick: plot}, `Plot ${fileName}`));
    return box;
  }));
}
