/*
 * The form: new logbooks and their items, and the copy of the form kept in
 * this browser (local draft).
 * Part of the logbook page, see app.js.
 */
import {fileFieldsOf, stripPending} from './files.js';
import {confirmReplace} from './home.js';
import {loadReferences} from './lookups.js';
import {go, refresh} from './render.js';
import {app, client, isEmpty, syncSampleMasks, validate} from './state.js';
import {uid} from './util.js';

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
 * measurement, and a file field that took one file now takes a list.
 */
export function upgradeForm(form) {
  // The browser's UTC offset, kept by older pages: times are on the lab's clock.
  if (form.run && typeof form.run === 'object') delete form.run.utc_offset;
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

/*
 * The key of the form kept in this browser: one per NOMAD user, so on a shared
 * computer one user's logbook is not offered to the next. None when logged out.
 */
function localDraftKey() {
  return app.user && app.user.user_id ? `${client().draft_key}:${app.user.user_id}` : null;
}

/* Kept in this browser as a safeguard; see saveDraftToNomad for drafts on NOMAD. */
export function saveDraft() {
  const key = localDraftKey();
  if (!key) {
    document.getElementById('draft-status').textContent = 'Not kept in this browser: log in to NOMAD first.';
    return;
  }
  try {
    localStorage.setItem(key, JSON.stringify({
      form: app.form, edit: app.edit, draft: app.draft, source: app.source, upload: app.upload,
      userId: app.user.user_id, savedAt: new Date().toISOString(),
    }));
    document.getElementById('draft-status').textContent = 'Kept in this browser at '
      + new Date().toLocaleTimeString();
  } catch (e) {
    document.getElementById('draft-status').textContent = 'The form could not be kept in this browser.';
  }
}

function readLocal(key) {
  try {
    const draft = JSON.parse(localStorage.getItem(key) || 'null');
    return draft && draft.form && draft.form.run ? draft : null;
  } catch (e) {
    return null;
  }
}

export function loadDraft() {
  const key = localDraftKey();
  if (!key) return null;
  // Kept by older versions under one key for everyone: taken over by the user
  // who kept it (or, when that is not recorded, by the first to log in).
  const legacy = readLocal(client().draft_key);
  if (legacy && !readLocal(key) && (!legacy.userId || legacy.userId === app.user.user_id)) {
    try {
      localStorage.setItem(key, JSON.stringify(legacy));
      localStorage.removeItem(client().draft_key);
    } catch (e) {
      /* storage unavailable: the legacy form stays where it is */
    }
  }
  return readLocal(key);
}

export function clearDraft() {
  const key = localDraftKey();
  if (!key) return;
  try {
    localStorage.removeItem(key);
  } catch (e) {
    /* storage unavailable */
  }
}

/*
 * Files chosen but not uploaded yet are lost on reload; ask for them again.
 * Files already in the upload (also those added in the NOMAD GUI) are kept.
 * Older versions kept the chosen files by form path (`pendingPaths`); now they
 * are tokens in the form (files.js).
 */
export function dropPendingFiles(form, pendingPaths) {
  return dropLegacyPendingFiles(form, pendingPaths) + stripPending(form, fileFieldsOf(app.spec), app.pendingFiles);
}

function dropLegacyPendingFiles(form, pendingPaths) {
  let dropped = 0;
  // From the end, so the positions of the files still to drop stay valid.
  const paths = [...(pendingPaths || [])].sort((a, b) => {
    const [pa, pb] = [a, b].map((p) => Number(p.split('.').pop()));
    return pb - pa;
  });
  for (const path of paths) {
    const parts = path.split('.');
    const last = parts.pop();
    const container = formAt(form, parts);
    if (Array.isArray(container) && container[Number(last)] !== undefined) {
      container.splice(Number(last), 1);
      dropped += 1;
    } else if (container && container[last]) {
      // Kept by an earlier version of the page, for a field of one file.
      container[last] = null;
      dropped += 1;
    }
  }
  return dropped;
}

/* The value at a form path given as parts, e.g. ['in_situ', '0', 'files']. */
function formAt(form, parts) {
  let value = form;
  for (const part of parts) {
    if (value === null || value === undefined) return undefined;
    value = value[Array.isArray(value) ? Number(part) : part];
  }
  return value;
}

/* Start a new logbook, after asking whether to replace the one in the form (unless `force`). */
export async function newLogbook(force) {
  if (!force && !(await confirmReplace())) return;
  app.form = newForm();
  app.edit = null;
  app.draft = null;
  app.source = null;
  app.pendingFiles = {};
  app.generation += 1;
  app.touched.clear();
  app.shown.clear();
  app.log = [];
  clearDraft();
  document.getElementById('banner').hidden = true;
  changed();
  go('run');
  // Targets and samples added elsewhere in NOMAD since the page was opened.
  loadReferences();
}
