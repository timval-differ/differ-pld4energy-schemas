// @ts-check
/*
 * What the page looks up in NOMAD: the user, entries, the target and substrate
 * database, references and uploads.
 */

import {el} from './dom.js';
import {api} from './nomad-api.js';
import {entryRef, formatNumber, validUploadId} from './util.js';
import {fillOperator} from './form.js';
import {INCH} from './report.js';
import {app, showBanner, validate} from './state.js';
import {refresh, render} from './view.js';

export async function loadUser() {
  try {
    app.user = await api('/users/me');
    document.getElementById('user').textContent = app.user.name || app.user.username || '';
    fillOperator(app.form);
  } catch (e) {
    app.user = null;
    showBanner(
      e.status === 401
        ? 'You are not logged in. Log in to NOMAD and reload this page to load targets and save logbooks.'
        : 'Could not reach the NOMAD API: ' + e.message,
      'error',
    );
  }
}

export async function searchEntries(qualifiedNames, required, {owner = 'visible', pageSize = 1000, uploadId = null} = {}) {
  const query = {'section_defs.definition_qualified_name:any': qualifiedNames};
  if (uploadId) query.upload_id = uploadId;
  const body = {
    owner,
    query,
    pagination: {page_size: pageSize, order_by: 'entry_create_time', order: 'desc'},
  };
  if (required) {
    body.required = required;
    return (await api('/entries/archive/query', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    })).data || [];
  }
  body.required = {include: ['entry_id', 'upload_id', 'entry_name', 'mainfile', 'entry_create_time']};
  return (await api('/entries/query', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  })).data || [];
}

/*
 * The page is read from disk on every request, the dashboard's Python code only
 * when NOMAD starts. After an update without a restart, this page would run
 * against an old form definition.
 */
export function checkServerVersion() {
  const meta = /** @type {HTMLMetaElement | null} */ (document.querySelector('meta[name="script-version"]'));
  const page = meta && meta.content;
  if (!page || page.startsWith('{{') || page === app.spec.script_version) return true;
  showBanner('The dashboard was updated, but NOMAD still runs the previous version of it. '
    + 'Restart NOMAD (stop it and run "poe start" again), then reload this page.', 'error');
  return false;
}

/*
 * Targets and substrates are only chosen from the target and substrate
 * database: one upload that maintainers edit (as its coauthors) and everyone
 * else can only view (as reviewers).
 */
export function databaseUpload() {
  return app.spec.database_upload_id || null;
}

/*
 * For now (prototype) every user may choose their own target and substrate
 * database: one of their uploads, which they then maintain. The choice is kept
 * in this browser per NOMAD user and shared by the logbook dashboards. Without
 * a choice the lab's database (`database_upload_id` in nomad.yaml) applies.
 * The choice replaces the spec's `database_upload_id`, so the page's rules use
 * it, and it is sent with every check by the server (`api/archive`).
 */
const DATABASE_KEY = 'differ_pld4e_database';

function databaseKey() {
  return app.user && app.user.user_id ? `${DATABASE_KEY}:${app.user.user_id}` : null;
}

function chosenDatabase() {
  const key = databaseKey();
  if (!key) return null;
  try {
    return validUploadId(localStorage.getItem(key));
  } catch (e) {
    return null; // storage unavailable: the lab's database applies
  }
}

export function applyDatabaseChoice() {
  if (app.labDatabase === undefined) app.labDatabase = app.spec.database_upload_id || null;
  app.spec.database_upload_id = chosenDatabase() || app.labDatabase;
}

async function chooseDatabase(uploadId) {
  const key = databaseKey();
  if (!key) return;
  try {
    if (uploadId) localStorage.setItem(key, uploadId);
    else localStorage.removeItem(key);
  } catch (e) {
    showBanner('Your choice could not be kept in this browser.', 'error');
    return;
  }
  applyDatabaseChoice();
  // The lists of the previous database are gone; the choice cannot change
  // again until the new ones are in, or a slower answer for the previous
  // database could overwrite them.
  app.refs.target = [];
  app.refs.substrate = [];
  app.databaseLoading = true;
  document.getElementById('banner').hidden = true;
  render();
  try {
    await Promise.all([loadDatabaseAccess(), loadReferences()]);
  } finally {
    app.databaseLoading = false;
  }
  app.errors = validate(app.form, app.spec);
  render();
}

export function databaseCard() {
  const chosen = chosenDatabase();
  const select = el('select', {
    onchange: (e) => chooseDatabase(e.target.value || null), disabled: app.databaseLoading,
  },
    el('option', {value: ''}, app.labDatabase ? `The lab's database (${app.labDatabase})` : 'None'));
  for (const upload of app.uploads) {
    select.append(el('option', {value: upload.upload_id},
      `${upload.upload_name || 'Unnamed upload'} (${upload.upload_id})`));
  }
  // A choice that is not among the uploads listed (e.g. published since).
  if (chosen && !app.uploads.some((u) => u.upload_id === chosen)) {
    select.append(el('option', {value: chosen}, chosen));
  }
  select.value = chosen || '';
  return el('div', {class: 'card'},
    el('h2', {}, 'Target and substrate database'),
    el('p', {class: 'muted small'}, 'The upload from which targets and substrates are chosen. '
      + 'For now you may use one of your unpublished uploads as your database: you then add '
      + 'its targets and substrates yourself. Kept in this browser. Targets and substrates '
      + 'of a previous database in the current logbook have to be chosen again.'),
    app.user
      ? el('div', {class: 'field'}, el('label', {}, 'Database upload'), select)
      : el('p', {class: 'muted small'}, 'Log in to NOMAD to choose a database.'));
}

export async function loadDatabaseAccess() {
  app.maintainer = false;
  const database = databaseUpload();
  if (!app.user || !database) return;
  try {
    const upload = (await api(`/uploads/${encodeURIComponent(database)}`)).data || {};
    const userId = app.user.user_id;
    if ((upload.writers || []).includes(userId)) {
      app.maintainer = true;
      return;
    }
    const groups = upload.writer_groups || [];
    if (!groups.length) return;
    const mine = (await api(`/groups?user_id=${encodeURIComponent(userId)}&page_size=1000`)).data || [];
    app.maintainer = mine.some((g) => groups.includes(g.group_id));
  } catch (e) {
    showBanner('Could not open the target and substrate database (upload '
      + `${database}): ${e.message}. Ask its owner to add you to it as a reviewer, `
      + 'or choose another database on the start page.', 'error');
  }
}

export async function loadReferences() {
  if (!app.user) return;
  const names = app.spec.reference_sections;
  const database = databaseUpload();
  if (!database) {
    showBanner('No target and substrate database is chosen, so no targets or substrates '
      + 'can be chosen. Choose one on the start page.', 'error');
  }
  try {
    const targets = !names.target || !database ? [] : await searchEntries([names.target], {
      data: '*', metadata: {entry_name: '*', mainfile: '*'},
    }, {uploadId: database});
    app.refs.target = targets.filter(Boolean).map((t) => {
      const data = (t.archive && t.archive.data) || {};
      const metadata = (t.archive && t.archive.metadata) || {};
      const file = metadata.mainfile ? metadata.mainfile.replace(/\.archive\.(json|yaml)$/, '') : t.entry_id;
      return {
        ref: entryRef(t.upload_id, t.entry_id),
        name: data.name || data.material || metadata.entry_name || `${file} (no material entered)`,
        material: data.material || null,
        retired: data.in_stock === false,
        info: [data.lab_id && `ID ${data.lab_id}`, data.material,
          data.diameter && `${Number((data.diameter / INCH).toPrecision(3))}"`,
          data.shape === 'Rectangular' && data.length && data.width && `${formatNumber(data.length * 1000)} x ${formatNumber(data.width * 1000)} mm`,
          data.manufacturer, data.purchase_date && String(data.purchase_date).slice(0, 10),
          data.in_stock === false ? 'out of stock' : null]
          .filter(Boolean).join(' · ') || 'This target has no material, size, manufacturer or purchase date yet.',
      };
    }).sort((a, b) => a.name.localeCompare(b.name));
  } catch (e) {
    showBanner('Could not load the targets: ' + e.message, 'error');
  }
  try {
    const samples = !names.sample ? [] : await searchEntries([names.sample], {
      data: {sample_id: '*', name: '*', system: '*'}, metadata: {entry_name: '*', mainfile: '*'},
    });
    app.refs.sample = samples.filter(Boolean).map((s) => {
      const data = (s.archive && s.archive.data) || {};
      const metadata = (s.archive && s.archive.metadata) || {};
      return {
        ref: entryRef(s.upload_id, s.entry_id),
        name: data.sample_id || metadata.entry_name || metadata.mainfile,
        sampleId: data.sample_id || null,
        sampleName: data.name || null,
        info: [data.name, data.system].filter(Boolean).join(' · '),
      };
    }).sort((a, b) => b.name.localeCompare(a.name));
  } catch (e) {
    showBanner('Could not load the samples: ' + e.message, 'error');
  }
  try {
    const substrates = !names.substrate || !database ? [] : await searchEntries([names.substrate], {
      data: {name: '*', material: '*', size: '*', supplier: '*', in_stock: '*'},
      metadata: {entry_name: '*', mainfile: '*'},
    }, {uploadId: database});
    app.refs.substrate = substrates.filter(Boolean).map((s) => {
      const data = (s.archive && s.archive.data) || {};
      const metadata = (s.archive && s.archive.metadata) || {};
      return {
        ref: entryRef(s.upload_id, s.entry_id),
        name: data.name || data.material || metadata.entry_name || metadata.mainfile,
        material: data.material || null,
        size: data.size || null,
        retired: data.in_stock === false,
        info: [data.material, data.size, data.supplier, data.in_stock === false ? 'out of stock' : null]
          .filter(Boolean).join(' · '),
      };
    }).sort((a, b) => a.name.localeCompare(b.name));
  } catch (e) {
    showBanner('Could not load the substrates: ' + e.message, 'error');
  }
  fillTargetMaterials(app.form);
  refresh();
}

/*
 * The material of each target, copied from its entry when the target was
 * chosen; filled in here for forms in which it is missing (older drafts, or
 * an entry that had no material yet), so that sample names in the page and
 * the saved logbook agree.
 */
function fillTargetMaterials(form) {
  for (const row of (form && form.targets) || []) {
    if (!row || !row.target || row.material) continue;
    const found = app.refs.target.find((r) => r.ref === row.target);
    if (found && found.material) row.material = found.material;
  }
}

/* Copy values of a chosen entry into the form, e.g. the material of a target. */
export function copyFromRef(field, local, value) {
  if (!field.ref_copy) return;
  const found = app.refs[field.reference].find((r) => r.ref === value) || {};
  for (const [key, attribute] of Object.entries(field.ref_copy)) local[key] = found[attribute] ?? null;
}

export async function loadUploads() {
  if (!app.user) return;
  try {
    const response = await api('/uploads?is_published=false&page_size=200&order_by=upload_create_time&order=desc');
    app.uploads = response.data || [];
  } catch (e) {
    app.uploads = [];
  }
}

export function refName(kind, ref) {
  const found = app.refs[kind].find((r) => r.ref === ref);
  return found ? found.name : ref;
}
