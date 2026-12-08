/*
 * The page's own dialogs (the sandboxed frame ignores window.confirm), and
 * starting, opening and adding logbooks, recipes, targets and substrates.
 */

import {el} from './dom.js';
import {hideBanner, showBanner} from './banner.js';
import {NEW_UPLOAD} from './constants.js';
import {api, dashboard, entryHash, putArchive} from './nomad-api.js';
import {entryRef, fileNameFor, uid, validUploadId} from './util.js';
import {clearDraft} from './drafts.js';
import {awaitingTechniques} from './fields.js';
import {changed, newForm, newItem, section} from './form.js';
import {copyFromRef, databaseUpload, loadReferences, loadUploads, searchEntries} from './lookups.js';
import {logLine} from './save.js';
import {app, checkedEdit, client, formUpload, madeHere, toNumber} from './state.js';
import {confirmReplace, render} from './view.js';
import {go} from './nav.js';

export function openDialog(title, content) {
  document.getElementById('dialog-title').textContent = title;
  document.getElementById('dialog-cancel').textContent = 'Cancel';
  document.getElementById('dialog-body').replaceChildren(...[content].flat());
  document.getElementById('dialog').hidden = false;
}

export function closeDialog() {
  document.getElementById('dialog').hidden = true;
  const cancelled = app.dialogCancelled;
  app.dialogCancelled = null;
  if (cancelled) cancelled();
}

/*
 * A yes/no question in the page's own dialog, resolving to true for yes.
 * (window.confirm() does nothing in the sandboxed frame NOMAD shows us in.)
 */
export function askConfirm(title, question, yes, no = 'Cancel') {
  return askChoice(title, question, {yes}, no).then((choice) => choice === 'yes');
}

/*
 * A question with one button per choice ({key: label}), resolving to the key
 * chosen, or null when the dialog is cancelled or closed: closing it never
 * picks one of the choices.
 */
export function askChoice(title, question, choices, cancel = 'Cancel') {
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

export function logbookItem(e) {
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
export async function currentEntryHash(entryId) {
  if (!entryId) return null;
  try {
    return await entryHash(entryId);
  } catch (e) {
    logLine(`Could not read the state of the saved logbook: ${e.message}`, 'warn');
    return null;
  }
}

export async function openLogbook(picked) {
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

export async function openLogbookDialog() {
  if (!app.user) return showBanner('Log in to NOMAD to open logbooks.', 'error');
  openDialog('Open logbook', el('p', {class: 'muted'}, 'Loading…'));
  try {
    const entries = await logbookEntries(app.spec.systems);
    openDialog('Open logbook', pickList(entries, openLogbook));
  } catch (e) {
    openDialog('Open logbook', el('p', {class: 'error'}, 'Could not load logbooks: ' + e.message));
  }
}

export async function recipeDialog() {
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

export function uploadSelect(onChange) {
  const select = el('select', {onchange: (e) => { app.upload = e.target.value; onChange && onChange(); }});
  const options = [el('option', {value: ''}, 'Choose an upload…'),
    el('option', {value: NEW_UPLOAD}, '+ New upload')];
  for (const upload of app.uploads) {
    options.push(el('option', {value: upload.upload_id},
      `${upload.upload_name || 'Unnamed upload'} (${String(upload.upload_create_time || '').slice(0, 10)})`));
  }
  select.replaceChildren(...options);
  select.value = app.upload;
  return select;
}

export async function ensureUpload() {
  if (formUpload()) return formUpload();
  if (app.upload && app.upload !== NEW_UPLOAD) return app.upload;
  if (app.upload === NEW_UPLOAD) {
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

export function newTargetDialog() {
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

export function newSubstrateDialog() {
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
  hideBanner();
  changed();
  go('run');
  // Targets and samples added elsewhere in NOMAD since the page was opened.
  loadReferences();
}
