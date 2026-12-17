// @ts-check
import {displayName, parsePending} from './files.js';
import {el} from './dom.js';
import {EVENT_MARK, eventClock, eventParts, eventsNear, xRange} from './chart-events.js';
import {formatNumber} from './util.js';
import {readFileData} from './readers.js';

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

/* `reduce` of each block of samples, keeping at most `points`. */
function blocks(values, points, reduce) {
  const size = Math.ceil(values.length / points);
  if (size <= 1) return values;
  const reduced = [];
  for (let start = 0; start < values.length; start += size) reduced.push(reduce(values.slice(start, start + size)));
  return reduced;
}

/*
 * The mean of the numbers of each block of samples, keeping at most `points`,
 * as in_situ.block_mean (NaN for a block without one).
 */
export function blockMean(values, points) {
  return blocks(values, points, (block) => {
    const numbers = block.filter(Number.isFinite);
    return numbers.length ? numbers.reduce((a, b) => a + b, 0) / numbers.length : NaN;
  });
}

/*
 * The largest number of each block of samples, keeping at most `points`: for
 * states and counters, as in_situ.block_max (NaN for a block without one).
 */
export function blockMax(values, points) {
  return blocks(values, points, (block) => {
    const numbers = block.filter(Number.isFinite);
    return numbers.length ? Math.max(...numbers) : NaN;
  });
}

/* How a plot's `reduce` averages a block of samples (FILE_CHARTS). */
const REDUCERS = {mean: blockMean, max: blockMax};

/*
 * The plots of a chart definition: [{title, xTitle, xUnit, yTitle, yLog, x,
 * series: [{name, values}], events, eventParts}]; `yLog` plots on a logarithmic
 * axis; `events` (of a TSST log, see chart-events.js) are marked on each plot.
 */
export function chartPlots(chart, {header, columns, events = []}) {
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
    const reduce = REDUCERS[plot.reduce || 'mean'];
    series = series.map((s) => ({...s, values: reduce(s.values, CHART_POINTS)}))
      .filter((s) => s.values.some(Number.isFinite));
    return {
      title: plot.title, xTitle: chart.x_title, xUnit: chart.x_unit, yTitle: plot.y_title, yLog: Boolean(plot.y_log), x, series,
      events, eventParts: chart.event_parts_shown,
    };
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
 * The y axis of a plot (see chartPlots), for the page and the PDF: its ticks,
 * and where a value falls on it (`at`: 0 at the bottom, 1 at the top, NaN off
 * the axis). Linear, or by decades with `yLog` (as the schema's figures),
 * where values that are not positive are left out.
 */
export function yScale({series, yLog}) {
  const finite = series.flatMap((s) => s.values).filter(Number.isFinite);
  const positive = finite.filter((v) => v > 0);
  if (yLog && positive.length) {
    const low = Math.floor(Math.log10(Math.min(...positive)));
    let high = Math.ceil(Math.log10(Math.max(...positive)));
    if (high === low) high += 1;
    const ticks = [];
    for (let k = low; k <= high; k++) ticks.push(Number(`1e${k}`));
    return {ticks, at: (v) => (v > 0 ? (Math.log10(v) - low) / (high - low) : NaN)};
  }
  let [min, max] = [Math.min(...finite), Math.max(...finite)];
  if (min === max) [min, max] = [min - 1, max + 1];
  const ticks = niceTicks(min, max, 5, true);
  [min, max] = [ticks[0], ticks[ticks.length - 1]];
  return {ticks, at: (v) => (v - min) / (max - min)};
}

/*
 * A line chart of one plot (against the time, or the energy), with a crosshair tooltip. It is
 * drawn at the width it gets (and redrawn when that changes), so that its text
 * keeps the size of the page's text instead of being scaled with the chart.
 */
export function lineChart(plot, fileName) {
  const H = 300;
  const m = {left: 72, right: 20, top: 12, bottom: 52};
  const {x, series, events = []} = plot;
  const color = (i) => SERIES_COLORS[i % SERIES_COLORS.length];
  const scale = yScale(plot);
  const [xMin, xMax] = xRange(plot);
  const sy = (v) => H - m.bottom - scale.at(v) * (H - m.top - m.bottom);
  // A value off the axis (e.g. 0 on a log axis) is a gap, as a missing one.
  const drawn = (v) => Number.isFinite(sy(v));
  const tooltip = el('div', {class: 'chart-tooltip', hidden: true});

  const draw = (W) => {
    const sx = (v) => m.left + ((v - xMin) / (xMax - xMin || 1)) * (W - m.left - m.right);
    const svg = svgEl('svg', {width: W, height: H, viewBox: `0 0 ${W} ${H}`, class: 'chart-svg', role: 'img',
      'aria-label': `${plot.title} against ${plot.xTitle}, ${fileName}`});
    for (const t of scale.ticks) {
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
        if (!drawn(v)) { pen = 'M'; return; }
        d += `${pen}${sx(x[j]).toFixed(1)} ${sy(v).toFixed(1)}`;
        pen = 'L';
      });
      svg.append(svgEl('path', {d, class: 'chart-line', stroke: color(i)}));
    });
    // The events: a line across the plot and a mark at its top; their text is in the tooltip.
    for (const {x: t} of events) {
      svg.append(svgEl('line', {x1: sx(t), x2: sx(t), y1: m.top, y2: H - m.bottom, class: 'chart-event'}),
        svgEl('path', {d: `M${sx(t) - EVENT_MARK.half} ${m.top - EVENT_MARK.height}h${2 * EVENT_MARK.half}`
          + `l${-EVENT_MARK.half} ${EVENT_MARK.height}z`, class: 'chart-event-mark'}));
    }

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
        const shown = drawn(s.values[j]);
        dots[i].setAttribute('visibility', shown ? 'visible' : 'hidden');
        if (shown) { dots[i].setAttribute('cx', sx(x[j])); dots[i].setAttribute('cy', sy(s.values[j])); }
      });
      const near = eventsNear(events, px, sx);
      tooltip.replaceChildren(el('div', {class: 'chart-tooltip-time'}, `${formatNumber(x[j])} ${plot.xUnit}`),
        ...series.map((s, i) => el('div', {class: 'chart-tooltip-row'},
          el('span', {class: 'chart-swatch', style: `background:${color(i)}`}),
          el('span', {}, s.name), el('span', {class: 'chart-tooltip-value'}, formatNumber(s.values[j])))),
        ...near.shown.map((event) => el('div', {class: 'chart-tooltip-event'}, el('strong', {}, eventClock(event)),
          ...eventParts(event, plot.eventParts).map((part) => el('div', {}, part)))),
        ...(near.more ? [el('div', {class: 'chart-tooltip-event'}, `… and ${near.more} more`)] : []));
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

  const eventKey = events.length ? [el('span', {class: 'chart-key'}, el('span', {class: 'chart-swatch chart-swatch-event'}), 'Events')] : [];
  const legend = series.length > 1 || eventKey.length ? el('div', {class: 'chart-legend'}, ...series.map((s, i) => el('span', {class: 'chart-key'},
    el('span', {class: 'chart-swatch', style: `background:${color(i)}`}), s.name)), ...eventKey) : null;
  return el('figure', {class: 'chart'},
    el('figcaption', {}, el('span', {class: 'chart-title'}, plot.title), el('span', {class: 'muted small'}, fileName)),
    legend, frame);
}

/*
 * Parsed plots by File (added here) or by path (saved in NOMAD), read once;
 * those of a chart cropped to the run (`crop_to_run`) once per run window.
 */
const chartCache = new Map();

/* The run window of a chart cropped to the run, or null; and as a key. */
const chartWindow = (chart, {runWindow}) => (chart.crop_to_run ? runWindow || null : null);
const windowKey = (window) => (window ? `${window.start}-${window.end}` : '');

/*
 * Where a file of the form is read from: a file still to be uploaded
 * (`pendingFiles`, by id; see files.js) from the browser; a saved one from
 * NOMAD with `readRaw` (giving the file's bytes), from the upload the form's
 * files are in (`uploadId`). Null if neither has it. A chart cropped to the
 * run reads the rows within `runWindow` (values.runWindow) only.
 */
function fileSource(chart, name, sources) {
  const {pendingFiles, uploadId, readRaw} = sources;
  const token = parsePending(name);
  const file = token ? pendingFiles[token.id] : undefined;
  const window = chartWindow(chart, sources);
  const variant = windowKey(window);
  if (file) return {key: file, variant, window, read: () => file.arrayBuffer()};
  if (uploadId) return {key: `${uploadId}/${name}`, variant, window, read: () => readRaw(uploadId, name)};
  return null;
}

const cached = ({key, variant}) => chartCache.get(key)?.get(variant);

function cachedPlots(chart, source) {
  const {key, variant, window, read} = source;
  if (!cached(source)) {
    // Let a message show before a large file is parsed.
    const plots = new Promise((resolve) => setTimeout(resolve)).then(read)
      .then((bytes) => chartPlots(chart, readFileData(chart, bytes, window)));
    // A file that could not be read is tried again next time; the error
    // itself goes to whoever awaits the plots.
    plots.catch(() => chartCache.get(key)?.delete(variant));
    if (!chartCache.has(key)) chartCache.set(key, new Map());
    chartCache.get(key).set(variant, plots);
  }
  return cached(source);
}

/* The plots of one file of a field with a `chart`, read once (see fileSource for `sources`). */
export function filePlots(chart, name, sources) {
  const source = fileSource(chart, name, sources);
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
 * The charts of the files of a field, redrawn only when its files (or, for a
 * chart cropped to the run, the run's window) change. A file still to be
 * uploaded is plotted straight away; a saved one, or one plotted before for
 * another run window (a log can be hundreds of MB), on request (see
 * fileSource for `sources`).
 */
export function renderFileCharts(r, value, sources) {
  const chart = r.field.chart;
  const files = value || [];
  const pending = files.map((name) => {
    const token = parsePending(name);
    return token ? sources.pendingFiles[token.id] : undefined;
  });
  const key = [files.join('|'), pending.map(Boolean).join(), windowKey(chartWindow(chart, sources))].join('|');
  if (r.charts.dataset.key === key) return;
  r.charts.dataset.key = key;
  r.charts.replaceChildren(...files.map((name, index) => {
    const fileName = displayName(name);
    const box = el('div', {class: 'file-chart'});
    const source = fileSource(chart, name, sources);
    if (!source) return box;
    const plot = () => plotFile(box, chart, source, fileName);
    if (cached(source) || (pending[index] && !chartCache.has(source.key))) plot();
    else box.append(el('button', {type: 'button', class: 'btn btn-text', onclick: plot}, `Plot ${fileName}`));
    return box;
  }));
}
