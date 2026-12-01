/*
 * Rendering the form: controls of the fields, sections, navigation and chips.
 * Part of the logbook page, see app.js.
 */
import {renderFileCharts} from './charts.js';
import {openDialog} from './dialogs.js';
import {el} from './dom.js';
import {displayName, isImage, parsePending, pendingToken, uniqueName} from './files.js';
import {changed, defaults, errorsFor, section, syncMasks} from './form.js';
import {renderHome, renderList, renderObject, renderSteps} from './home.js';
import {copyFromRef, loadReferences, refName} from './lookups.js';
import {rawFileBytes} from './nomad-api.js';
import {displayValue} from './report.js';
import {renderSave, updateSaveState} from './save.js';
import {app, client, compute, evaluate, fieldOptions, fileSources, formUpload, isEmpty, madeHere, normalTime, sampleId, sampleName, sectionRequirement, stepTimeWarnings} from './state.js';
import {clockIn, formatNumber, uid} from './util.js';

export function choiceOptions(field, local) {
  const root = app.form;
  if (field.kind === 'target_choice') {
    return (root.targets || []).filter((t) => t.target).map((t) => ({
      value: t.target,
      label: refName('target', t.target) + (t.target_number ? ` (target ${t.target_number})` : ''),
    }));
  }
  if (field.kind === 'sample_choice' || field.kind === 'sample_mask') {
    return (root.samples || []).map((s, index) => {
      if (madeHere(s)) {
        return {value: `new:${s.uid}`, label: sampleId(s, root) || sampleName(s, root) || `Sample ${index + 1}`};
      }
      return s.sample ? {value: s.sample, label: refName('sample', s.sample)} : null;
    }).filter(Boolean);
  }
  if (field.kind === 'reference') {
    // Entries that are out of stock are not offered, unless already chosen here.
    return app.refs[field.reference]
      .filter((r) => !r.retired || r.ref === local[field.key])
      .map((r) => ({value: r.ref, label: r.name + (r.retired ? ' (out of stock)' : '')}));
  }
  return fieldOptions(field, local, root).map((o) => ({value: o, label: o}));
}

function emptyChoiceText(field) {
  if (field.options_by) return field.options_by.empty_text || 'Choose the other options first';
  if (field.kind === 'target_choice') return 'Select targets under Targets first';
  if (field.kind === 'sample_choice') return 'Add samples under Samples first';
  if (field.kind === 'reference') return 'None found in NOMAD';
  return 'No options available';
}

const CHOICE_KINDS = ['select', 'reference', 'target_choice', 'sample_choice'];

function fillSelect(select, options, value, field) {
  const current = value === undefined || value === null ? '' : value;
  const items = [el('option', {value: ''}, options.length ? 'Choose…' : emptyChoiceText(field))];
  for (const option of options) items.push(el('option', {value: option.value}, option.label));
  if (current !== '' && !options.some((o) => o.value === current)) {
    items.push(el('option', {value: current}, `${current} (not available)`));
  }
  select.replaceChildren(...items);
  select.value = current;
}

function control(field, local, path) {
  const id = 'f-' + path.replace(/\./g, '-');
  const set = (value) => {
    local[field.key] = value;
    copyFromRef(field, local, value);
    app.touched.add(path);
    changed();
  };
  const unitLabel = field.unit_label || field.unit;
  let input = null;
  let body = null;
  switch (field.kind) {
    case 'bool': {
      input = el('input', {type: 'checkbox', id, checked: Boolean(local[field.key]), onchange: (e) => set(e.target.checked)});
      body = el('label', {class: 'switch', for: id}, input, el('span', {class: 'track'}), el('span', {}, field.label));
      return {body, input, labelInside: true};
    }
    case 'textarea':
      input = el('textarea', {id, value: local[field.key] || '', oninput: (e) => set(e.target.value)});
      return {body: input, input};
    case 'select':
    case 'reference':
    case 'target_choice':
    case 'sample_choice': {
      input = el('select', {id, onchange: (e) => set(e.target.value || null)});
      body = el('div', {class: 'input-wrap'}, input);
      return {body, input};
    }
    case 'rows':
      return rowsControl(field, local, path, id);
    case 'computed': {
      input = el('div', {class: 'computed', id});
      return {body: input, input};
    }
    case 'files': {
      // Several files of one format; each is uploaded on save (see uploadPendingFiles).
      const files = el('div', {class: 'file-list'});
      input = el('input', {
        type: 'file', id, multiple: true, accept: field.accept || undefined,
        onchange: (e) => {
          const values = local[field.key] || (local[field.key] = []);
          for (const file of e.target.files) {
            // A token that moves with its item (files.js); a name given twice
            // in this field gets a number, so neither replaces the other.
            const id = uid();
            app.pendingFiles[id] = file;
            values.push(pendingToken(id, uniqueName(file.name, values.map(displayName))));
          }
          input.value = '';
          app.touched.add(path);
          changed();
        },
      });
      input.hidden = true;
      const choose = el('button', {type: 'button', class: 'btn btn-outlined', onclick: () => input.click()}, 'Add files');
      // Exported data files are plotted (see renderFileCharts).
      const charts = field.chart ? el('div', {class: 'file-charts'}) : null;
      body = el('div', {class: 'rows'}, input, files, choose, charts);
      return {body, input, fileList: files, charts};
    }
    case 'step_choice':
    case 'sample_mask': {
      // One checkbox per process step or sample, rebuilt by refresh when they change.
      input = el('div', {class: 'step-choices', id});
      return {body: input, input};
    }
    case 'date':
      input = el('input', {type: field.kind, id, value: local[field.key] || '', onchange: (e) => set(e.target.value || null)});
      return {body: el('div', {class: 'input-wrap'}, input), input};
    case 'time':
      // Text, not <input type="time">: that shows AM/PM in some browser languages.
      input = el('input', {
        type: 'text', id, inputMode: 'numeric', placeholder: 'hh:mm (24 h)', maxLength: 5,
        autocomplete: 'off', value: local[field.key] || '',
        oninput: (e) => set(e.target.value || null),
        onchange: (e) => { e.target.value = normalTime(e.target.value); set(e.target.value || null); },
      });
      if (path === 'run.time') {
        // The start of the run: today and now on the lab's clock.
        const now = el('button', {
          type: 'button', class: 'btn btn-outlined', title: `Now, on the lab clock (${app.spec.lab_time_zone})`,
          onclick: () => {
            Object.assign(local, clockIn(app.spec.lab_time_zone));
            app.touched.add('run.date');
            app.touched.add(path);
            changed();
            render();
          },
        }, 'Now');
        return {body: el('div', {class: 'input-wrap'}, input, now), input};
      }
      return {body: el('div', {class: 'input-wrap'}, input), input};
    default: {
      const numeric = field.kind === 'number' || field.kind === 'integer';
      input = el('input', {
        type: 'text', id, inputMode: numeric ? (field.kind === 'integer' ? 'numeric' : 'decimal') : undefined,
        placeholder: field.placeholder || '', value: local[field.key] ?? '', autocomplete: 'off',
        oninput: (e) => set(e.target.value === '' ? null : e.target.value),
      });
      body = el('div', {class: 'input-wrap' + (unitLabel ? ' has-unit' : '')}, input,
        unitLabel ? el('span', {class: 'unit'}, unitLabel) : null);
      return {body, input};
    }
  }
}

/* A repeating sub-section (e.g. the films of a sample): one small grid per row. */
function rowsControl(field, local, path, id) {
  const rows = local[field.key] || (local[field.key] = []);
  const body = el('div', {class: 'rows', id});
  rows.forEach((row, index) => {
    const line = el('div', {class: 'row-line'});
    renderFields(line, field.columns, row, `${path}.${index}`);
    line.append(el('button', {
      type: 'button', class: 'btn btn-text btn-icon btn-danger', title: `Remove ${field.item_label || 'row'}`,
      onclick: () => { rows.splice(index, 1); changed(); render(); },
    }, '✕'));
    body.append(line);
  });
  body.append(el('button', {
    type: 'button', class: 'btn btn-text',
    onclick: () => { rows.push(defaults(field.columns)); changed(); render(); },
  }, `+ Add ${field.item_label || 'row'}`));
  return {body, input: body};
}

export function renderFields(container, fields, local, path) {
  let group = null;
  let grid = null;
  const newGrid = (title) => {
    grid = el('div', {class: 'grid'});
    if (title) {
      const fieldset = el('fieldset', {}, el('legend', {}, title), grid);
      container.append(fieldset);
      grid.fieldset = fieldset;
    } else {
      container.append(grid);
    }
  };
  for (const field of fields) {
    if (grid === null || field.group !== group) {
      group = field.group;
      newGrid(group);
    }
    const fieldPath = `${path}.${field.key}`;
    const made = control(field, local, fieldPath);
    const error = el('div', {class: 'error'});
    const wide = ['textarea', 'files', 'rows', 'step_choice', 'sample_mask'].includes(field.kind);
    const classes = 'field' + (wide ? ' wide' : '') + (field.row_start ? ' row-start' : '');
    const helper = el('div', {class: 'helper'}, field.help || '');
    const wrap = el('div', {class: classes, 'data-path': fieldPath},
      made.labelInside ? null : el('label', {for: made.input.id, class: field.required ? 'required' : ''},
        field.label),
      made.body,
      helper,
      error);
    grid.append(wrap);
    app.rendered.push({field, local, path: fieldPath, wrap, error, grid, helper, ...made});
  }
}

/*
 * Object URLs of the images shown as thumbnails, by pending file id or upload
 * path: each image is read once (from the browser, or from NOMAD once saved).
 */
const imageUrls = new Map();

/* A thumbnail of an image in a `files` field (e.g. a RHEED pattern); a click shows it at full size. */
function fileThumbnail(name) {
  if (!isImage(name)) return null;
  const pending = parsePending(name);
  const uploadId = formUpload();
  const key = pending ? `pending:${pending.id}` : `${uploadId}/${name}`;
  if (!imageUrls.has(key)) {
    const file = pending ? app.pendingFiles[pending.id] : null;
    if (file) imageUrls.set(key, Promise.resolve(URL.createObjectURL(file)));
    else if (!pending && uploadId) {
      imageUrls.set(key, rawFileBytes(uploadId, name).then((bytes) => URL.createObjectURL(new Blob([bytes]))));
    } else return null;
  }
  const title = displayName(name);
  const img = el('img', {class: 'file-thumb', alt: title, title: 'Show full size'});
  const failed = (message, retry) => img.replaceWith(el('span', {class: 'muted'},
    `Could not show the image: ${message} `,
    retry ? el('button', {type: 'button', class: 'btn btn-text', onclick: retry}, 'Retry') : null));
  img.onerror = () => failed('the browser cannot read it');
  // A failed read is kept (not repeated at every change) until Retry.
  imageUrls.get(key).then((url) => {
    img.src = url;
    img.onclick = () => openDialog(title, el('img', {class: 'file-image', src: url, alt: title}));
  }, (e) => failed(e.message, () => { imageUrls.delete(key); refresh(); }));
  return img;
}

/* Lets go of the images of files no longer at hand (removed, uploaded, or of another form). */
function releaseImages() {
  for (const [key, url] of imageUrls) {
    if (key.startsWith('pending:') && !Object.hasOwn(app.pendingFiles, key.slice('pending:'.length))) {
      url.then((u) => URL.revokeObjectURL(u));
      imageUrls.delete(key);
    }
  }
}

/* Remove one file of a `files` field. */
function removeFile(local, key, path, index) {
  const [removed] = local[key].splice(index, 1);
  const pending = parsePending(removed);
  if (pending) delete app.pendingFiles[pending.id];
  app.touched.add(path);
  changed();
}

function renderStepChoices(r) {
  const chosen = r.local[r.field.key] || [];
  const steps = app.form.steps || [];
  const toggle = (stepUid, on) => {
    const current = (r.local[r.field.key] || []).filter((v) => v !== stepUid);
    // Kept in the order of the steps.
    r.local[r.field.key] = on
      ? steps.map((s) => s.uid).filter((v) => v === stepUid || current.includes(v)) : current;
    app.touched.add(r.path);
    changed();
  };
  const boxes = steps.map((s, index) => {
    const id = `${r.input.id}-${s.uid}`;
    return el('label', {class: 'step-choice', for: id},
      el('input', {type: 'checkbox', id, checked: chosen.includes(s.uid), onchange: (e) => toggle(s.uid, e.target.checked)}),
      itemTitle(`steps.${index}`));
  });
  // A step that was removed after it was chosen.
  if (chosen.some((v) => !steps.some((s) => s.uid === v))) {
    boxes.push(el('button', {
      type: 'button', class: 'btn btn-text',
      onclick: () => toggle(chosen.find((v) => !steps.some((s) => s.uid === v)), false),
    }, 'Remove a step that no longer exists'));
  }
  r.input.replaceChildren(...(boxes.length ? boxes : [el('span', {class: 'muted'}, 'Add process steps first')]));
}

/* The samples a film step covers: one checkbox per sample of the run. */
function renderSampleMask(r) {
  const chosen = r.local[r.field.key] || [];
  const options = choiceOptions(r.field, r.local);
  const set = (values) => {
    r.local[r.field.key] = values;
    app.touched.add(r.path);
    changed();
  };
  const toggle = (value, on) => {
    const current = (r.local[r.field.key] || []).filter((v) => v !== value);
    // In the order of the samples; values naming no sample stay until removed.
    set(on ? [...options.map((o) => o.value).filter((v) => v === value || current.includes(v)),
      ...current.filter((v) => !options.some((o) => o.value === v))] : current);
  };
  const boxes = options.map((option, index) => {
    const id = `${r.input.id}-${index}`;
    return el('label', {class: 'step-choice', for: id},
      el('input', {type: 'checkbox', id, checked: chosen.includes(option.value), onchange: (e) => toggle(option.value, e.target.checked)}),
      option.label);
  });
  // Samples the step names that are not in this run (e.g. from a saved logbook).
  const gone = chosen.filter((v) => !options.some((o) => o.value === v));
  if (gone.length) {
    boxes.push(el('button', {type: 'button', class: 'btn btn-text', onclick: () => set(chosen.filter((v) => !gone.includes(v)))},
      gone.length === 1 ? 'Remove a sample that no longer exists' : `Remove ${gone.length} samples that no longer exist`));
  }
  r.input.replaceChildren(...(boxes.length ? boxes : [el('span', {class: 'muted'}, 'Add samples under Samples first')]));
}

/* Whether a ticked in-situ technique of a measurement has no data file yet. */
function awaitingData(technique, measurement) {
  return section('in_situ').fields
    .filter((f) => f.technique === technique)
    .every((f) => isEmpty(measurement[f.key]));
}

/* E.g. ['Measurement 1: RHEED (KSA 400)']. */
export function awaitingTechniques(form) {
  if (!section('in_situ')) return [];
  const techniques = section('in_situ').fields.filter((f) => f.kind === 'bool');
  return (Array.isArray(form.in_situ) ? form.in_situ : []).flatMap((measurement, index) => techniques
    .filter((f) => measurement[f.key] && awaitingData(f.key, measurement))
    .map((f) => `Measurement ${index + 1}: ${f.group}`));
}

function sectionShown(path) {
  return app.shown.has(path.split('.')[0]);
}

export function refresh() {
  releaseImages();
  const root = app.form;
  const byPath = new Map();
  for (const error of app.errors) if (!byPath.has(error.path)) byPath.set(error.path, error.message);
  // Warnings show at once, without waiting for the field to be touched.
  const warnings = new Map(stepTimeWarnings(root).map((w) => [w.path, w.message]));
  const grids = new Set();
  for (const r of app.rendered) {
    const visible = evaluate(r.field.visible_if, r.local, root);
    r.wrap.hidden = !visible;
    grids.add(r.grid);
    const kind = r.field.kind;
    const value = r.local[r.field.key];
    if (CHOICE_KINDS.includes(kind) && document.activeElement !== r.input) {
      fillSelect(r.input, choiceOptions(r.field, r.local), value, r.field);
    }
    if (kind === 'computed') {
      const computed = compute(r.field.compute, r.local, root);
      r.input.textContent = computed === null ? '–'
        : (typeof computed === 'number' ? `${formatNumber(computed)} ${r.field.unit_label || ''}` : computed);
    }
    if (kind === 'files') {
      r.fileList.replaceChildren(...(value || []).map((name, index) => el('div', {class: 'file-row'},
        fileThumbnail(name),
        el('span', {class: 'file-name'}, displayName(name)),
        el('span', {class: 'file-pending'}, parsePending(name) ? 'uploaded on save' : ''),
        el('button', {
          type: 'button', class: 'btn btn-text btn-icon btn-danger', title: 'Remove file',
          onclick: () => removeFile(r.local, r.field.key, r.path, index),
        }, '✕'))));
      if (!(value || []).length) r.fileList.append(el('span', {class: 'muted'}, 'No files added'));
      if (r.charts && visible) renderFileCharts(r, value, fileSources());
    }
    if (kind === 'step_choice') renderStepChoices(r);
    if (kind === 'sample_mask') renderSampleMask(r);
    if (r.field.required && r.field.required_if) {
      const label = r.wrap.querySelector('label');
      if (label) label.classList.toggle('required', evaluate(r.field.required_if, r.local, root));
    }
    if (r.field.reference) {
      const found = app.refs[r.field.reference].find((t) => t.ref === value);
      r.helper.textContent = found ? found.info : (r.field.help || '');
    }
    if (r.path.startsWith('in_situ.') && kind === 'bool') {
      r.helper.textContent = value && awaitingData(r.field.key, r.local)
        ? 'Awaiting data: add the files now or later, by opening the saved logbook.' : '';
    }
    const message = visible ? byPath.get(r.path) : null;
    const show = message && (app.touched.has(r.path) || sectionShown(r.path));
    const warning = !show && visible ? warnings.get(r.path) : null;
    r.wrap.classList.toggle('invalid', Boolean(show));
    r.wrap.classList.toggle('warning', Boolean(warning));
    r.error.textContent = show ? message : (warning || '');
  }
  for (const grid of grids) {
    if (grid.fieldset) grid.fieldset.hidden = [...grid.children].every((c) => c.hidden);
  }
  for (const box of document.querySelectorAll('[data-list-errors]')) {
    const key = box.getAttribute('data-list-errors');
    const messages = app.errors.filter((e) => e.path === key).map((e) => e.message);
    box.hidden = !messages.length || !sectionShown(key);
    box.textContent = messages.join(' ');
  }
  for (const badge of document.querySelectorAll('[data-item-errors]')) {
    const count = errorsFor(badge.getAttribute('data-item-errors')).length;
    badge.textContent = count ? `${count} to do` : 'complete';
    badge.className = 'badge ' + (count ? 'todo' : 'done');
  }
  for (const title of document.querySelectorAll('[data-item-title]')) {
    title.textContent = itemTitle(title.getAttribute('data-item-title'));
  }
  renderNav();
  renderChips();
  if (app.current === 'save') updateSaveState();
}

export function itemTitle(path) {
  const [key, index] = path.split('.');
  const item = app.form[key][Number(index)];
  const s = section(key);
  if (!item) return '';
  if (key === 'steps') return `${Number(index) + 1}. ${s.variants[item.type].label}`;
  if (key === 'targets') {
    return `${s.item_label} ${Number(index) + 1}` + (item.target ? `: ${refName('target', item.target)}` : '');
  }
  if (key === 'samples') {
    const name = sampleId(item, app.form) || sampleName(item, app.form);
    return `${s.item_label} ${Number(index) + 1}` + (name ? `: ${name}` : '');
  }
  if (key === 'in_situ') {
    const field = s.fields.find((f) => f.kind === 'sample_choice');
    const sample = field && displayValue(field, item);
    return `${s.item_label} ${Number(index) + 1}` + (sample ? `: ${sample}` : '');
  }
  return `${s.item_label} ${Number(index) + 1}`;
}

function renderChips() {
  const system = app.form.run.system;
  const chip = document.getElementById('system-chip');
  chip.hidden = !system;
  chip.textContent = system || '';
  const mode = document.getElementById('mode-chip');
  mode.hidden = !app.edit && !app.draft;
  mode.textContent = app.edit ? 'Saved logbook' : (app.draft ? 'Draft' : '');
  mode.title = app.edit ? `Editing ${app.edit.mainfile}; saving overwrites it.` : (app.draft ? app.draft.path : '');
  const home = app.current === 'home';
  chip.hidden = home || !system;
  mode.hidden = home || mode.hidden;
  document.getElementById('btn-draft-save').hidden = home;
  document.getElementById('btn-pdf').hidden = home;
  document.getElementById('btn-home').hidden = home;
}

export function navSections() {
  return [...app.spec.sections.map((s) => ({key: s.key, title: s.title})), {key: 'save', title: 'Review and save'}];
}

const REQUIREMENT_NOTES = {
  none: 'Not needed for these process steps: it is only logged when a step needs it. '
    + 'What you enter here is not saved.',
  optional: 'Optional for these process steps: fill it in if it applies.',
};

export function requirementNote(level) {
  return level === 'none' && client().requirement_note ? client().requirement_note : REQUIREMENT_NOTES[level];
}

function renderNav() {
  const nav = document.getElementById('nav');
  const items = navSections().map((s, index) => {
    const level = s.key === 'save' ? 'required' : sectionRequirement(section(s.key), app.form);
    const count = s.key === 'save' ? app.errors.length : errorsFor(s.key).length;
    let state = s.key === 'save' ? (count ? '' : 'done') : (count ? 'todo' : 'done');
    if (level === 'none') state = 'skipped';
    return el('li', {}, el('button', {
      type: 'button', class: (s.key === app.current ? 'active' : '') + (level === 'none' ? ' not-needed' : ''),
      onclick: () => go(s.key),
      title: level === 'required' ? '' : requirementNote(level),
    }, el('span', {class: 'nav-index ' + state}, state === 'done' ? '✓' : (state === 'skipped' ? '–' : String(index + 1))),
    el('span', {class: 'nav-title'}, s.title,
      level === 'none' ? el('span', {class: 'nav-note'}, 'not needed') : null,
      level === 'optional' ? el('span', {class: 'nav-note'}, 'optional') : null),
    count && s.key !== 'save' ? el('span', {class: 'nav-count'}, String(count)) : null));
  });
  nav.replaceChildren(...items);
  const keys = navSections().map((s) => s.key);
  const position = keys.indexOf(app.current);
  document.getElementById('btn-prev').disabled = position <= 0;
  const next = document.getElementById('btn-next');
  next.hidden = position >= keys.length - 1;
}

export function go(key, focusPath) {
  if (key !== app.current && (key === 'targets' || key === 'samples') && Date.now() - app.referencesLoadedAt > 30000) {
    app.referencesLoadedAt = Date.now();
    loadReferences();
  }
  app.current = key;
  window.history.replaceState(null, '', key === 'home' ? window.location.pathname : '#' + key);
  render();
  window.scrollTo(0, 0);
  if (focusPath) {
    const target = document.querySelector(`[data-path="${focusPath}"]`);
    if (target) {
      const item = target.closest('.item-card');
      if (item && item.classList.contains('collapsed')) item.querySelector('.item-header').click();
      target.scrollIntoView({block: 'center'});
      const input = target.querySelector('input, select, textarea');
      if (input) input.focus();
    }
  }
}

export function render() {
  if (app.form) syncMasks();
  app.rendered = [];
  const container = document.getElementById('section');
  container.replaceChildren();
  document.body.classList.toggle('home', app.current === 'home');
  if (app.current === 'home') renderHome(container);
  else if (app.current === 'save') renderSave(container);
  else {
    const s = section(app.current);
    if (s.kind === 'object') renderObject(container, s);
    else if (s.kind === 'list') renderList(container, s);
    else renderSteps(container, s);
  }
  refresh();
}
