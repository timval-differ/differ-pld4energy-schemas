// @ts-check
/*
 * Requests to the NOMAD API, with the user's session (the GUI's cookie), and
 * to this dashboard's own API (api/spec, api/validate, api/archive, ...).
 */

import {API, DASHBOARD} from './config.js';
import {uploadPath} from './util.js';

/**
 * The Error of an error answer: its `detail` (or the HTTP status) as the
 * message, and the HTTP `status`.
 * @param {Response} response
 * @param {any} body the parsed answer, if any
 */
export function responseError(response, body) {
  const detail = body && body.detail;
  const error = /** @type {Error & {status?: number}} */ (new Error(detail
    ? (typeof detail === 'string' ? detail : JSON.stringify(detail))
    : `HTTP ${response.status}`));
  error.status = response.status;
  return error;
}

/**
 * A request to the NOMAD API: the parsed JSON (or text) of the answer. An
 * error answer throws an Error with its `detail` and HTTP `status`.
 * @param {string} path e.g. '/uploads/<id>/raw/<path>'
 * @param {RequestInit & {headers?: Object<string, string>}} [options]
 */
export async function api(path, options = {}) {
  // Several NOMAD endpoints (creating an upload, writing raw files) only answer
  // in JSON when asked for exactly `application/json`.
  const headers = {Accept: 'application/json', ...(options.headers || {})};
  const response = await fetch(API + path, {credentials: 'same-origin', ...options, headers});
  let body = null;
  const text = await response.text();
  try {
    body = text ? JSON.parse(text) : null;
  } catch (e) {
    body = text;
  }
  if (!response.ok) throw responseError(response, body);
  return body;
}

/**
 * A request to this dashboard's own API: GET without a body, else POST. A POST
 * needs the logged-in user. NOMAD's session cookie is sent to NOMAD's API only,
 * so it carries a signature token from the API (valid for 10 s, so one is
 * fetched per request), as in the publication dashboard.
 * @param {string} path e.g. 'api/archive'
 * @param {object} [body]
 */
export async function dashboard(path, body) {
  /** @type {Object<string, string>} */
  const headers = {};
  if (body !== undefined) {
    const {signature_token: token} = await api('/auth/signature_token');
    headers['Content-Type'] = 'application/json';
    headers.Authorization = `Bearer ${token}`;
  }
  const response = await fetch(DASHBOARD + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let json = null;
  try {
    json = text ? JSON.parse(text) : null;
  } catch (e) {
    // E.g. an error page of a proxy.
  }
  if (!response.ok) throw responseError(response, json);
  if (json === null) throw new Error(`The dashboard sent no data (HTTP ${response.status}).`);
  return json;
}

/*
 * A raw file in an upload. An error answer throws, like `api`, an Error with
 * its `detail` and HTTP `status` (e.g. 401 once the session has expired).
 */
async function rawFile(uploadId, path) {
  const url = API + uploadPath(uploadId, 'raw', path);
  const response = await fetch(url, {credentials: 'same-origin'});
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body && typeof body.detail === 'string' ? body.detail : '';
    const error = /** @type {Error & {status?: number}} */ (
      new Error(`HTTP ${response.status}${detail ? ': ' + detail : ''}`));
    error.status = response.status;
    throw error;
  }
  return response;
}

/* The bytes of a raw file in an upload, e.g. an export to decode (charts.decodeExport). */
export async function rawFileBytes(uploadId, path) {
  return (await rawFile(uploadId, path)).arrayBuffer();
}

export async function rawFileText(uploadId, path) {
  return (await rawFile(uploadId, path)).text();
}

/**
 * JSON with every character outside ASCII as a `\u` escape. NOMAD opens an
 * archive file with the server's default encoding (cp1252 on Windows), which
 * misreads UTF-8 text, e.g. the superscript 2 of the SPS carrier "1 cm2 sub
 * plate"; an escape reads the same in every encoding.
 * @param {unknown} value
 * @returns {string}
 */
export function asciiJson(value) {
  return JSON.stringify(value).replace(
    /[^\x00-\x7f]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`);
}

/**
 * Write an archive file, as pure ASCII (see `asciiJson`). With `entryHash`
 * (that of the entry as it was read), NOMAD refuses with a 409 when the file
 * was changed since.
 */
export async function putArchive(uploadId, fileName, archive, overwrite, entryHash = null) {
  return api(`${uploadPath(uploadId, 'raw')}?file_name=${encodeURIComponent(fileName)}`
    + `&overwrite_if_exists=${overwrite}&wait_for_processing=true`
    + (entryHash ? `&entry_hash=${encodeURIComponent(entryHash)}` : ''), {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: asciiJson(archive),
  });
}

/** The hash of an entry's raw file as NOMAD last processed it, or null. */
export async function entryHash(entryId) {
  const response = await api(`/entries/${encodeURIComponent(entryId)}/archive/query`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({required: {metadata: {entry_hash: '*'}}}),
  });
  const metadata = (((response || {}).data || {}).archive || {}).metadata || {};
  return typeof metadata.entry_hash === 'string' ? metadata.entry_hash : null;
}

const PROBLEM_LEVELS = ['WARNING', 'ERROR', 'CRITICAL'];

/**
 * The warnings and errors logged while NOMAD processed an entry (e.g. by the
 * normalizers), as {level, event}, each message once and in order.
 */
export async function processingProblems(entryId) {
  const response = await api(`/entries/${encodeURIComponent(entryId)}/archive/query`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({required: {processing_logs: '*'}}),
  });
  const logs = (((response || {}).data || {}).archive || {}).processing_logs;
  const seen = new Set();
  const problems = [];
  for (const log of Array.isArray(logs) ? logs : []) {
    const level = String((log && log.level) || '').toUpperCase();
    if (!PROBLEM_LEVELS.includes(level) || typeof log.event !== 'string' || seen.has(log.event)) continue;
    seen.add(log.event);
    problems.push({level, event: log.event});
  }
  return problems;
}

/**
 * The `data` of a JSON archive file in an upload, or null if there is no such
 * file. A file that is not an archive throws: overwriting it would lose it.
 */
export async function readArchiveData(uploadId, path) {
  let archive;
  try {
    archive = await api(uploadPath(uploadId, 'raw', path));
  } catch (e) {
    if (e.status === 404) return null;
    throw e;
  }
  if (!archive || typeof archive !== 'object' || !archive.data || typeof archive.data !== 'object') {
    throw new Error(`${path} is not an archive file the dashboard can update.`);
  }
  return archive.data;
}

export async function readNomadDraft(uploadId, path) {
  try {
    return await api(uploadPath(uploadId, 'raw', path));
  } catch (e) {
    if (e.status === 404) return null;
    throw e;
  }
}

/**
 * Upload one file into a folder of an upload, never replacing a file that is
 * there (NOMAD then refuses the request). Waits for NOMAD to process the
 * upload, so the next write does not find it busy; NOMAD only waits for a
 * request with a single file, hence one file per request.
 * @param {string} uploadId
 * @param {string} folder
 * @param {{name: string, file: Blob}} file
 */
export async function putRawFile(uploadId, folder, {name, file}) {
  const body = new FormData();
  body.append('file', file, name);
  return api(`${uploadPath(uploadId, 'raw', folder)}?overwrite_if_exists=false&wait_for_processing=true`, {
    method: 'PUT', body,
  });
}

/** The names of the files in a folder of an upload; none if it does not exist. */
export async function folderFileNames(uploadId, folder) {
  try {
    const listing = await api(`${uploadPath(uploadId, 'rawdir', folder)}?page_size=1000`);
    return ((listing.directory_metadata || {}).content || []).filter((f) => f.is_file).map((f) => f.name);
  } catch (e) {
    if (e.status === 404) return [];
    throw e;
  }
}

/** Whether a file exists in an upload. */
export async function rawExists(uploadId, path) {
  try {
    await api(uploadPath(uploadId, 'rawdir', path));
    return true;
  } catch (e) {
    if (e.status === 404) return false;
    throw e;
  }
}
