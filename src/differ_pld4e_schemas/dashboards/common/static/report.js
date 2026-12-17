/*
 * The logbook as a PDF report (pdf.js). Only the fields that apply and are
 * filled in are listed, like in the saved logbook.
 */

import {makePdf} from './pdf.js';
import {el} from './dom.js';
import {filePlots} from './file-charts.js';
import {eventClock, eventParts} from './chart-events.js';
import {displayName} from './files.js';
import {formatNumber} from './util.js';
import {choiceOptions} from './fields.js';
import {refName} from './lookups.js';
import {checkSession} from './save.js';
import {
  app, client, compute, evaluate, fileSources, isEmpty, sectionRequirement,
} from './state.js';
import {showBanner} from './banner.js';
import {runLabel} from './view.js';
import {itemTitle} from './sections.js';

export function displayValue(field, local) {
  const root = app.form;
  if (field.kind === 'computed') {
    const value = compute(field.compute, local, root);
    if (value === null || value === undefined) return null;
    return typeof value === 'number' ? `${formatNumber(value)} ${field.unit_label || ''}`.trim() : String(value);
  }
  const value = local[field.key];
  if (field.kind === 'bool') {
    // Switches that only open a group (a gas, a technique) are shown by their fields.
    if (!value && field.archive === null) return null;
    return value ? 'yes' : 'no';
  }
  if (isEmpty(value)) return null;
  if (field.kind === 'rows') {
    const rows = value.map((row) => field.columns.map((c) => displayValue(c, row)).filter(Boolean).join(', '));
    return rows.filter(Boolean).join('; ') || null;
  }
  if (field.kind === 'reference') return refName(field.reference, value);
  if (field.kind === 'target_choice') return refName('target', value);
  if (field.kind === 'sample_choice') {
    const option = choiceOptions(field, local).find((o) => o.value === value);
    return option ? option.label : value;
  }
  if (field.kind === 'sample_mask') {
    const options = choiceOptions(field, local);
    return value.map((v) => (options.find((o) => o.value === v) || {label: v}).label).join(', ');
  }
  if (field.kind === 'files') return value.map(displayName).join(', ');
  if (field.kind === 'step_choice') {
    return value.map((stepUid) => {
      const index = (root.steps || []).findIndex((s) => s.uid === stepUid);
      return index < 0 ? 'removed step' : itemTitle(`steps.${index}`);
    }).join('; ');
  }
  const unit = field.unit_label || field.unit;
  return field.kind === 'number' && unit ? `${value} ${unit}` : String(value);
}

function reportFields(fields, local) {
  const blocks = [];
  let group = null;
  for (const field of fields) {
    if (!evaluate(field.visible_if, local, app.form)) continue;
    const value = displayValue(field, local);
    if (value === null) continue;
    if (field.group && field.group !== group) {
      group = field.group;
      if (field.label !== group) blocks.push({kind: 'group', text: group});
    }
    blocks.push({kind: 'row', label: field.label, value});
    // Plotted data files: their charts follow, once read (see withCharts).
    if (field.kind === 'files' && field.chart) blocks.push({kind: 'file-charts', chart: field.chart, files: local[field.key]});
  }
  return blocks.length ? blocks : [{kind: 'note', text: 'Nothing filled in.'}];
}

/* The events marked on the charts of a file (a TSST log), listed after them: the PDF cannot show them on hover. */
function eventBlocks({events = [], eventParts: shown} = {}, fileName) {
  if (!events.length) return [];
  return [{kind: 'group', text: `Events in ${fileName}`},
    ...events.map((event) => ({kind: 'note', text: `${eventClock(event)}  ${eventParts(event, shown).join(', ')}`}))];
}

/*
 * The report with the charts of its data files, as on the page. Saved files
 * are read from NOMAD, also those not plotted on the page yet; a file that
 * cannot be read or plotted is named in a note. `refused` tells whether NOMAD
 * refused to give a file (401), e.g. as the session has expired.
 */
async function withCharts(blocks) {
  const sources = fileSources();
  let refused = false;
  const charts = async (name, chart) => {
    const fileName = displayName(name);
    try {
      const plots = await filePlots(chart, name, sources);
      return [...plots.map((plot) => ({kind: 'chart', caption: fileName, ...plot})), ...eventBlocks(plots[0], fileName)];
    } catch (error) {
      if (error.status === 401) refused = true;
      return [{kind: 'note', text: `Could not plot ${fileName}: ${error.message}`}];
    }
  };
  const expanded = await Promise.all(blocks.map(async (block) => (block.kind === 'file-charts'
    ? (await Promise.all((block.files || []).map((name) => charts(name, block.chart)))).flat()
    : [block])));
  return {blocks: expanded.flat(), refused};
}

function reportBlocks() {
  const form = app.form;
  const complete = Boolean(app.edit) && !app.errors.length;
  const missing = app.errors.length;
  const blocks = [
    {kind: 'title', text: `${client().title} · ${runLabel(form)}`},
    complete
      ? {kind: 'status', text: `Saved logbook ${app.edit.mainfile}`}
      : {kind: 'alert', text: 'DRAFT / INCOMPLETE: this is not a logged logbook'
        + (missing ? ` (${missing} thing${missing === 1 ? '' : 's'} still missing)` : '')},
    {kind: 'note', text: [
      form.run.operator_name && `Operator: ${form.run.operator_name}`,
      `Exported ${new Date().toLocaleString()}`,
    ].filter(Boolean).join(' · ')},
  ];
  for (const s of app.spec.sections) {
    if (sectionRequirement(s, form) === 'none') continue;
    blocks.push({kind: 'heading', text: s.title});
    if (s.kind === 'object') {
      blocks.push(...reportFields(s.fields, form[s.key] || {}));
      continue;
    }
    const items = form[s.key] || [];
    if (!items.length) blocks.push({kind: 'note', text: 'None.'});
    items.forEach((item, index) => {
      const fields = s.kind === 'variant_list' ? (s.variants[item.type] || {fields: []}).fields : s.fields;
      blocks.push({kind: 'subheading', text: itemTitle(`${s.key}.${index}`)}, ...reportFields(fields, item));
    });
  }
  return blocks;
}

/*
 * A PDF file made in the browser and downloaded. NOMAD shows the dashboard in a
 * sandboxed frame in which browsers ignore window.print(), but allow downloads.
 * Saved data files are read from NOMAD for their charts first.
 */
export async function exportPdf() {
  if (app.exportingPdf) return;
  app.exportingPdf = true;
  // The report of the logbook in the form now, even if another is opened while its files are read.
  const generation = app.generation;
  const title = `${client().title} ${runLabel(app.form)}`;
  const banner = document.getElementById('banner');
  const message = 'Plotting the data files for the PDF…';
  let blocks;
  try {
    const report = reportBlocks();
    if (report.some((b) => b.kind === 'file-charts')) showBanner(message);
    const result = await withCharts(report);
    // No PDF without its charts if only the expired session kept them out.
    if (result.refused) await checkSession('export the PDF again');
    blocks = result.blocks;
  } catch (error) {
    showBanner('Could not make the PDF: ' + error.message, 'error');
    return;
  } finally {
    app.exportingPdf = false;
    // Only the banner shown here: one shown meanwhile (e.g. a save error) stays.
    if (!banner.hidden && banner.textContent.startsWith(message)) banner.hidden = true;
  }
  if (app.generation !== generation) {
    showBanner('Another logbook was opened while the PDF was made: export it again.', 'error');
    return;
  }
  const blob = makePdf(blocks, title);
  const fileName = title.replace(/ · /g, ' ').replace(/:/g, '-').replace(/[^\w .-]+/g, '_') + '.pdf';
  const link = el('a', {href: URL.createObjectURL(blob), download: fileName});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}
