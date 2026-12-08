/*
 * Drafts: the form kept in this browser as a safeguard, and drafts kept as
 * plain files in NOMAD.
 */

import {api, dashboard, readNomadDraft} from './nomad-api.js';
import {fileFieldsOf, stripPending} from './files.js';
import {uploadPath} from './util.js';
import {askChoice, closeDialog, ensureUpload} from './dialogs.js';
import {changed, formAt, upgradeForm} from './form.js';
import {loadUploads} from './lookups.js';
import {checkSession, logLine, renderLog, updateSaveState, uploadPendingFiles} from './save.js';
import {showBanner} from './banner.js';
import {app, checkedEdit, client, UNVERIFIED_EDIT, validateDraft} from './state.js';
import {confirmReplace, refresh} from './view.js';
import {go} from './nav.js';

const DRAFT_VERSION = 1;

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


/*
 * A draft is the form state kept as a plain file in the upload
 * (e.g. pld_drafts/<run>.draft.json). No parser reads it, so it never becomes an
 * entry: only the final save creates the logbook and sample entries, and it
 * deletes the draft.
 */

export async function saveDraftToNomad() {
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

export async function deleteNomadDraft() {
  if (!app.draft) return;
  try {
    await api(uploadPath(app.draft.upload_id, 'raw', app.draft.path), {method: 'DELETE'});
    logLine('Draft removed: the logbook is saved.', 'ok');
  } catch (e) {
    if (e.status !== 404) logLine(`The draft ${app.draft.path} could not be removed: ${e.message}`, 'warn');
  }
  app.draft = null;
}

export async function openNomadDraft(uploadId, path, listed, force) {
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
export async function findDrafts() {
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
