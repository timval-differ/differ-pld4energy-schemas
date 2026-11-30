/*
 * Logbook dashboard (PLD logbook, sputter logbook).
 *
 * The form is built from the definition served by `api/spec` (see the spec.py
 * of each dashboard); its `client` part holds the texts and settings of the
 * page that differ between dashboards. The rules below mirror
 * common/rules.py so problems show while typing; the server validates again
 * before it builds the archive files. Everything that needs the user's NOMAD
 * session (uploads, searching entries, writing files) goes straight to the
 * NOMAD API, which accepts the GUI's Authorization cookie.
 *
 * The page loads this file as an ES module (strict mode, its own scope); it
 * imports the other scripts in this folder.
 */
import {makePdf} from './pdf.js';
import {createRules} from './rules.js';
import {API, GUI} from './config.js';
import {el, setChildren} from './dom.js';
import {
  api, dashboard, entryHash, folderFileNames, processingProblems, putArchive, putRawFile, rawExists,
  rawFileBytes, readArchiveData, readNomadDraft,
} from './nomad-api.js';
import {filePlots, renderFileCharts} from './charts.js';
import {displayName, fileFieldsOf, isImage, parsePending, pendingToken, planUploads, stripPending, uniqueName} from './files.js';
import {uid, clockIn, fileNameFor, entryRef, uploadPath, validUploadId, formatNumber} from './util.js';

const DRAFT_VERSION = 1;
const INCH = 0.0254;

const app = {
  spec: null,
  form: null,
  edit: null, // {upload_id, entry_id, mainfile} of an opened logbook
  draft: null, // {upload_id, path, savedAt} of the draft kept in NOMAD
  // Upload holding the files of an opened logbook or draft. Its file fields
  // name files there, so the logbook is saved to it, overwritten or not.
  source: null,
  upload: '', // selected upload id, or '__new__'
  newUploadName: '',
  current: 'home', // 'home' (start page), a section key, or 'save'
  started: false, // whether the form holds a logbook being worked on
  user: null,
  uploads: [],
  refs: {target: [], sample: [], substrate: []},
  maintainer: false, // whether the user can edit the target and substrate database
  // The database of nomad.yaml, taken from the spec when it is first loaded
  // (api/spec is fetched once); see applyDatabaseChoice.
  labDatabase: undefined,
  databaseLoading: false, // a newly chosen database is being loaded
  pendingFiles: {}, // id -> File chosen but not uploaded yet (see files.js)
  exportingPdf: false, // the PDF report is being made (its data files read)
  // Counts the logbooks put in the form: a save that ends after another
  // logbook was opened does not change the new one.
  generation: 0,
  changedSinceDraft: false, // the form was changed since its draft was saved or opened
  touched: new Set(),
  shown: new Set(), // sections whose problems are all shown
  collapsed: new Set(), // collapsed step uids
  errors: [],
  rendered: [],
  saving: false,
  log: [],
  referencesLoadedAt: 0, // when targets and samples were last loaded (ms)
  dialogCancelled: null, // closes the open dialog as cancelled
};

// The rules read the form definition and the entries in NOMAD from the page's
// state when they run (see rules.js).
const {
  evaluate,
  fieldOptions,
  toNumber,
  compute,
  madeHere,
  sampleId,
  syncSampleMasks,
  sampleName,
  isEmpty,
  sectionRequirement,
  validate,
  stepTimeWarnings,
  normalTime,
  validateDraft,
} = createRules(app);

/* ---------------------------------------------------------------- helpers */

/* Texts and settings of this dashboard (the spec's `client`). */
function client() {
  return app.spec.client;
}

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/*
 * Whether `name` is a logbook file this dashboard makes, mirroring
 * is_logbook_file in common/convert.py. Only such a file may be overwritten
 * when an opened logbook is saved; the server checks it again.
 */
function isLogbookFile(name) {
  const systems = (app.spec && app.spec.systems) || [];
  if (typeof name !== 'string' || !systems.length) return false;
  return new RegExp(`^(?:${systems.map(escapeRegExp).join('|')})`
    + '_\\d{4}-\\d{2}-\\d{2}_\\d{4}(?:_[\\p{L}\\p{N}\\p{M}_.-]+)?\\.archive\\.json$', 'u').test(name);
}

/*
 * The logbook a save may overwrite, or null. A draft is a file in an upload that
 * others may write to, so the logbook it names must be in the draft's own upload
 * (`uploadId`) and be one this dashboard makes; else the save would go into
 * another upload or overwrite another file.
 */
function checkedEdit(edit, uploadId) {
  if (!edit || typeof edit !== 'object') return null;
  if (typeof edit.upload_id !== 'string' || !/^[\w-]+$/.test(edit.upload_id)) return null;
  if (uploadId !== undefined && edit.upload_id !== uploadId) return null;
  if (!isLogbookFile(edit.mainfile)) return null;
  const entryId = typeof edit.entry_id === 'string' ? edit.entry_id : null;
  // The entry's hash when it was opened: a save checks it was not changed since.
  const hash = typeof edit.entry_hash === 'string' && /^[\w-]+$/.test(edit.entry_hash) ? edit.entry_hash : null;
  return {upload_id: edit.upload_id, entry_id: entryId, mainfile: edit.mainfile, entry_hash: hash};
}

const UNVERIFIED_EDIT = 'It referred to a logbook that could not be verified, '
  + 'so saving stores it as a new logbook.';

/* The upload the logbook is saved to whatever is chosen, or null. */
function formUpload() {
  return app.edit ? app.edit.upload_id : app.source;
}

/* Where the form's files are read from, for plotting them (charts.js). */
function fileSources() {
  return {pendingFiles: app.pendingFiles, uploadId: formUpload(), readRaw: rawFileBytes};
}

function showBanner(message, kind, action) {
  const banner = document.getElementById('banner');
  banner.replaceChildren(el('span', {}, message));
  banner.className = 'banner' + (kind ? ' ' + kind : '');
  if (action) banner.append(el('button', {class: 'btn btn-text', type: 'button', onclick: action.run}, action.label));
  banner.append(el('button', {class: 'btn btn-text btn-icon', type: 'button', title: 'Close', onclick: () => { banner.hidden = true; }}, '✕'));
  banner.hidden = false;
}

/* ------------------------------------------------------------ form state */

function defaults(fields) {
  const values = {};
  for (const field of fields) {
    if ('default' in field) values[field.key] = field.default;
    else if (field.kind === 'bool') values[field.key] = false;
  }
  return values;
}

function section(key) {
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

function newItem(listSection, variantKey, list) {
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

function syncMasks() {
  maskSamples.set(app.form, syncSampleMasks(app.form, maskSamples.get(app.form) || null));
}

function newForm() {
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
function upgradeForm(form) {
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

function fillOperator(form) {
  if (!app.user || !form.run) return;
  if (!form.run.operator_name) form.run.operator_name = app.user.name || app.user.username || null;
  if (!form.run.operator_email) form.run.operator_email = app.user.email || null;
}

function errorsFor(prefix) {
  return app.errors.filter((e) => e.path === prefix || e.path.startsWith(prefix + '.'));
}

let draftTimer = null;
function changed() {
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
function saveDraft() {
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

function loadDraft() {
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

function clearDraft() {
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
function dropPendingFiles(form, pendingPaths) {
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

/* ------------------------------------------------------- NOMAD lookups */

async function loadUser() {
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

async function searchEntries(qualifiedNames, required, {owner = 'visible', pageSize = 1000, uploadId = null} = {}) {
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
function checkServerVersion() {
  const meta = document.querySelector('meta[name="script-version"]');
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
function databaseUpload() {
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

function applyDatabaseChoice() {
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

function databaseCard() {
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

async function loadDatabaseAccess() {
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

async function loadReferences() {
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
function copyFromRef(field, local, value) {
  if (!field.ref_copy) return;
  const found = app.refs[field.reference].find((r) => r.ref === value) || {};
  for (const [key, attribute] of Object.entries(field.ref_copy)) local[key] = found[attribute] ?? null;
}

async function loadUploads() {
  if (!app.user) return;
  try {
    const response = await api('/uploads?is_published=false&page_size=200&order_by=upload_create_time&order=desc');
    app.uploads = response.data || [];
  } catch (e) {
    app.uploads = [];
  }
}

function refName(kind, ref) {
  const found = app.refs[kind].find((r) => r.ref === ref);
  return found ? found.name : ref;
}

/* ------------------------------------------------------------ rendering */

function choiceOptions(field, local) {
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

function renderFields(container, fields, local, path) {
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
function awaitingTechniques(form) {
  if (!section('in_situ')) return [];
  const techniques = section('in_situ').fields.filter((f) => f.kind === 'bool');
  return (Array.isArray(form.in_situ) ? form.in_situ : []).flatMap((measurement, index) => techniques
    .filter((f) => measurement[f.key] && awaitingData(f.key, measurement))
    .map((f) => `Measurement ${index + 1}: ${f.group}`));
}

function sectionShown(path) {
  return app.shown.has(path.split('.')[0]);
}

function refresh() {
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

function itemTitle(path) {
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

function navSections() {
  return [...app.spec.sections.map((s) => ({key: s.key, title: s.title})), {key: 'save', title: 'Review and save'}];
}

const REQUIREMENT_NOTES = {
  none: 'Not needed for these process steps: it is only logged when a step needs it. '
    + 'What you enter here is not saved.',
  optional: 'Optional for these process steps: fill it in if it applies.',
};

function requirementNote(level) {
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


function go(key, focusPath) {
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

function render() {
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

/* ------------------------------------------------------------ start page */

function runLabel(form) {
  const run = (form && form.run) || {};
  const when = [run.date, run.time].filter(Boolean).join(' ');
  return [run.system || 'No system chosen yet', when, run.name].filter(Boolean).join(' · ');
}

/* Starting or opening another logbook replaces the one in the form. */
async function confirmReplace() {
  if (app.saving) {
    showBanner('Wait until the save is finished.', 'error');
    return false;
  }
  return !app.started || askConfirm('Replace the logbook in the form?',
    `Replace the logbook you are working on (${runLabel(app.form)})? `
    + 'What is not saved as a draft or logbook is lost.', 'Replace');
}

function entryList(id, empty) {
  return el('ul', {class: 'pick-list home-list', id}, el('li', {class: 'muted'}, empty));
}

function fillEntryList(id, entries, empty, onPick) {
  const list = document.getElementById(id);
  if (!list) return; // the start page was left meanwhile
  list.replaceChildren(...(entries.length ? entries.map((e) => el('li', {}, el('button', {
    type: 'button', onclick: () => onPick(e),
  }, e.title, el('span', {class: 'sub'}, e.sub)))) : [el('li', {class: 'muted'}, empty)]));
}

function renderHome(container) {
  const intro = el('div', {class: 'card'},
    el('h1', {}, client().title),
    el('p', {class: 'section-intro'}, client().intro),
    el('div', {class: 'btn-row'},
      el('button', {type: 'button', class: 'btn btn-contained', onclick: () => newLogbook(false)}, 'New logbook'),
      app.started ? el('button', {type: 'button', class: 'btn btn-outlined', onclick: () => go('run')},
        'Continue current logbook') : null));
  if (app.started) {
    const where = app.edit ? `Saved logbook ${app.edit.mainfile}`
      : (app.draft ? `Draft ${app.draft.path}` : 'Not saved yet: kept in this browser only');
    intro.append(el('div', {class: 'info'}, el('strong', {}, 'Current logbook: '), runLabel(app.form), el('br'), where));
  }
  const drafts = el('div', {class: 'card'},
    el('h2', {}, 'Drafts'),
    el('p', {class: 'muted small'}, 'Unfinished runs kept in your uploads, to continue on any computer. '
      + 'They only count as logged once the logbook is saved.'),
    entryList('home-drafts', app.user ? 'Looking for drafts…' : 'Log in to NOMAD to see your drafts.'));
  const recent = el('div', {class: 'card'},
    el('h2', {}, 'Recent logbooks'),
    entryList('home-recent', app.user ? 'Loading…' : 'Log in to NOMAD to see your logbooks.'),
    el('div', {class: 'btn-row'},
      el('button', {type: 'button', class: 'btn btn-text', onclick: openLogbookDialog}, 'Find a logbook…')));
  container.append(intro, databaseCard(), el('div', {class: 'home-grid'}, drafts, recent));
  if (!app.user) return;
  findDrafts().then(
    (entries) => fillEntryList('home-drafts', entries, 'No drafts.', (e) => openNomadDraft(e.uploadId, e.path, e.stored)),
    (e) => fillEntryList('home-drafts', [], 'Could not look for drafts: ' + e.message),
  );
  searchEntries(Object.values(app.spec.logbook_sections), null, {owner: 'user', pageSize: 8}).then(
    (entries) => fillEntryList('home-recent', entries.map(logbookItem), 'No logbooks yet.', openLogbook),
    (e) => fillEntryList('home-recent', [], 'Could not load logbooks: ' + e.message),
  );
}

function sectionHeader(s, intro) {
  const level = sectionRequirement(s, app.form);
  return [
    el('h1', {}, s.title),
    intro ? el('p', {class: 'section-intro'}, intro) : null,
    level === 'required' ? null : el('div', {class: 'info requirement-' + level}, requirementNote(level)),
  ];
}

function renderObject(container, s) {
  const card = el('div', {class: 'card'}, sectionHeader(s));
  if (s.intro) card.append(el('div', {class: 'info'}, s.intro));
  if (s.key === 'run' && app.form.recipe) {
    card.append(el('div', {class: 'info'}, 'The process steps were loaded from a recipe.'));
  }
  renderFields(card, s.fields, app.form[s.key], s.key);
  container.append(card);
}

function moveItem(list, index, offset) {
  const target = index + offset;
  if (target < 0 || target >= list.length) return;
  [list[index], list[target]] = [list[target], list[index]];
  changed();
  render();
}

function removeItem(list, index) {
  list.splice(index, 1);
  changed();
  render();
}

function itemCard(s, list, index, bodyFill, options = {}) {
  const item = list[index];
  const path = `${s.key}.${index}`;
  const collapsed = options.collapsible && app.collapsed.has(item.uid);
  const body = el('div', {class: 'item-body'});
  const header = el('div', {class: 'item-header'},
    el('h2', {'data-item-title': path}, itemTitle(path)),
    el('span', {class: 'badge', 'data-item-errors': path}),
    options.movable ? el('button', {type: 'button', class: 'btn btn-text btn-icon', title: 'Move up', disabled: index === 0, onclick: (e) => { e.stopPropagation(); moveItem(list, index, -1); }}, '↑') : null,
    options.movable ? el('button', {type: 'button', class: 'btn btn-text btn-icon', title: 'Move down', disabled: index === list.length - 1, onclick: (e) => { e.stopPropagation(); moveItem(list, index, 1); }}, '↓') : null,
    el('button', {type: 'button', class: 'btn btn-text btn-danger', onclick: (e) => { e.stopPropagation(); removeItem(list, index); }}, 'Remove'));
  const card = el('div', {class: 'item-card' + (collapsed ? ' collapsed' : '')}, header, body);
  if (options.collapsible) {
    header.style.cursor = 'pointer';
    header.title = 'Show or hide';
    header.addEventListener('click', () => {
      card.classList.toggle('collapsed');
      if (card.classList.contains('collapsed')) app.collapsed.add(item.uid);
      else app.collapsed.delete(item.uid);
    });
  }
  bodyFill(body, item, path);
  return card;
}

/* "How many": adds or removes new samples at the end of the list. */
function countControl(s, list) {
  const count = list.filter(madeHere).length;
  const input = el('input', {type: 'number', min: 0, max: 99, value: count, class: 'count-input'});
  const apply = async () => {
    const wanted = Math.max(0, Math.min(99, Number(input.value) || 0));
    let made = list.filter(madeHere);
    while (made.length < wanted) {
      list.push(newItem(s));
      made = list.filter(madeHere);
    }
    const extra = made.slice(wanted);
    const filled = extra.filter((item) => item.substrate || (item.layers || []).length || item.comments);
    if (filled.length && !(await askConfirm('Remove samples?',
      `Remove ${extra.length} sample(s), of which ${filled.length} filled in?`, 'Remove'))) {
      input.value = made.length;
      return;
    }
    for (const item of extra) list.splice(list.indexOf(item), 1);
    changed();
    render();
  };
  return el('div', {class: 'count-row'},
    el('label', {}, `Number of new and external samples`), input,
    el('button', {type: 'button', class: 'btn btn-outlined', onclick: apply}, 'Set'));
}

function renderList(container, s) {
  const intro = s.intro || (s.key === 'targets'
    ? 'Select the targets that are in the system and enter their target number for this run.' : '');
  const card = el('div', {class: 'card'}, sectionHeader(s, intro), el('div', {class: 'list-error', 'data-list-errors': s.key}));
  const list = app.form[s.key];
  if (s.count_control) card.append(countControl(s, list));
  if (s.key === 'in_situ' && awaitingTechniques(app.form).length) {
    card.append(el('div', {class: 'info'},
      `Awaiting data: ${awaitingTechniques(app.form).join(', ')}. The logbook can be saved without them.`));
  }
  list.forEach((item, index) => {
    card.append(itemCard(s, list, index, (body, it, path) => renderFields(body, s.fields, it, path)));
  });
  const actions = el('div', {class: 'btn-row'}, el('button', {
    type: 'button', class: 'btn btn-outlined',
    onclick: () => { list.push(newItem(s)); changed(); render(); },
  }, `+ Add ${s.item_label.toLowerCase()}`));
  // Only maintainers add targets and substrates, in the database upload.
  // Without a `target_entry` targets are only added in NOMAD itself.
  const database = databaseUpload();
  const usesDatabase = s.key === 'targets' || s.key === 'samples';
  if (app.maintainer && database) {
    if (s.key === 'samples') {
      actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: newSubstrateDialog}, 'New substrate in the database'));
    }
    if (client().target_entry && usesDatabase) {
      actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: newTargetDialog}, 'New target in the database'));
    }
  }
  if (database && usesDatabase) {
    actions.append(el('a', {class: 'btn btn-text', href: `${GUI}/projects/${database}`, target: '_blank', rel: 'noopener'},
      app.maintainer ? 'Edit the database in NOMAD' : 'View the database in NOMAD'));
  }
  actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: loadReferences}, 'Refresh lists'));
  card.append(actions);
  if (usesDatabase && !app.maintainer) {
    card.append(el('p', {class: 'muted small'}, 'Targets and substrates are chosen from the target and '
      + 'substrate database. Is one missing? Ask a maintainer to add it.'
      + (s.key === 'samples' ? ' An external sample on a substrate that is not in the database: '
        + 'leave the substrate empty and describe it under Substrate details.' : '')));
  }
  container.append(card);
}

function renderSteps(container, s) {
  const card = el('div', {class: 'card'}, sectionHeader(s, s.intro),
    el('div', {class: 'list-error', 'data-list-errors': s.key}));
  const system = app.form.run.system;
  if (!system) {
    card.append(el('div', {class: 'info'}, 'Choose the PVD system under Run first: the fields of the steps depend on it.'));
  } else if ((client().system_notes || {})[system]) {
    card.append(el('div', {class: 'info'}, client().system_notes[system]));
  }
  const list = app.form.steps;
  list.forEach((item, index) => {
    card.append(itemCard(s, list, index,
      (body, it, path) => renderFields(body, s.variants[it.type].fields, it, path),
      {movable: true, collapsible: true}));
  });
  const actions = el('div', {class: 'btn-row'});
  for (const [key, variant] of Object.entries(s.variants)) {
    actions.append(el('button', {
      type: 'button', class: 'btn btn-outlined',
      onclick: () => { list.push(newItem(s, key, list)); changed(); render(); },
    }, `+ ${variant.label}`));
  }
  actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: recipeDialog},
    'Load steps from a recipe…'));
  card.append(actions);
  container.append(card);
}

/* -------------------------------------------------------------- dialogs */

function openDialog(title, content) {
  document.getElementById('dialog-title').textContent = title;
  document.getElementById('dialog-cancel').textContent = 'Cancel';
  document.getElementById('dialog-body').replaceChildren(...[content].flat());
  document.getElementById('dialog').hidden = false;
}

function closeDialog() {
  document.getElementById('dialog').hidden = true;
  const cancelled = app.dialogCancelled;
  app.dialogCancelled = null;
  if (cancelled) cancelled();
}

/*
 * A yes/no question in the page's own dialog, resolving to true for yes.
 * (window.confirm() does nothing in the sandboxed frame NOMAD shows us in.)
 */
function askConfirm(title, question, yes, no = 'Cancel') {
  return askChoice(title, question, {yes}, no).then((choice) => choice === 'yes');
}

/*
 * A question with one button per choice ({key: label}), resolving to the key
 * chosen, or null when the dialog is cancelled or closed: closing it never
 * picks one of the choices.
 */
function askChoice(title, question, choices, cancel = 'Cancel') {
  return new Promise((resolve) => {
    const answer = (value) => {
      app.dialogCancelled = null;
      closeDialog();
      resolve(value);
    };
    openDialog(title, [
      el('p', {}, question),
      el('div', {class: 'btn-row'}, ...Object.entries(choices).map(([key, label], index) => el('button', {
        type: 'button', class: index ? 'btn btn-outlined' : 'btn btn-contained', onclick: () => answer(key),
      }, label))),
    ]);
    document.getElementById('dialog-cancel').textContent = cancel;
    app.dialogCancelled = () => resolve(null);
  });
}

function pickList(entries, onPick) {
  const filter = el('input', {type: 'text', placeholder: 'Filter…', class: 'filter'});
  const list = el('ul', {class: 'pick-list'});
  const fill = () => {
    const text = filter.value.toLowerCase();
    const shown = entries.filter((e) => (e.title + ' ' + e.sub).toLowerCase().includes(text));
    list.replaceChildren(...(shown.length ? shown.map((e) => el('li', {}, el('button', {
      type: 'button', onclick: () => onPick(e),
    }, e.title, el('span', {class: 'sub'}, e.sub)))) : [el('li', {class: 'muted'}, 'Nothing found.')]));
  };
  filter.addEventListener('input', fill);
  fill();
  return [el('div', {class: 'input-wrap'}, filter), list];
}

function logbookItem(e) {
  const created = String(e.entry_create_time || '').slice(0, 10);
  if (e.entry_name) return {entry: e, title: e.entry_name, sub: `${e.mainfile} · ${created}`};
  return {entry: e, title: String(e.mainfile).replace(/\.archive\.(json|yaml)$/, ''), sub: `saved ${created}`};
}

async function logbookEntries(systems) {
  const names = systems.map((s) => app.spec.logbook_sections[s]);
  return (await searchEntries(names)).map(logbookItem);
}

async function fetchLogbook(entry) {
  const response = await api(`/entries/${encodeURIComponent(entry.entry_id)}/archive`);
  return response.data.archive.data;
}

/* The hash of the entry, kept to notice a change made elsewhere; null if not found. */
async function currentEntryHash(entryId) {
  if (!entryId) return null;
  try {
    return await entryHash(entryId);
  } catch (e) {
    logLine(`Could not read the state of the saved logbook: ${e.message}`, 'warn');
    return null;
  }
}

async function openLogbook(picked) {
  if (!(await confirmReplace())) return;
  try {
    const data = await fetchLogbook(picked.entry);
    // Run and step times come on the lab's clock (see time_zone.py).
    const form = await dashboard('api/form-from-archive', {data, mode: 'edit'});
    app.form = {recipe: null, ...form};
    // A logbook not made by this dashboard (e.g. a hand-written .archive.yaml)
    // is saved as a new file instead of being overwritten.
    app.edit = checkedEdit({
      upload_id: picked.entry.upload_id, entry_id: picked.entry.entry_id, mainfile: picked.entry.mainfile,
      entry_hash: await currentEntryHash(picked.entry.entry_id),
    });
    app.source = validUploadId(picked.entry.upload_id);
    app.draft = null;
    app.upload = picked.entry.upload_id;
    app.pendingFiles = {};
    app.generation += 1;
    app.touched.clear();
    app.shown.clear();
    closeDialog();
    changed();
    go('run');
    const awaiting = awaitingTechniques(app.form);
    showBanner(`Opened ${picked.title}. `
      + (app.edit ? 'Saving overwrites this logbook.'
        : 'Its file name is not one this dashboard writes (e.g. a hand-written or older logbook), '
          + 'so saving stores it as a new logbook in the same upload.')
      + (awaiting.length ? ` Awaiting in-situ data: ${awaiting.join(', ')}.` : ''));
  } catch (e) {
    showBanner('Could not open the logbook: ' + e.message, 'error');
  }
}

async function openLogbookDialog() {
  if (!app.user) return showBanner('Log in to NOMAD to open logbooks.', 'error');
  openDialog('Open logbook', el('p', {class: 'muted'}, 'Loading…'));
  try {
    const entries = await logbookEntries(app.spec.systems);
    openDialog('Open logbook', pickList(entries, openLogbook));
  } catch (e) {
    openDialog('Open logbook', el('p', {class: 'error'}, 'Could not load logbooks: ' + e.message));
  }
}

async function recipeDialog() {
  if (!app.user) return showBanner('Log in to NOMAD to load recipes.', 'error');
  const system = app.form.run.system;
  if (!system) {
    go('run');
    return showBanner('Choose the PVD system first: a recipe must be from the same system.', 'error');
  }
  openDialog('Load recipe', el('p', {class: 'muted'}, 'Loading…'));
  try {
    const entries = (await logbookEntries([system]))
      .filter((e) => !app.edit || e.entry.entry_id !== app.edit.entry_id);
    openDialog(`Load recipe (${system})`, [
      el('p', {class: 'muted'}, 'The process steps of the chosen logbook are added after the current steps. '
        + 'Samples are not copied: the steps apply to the samples of this run.'),
      ...pickList(entries, async (picked) => {
        try {
          const data = await fetchLogbook(picked.entry);
          const recipe = await dashboard('api/form-from-archive', {data, mode: 'recipe'});
          const hasTargets = app.form.targets.some((t) => t.target);
          if (!hasTargets) app.form.targets = recipe.targets;
          app.form.steps.push(...recipe.steps);
          app.form.recipe = entryRef(picked.entry.upload_id, picked.entry.entry_id);
          closeDialog();
          changed();
          go('steps');
          showBanner(`Added ${recipe.steps.length} steps from ${picked.title}`
            + (hasTargets ? '.' : ' and its targets.') + ' Check the targets'
            + (client().mask_systems.includes(system) ? '.' : ' and choose the sample of each deposition step.'));
        } catch (e) {
          showBanner('Could not load the recipe: ' + e.message, 'error');
        }
      }),
    ]);
  } catch (e) {
    openDialog('Load recipe', el('p', {class: 'error'}, 'Could not load logbooks: ' + e.message));
  }
}

function uploadSelect(onChange) {
  const select = el('select', {onchange: (e) => { app.upload = e.target.value; onChange && onChange(); }});
  const options = [el('option', {value: ''}, 'Choose an upload…'),
    el('option', {value: '__new__'}, '+ New upload')];
  for (const upload of app.uploads) {
    options.push(el('option', {value: upload.upload_id},
      `${upload.upload_name || 'Unnamed upload'} (${String(upload.upload_create_time || '').slice(0, 10)})`));
  }
  select.replaceChildren(...options);
  select.value = app.upload;
  return select;
}

async function ensureUpload() {
  if (formUpload()) return formUpload();
  if (app.upload && app.upload !== '__new__') return app.upload;
  if (app.upload === '__new__') {
    const name = encodeURIComponent(app.newUploadName || client().upload_name);
    const response = await api(`/uploads?upload_name=${name}`, {method: 'POST'});
    app.upload = response.upload_id;
    await loadUploads();
    return app.upload;
  }
  throw new Error('Choose an upload first.');
}

/*
 * Add an entry to one of the databases (targets, substrates) without leaving
 * the form. `place` puts the new entry into the form, e.g. into the first
 * empty target row.
 */
function newEntryDialog({kind, noun, intro, fields, build, place}) {
  if (!app.user) return showBanner(`Log in to NOMAD to add ${noun}s.`, 'error');
  const database = databaseUpload();
  if (!app.maintainer || !database) {
    return showBanner(`Only maintainers add ${noun}s to the target and substrate database.`, 'error');
  }
  const values = Object.fromEntries(fields.map((f) => [f.key, '']));
  const message = el('p', {class: 'error'});
  const input = (f) => el('div', {class: 'field'},
    el('label', {class: f.required ? 'required' : ''}, f.label),
    el('div', {class: 'input-wrap'}, el('input', {type: f.type || 'text', placeholder: f.placeholder || '',
      oninput: (e) => { values[f.key] = e.target.value.trim(); }})));
  const create = el('button', {type: 'button', class: 'btn btn-contained', onclick: async () => {
    const missing = fields.find((f) => f.required && !values[f.key]);
    if (missing) {
      message.textContent = `Enter the ${missing.label.toLowerCase()}.`;
      return;
    }
    create.disabled = true;
    try {
      const uploadId = database;
      const data = {m_def: app.spec.reference_sections[kind], ...build(values)};
      const fileName = fileNameFor(`${kind}_${data.name || data.material}_${uid().slice(0, 6)}`) + '.archive.json';
      const response = await putArchive(uploadId, fileName, {data}, false);
      const entry = response.processing && response.processing.entry_id;
      await loadReferences();
      if (entry) place(entryRef(uploadId, entry), data);
      closeDialog();
      changed();
      render();
      showBanner(`${noun[0].toUpperCase() + noun.slice(1)} ${data.name || data.material} added to the database.`, 'success');
    } catch (e) {
      message.textContent = `Could not create the ${noun}: ${e.message}`;
      create.disabled = false;
    }
  }}, `Create ${noun}`);
  openDialog(`New ${noun} in the database`, [
    el('p', {class: 'muted'}, intro),
    el('p', {class: 'muted small'}, `Saved in the target and substrate database (upload ${database}).`),
    el('div', {class: 'grid'}, ...fields.map(input)),
    message,
    el('div', {class: 'btn-row'}, create),
  ]);
}

function setReference(field, local, ref) {
  local[field.key] = ref;
  copyFromRef(field, local, ref);
}

function newTargetDialog() {
  newEntryDialog({
    kind: 'target',
    noun: 'target',
    intro: client().target_entry.intro,
    // A field with a `scale` is a number, multiplied into the schema's unit.
    fields: client().target_entry.fields,
    build: (v) => Object.fromEntries(client().target_entry.fields.map((f) => {
      const value = v[f.key];
      if (!value) return [f.key, null];
      if (f.type === 'date') return [f.key, value + 'T00:00:00+00:00'];
      if (f.scale) return [f.key, toNumber(value) === null ? null : toNumber(value) * f.scale];
      return [f.key, value];
    }).filter(([, value]) => value !== null)),
    place: (ref) => {
      const empty = app.form.targets.find((t) => !t.target);
      if (empty) empty.target = ref;
      else app.form.targets.push({...newItem(section('targets')), target: ref});
    },
  });
}

function newSubstrateDialog() {
  const samples = section('samples');
  newEntryDialog({
    kind: 'substrate',
    noun: 'substrate',
    intro: 'Creates a Substrate type entry: a kind of substrate that samples are made on, '
      + 'e.g. SrTiO3 10x10 mm. Its material is used in the sample names; NOMAD finds '
      + 'the samples by the elements of its chemical formula.',
    fields: [
      {key: 'material', label: 'Material', required: true, placeholder: 'e.g. SrTiO3'},
      {key: 'chemical_formula', label: 'Chemical formula', required: true,
        placeholder: 'e.g. SrTiO3 or Si, not a lab name'},
      {key: 'size', label: 'Size', placeholder: 'e.g. 10x10 mm or 1" with flat'},
      {key: 'name', label: 'Name (optional, defaults to material and size)'},
      {key: 'supplier', label: 'Supplier'},
    ],
    build: (v) => Object.fromEntries(Object.entries(v).filter(([, value]) => value)),
    place: (ref, data) => {
      const field = samples.fields.find((f) => f.key === 'substrate');
      const empty = app.form.samples.find((item) => madeHere(item) && !item.substrate);
      if (!empty) return;
      setReference(field, empty, ref);
      // In case the search does not list the new entry yet.
      empty.substrate_material = empty.substrate_material || data.material;
    },
  });
}

/* ---------------------------------------------------------------- save */

function describeError(error) {
  const [key, index, field] = error.path.split('.');
  const s = section(key);
  if (!s) return error.message;
  let where = s.title;
  if (index !== undefined && s.kind !== 'object') where += ` › ${itemTitle(`${key}.${index}`)}`;
  const fieldKey = s.kind === 'object' ? index : field;
  if (fieldKey) {
    let fields = s.fields;
    if (s.kind === 'variant_list') {
      const item = app.form.steps[Number(index)];
      fields = item && s.variants[item.type] ? s.variants[item.type].fields : [];
    }
    const f = (fields || []).find((x) => x.key === fieldKey);
    if (f) where += ` › ${f.group ? f.group + ' › ' : ''}${f.label}`;
  }
  return {where, message: error.message, section: key};
}

function renderSave(container) {
  const card = el('div', {class: 'card'}, el('h1', {}, 'Review and save'));
  const status = el('div', {id: 'save-status'});
  card.append(status);

  const where = el('div', {class: 'grid'});
  if (app.edit) {
    where.append(el('div', {class: 'field wide'}, el('span', {class: 'label'}, 'Saved to'),
      el('div', {class: 'computed'}, `${app.edit.mainfile} in upload ${app.edit.upload_id} (overwritten on save)`)));
  } else if (app.source) {
    where.append(el('div', {class: 'field wide'}, el('span', {class: 'label'}, 'Saved to'),
      el('div', {class: 'computed'}, `A new logbook in upload ${app.source}, which holds its files`)));
  } else {
    const nameField = el('div', {class: 'field', id: 'new-upload-name'},
      el('label', {}, 'Name of the new upload'),
      el('div', {class: 'input-wrap'}, el('input', {type: 'text', value: app.newUploadName,
        oninput: (e) => { app.newUploadName = e.target.value; }})));
    where.append(el('div', {class: 'field'}, el('label', {class: 'required'}, 'Upload'),
      el('div', {class: 'input-wrap'}, uploadSelect(() => { nameField.hidden = app.upload !== '__new__'; updateSaveState(); }))),
    nameField);
    nameField.hidden = app.upload !== '__new__';
  }
  card.append(where);

  const save = el('button', {type: 'button', class: 'btn btn-contained', id: 'btn-save', onclick: saveLogbook}, 'Save logbook to NOMAD');
  const draft = el('button', {type: 'button', class: 'btn btn-outlined', id: 'btn-save-draft', onclick: saveDraftToNomad}, 'Save draft');
  const pdf = el('button', {type: 'button', class: 'btn btn-text', onclick: exportPdf}, 'Export as PDF');
  card.append(el('div', {class: 'btn-row'}, save, draft, pdf));
  card.append(el('p', {class: 'muted small'}, 'A draft keeps an unfinished run in the upload so it can be '
    + 'continued on another computer. Drafts are not logbooks: only a complete, saved logbook counts as logged.'));
  card.append(el('div', {class: 'save-result', id: 'save-log'}));
  container.append(card);
  renderLog();
}

function updateSaveState() {
  const status = document.getElementById('save-status');
  if (!status) return;
  if (app.errors.length) {
    const items = app.errors.map((error) => {
      const d = describeError(error);
      return el('li', {}, el('a', {onclick: () => { app.shown.add(d.section); go(d.section, error.path); }}, d.where),
        ' — ', d.message);
    });
    status.replaceChildren(el('div', {class: 'list-error'},
      `${app.errors.length} ${app.errors.length === 1 ? 'thing is' : 'things are'} still missing. `
      + 'The logbook can only be saved when it is complete.'),
    el('ul', {class: 'problems'}, items));
  } else {
    const awaiting = awaitingTechniques(app.form);
    status.replaceChildren(el('div', {class: 'banner success', style: 'margin: 8px 0 16px'},
      'Everything is filled in.' + (awaiting.length ? ` In-situ data still to come: ${awaiting.join(', ')}.` : '')));
  }
  const noUpload = !formUpload() && !app.draft && !app.upload;
  const reason = !app.user ? 'Log in to NOMAD first' : (noUpload ? 'Choose an upload' : '');
  const save = document.getElementById('btn-save');
  if (save) {
    save.disabled = app.saving || Boolean(app.errors.length) || Boolean(reason);
    save.title = reason;
  }
  const draft = document.getElementById('btn-save-draft');
  if (draft) {
    const draftErrors = validateDraft(app.form);
    draft.disabled = app.saving || Boolean(reason) || Boolean(draftErrors.length);
    draft.title = reason || draftErrors.map((e) => e.message).join(' ');
  }
}

/** A line of the save log: `kind` is 'ok', 'warn', 'err' or none; `source` names what it is about. */
function logLine(text, kind, source = null) {
  app.log.push({text, kind, source});
  renderLog();
}

const isProblem = (line) => line.kind === 'err' || line.kind === 'warn';

function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}

/** The outcome of the save so far, as a banner: what needs attention first. */
function logSummary(lines) {
  const errors = lines.filter((line) => line.kind === 'err').length;
  const warnings = lines.filter((line) => line.kind === 'warn').length;
  if (app.saving) return el('div', {class: 'banner', role: 'status'}, 'Saving…');
  if (errors) {
    return el('div', {class: 'banner error', role: 'alert'}, plural(errors, 'error')
      + (warnings ? ` and ${plural(warnings, 'warning')}` : '') + ': see below.');
  }
  if (warnings) {
    return el('div', {class: 'banner warning', role: 'status'}, `Done, with ${plural(warnings, 'warning')} to check.`);
  }
  return el('div', {class: 'banner success', role: 'status'}, 'Done.');
}

function notice(line) {
  return el('li', {class: `notice ${line.kind}`},
    el('span', {class: 'notice-icon', 'aria-hidden': 'true'}, line.kind === 'err' ? '×' : '!'),
    el('div', {class: 'notice-body'},
      el('span', {class: 'visually-hidden'}, line.kind === 'err' ? 'Error: ' : 'Warning: '),
      line.source ? el('div', {class: 'notice-source'}, line.source) : null,
      el('div', {}, line.text)));
}

function renderLog() {
  const log = document.getElementById('save-log');
  if (!log) return;
  if (!app.log.length) {
    log.replaceChildren();
    return;
  }
  const problems = app.log.filter(isProblem);
  const links = app.log.filter((line) => line.link);
  const steps = app.log.filter((line) => !line.link && !isProblem(line));
  setChildren(log,
    logSummary(app.log),
    problems.length ? el('ul', {class: 'notices'}, problems.map(notice)) : null,
    // A new tab: NOMAD's sandboxed frame blocks navigating the page itself (_top).
    links.length ? el('div', {class: 'btn-row'}, links.map((line) =>
      el('a', {class: 'btn btn-outlined', href: line.link, target: '_blank', rel: 'noopener'}, line.text))) : null,
    steps.length ? el('details', {class: 'save-steps', open: app.saving},
      el('summary', {}, `Steps (${steps.length})`),
      el('ul', {class: 'log'}, steps.map((line) => el('li', {class: line.kind || ''}, line.text)))) : null,
  );
}

async function processingMessages(response, label) {
  const processing = (response && response.processing) || {};
  const entry = processing.entry || {};
  const shown = new Set();
  for (const message of entry.errors || []) { logLine(message, 'err', label); shown.add(message); }
  for (const message of entry.warnings || []) { logLine(message, 'warn', label); shown.add(message); }
  // What the normalizers logged, e.g. a data file that could not be read: kept
  // in the entry's processing logs, not in the answer to the save.
  if (!processing.entry_id) return;
  let problems;
  try {
    problems = await processingProblems(processing.entry_id);
  } catch (e) {
    logLine(`Could not read the processing log from NOMAD (${e.message}).`, 'warn', label);
    return;
  }
  for (const {level, event} of problems) {
    if (!shown.has(event)) logLine(event, level === 'WARNING' ? 'warn' : 'err', label);
  }
}

/*
 * A pending file is kept under `<field path>.<position in the list>`, e.g.
 * `in_situ.0.rheed_pattern_export_files.2`. The files of a list item go into
 * a folder of their own (`in_situ_1`), so equal file names of two
 * measurements do not overwrite each other.
 */
async function uploadPendingFiles(uploadId, directory, form = app.form) {
  const fields = fileFieldsOf(app.spec);
  // The files at hand when the save started: opening another logbook meanwhile
  // resets app.pendingFiles, but not what this save uploads for its form.
  const files = {...app.pendingFiles};
  const folders = planUploads(form, fields, files, directory).map((g) => g.folder);
  // The names already in each folder, so none is replaced (files.planUploads).
  const existing = {};
  for (const folder of folders) existing[folder] = await folderFileNames(uploadId, folder);
  for (const group of planUploads(form, fields, files, directory, existing)) {
    // One request per file (putRawFile); each file is marked uploaded at once,
    // so a save that fails halfway does not upload the first files again.
    for (const f of group.files) {
      await putRawFile(uploadId, group.folder, f);
      f.target(`${group.folder}/${f.name}`);
      delete app.pendingFiles[f.id];
      logLine(`Uploaded ${group.folder}/${f.name}`, 'ok');
    }
  }
}

/* A copy of the form without the files not uploaded yet: what the server checks first. */
function formWithoutPending(form) {
  const copy = JSON.parse(JSON.stringify(form));
  stripPending(copy, fileFieldsOf(app.spec), {});
  return copy;
}

/*
 * Saving needs the NOMAD session; checked before anything is written. `again`
 * is what to do once logged in again.
 */
async function checkSession(again = 'save again') {
  try {
    await api('/users/me');
  } catch (e) {
    if (e.status === 401) {
      throw new Error(`Your NOMAD session has expired. Log in to NOMAD again in another tab, then ${again}: `
        + 'the form is kept.');
    }
    throw e;
  }
}

/** Throws unless api/archive returned the files of a logbook without errors. */
function checkArchiveResult(result) {
  const errors = result.errors || [];
  if (errors.length) {
    throw new Error('The server found problems: ' + errors.map((e) => `${e.path}: ${e.message}`).join('; '));
  }
  if (!result.logbook_file || !Array.isArray(result.files) || !result.files.length) {
    throw new Error('The server returned no logbook to save.');
  }
}

async function saveLogbook() {
  if (app.saving) return;
  let rerender = false;
  app.errors = validate(app.form, app.spec);
  if (app.errors.length) {
    app.spec.sections.forEach((s) => app.shown.add(s.key));
    return refresh();
  }
  app.saving = true;
  app.log = [];
  updateSaveState();
  // The form being saved; another logbook may be opened when the save ends.
  const generation = app.generation;
  const form = app.form;
  const current = () => app.generation === generation;
  try {
    await checkSession();
    // Checked again here, whichever way the logbook was opened: the save goes
    // to the upload of `app.edit` and overwrites its file.
    if (app.edit && !checkedEdit(app.edit, app.draft ? app.draft.upload_id : undefined)) {
      app.edit = null;
      rerender = true;
      logLine('The logbook to overwrite could not be verified, so it is saved as a new logbook.', 'warn');
    }
    const logbookFile = app.edit ? app.edit.mainfile : null;
    // The opened logbook as it is now: the server refuses to overwrite one with
    // steps the form cannot hold, before anything is uploaded.
    const opened = logbookFile ? await readArchiveData(app.edit.upload_id, logbookFile) : null;
    // Checked without the files still to upload: only the uploaded ones count.
    let result = await dashboard('api/archive', {
      form: formWithoutPending(form), logbook_file: logbookFile, existing: {logbook: opened, samples: {}},
      database_upload_id: databaseUpload(),
    });
    const fileError = result.errors.find((e) => e.path === 'logbook_file');
    if (fileError) {
      app.edit = null;
      rerender = true;
      logLine(fileError.message, 'err');
      showBanner(`${fileError.message} Save again to store it as a new logbook.`, 'error');
      return;
    }
    checkArchiveResult(result);
    const uploadId = await ensureUpload();
    logLine(`Saving to upload ${uploadId}`);
    // A new logbook never overwrites a file: stop before uploading anything.
    const logbook = result.files.find((f) => f.kind === 'logbook');
    if (logbook && !logbook.overwrite && await rawExists(uploadId, logbook.file_name)) {
      throw new Error(`${logbook.file_name} already exists in this upload. `
        + 'Change the run name or time, or open the existing logbook.');
    }
    // An opened logbook changed elsewhere since (e.g. in NOMAD's editor): ask first.
    let hash = logbook && logbook.overwrite && app.edit ? app.edit.entry_hash : null;
    if (logbook && logbook.overwrite && !hash) {
      logLine('Whether the logbook was changed in NOMAD since it was opened could not be checked.', 'warn');
    }
    if (hash) {
      const now = await currentEntryHash(app.edit.entry_id);
      if (now && now !== hash) {
        const choice = await askChoice('Logbook changed elsewhere',
          `${logbook.file_name} (or a file next to it in the upload) was changed in NOMAD after you `
          + 'opened it here. Overwrite it with this form '
          + '(what the form holds replaces those changes; values the form does not hold are kept), '
          + 'or save this form as a new logbook?',
          {overwrite: 'Overwrite it', new: 'Save as a new logbook'});
        if (choice === 'new') {
          app.edit = null;
          rerender = true;
          showBanner('Save again to store the form as a new logbook.');
          return;
        }
        if (choice !== 'overwrite') {
          showBanner('Not saved: the form is kept. Open the logbook again to see what changed.');
          return;
        }
        hash = now;
      }
    }
    // Uploads nothing when no file is waiting (files of removed items are left out).
    const directory = `${client().file_dir}/${result.logbook_file.replace(/\.archive\.json$/, '')}`;
    await uploadPendingFiles(uploadId, directory, form);
    if (current()) saveDraft();
    // The files the save overwrites, as they are now: what the form does not
    // hold is kept from them (convert.form_to_files).
    const existing = {logbook: null, samples: {}};
    for (const file of result.files.filter((f) => f.overwrite)) {
      const data = await readArchiveData(uploadId, file.file_name);
      if (file.kind === 'logbook') existing.logbook = data;
      else if (data) existing.samples[file.file_name] = data;
    }
    // Built again with the uploaded file names. Checked like the first time:
    // with errors there are no files, and an unchecked result would be
    // reported as saved and the draft deleted.
    result = await dashboard('api/archive', {
      form, logbook_file: logbookFile, existing, database_upload_id: databaseUpload(),
    });
    const keptError = (result.errors || []).find((e) => e.path === 'logbook_file');
    if (keptError) {
      app.edit = null;
      rerender = true;
      throw new Error(`${keptError.message} Save again to store it as a new logbook.`);
    }
    checkArchiveResult(result);
    // Checked again right before the first write: the uploads above take time.
    if (hash) {
      const now = await currentEntryHash(app.edit.entry_id);
      if (now && now !== hash) {
        throw new Error(`${logbook.file_name} was changed in NOMAD during this save; nothing of it `
          + 'was written but the data files. Save again to decide whether to overwrite it.');
      }
    }
    let logbookEntry = null;
    for (const file of result.files) {
      let response;
      try {
        response = await putArchive(uploadId, file.file_name, file.archive, file.overwrite,
          file.kind === 'logbook' ? hash : null);
      } catch (e) {
        if (e.status === 409 && /hash/i.test(e.message)) {
          throw new Error(`${file.file_name} was changed in NOMAD during this save. Save again to decide `
            + 'whether to overwrite it.');
        }
        if (e.status === 409 || /exist/i.test(e.message)) {
          throw new Error(`${file.file_name} already exists in this upload. `
            + (file.kind === 'sample'
              ? 'A sample with this ID was saved before: check the date and time of the run.'
              : 'Change the run name or time, or open the existing logbook.'));
        }
        throw e;
      }
      const label = file.kind === 'sample' ? `Sample ${file.archive.data.sample_id}` : `Logbook ${file.file_name}`;
      logLine(`${label} saved`, 'ok');
      await processingMessages(response, label);
      if (file.kind === 'sample') {
        const item = form.samples.find((s) => s.uid === file.uid);
        if (item) {
          // From now on the sample keeps this ID and its entry is updated on save.
          item.ref = file.reference;
          item.sample_id = file.archive.data.sample_id;
          item.sample_uuid = file.archive.data.sample_uuid;
          // Kept at once: a save that fails later must not make the sample again.
          if (current()) saveDraft();
        }
      } else {
        logbookEntry = response.processing && response.processing.entry_id;
      }
    }
    for (const warning of result.warnings || []) {
      const sample = /^samples\.(\d+)$/.exec(warning.path || '');
      logLine(warning.message, 'warn', sample ? `Sample ${Number(sample[1]) + 1}` : null);
    }
    if (!current()) {
      // Another logbook was opened meanwhile: it is left as it is.
      logLine(`Saved ${result.logbook_file}; the form now holds another logbook.`, 'ok');
      return;
    }
    await deleteNomadDraft();
    app.edit = {
      upload_id: uploadId, entry_id: logbookEntry, mainfile: result.logbook_file,
      entry_hash: await currentEntryHash(logbookEntry),
    };
    app.source = uploadId;
    app.upload = uploadId;
    if (logbookEntry) {
      app.log.push({text: 'Open the logbook in NOMAD', link: `${GUI}/projects/${uploadId}/entries/${logbookEntry}`, kind: 'ok'});
    }
    app.log.push({text: 'Open the upload in NOMAD', link: `${GUI}/projects/${uploadId}`, kind: 'ok'});
    renderLog();
    showBanner('The logbook was saved to NOMAD. Further saves update the same logbook.', 'success',
      {label: 'Start a new logbook', run: () => newLogbook(true)});
    clearDraft();
  } catch (e) {
    logLine('Saving failed: ' + e.message, 'err');
  } finally {
    app.saving = false;
    renderLog();  // the summary of the finished save
    // The save card shows where the logbook goes, which changed.
    if (rerender && app.current === 'save') render();
    else refresh();
  }
}

/* ------------------------------------------------------------ PDF export */

/*
 * The logbook as a PDF report (pdf.js). Only the fields that apply and are
 * filled in are listed, like in the saved logbook.
 */

function displayValue(field, local) {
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
      return plots.map((plot) => ({kind: 'chart', caption: fileName, ...plot}));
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
async function exportPdf() {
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

/* ---------------------------------------------------- drafts on NOMAD */

/*
 * A draft is the form state kept as a plain file in the upload
 * (e.g. pld_drafts/<run>.draft.json). No parser reads it, so it never becomes an
 * entry: only the final save creates the logbook and sample entries, and it
 * deletes the draft.
 */

async function saveDraftToNomad() {
  if (app.saving) return;
  if (!app.user) return showBanner('Log in to NOMAD to save a draft.', 'error');
  const problems = validateDraft(app.form);
  if (problems.length) {
    app.shown.add('run');
    go('run', problems[0].path);
    return showBanner('A draft needs the PVD system, date and start time of the run.', 'error');
  }
  if (!app.edit && !app.draft && !app.upload) {
    go('save');
    return showBanner('Choose the upload to keep the draft in.', 'error');
  }
  app.saving = true;
  app.log = [];
  updateSaveState();
  const generation = app.generation;
  const form = app.form;
  try {
    await checkSession();
    const uploadId = app.draft ? app.draft.upload_id : await ensureUpload();
    let path = app.draft && app.draft.upload_id === uploadId ? app.draft.path : null;
    if (!path) {
      const named = await dashboard('api/draft-name', {form});
      if (named.errors.length) throw new Error(named.errors.map((e) => e.message).join(' '));
      path = named.path;
    }
    // Another computer may have saved this draft since it was opened here.
    const stored = await readNomadDraft(uploadId, path);
    if (stored && (!app.draft || stored.savedAt !== app.draft.savedAt)) {
      const by = stored.savedBy ? ` by ${stored.savedBy}` : '';
      const choice = await askChoice('Draft changed elsewhere',
        `This draft was saved${by} on ${new Date(stored.savedAt).toLocaleString()}, after you opened it here. `
        + 'Overwrite it with this form, or load that version instead (this form is then lost)?',
        {overwrite: 'Overwrite', load: 'Load that version'});
      if (choice === 'load') {
        openNomadDraft(uploadId, path, stored, true);
        return;
      }
      if (choice !== 'overwrite') {
        showBanner('The draft was not saved: the form is kept as it is.');
        return;
      }
    }
    const directory = path.slice(0, path.lastIndexOf('/'));
    const fileName = path.slice(path.lastIndexOf('/') + 1);
    const stem = fileName.replace(/\.draft\.json$/, '');
    await uploadPendingFiles(uploadId, `${client().file_dir}/${stem}`, form);
    const draft = {
      version: DRAFT_VERSION,
      form,
      edit: app.edit,
      savedAt: new Date().toISOString(),
      savedBy: app.user.name || app.user.username || '',
    };
    await api(`${uploadPath(uploadId, 'raw', directory)}?file_name=${encodeURIComponent(fileName)}`
      + '&overwrite_if_exists=true&wait_for_processing=false', {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(draft),
    });
    logLine(`Draft saved as ${path}`, 'ok');
    if (app.generation !== generation) return; // another logbook was opened meanwhile
    app.draft = {upload_id: uploadId, path, savedAt: draft.savedAt};
    app.changedSinceDraft = false;
    // Files added to the form were just uploaded here.
    app.source = uploadId;
    app.upload = uploadId;
    saveDraft();
    showBanner(`Draft saved in the upload at ${new Date(draft.savedAt).toLocaleTimeString()}. Continue it on any `
      + 'computer from the start page. It only counts as logged once the logbook is saved.', 'success');
  } catch (e) {
    logLine('Saving the draft failed: ' + e.message, 'err');
    showBanner('Saving the draft failed: ' + e.message, 'error');
  } finally {
    app.saving = false;
    renderLog();  // the summary of the finished save
    refresh();
  }
}

async function deleteNomadDraft() {
  if (!app.draft) return;
  try {
    await api(uploadPath(app.draft.upload_id, 'raw', app.draft.path), {method: 'DELETE'});
    logLine('Draft removed: the logbook is saved.', 'ok');
  } catch (e) {
    if (e.status !== 404) logLine(`The draft ${app.draft.path} could not be removed: ${e.message}`, 'warn');
  }
  app.draft = null;
}

async function openNomadDraft(uploadId, path, listed, force) {
  const same = app.draft && app.draft.upload_id === uploadId && app.draft.path === path;
  // The form's own draft only replaces it without asking when nothing changed since.
  if (!force && !(same && !app.changedSinceDraft) && !(await confirmReplace())) return;
  // As it is now, not as it was when the start page listed it.
  let stored;
  try {
    stored = await readNomadDraft(uploadId, path);
  } catch (e) {
    return showBanner(`The draft could not be read: ${e.message}`, 'error');
  }
  if (!stored || !stored.form) return showBanner('The draft was not found or is not a draft of this dashboard.', 'error');
  app.form = upgradeForm(stored.form);
  // Files a draft names are uploaded; a left-over token (e.g. a draft written
  // by hand) has no file here.
  const dropped = stripPending(app.form, fileFieldsOf(app.spec), {});
  // The draft is a file others in the upload can change: only a logbook of
  // this upload, made by this dashboard, may be overwritten by the save.
  app.edit = checkedEdit(stored.edit, uploadId);
  const unverified = Boolean(stored.edit) && !app.edit;
  app.source = uploadId;
  app.draft = {upload_id: uploadId, path, savedAt: stored.savedAt};
  app.upload = uploadId;
  app.pendingFiles = {};
  app.generation += 1;
  app.touched.clear();
  app.shown.clear();
  closeDialog();
  changed();
  app.changedSinceDraft = false; // the form is the draft as saved
  go('run');
  showBanner(`Continuing the draft ${path}, saved ${new Date(stored.savedAt).toLocaleString()}`
    + (stored.savedBy ? ` by ${stored.savedBy}` : '') + '.'
    + (dropped ? ` ${dropped} file(s) in it were never uploaded: add them again.` : '')
    + (unverified ? ` ${UNVERIFIED_EDIT}` : ''), unverified ? 'error' : undefined);
}

/* The drafts in the user's unpublished uploads, newest first. */
async function findDrafts() {
  await loadUploads();
  const found = await Promise.all(app.uploads.map(async (upload) => {
    let listing;
    try {
      listing = await api(`${uploadPath(upload.upload_id, 'rawdir', client().draft_dir)}?page_size=200`);
    } catch (e) {
      return [];
    }
    const files = ((listing.directory_metadata || {}).content || [])
      .filter((f) => f.is_file && /^[\p{L}\p{N}\p{M}_.-]+\.draft\.json$/u.test(f.name));
    return Promise.all(files.map(async (f) => {
      const path = `${client().draft_dir}/${f.name}`;
      const stored = await readNomadDraft(upload.upload_id, path).catch(() => null);
      if (!stored || !stored.form) return null;
      return {
        title: f.name.replace(/\.draft\.json$/, ''),
        sub: `${upload.upload_name || upload.upload_id} · saved `
          + (stored.savedAt ? new Date(stored.savedAt).toLocaleString() : 'at an unknown time')
          + (stored.savedBy ? ` by ${stored.savedBy}` : ''),
        uploadId: upload.upload_id, path, stored,
      };
    }));
  }));
  const savedAt = (e) => String(e.stored.savedAt || '');
  return found.flat().filter(Boolean).sort((a, b) => savedAt(b).localeCompare(savedAt(a)));
}

/* ----------------------------------------------------------- lifecycle */

async function newLogbook(force) {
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

function step(offset) {
  const keys = navSections().map((s) => s.key);
  const position = keys.indexOf(app.current);
  if (offset > 0 && app.current !== 'save') app.shown.add(app.current);
  const next = keys[position + offset];
  if (next) go(next);
}

async function init() {
  document.getElementById('btn-home').addEventListener('click', () => go('home'));
  document.getElementById('brand').addEventListener('click', () => go('home'));
  document.getElementById('btn-draft-save').addEventListener('click', saveDraftToNomad);
  document.getElementById('btn-pdf').addEventListener('click', exportPdf);
  document.getElementById('btn-prev').addEventListener('click', () => step(-1));
  document.getElementById('btn-next').addEventListener('click', () => step(1));
  document.getElementById('dialog-cancel').addEventListener('click', closeDialog);
  document.getElementById('dialog').addEventListener('click', (e) => {
    if (e.target.id === 'dialog') closeDialog();
  });

  try {
    app.spec = await dashboard('api/spec');
  } catch (e) {
    document.getElementById('section').replaceChildren(el('div', {class: 'card'}, 'Could not load the form: ' + e.message));
    return;
  }
  checkServerVersion();
  app.newUploadName = client().upload_name;
  app.form = newForm();
  app.errors = validate(app.form, app.spec);
  render();
  // The logbook last worked on in this browser by this user is offered on the
  // start page, or opened straight away when the page is reloaded inside the form.
  await loadUser();
  applyDatabaseChoice();
  restoreLocalDraft();
  app.errors = validate(app.form, app.spec);
  app.referencesLoadedAt = Date.now();
  render();
  await Promise.all([loadDatabaseAccess(), loadReferences(), loadUploads()]);
  // Render again: the operator is filled in from the login.
  render();
}

function restoreLocalDraft() {
  // Something was started while the login was looked up: it is kept.
  if (app.started) return;
  const draft = loadDraft();
  if (!draft) return;
  const linked = window.location.hash.slice(1);
  app.form = draft.form;
  app.draft = draft.draft || null;
  app.edit = checkedEdit(draft.edit, app.draft ? app.draft.upload_id : undefined);
  // Kept by older versions only as the upload of `edit` or `draft`.
  app.source = validUploadId(draft.source)
    || (app.draft ? validUploadId(app.draft.upload_id) : null)
    || (app.edit ? app.edit.upload_id : null);
  app.upload = draft.upload || '';
  app.started = true;
  // The browser keeps every edit, the draft in NOMAD only what was saved: so
  // opening that draft asks first.
  app.changedSinceDraft = true;
  upgradeForm(app.form);
  fillOperator(app.form);
  const dropped = dropPendingFiles(app.form, draft.pending);
  if (dropped) {
    showBanner(`Choose the ${dropped} file(s) of the current logbook again: `
      + 'files are only kept until the page is closed.');
  }
  if (navSections().some((s) => s.key === linked)) app.current = linked;
}

init();
