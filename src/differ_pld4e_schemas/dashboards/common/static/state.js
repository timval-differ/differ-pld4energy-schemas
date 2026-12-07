// @ts-check
/*
 * The page's state: the one `app` object every module reads and changes, the
 * rules bound to it (rules.js), and small helpers over it.
 */

import {createRules} from './rules.js';
import {el} from './dom.js';
import {rawFileBytes} from './nomad-api.js';

export const app = {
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
export const {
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

/* Texts and settings of this dashboard (the spec's `client`). */
export function client() {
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
export function checkedEdit(edit, uploadId) {
  if (!edit || typeof edit !== 'object') return null;
  if (typeof edit.upload_id !== 'string' || !/^[\w-]+$/.test(edit.upload_id)) return null;
  if (uploadId !== undefined && edit.upload_id !== uploadId) return null;
  if (!isLogbookFile(edit.mainfile)) return null;
  const entryId = typeof edit.entry_id === 'string' ? edit.entry_id : null;
  // The entry's hash when it was opened: a save checks it was not changed since.
  const hash = typeof edit.entry_hash === 'string' && /^[\w-]+$/.test(edit.entry_hash) ? edit.entry_hash : null;
  return {upload_id: edit.upload_id, entry_id: entryId, mainfile: edit.mainfile, entry_hash: hash};
}

export const UNVERIFIED_EDIT = 'It referred to a logbook that could not be verified, '
  + 'so saving stores it as a new logbook.';

/* The upload the logbook is saved to whatever is chosen, or null. */
export function formUpload() {
  return app.edit ? app.edit.upload_id : app.source;
}

/* Where the form's files are read from, for plotting them (charts.js). */
export function fileSources() {
  return {pendingFiles: app.pendingFiles, uploadId: formUpload(), readRaw: rawFileBytes};
}

export function showBanner(message, kind, action) {
  const banner = document.getElementById('banner');
  banner.replaceChildren(el('span', {}, message));
  banner.className = 'banner' + (kind ? ' ' + kind : '');
  if (action) banner.append(el('button', {class: 'btn btn-text', type: 'button', onclick: action.run}, action.label));
  banner.append(el('button', {class: 'btn btn-text btn-icon', type: 'button', title: 'Close', onclick: () => { banner.hidden = true; }}, '✕'));
  banner.hidden = false;
}
