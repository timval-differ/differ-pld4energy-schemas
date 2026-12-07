// Tests of saving a logbook (static/save.js): the session check before anything
// is written, and uploading the files chosen in the form. With stand-ins for
// fetch and the page, on which no save page is shown.
import assert from 'node:assert/strict';
import {afterEach, beforeEach, describe, test} from 'node:test';

import {pendingToken} from '../../src/differ_pld4e_schemas/dashboards/common/static/files.js';
import {checkSession, logLine, uploadPendingFiles} from '../../src/differ_pld4e_schemas/dashboards/common/static/save.js';
import {app} from '../../src/differ_pld4e_schemas/dashboards/common/static/state.js';

const SPEC = {
  client: {draft_key: 'test-logbook-draft', draft_dir: 'drafts', file_dir: 'files'},
  sections: [
    {key: 'run', kind: 'object', fields: [{key: 'name', kind: 'text'}]},
    {key: 'logfiles', kind: 'object', fields: [{key: 'system_logfiles', kind: 'files'}]},
  ],
};
const FOLDER = 'files/run/logfiles/system_logfiles';
const LISTING = `/api/v1/uploads/u1/rawdir/${FOLDER}?page_size=1000`;
const PUT = `/api/v1/uploads/u1/raw/${FOLDER}?overwrite_if_exists=false&wait_for_processing=true`;

const globals = ['document', 'fetch'].map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
const setGlobal = (name, value) => Object.defineProperty(globalThis, name, {value, configurable: true, writable: true});

let requests;

/*
 * Answers fetch with `answers[url]`: [status, body], or a list of them, one
 * per request in turn. Unknown URLs are not found.
 */
function serve(answers) {
  requests = [];
  setGlobal('fetch', async (url, options = {}) => {
    const method = options.method || 'GET';
    requests.push({url, method, file: options.body instanceof FormData ? options.body.get('file').name : undefined});
    let answer = answers[url] || [404, '{"detail": "Not found"}'];
    if (Array.isArray(answer[0])) answer = answer.shift();
    const [status, body] = answer;
    return new Response(typeof body === 'string' ? body : JSON.stringify(body), {status});
  });
}

let appBefore;

beforeEach(() => {
  appBefore = {...app};
  setGlobal('document', {getElementById: () => null});
  Object.assign(app, {spec: SPEC, log: [], pendingFiles: {}});
});

afterEach(() => {
  Object.assign(app, appBefore);
  for (const [name, descriptor] of globals) {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor);
    else delete globalThis[name];
  }
});

describe('the NOMAD session, checked before a save writes anything', () => {
  test('a valid session lets the save go on', async () => {
    serve({'/api/v1/users/me': [200, {user_id: 'u1'}]});
    await checkSession();
    assert.deepEqual(requests.map((r) => r.url), ['/api/v1/users/me']);
  });

  test('an expired session says how to go on without losing the form', async () => {
    serve({'/api/v1/users/me': [401, '{"detail": "Unauthorized"}']});
    await assert.rejects(checkSession(), {
      message: 'Your NOMAD session has expired. Log in to NOMAD again in another tab, then save again: the form is kept.',
    });
    await assert.rejects(checkSession('save the draft again'), /then save the draft again: the form is kept/);
  });

  test('any other failure is passed on as it is', async () => {
    serve({'/api/v1/users/me': [503, '{"detail": "Down for maintenance"}']});
    await assert.rejects(checkSession(), {message: 'Down for maintenance', status: 503});
  });
});

describe('the files chosen in the form', () => {
  const form = () => ({logfiles: {system_logfiles: [
    'files/run/logfiles/system_logfiles/old.txt', pendingToken('a', 'log.txt'), pendingToken('b', 'other.txt'),
  ]}});

  beforeEach(() => {
    app.pendingFiles = {a: new Blob(['A']), b: new Blob(['B'])};
  });

  test('are uploaded one by one, never replacing a file in the upload', async () => {
    serve({
      [LISTING]: [200, {directory_metadata: {content: [{name: 'log.txt', is_file: true}, {name: 'other.txt', is_file: false}]}}],
      [PUT]: [200, '{}'],
    });
    const data = form();
    await uploadPendingFiles('u1', 'files/run', data);
    assert.deepEqual(requests.filter((r) => r.method === 'PUT').map((r) => r.file), ['log (2).txt', 'other.txt']);
    assert.deepEqual(data.logfiles.system_logfiles, [
      'files/run/logfiles/system_logfiles/old.txt',
      `${FOLDER}/log (2).txt`,
      `${FOLDER}/other.txt`,
    ]);
    assert.deepEqual(app.pendingFiles, {});
    assert.deepEqual(app.log.map((line) => [line.text, line.kind]), [
      [`Uploaded ${FOLDER}/log (2).txt`, 'ok'],
      [`Uploaded ${FOLDER}/other.txt`, 'ok'],
    ]);
  });

  test('a save that fails halfway keeps those already uploaded, so they are not uploaded again', async () => {
    serve({[PUT]: [[200, '{}'], [500, '{"detail": "disk full"}']]}); // the folder does not exist yet
    const data = form();
    await assert.rejects(uploadPendingFiles('u1', 'files/run', data), /disk full/);
    assert.deepEqual(data.logfiles.system_logfiles.slice(1), [`${FOLDER}/log.txt`, pendingToken('b', 'other.txt')]);
    assert.deepEqual(Object.keys(app.pendingFiles), ['b']);
  });

  test('none chosen: nothing is asked of NOMAD', async () => {
    serve({});
    app.pendingFiles = {};
    const data = {logfiles: {system_logfiles: ['files/run/logfiles/system_logfiles/old.txt']}};
    await uploadPendingFiles('u1', 'files/run', data);
    assert.deepEqual(requests, []);
    assert.deepEqual(app.log, []);
  });
});

test('a line of the save log names what it is about', () => {
  logLine('Sample S01 saved', 'ok');
  logLine('Value out of range', 'warn', 'Sample 1');
  assert.deepEqual(app.log, [
    {text: 'Sample S01 saved', kind: 'ok', source: null},
    {text: 'Value out of range', kind: 'warn', source: 'Sample 1'},
  ]);
});
