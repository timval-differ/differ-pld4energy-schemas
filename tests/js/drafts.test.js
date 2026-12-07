// Tests of the drafts of a logbook (static/drafts.js): the form kept in this
// browser as a safeguard, the files dropped from a kept form, and finding and
// removing drafts kept as files in NOMAD. With stand-ins for localStorage,
// fetch and the page elements the module writes to. Saving and opening a draft
// in NOMAD (saveDraftToNomad, openNomadDraft) render the page and are not
// tested here.
import assert from 'node:assert/strict';
import {afterEach, beforeEach, describe, test} from 'node:test';

import {
  clearDraft, deleteNomadDraft, dropPendingFiles, findDrafts, loadDraft, saveDraft,
} from '../../src/differ_pld4e_schemas/dashboards/common/static/drafts.js';
import {pendingToken} from '../../src/differ_pld4e_schemas/dashboards/common/static/files.js';
import {app} from '../../src/differ_pld4e_schemas/dashboards/common/static/state.js';

const KEY = 'test-logbook-draft';
const SPEC = {
  client: {draft_key: KEY, draft_dir: 'drafts', file_dir: 'files'},
  sections: [
    {key: 'run', kind: 'object', fields: [{key: 'name', kind: 'text'}]},
    {key: 'logfiles', kind: 'object', fields: [{key: 'system_logfiles', kind: 'files'}]},
    {key: 'in_situ', kind: 'list', fields: [{key: 'rheed_files', kind: 'files'}]},
  ],
};

/* localStorage as browsers have it, which can be made to refuse writes (full or disabled). */
class Storage {
  constructor() {
    this.items = new Map();
    this.refusing = false;
  }

  getItem(key) {
    return this.items.has(key) ? this.items.get(key) : null;
  }

  setItem(key, value) {
    if (this.refusing) throw new Error('QuotaExceededError');
    this.items.set(key, String(value));
  }

  removeItem(key) {
    this.items.delete(key);
  }
}

const globals = ['localStorage', 'document', 'fetch'].map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
const setGlobal = (name, value) => Object.defineProperty(globalThis, name, {value, configurable: true, writable: true});

let storage;
let status;
let appBefore;

beforeEach(() => {
  appBefore = {...app};
  storage = new Storage();
  status = {textContent: ''};
  setGlobal('localStorage', storage);
  // No save page is shown: the save log has nowhere to render.
  setGlobal('document', {getElementById: (id) => (id === 'draft-status' ? status : null)});
  Object.assign(app, {
    spec: SPEC, form: {run: {name: 'Run A'}}, user: {user_id: 'u1', name: 'Ann'},
    edit: null, draft: null, source: null, upload: '', pendingFiles: {}, log: [], uploads: [],
  });
});

afterEach(() => {
  Object.assign(app, appBefore);
  for (const [name, descriptor] of globals) {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor);
    else delete globalThis[name];
  }
});

const kept = (userId) => JSON.parse(storage.getItem(`${KEY}:${userId}`));

describe('the form kept in this browser', () => {
  test('is kept for each NOMAD user, so the next user of the computer is not offered it', () => {
    saveDraft();
    assert.deepEqual(kept('u1').form, {run: {name: 'Run A'}});
    assert.equal(kept('u1').userId, 'u1');
    assert.match(status.textContent, /^Kept in this browser at /);
    app.user = {user_id: 'u2'};
    assert.equal(loadDraft(), null);
    app.user = {user_id: 'u1'};
    assert.deepEqual(loadDraft().form, {run: {name: 'Run A'}});
  });

  test('is not kept when logged out', () => {
    app.user = null;
    saveDraft();
    assert.equal(storage.items.size, 0);
    assert.equal(status.textContent, 'Not kept in this browser: log in to NOMAD first.');
    assert.equal(loadDraft(), null);
    storage.setItem(`${KEY}:u1`, JSON.stringify({form: {run: {}}}));
    clearDraft(); // removes nothing: no user, no key
    assert.notEqual(storage.getItem(`${KEY}:u1`), null);
  });

  test('a browser that refuses to keep it says so instead of failing', () => {
    storage.refusing = true;
    saveDraft();
    assert.equal(status.textContent, 'The form could not be kept in this browser.');
  });

  test('is cleared for its user only', () => {
    saveDraft();
    storage.setItem(`${KEY}:u2`, JSON.stringify({form: {run: {}}}));
    clearDraft();
    assert.equal(storage.getItem(`${KEY}:u1`), null);
    assert.notEqual(storage.getItem(`${KEY}:u2`), null);
  });

  test('a stored value that is not a form is ignored', () => {
    for (const value of ['{not json', '{"form": {}}', 'null', '"text"']) {
      storage.setItem(`${KEY}:u1`, value);
      assert.equal(loadDraft(), null, value);
    }
  });
});

describe('the form kept by older versions under one key for everyone', () => {
  const legacy = (userId) => JSON.stringify({form: {run: {name: 'Old'}}, ...(userId ? {userId} : {})});

  test('is taken over by the user who kept it, and by no one else', () => {
    storage.setItem(KEY, legacy('u1'));
    app.user = {user_id: 'u2'};
    assert.equal(loadDraft(), null);
    assert.notEqual(storage.getItem(KEY), null);
    app.user = {user_id: 'u1'};
    assert.equal(loadDraft().form.run.name, 'Old');
    assert.equal(storage.getItem(KEY), null);
    assert.equal(kept('u1').form.run.name, 'Old');
  });

  test('without a recorded user, is taken over by the first to log in', () => {
    storage.setItem(KEY, legacy(null));
    app.user = {user_id: 'u2'};
    assert.equal(loadDraft().form.run.name, 'Old');
    app.user = {user_id: 'u3'};
    assert.equal(loadDraft(), null);
  });

  test('does not replace a form the user kept since', () => {
    storage.setItem(KEY, legacy('u1'));
    storage.setItem(`${KEY}:u1`, JSON.stringify({form: {run: {name: 'New'}}}));
    assert.equal(loadDraft().form.run.name, 'New');
    assert.notEqual(storage.getItem(KEY), null);
  });

  test('stays where it is when the browser refuses to move it', () => {
    storage.setItem(KEY, legacy('u1'));
    storage.refusing = true;
    assert.equal(loadDraft(), null);
    assert.notEqual(storage.getItem(KEY), null);
  });
});

describe('files chosen but not uploaded when the form was kept', () => {
  test('are dropped, and counted, as they must be chosen again', () => {
    app.pendingFiles = {b: new Blob(['B'])}; // still chosen in this page
    const form = {logfiles: {system_logfiles: ['files/run/log.txt', pendingToken('a', 'a.txt'), pendingToken('b', 'b.txt')]}};
    assert.equal(dropPendingFiles(form, []), 1);
    assert.deepEqual(form.logfiles.system_logfiles, ['files/run/log.txt', pendingToken('b', 'b.txt')]);
  });

  test('kept by form path by older versions are dropped from the end, so the paths stay valid', () => {
    const form = {in_situ: [{rheed_files: ['f0', 'f1', 'f2']}]};
    const dropped = dropPendingFiles(form, ['in_situ.0.rheed_files.0', 'in_situ.0.rheed_files.2', 'in_situ.3.rheed_files.0']);
    assert.equal(dropped, 2);
    assert.deepEqual(form.in_situ[0].rheed_files, ['f1']);
  });

  test('kept by older versions for a field of one file are cleared', () => {
    const form = {logfiles: {logfile: 'old.txt'}};
    assert.equal(dropPendingFiles(form, ['logfiles.logfile']), 1);
    assert.equal(form.logfiles.logfile, null);
  });
});

/* Answers fetch with `routes[url]`: [status, body]. Unknown URLs are not found. */
function serve(routes) {
  const requests = [];
  setGlobal('fetch', async (url, options = {}) => {
    requests.push({url, method: options.method || 'GET'});
    const [status, body] = routes[url] || [404, '{"detail": "Not found"}'];
    return new Response(typeof body === 'string' ? body : JSON.stringify(body), {status});
  });
  return requests;
}

describe('the draft in NOMAD', () => {
  test('is removed once the logbook is saved', async () => {
    app.draft = {upload_id: 'u1', path: 'drafts/run.draft.json'};
    const requests = serve({'/api/v1/uploads/u1/raw/drafts/run.draft.json': [200, '{}']});
    await deleteNomadDraft();
    assert.deepEqual(requests, [{url: '/api/v1/uploads/u1/raw/drafts/run.draft.json', method: 'DELETE'}]);
    assert.deepEqual(app.log, [{text: 'Draft removed: the logbook is saved.', kind: 'ok', source: null}]);
    assert.equal(app.draft, null);
  });

  test('already gone is no problem', async () => {
    app.draft = {upload_id: 'u1', path: 'drafts/run.draft.json'};
    serve({});
    await deleteNomadDraft();
    assert.deepEqual(app.log, []);
    assert.equal(app.draft, null);
  });

  test('that cannot be removed is a warning: the logbook is saved all the same', async () => {
    app.draft = {upload_id: 'u1', path: 'drafts/run.draft.json'};
    serve({'/api/v1/uploads/u1/raw/drafts/run.draft.json': [500, '{"detail": "busy"}']});
    await deleteNomadDraft();
    assert.equal(app.log.length, 1);
    assert.equal(app.log[0].kind, 'warn');
    assert.match(app.log[0].text, /drafts\/run\.draft\.json could not be removed: busy/);
    assert.equal(app.draft, null);
  });
});

test('the drafts in the unpublished uploads are listed newest first', async () => {
  const draft = (savedAt, savedBy) => ({form: {run: {}}, savedAt, ...(savedBy ? {savedBy} : {})});
  const listing = (...files) => ({directory_metadata: {content: files}});
  const file = (name, isFile = true) => ({name, is_file: isFile});
  // Not drafts by their listing: never read, though they would read as drafts.
  const skipped = ['notes.txt', 'folder.draft.json', 'name with spaces.draft.json'];
  const raw = (upload, name) => `/api/v1/uploads/${upload}/raw/drafts/${name}`;
  const requests = serve({
    '/api/v1/uploads?is_published=false&page_size=200&order_by=upload_create_time&order=desc':
      [200, {data: [{upload_id: 'u1', upload_name: 'Run A'}, {upload_id: 'u2'}, {upload_id: 'u3'}]}],
    '/api/v1/uploads/u1/rawdir/drafts?page_size=200': [200, listing(
      file('a.draft.json'), file('notes.txt'), file('not-a-draft.draft.json'), file('folder.draft.json', false),
      file('name with spaces.draft.json'))],
    ...Object.fromEntries(skipped.map((name) => [raw('u1', name), [200, draft('2026-12-09T10:00:00Z')]])),
    ...Object.fromEntries(skipped.map((name) => [raw('u1', encodeURIComponent(name)), [200, draft('2026-12-09T10:00:00Z')]])),
    '/api/v1/uploads/u1/raw/drafts/a.draft.json': [200, draft('2026-12-01T10:00:00Z', 'Ann')],
    '/api/v1/uploads/u1/raw/drafts/not-a-draft.draft.json': [200, {something: 'else'}],
    '/api/v1/uploads/u2/rawdir/drafts?page_size=200': [200, listing(file('b.draft.json'), file('c.draft.json'))],
    '/api/v1/uploads/u2/raw/drafts/b.draft.json': [200, draft('2026-12-05T10:00:00Z')],
    '/api/v1/uploads/u2/raw/drafts/c.draft.json': [500, '{"detail": "busy"}'],
    // u3 has no drafts folder: not found.
  });
  const found = await findDrafts();
  assert.deepEqual(found.map((d) => [d.uploadId, d.path, d.title]), [
    ['u2', 'drafts/b.draft.json', 'b'],
    ['u1', 'drafts/a.draft.json', 'a'],
  ]);
  assert.match(found[1].sub, /^Run A · saved .* by Ann$/);
  assert.match(found[0].sub, /^u2 · saved /);
  const read = requests.map((r) => decodeURIComponent(r.url));
  for (const name of skipped) assert.ok(!read.some((url) => url.endsWith(`/${name}`)), name);
});
