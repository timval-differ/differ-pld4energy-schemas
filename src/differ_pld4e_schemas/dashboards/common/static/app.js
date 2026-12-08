/*
 * Logbook dashboard (PLD logbook, sputter logbook).
 *
 * The form is built from the definition served by `api/spec` (see the spec.py
 * of each dashboard); its `client` part holds the texts and settings of the
 * page that differ between dashboards. The rules (rules.js) mirror
 * common/rules.py so problems show while typing; the server validates again
 * before it builds the archive files. Everything that needs the user's NOMAD
 * session (uploads, searching entries, writing files) goes straight to the
 * NOMAD API, which accepts the GUI's Authorization cookie.
 *
 * The page loads this file as an ES module (strict mode, its own scope); it
 * imports the other scripts in this folder and starts the page. The page's
 * state lives in state.js; the modules of the page import each other in
 * cycles, which is safe as nothing but declarations runs when they load.
 */

import {el} from './dom.js';
import {dashboard} from './nomad-api.js';
import {validUploadId} from './util.js';
import {closeDialog} from './dialogs.js';
import {dropPendingFiles, loadDraft, saveDraftToNomad} from './drafts.js';
import {fillOperator, newForm, upgradeForm} from './form.js';
import {
  applyDatabaseChoice, checkServerVersion, loadDatabaseAccess, loadReferences, loadUploads, loadUser,
} from './lookups.js';
import {exportPdf} from './report.js';
import {showBanner} from './banner.js';
import {app, checkedEdit, client, validate} from './state.js';
import {render} from './view.js';
import {go, navSections} from './nav.js';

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
