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
 * The page loads this file as an ES module (strict mode, its own scope). It
 * starts the page; the parts of the page are modules of their own, which share
 * the page's state (`app` in state.js):
 *   state.js         the state, the rules bound to it, small helpers
 *   form.js          new logbooks and items, the draft kept in this browser
 *   lookups.js       the user, database, targets, samples and uploads in NOMAD
 *   render.js        the controls, sections and navigation of the form
 *   home.js          the start page and the cards of list sections
 *   dialogs.js       confirmations, opening logbooks and recipes, new entries
 *   save.js          saving to NOMAD and its log
 *   report.js        the PDF report
 *   nomad-drafts.js  drafts kept in NOMAD
 * The modules import each other's functions; only this one runs code when it
 * is loaded (`init`), once all of them are.
 */
import {closeDialog} from './dialogs.js';
import {el} from './dom.js';
import {dropPendingFiles, fillOperator, loadDraft, newForm, upgradeForm} from './form.js';
import {applyDatabaseChoice, checkServerVersion, loadDatabaseAccess, loadReferences, loadUploads, loadUser} from './lookups.js';
import {dashboard} from './nomad-api.js';
import {saveDraftToNomad} from './nomad-drafts.js';
import {go, navSections, render} from './render.js';
import {exportPdf} from './report.js';
import {app, checkedEdit, client, showBanner, validate} from './state.js';
import {validUploadId} from './util.js';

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
