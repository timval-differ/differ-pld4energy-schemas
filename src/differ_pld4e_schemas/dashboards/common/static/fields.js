/*
 * The controls of the form's fields: inputs, choices, repeating rows, files
 * with thumbnails, step choices and sample masks.
 */

import {el} from './dom.js';
import {rawFileBytes} from './nomad-api.js';
import {displayName, isImage, parsePending, pendingToken, uniqueName} from './files.js';
import {clockIn, formatNumber, uid} from './util.js';
import {renderFileCharts} from './file-charts.js';
import {openDialog} from './dialogs.js';
import {changed, defaults, section} from './form.js';
import {copyFromRef, refName} from './lookups.js';
import {app, compute, fieldOptions, fileSources, formUpload, isEmpty, madeHere, normalTime, sampleId, sampleName} from './state.js';
import {refresh, render} from './view.js';
import {itemTitle} from './sections.js';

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

export const CHOICE_KINDS = ['select', 'reference', 'target_choice', 'sample_choice'];

export function fillSelect(select, options, value, field) {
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
export function fileThumbnail(name) {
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
export function releaseImages() {
  for (const [key, url] of imageUrls) {
    if (key.startsWith('pending:') && !Object.hasOwn(app.pendingFiles, key.slice('pending:'.length))) {
      url.then((u) => URL.revokeObjectURL(u));
      imageUrls.delete(key);
    }
  }
}

/* Remove one file of a `files` field. */
export function removeFile(local, key, path, index) {
  const [removed] = local[key].splice(index, 1);
  const pending = parsePending(removed);
  if (pending) delete app.pendingFiles[pending.id];
  app.touched.add(path);
  changed();
}

export function renderStepChoices(r) {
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
export function renderSampleMask(r) {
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
export function awaitingData(technique, measurement) {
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

/* What refresh() (view.js) updates of a rendered field `r` of each kind, given
   its `value` and whether it is `visible`. */
export const UPDATERS = {
  computed(r) {
    const computed = compute(r.field.compute, r.local, app.form);
    r.input.textContent = computed === null ? '–'
      : (typeof computed === 'number' ? `${formatNumber(computed)} ${r.field.unit_label || ''}` : computed);
  },
  files(r, value, visible) {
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
  },
  step_choice: renderStepChoices,
  sample_mask: renderSampleMask,
};
