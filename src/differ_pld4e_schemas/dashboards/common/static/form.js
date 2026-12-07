/*
 * The form being filled in: new and upgraded forms, list items, sample masks,
 * and what happens on every change.
 */

import {uid} from './util.js';
import {saveDraft} from './drafts.js';
import {app, isEmpty, syncSampleMasks, validate} from './state.js';
import {refresh} from './view.js';

export function defaults(fields) {
  const values = {};
  for (const field of fields) {
    if ('default' in field) values[field.key] = field.default;
    else if (field.kind === 'bool') values[field.key] = false;
  }
  return values;
}

export function section(key) {
  return app.spec.sections.find((s) => s.key === key);
}

/*
 * A new step of a variant with `prefill_from` starts with the values it shares
 * with the last step of that variant, e.g. a deposition step with the target,
 * target stage, gases and laser of the pre-ablation before it.
 */
function prefill(listSection, variantKey, list) {
  const variant = listSection.variants[variantKey];
  const source = [...(list || [])].reverse().find((item) => item.type === variant.prefill_from);
  if (!source) return {};
  const keys = new Set(listSection.variants[variant.prefill_from].fields.map((f) => f.key));
  const values = {};
  for (const field of variant.fields) {
    if (field.key === 'comments' || field.prefill === false || !keys.has(field.key)
        || isEmpty(source[field.key])) continue;
    values[field.key] = source[field.key];
  }
  return values;
}

/* A new step starts by default when the step before it ended. */
function startAfterPrevious(fields, list) {
  const previous = (list || [])[(list || []).length - 1];
  if (!previous || isEmpty(previous.end_time) || !fields.some((f) => f.key === 'start_time')) return {};
  return {start_time: previous.end_time};
}

export function newItem(listSection, variantKey, list) {
  if (variantKey) {
    const fields = listSection.variants[variantKey].fields;
    return {
      uid: uid(), type: variantKey, ...defaults(fields),
      ...prefill(listSection, variantKey, list),
      ...startAfterPrevious(fields, list),
    };
  }
  return {uid: uid(), ...defaults(listSection.fields)};
}

/* The samples of each form as its sample masks last saw them (rules.syncSampleMasks). */
const maskSamples = new WeakMap();

export function syncMasks() {
  maskSamples.set(app.form, syncSampleMasks(app.form, maskSamples.get(app.form) || null));
}

export function newForm() {
  const form = {recipe: null};
  for (const s of app.spec.sections) {
    if (s.kind === 'object') form[s.key] = defaults(s.fields);
    else if (s.kind === 'list' && s.min_items !== 0) form[s.key] = [newItem(s)];
    else form[s.key] = [];
  }
  // The start of the run is not filled in: it makes the sample IDs, so the
  // operator enters it (or presses Now when starting the run).
  fillOperator(form);
  return form;
}

/*
 * A draft kept from an earlier version of the form: sections added since get
 * their defaults, the in-situ techniques (once one set per run) become one
 * measurement, a file field that took one file now takes a list, and the
 * general comments (once a section of the sputter logbook) are those of the
 * system details, as in the PLD logbook.
 */
export function upgradeForm(form) {
  // The browser's UTC offset, kept by older pages: times are on the lab's clock.
  if (form.run && typeof form.run === 'object') delete form.run.utc_offset;
  const general = form.comments;
  if (general && typeof general === 'object' && !section('comments')) {
    if (!form.chamber || typeof form.chamber !== 'object') {
      form.chamber = defaults((section('chamber') || {fields: []}).fields);
    }
    if (isEmpty(form.chamber.comments) && !isEmpty(general.comments)) {
      form.chamber.comments = general.comments;
    }
    delete form.comments;
  }
  for (const s of app.spec.sections) {
    const value = form[s.key];
    if (s.kind === 'object') {
      if (!value || typeof value !== 'object') form[s.key] = defaults(s.fields);
    } else if (!Array.isArray(value)) {
      const filled = value && typeof value === 'object' && Object.values(value).some((v) => v === true);
      form[s.key] = filled ? [{uid: uid(), steps: [], ...value}] : [];
    }
    const items = s.kind === 'object' ? [form[s.key]] : form[s.key];
    for (const item of items) {
      const fields = s.kind === 'variant_list' ? (s.variants[item.type] || {fields: []}).fields : s.fields;
      for (const field of fields) {
        if (field.kind !== 'files') continue;
        // Renamed from `..._file`, which held one file.
        const old = field.key.slice(0, -1);
        if (isEmpty(item[field.key]) && typeof item[old] === 'string') item[field.key] = [item[old]];
        if (typeof item[field.key] === 'string') item[field.key] = [item[field.key]];
        delete item[old];
      }
    }
  }
  return form;
}

export function fillOperator(form) {
  if (!app.user || !form.run) return;
  if (!form.run.operator_name) form.run.operator_name = app.user.name || app.user.username || null;
  if (!form.run.operator_email) form.run.operator_email = app.user.email || null;
}

export function errorsFor(prefix) {
  return app.errors.filter((e) => e.path === prefix || e.path.startsWith(prefix + '.'));
}

let draftTimer = null;
export function changed() {
  app.started = true;
  app.changedSinceDraft = true;
  syncMasks();
  app.errors = validate(app.form, app.spec);
  refresh();
  clearTimeout(draftTimer);
  draftTimer = setTimeout(saveDraft, 400);
}


/* The value at a form path given as parts, e.g. ['in_situ', '0', 'files']. */
export function formAt(form, parts) {
  let value = form;
  for (const part of parts) {
    if (value === null || value === undefined) return undefined;
    value = value[Array.isArray(value) ? Number(part) : part];
  }
  return value;
}
