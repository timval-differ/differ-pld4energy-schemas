// @ts-check
import {displayName, parsePending} from './files.js';
import {el} from './dom.js';
import {chartPlots, lineChart} from './charts.js';
import {readFileData} from './readers.js';

/*
 * The charts of the data files of a field (see charts.js): plotted as soon as
 * a file is added, from the file in the browser; once saved, from NOMAD on
 * request. Each file is read once (per run window, for a chart cropped to the
 * run).
 */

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
