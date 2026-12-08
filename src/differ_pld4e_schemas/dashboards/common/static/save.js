/*
 * The save page and saving a logbook: uploading its files, building the
 * archive files on the server, and the save log.
 */

import {GUI} from './config.js';
import {el, setChildren} from './dom.js';
import {
  api, dashboard, folderFileNames, processingProblems, putArchive, putRawFile, rawExists, readArchiveData,
} from './nomad-api.js';
import {fileFieldsOf, planUploads, stripPending} from './files.js';
import {askChoice, currentEntryHash, ensureUpload, newLogbook, uploadSelect} from './dialogs.js';
import {clearDraft, deleteNomadDraft, saveDraft, saveDraftToNomad} from './drafts.js';
import {awaitingTechniques} from './fields.js';
import {section} from './form.js';
import {databaseUpload} from './lookups.js';
import {exportPdf} from './report.js';
import {showBanner} from './banner.js';
import {NEW_UPLOAD} from './constants.js';
import {app, checkedEdit, client, formUpload, validate, validateDraft} from './state.js';
import {refresh, render} from './view.js';
import {go} from './nav.js';
import {itemTitle} from './sections.js';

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

export function renderSave(container) {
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
      el('div', {class: 'input-wrap'}, uploadSelect(() => { nameField.hidden = app.upload !== NEW_UPLOAD; updateSaveState(); }))),
    nameField);
    nameField.hidden = app.upload !== NEW_UPLOAD;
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

export function updateSaveState() {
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
export function logLine(text, kind, source = null) {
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

export function renderLog() {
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
export async function uploadPendingFiles(uploadId, directory, form = app.form) {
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
export async function checkSession(again = 'save again') {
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
