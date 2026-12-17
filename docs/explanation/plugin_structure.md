# Plugin structure

This page is the map of the plugin for developers: what the parts are, where
they live, how they talk to each other, what is checked where, and where to make
a change. Read it before your first change; the
[contributing guide](../how_to/contribute_to_this_plugin.md) has the recipes
for the common changes, and the [explanation](explanation.md) gives the reasons
behind the data model.

## The plugin in one picture

The plugin adds two things to NOMAD: **schemas** (the entry types of the lab's
electronic notebook) and **logbook dashboards** (guided forms that write
entries of those schemas).

```
                        ┌──────────────────────── NOMAD ────────────────────────┐
 pyproject.toml         │                                                        │
 [nomad.plugin]  ──────►│  schema package  ──►  processes archive files into     │
 entry points           │  (src/.../*.py)       entries: normalize(), search     │
                        │                                                        │
                        │  dashboards      ──►  FastAPI apps mounted at          │
                        │  (src/.../dashboards)  /dashboards/<id>/               │
                        └───────────▲───────────────────────────▲───────────────┘
                                    │ api/spec, api/archive, …   │ NOMAD API with the
                                    │ (form logic)               │ user's session:
                        ┌───────────┴────────────────────────────┴───────────────┐
                        │ browser: static/*.js — the form; writes archive files,  │
                        │ drafts and data files into the user's upload            │
                        └─────────────────────────────────────────────────────────┘
```

The dashboards never write to NOMAD themselves: the dashboard app only turns a
form into archive files (JSON), and the page writes them into an upload through
the NOMAD API, with the user's own permissions. NOMAD then processes them with
the plugin's schemas, exactly like files uploaded by hand. A logbook made with
the dashboard and one made in NOMAD's entry editor are the same kind of entry.

## Repository map

```
differ-pld4energy-schemas/
├── src/differ_pld4e_schemas/
│   ├── __init__.py              the shared metainfo package (m_package)
│   ├── schema_packages/         the schema entry point; imports every schema module
│   ├── pld_deposition.py        SA-PLD and LA-PLD logbooks, their steps and save logic
│   ├── sps_deposition.py        the SPS (sputter) logbook and its steps
│   ├── process_steps.py         steps shared by all systems (gases, heating, cool-down)
│   ├── base_sections.py         what every logbook adds to the native process (operator)
│   ├── logbook.py               what the PLD and SPS logbooks share (Logbook):
│   │                            in-situ, logfiles, targets and save logic
│   ├── recipes.py               the recipe loader of the PLD and SPS logbooks
│   ├── workflow.py              the workflow graph of a logbook (steps, in-situ)
│   ├── sample.py                Sample and Substrate type entries, SampleInRun, Layer,
│   │                            sample IDs and names
│   ├── target.py                PLD and sputter target database entries
│   ├── laser.py, gas.py,        laser calibration, background gases,
│   │   stages.py                heater and target stages
│   ├── in_situ/                 in-situ techniques; reads and plots exported data files:
│   │                            one module per technique (rheed, mic, laeds, se), the
│   │                            parts they share (common, plotting, settings) and the
│   │                            measurement holding them (container)
│   ├── tsst/                    TSST system logs: the format, reading it (pandas),
│   │                            the channel groups, the log section and the part of
│   │                            the PLD logbook that reads its logs (sections), and
│   │                            the parser of a log uploaded on its own
│   ├── parsers/                 the parser entry point (TSST logs)
│   ├── woollam.py               reads CompleteEASE ellipsometry exports (no NOMAD code)
│   ├── composition.py,          chemical formulas → elements (native search),
│   │   database.py,             the target and substrate database upload,
│   │   references.py            comparing and copying references
│   ├── snapshot.py              self-contained copy of an upload for publication
│   ├── yaml_schema.py           the plugins' schemas as YAML schemas, for the copy
│   ├── apps/                    NOMAD search apps: PLD and SPS runs, samples,
│   │                            targets, substrate types; common.py: shared paths,
│   │                            columns, menus and widgets
│   └── dashboards/
│       ├── __init__.py          the three dashboard entry points
│       ├── pld_logbook/         PLD dashboard: spec.py, rules.py, convert.py; the
│       │                        form's fields in systems.py, laser_fields.py,
│       │                        stage_fields.py and step_fields.py
│       ├── sputter_logbook/     sputter dashboard: spec.py, rules.py, convert.py
│       ├── publication/         export for publication: app.py, jobs.py
│       │                        (background exports), source.py (reads uploads
│       │                        as the user), static/
│       └── common/              everything the dashboards share
│           ├── app.py           the FastAPI app (create_app) and its endpoints
│           ├── entry_point.py   LogbookDashboardEntryPoint: loads a dashboard's parts
│           ├── fields.py        building blocks of a form definition (field(), …)
│           ├── values.py        conditions, numbers, dates and times, step times
│           ├── rules.py         LogbookRules: computed values and validation
│           ├── sample_spec.py   the Samples section of the form
│           ├── samples.py       sample IDs and names, the samples a step can choose
│           ├── sample_files.py  the Sample files: made, overwritten, read back
│           ├── archive.py       form values ⇄ archive quantities (units)
│           ├── convert.py       LogbookConverter: form ⇄ archive files
│           ├── logbook_files.py logbook and draft file names, which a save may overwrite
│           ├── steps.py         field groups every system has
│           ├── in_situ_form.py  in-situ section, shared by PLD and SPS
│           ├── logfiles_form.py system logfiles section, shared by PLD and SPS
│           ├── tsst_chart.py    the page's chart of the TSST logs, from the schema's figures
│           ├── sections.py      sections and builders every logbook shares, frame of
│           │                    the form definition
│           └── static/          the page (HTML, CSS, ES modules), no build step
├── tests/
│   ├── test_*.py                the schemas (Python)
│   ├── schema_packages/         the schema package loads
│   ├── apps/                    the search apps name quantities NOMAD can search
│   ├── dashboards/              the dashboards (Python)
│   ├── js/                      the page's scripts (Node), fixtures/parity.json
│   └── data/                    example archives; exports/ (small RHEED and MIC files)
├── docs/, mkdocs.yml            this documentation
├── package.json, jsconfig.json  type checking and tests of the scripts (dev only)
├── pyproject.toml               package, dependencies, entry points, ruff, pytest
├── .github/                     CI, docs deployment, Dependabot
├── .gitattributes               test exports are kept byte for byte
├── .devcontainer/               a Python and Node container for the plugin alone
│                                (no NOMAD services), see "Tests and CI"
└── .cruft.json                 left from the plugin template (its configuration
                                 is the nomad.yaml at the distribution root)
```

## Part 1: the schemas

Each entry type is a section class that extends a native NOMAD section (e.g.
`PulsedLaserDeposition`, `CompositeSystem`), so NOMAD's search finds entries by
method, elements and lab ID; see [Search](explanation.md#search).

- **One package.** All modules define their sections in one metainfo package
  (`differ_pld4e_schemas/__init__.py`); `schema_packages/schema_package.py`
  imports every module and gives the package its final name. Entry types are
  stored as `differ_pld4e_schemas.schema_packages.schema_package.<Section>`, so
  renaming a section breaks existing entries
  ([why](../how_to/contribute_to_this_plugin.md#the-shared-schema-package)).
- **Save logic** lives in `normalize()` of the sections: sample IDs and names,
  creating Sample entries, copying target details, applying recipes, filling
  the native search sections. NOMAD normalizes sub-sections before their
  parents.
- **Systems** are kept apart by class hierarchy: a step must inherit from its
  system's step class (`SAPLDStep`, `LAPLDStep`, `SPSStep`) to be offered in
  that logbook; shared content lives in base classes and `process_steps.py`.
- **Exported data files** (RHEED, MIC) are read in `in_situ/`. Instrument
  exports come in several encodings (the MIC export has a Latin-1 header), so
  they are read as bytes and decoded as a whole (`decode_export`). The
  dashboard's `readers.js` reads the same files in the browser to plot them on
  the page and in the PDF report (`FILE_CHARTS` in `common/in_situ_form.py`),
  with the same axes as the schema's figures (`AXES` in `in_situ/plotting.py`).
- **System logs** (TSST) are read in `tsst/`, with the same helpers
  (`read_raw_files`, block averaging, `line_figure`, `AXES`). They are large,
  so they are read with pandas from the open file. The page charts the part
  within the run with `readTsst` (`readers.js`), streaming the bytes; its
  chart (`common/tsst_chart.py`) is built from the schema's figures and
  channel units, so the two plot the same. A PLD or SPS logbook keeps the
  part within its run (`TSSTLogs`, first among its bases); the parser
  (`parsers/`, the plugin's only one) makes a log uploaded on its own an entry.

## Part 2: the dashboards

### The server: one FastAPI app per dashboard

The dashboard's entry point (`dashboards/<name>/__init__.py`) is a
`common.entry_point.LogbookDashboardEntryPoint` naming its package. On load it
calls `common.app.create_app(form_spec, rules, converter)` with the
dashboard's own three parts:

| Part | File | What it is |
| --- | --- | --- |
| Form definition (spec) | `<name>/spec.py` | Every section and field of the form: kind, unit, schema path (`archive`), choices, when it is shown (`visible_if`) and required. Its `client` part holds the page's texts and settings. |
| Rules | `<name>/rules.py` | A `LogbookRules`: which steps grow films, on which samples, extra computed values. |
| Converter | `<name>/convert.py` | A `LogbookConverter`, plus the sections only this dashboard has (PLD: laser). |

The app serves:

| Endpoint | Does |
| --- | --- |
| `GET /` | The page, with every linked static file versioned by its content (`?v=`). |
| `GET /static/<file>` | The page's files, always revalidated by the browser (`Cache-Control: no-cache`, 304 while unchanged). |
| `GET /api/spec` | The form definition, plus `script_version` (a hash of all static files): when the page and the running server disagree, the page asks for a restart of NOMAD. |
| `POST /api/validate` | Errors and warnings of a form (the page checks locally; used by tests). |
| `POST /api/archive` | Validates again, then returns the archive files to write: one per new or external sample, then the logbook. |
| `POST /api/draft-name` | Where a draft of the form is kept in the upload. |
| `POST /api/form-from-archive` | A saved logbook (or a recipe) read back into a form. |

The `POST` endpoints need a logged-in user, checked as in the publication
dashboard (below): the page sends a signature token from NOMAD's API with each
one, and without it they answer **401**. The page and `api/spec` need no login.
A request body over 10 MB gets a **413**.

No request is answered with a 500. A body that does not fit the request model
(e.g. `form` is not an object, or `existing` is not
`{logbook: object or null, samples: {file name: object}}`) gets FastAPI's
**422**; a form whose content has an unexpected shape gets **400 "Malformed
form (<error type>)"** where reading it fails, with the details only in the
NOMAD log, or a 200 that lists the problems where validation catches them.

### The form definition is the contract

The spec is plain data (dicts and lists) that both sides read: Python validates
and converts with it, the page renders the form from it. Nothing types it, so
`tests/dashboards/test_spec_contract.py` checks every field kind and key
(`KNOWN_KINDS`, `FIELD_KEYS` in `common/fields.py`), every condition, the
sections and the computed values of both dashboards. When you introduce a
key:

- a **field** key or kind: add it to `KNOWN_KINDS`/`FIELD_KEYS` and the
  docstring of `common/fields.py`;
- a **section** or **step variant** key (like `requirement`, `count_control`,
  `prefill_from`, `laser`): add it to `SECTION_KEYS`/`VARIANT_KEYS` in
  `test_spec_contract.py` and to the docstring of `pld_logbook/spec.py`, which
  documents them.

### The page: ES modules without a build step

The browser loads the files in `common/static/` as they are: `index.html` loads
`app.js` as an ES module, which imports the others. There is no bundler and no
transpiler; Node is only used to type-check and test them.

| Module | What | Uses |
| --- | --- | --- |
| `app.js` | The entry point: wires the page's buttons and starts it (loads the spec, the login, a kept draft). | the page's modules below |
| `state.js` | The page's state in one `app` object, the rules bound to it (`createRules(app)`), and helpers over it (`client()`, `formUpload()`). | `rules.js`, `nomad-api.js` |
| `form.js` | The form being filled in: new and upgraded forms, list items, sample masks, `changed()` on every edit. | `util.js`, the page's modules |
| `drafts.js` | Drafts kept in this browser and as plain files in NOMAD. | `nomad-api.js`, `files.js`, `util.js`, the page's modules |
| `lookups.js` | Lookups in NOMAD: the user, entries, the target and substrate database, references, uploads. | `nomad-api.js`, `dom.js`, `util.js`, the page's modules |
| `fields.js` | The controls of the fields: inputs, choices, repeating rows, files with thumbnails, step choices, sample masks. | `dom.js`, `nomad-api.js`, `file-charts.js`, `files.js`, `util.js`, the page's modules |
| `view.js` | Problems shown on the page (`refresh`), rendering the current section (`render`) and the start page. | `dom.js`, `banner.js`, `files.js`, `util.js`, the page's modules |
| `nav.js` | The side navigation and the problem chips (`navSections`, `go`). | `dom.js`, the page's modules |
| `sections.js` | The sections of the form: object sections, lists of items and the process steps (`itemTitle`). | `config.js`, `dom.js`, the page's modules |
| `dialogs.js` | The page's own dialogs, and starting, opening and adding logbooks, recipes, targets and substrates. | `dom.js`, `nomad-api.js`, `util.js`, the page's modules |
| `save.js` | The save page and saving: uploading files, building the archive files, the save log. | `config.js`, `dom.js`, `nomad-api.js`, `files.js`, the page's modules |
| `report.js` | The PDF report of the logbook, with the events of the TSST logs listed below their charts. | `pdf.js`, `file-charts.js`, `chart-events.js`, `dom.js`, `files.js`, `util.js`, the page's modules |
| `rules.js` | Computed values and validation, the counterpart of `rules.py` (`createRules(ctx)` reads `ctx.spec`, `ctx.refs` and `ctx.pendingFiles` when a rule runs). | `constants.js`, `files.js`, `util.js`, `values.js` |
| `values.js` | Reading form values without state: conditions, numbers, dates, times and timestamps, the counterpart of `values.py`. | – |
| `charts.js` | Plotting exported data files and TSST logs: the plots of a chart definition and their SVG charts. | `chart-events.js`, `dom.js`, `util.js` |
| `file-charts.js` | The charts of a field's data files: reading each file once (per run window), from the browser or NOMAD, and drawing them on the page. | `charts.js`, `dom.js`, `files.js`, `readers.js` |
| `chart-events.js` | The events of a TSST log on a chart, for the page and the PDF: those within a plot, their lab-clock time, their text in parts. | `util.js` |
| `readers.js` | Reading data files to columns: text exports, LA-EDS `.sp0` spectra and SE CompleteEASE exports as `in_situ/` reads them, TSST logs as `tsst/` does. | – |
| `files.js` | Data files chosen but not uploaded yet: the `pending:<id>/<name>` tokens in the form, and the folders and unique names a save uploads them to. | – |
| `nomad-api.js` | Requests to NOMAD (with the session cookie) and to the dashboard's API. | `config.js`, `util.js` |
| `pdf.js` | A small PDF writer for the report, with the plots of its data files (the sandboxed frame ignores `window.print()`). | `charts.js`, `chart-events.js`, `pdf-text.js`, `util.js` |
| `pdf-text.js` | Text in the PDF: the Helvetica character widths, encoding to Windows Latin-1, wrapping. | – |
| `config.js` | URLs from the page's location: `API`, `GUI`, `DASHBOARD`. | – |
| `dom.js` | `el()`: elements built in code, never from HTML strings. | – |
| `banner.js` | The message banner at the top of the page (`showBanner`, `hideBanner`); the publication page uses it too. | `dom.js` |
| `util.js`, `constants.js` | Stateless helpers (dates, file names, upload paths), and values mirrored from Python (`NEW_SAMPLE`, `MADE_HERE`, `LEVELS`, `INCH`; `test_page_constants_match_python` checks them) or used by several modules (`NEW_UPLOAD`). | – |

Rules for the scripts:

- They never name a system or dashboard: what differs comes from the spec.
- The page's modules (`app.js` to `report.js` above) share the state in
  `state.js` and import each other in cycles. That is safe because nothing but
  declarations runs when they load; keep it so (no top-level code that calls
  into another page module). The other modules have no state of their own; they get
  what they need as arguments (see `renderFileCharts`).
- A file is type-checked once it starts with `// @ts-check` (all but the
  page's modules so far), using JSDoc types.
- NOMAD shows the dashboard in a sandboxed frame without `allow-modals`:
  `window.confirm/alert/prompt/print` do nothing, so the page has its own
  dialogs and makes PDFs itself (a test enforces this).

### The rules exist twice, and must agree

The page checks the form while you type (`rules.js`); the server checks it
again before it builds anything (`rules.py`). Python is the reference: it
decides what is saved. `tests/dashboards/test_js_parity.py` runs about 90 forms
of both dashboards through the Python rules and keeps the results in
`tests/js/fixtures/parity.json`; `tests/js/parity.test.js` requires `rules.js`
to give the same errors, warnings, draft errors and computed values. After a
deliberate change of the rules:

```sh
UPDATE_JS_PARITY=1 uv run pytest tests/dashboards/test_js_parity.py
npm test     # fails until rules.js agrees
```

In PowerShell, set the variable first:
`$env:UPDATE_JS_PARITY=1; uv run pytest tests/dashboards/test_js_parity.py; Remove-Item Env:UPDATE_JS_PARITY`.

One check is deliberately browser-only: an existing sample whose sample ID is
also that of a sample made in the run (the server does not look samples up).

### What happens when a logbook is saved

```
page                                   dashboard app                NOMAD API
 │ validate locally (rules.js); check the session ────────────────►  GET users/me
 │ ─ POST api/archive {form without pending files, logbook_file} ──►  validate (rules.py)
 │                                               build files (convert.py)
 │ ◄──────────── files, logbook_file, warnings ─┘
 │ new logbook: stop if its file exists ──────────────────────────►  GET rawdir/<logbook>
 │ per file field: names in its folder, then ─────────────────────►  GET rawdir/<folder>
 │ upload each new file, one request each ────────────────────────►  PUT raw/<file_dir>/<run>/<section>/<field>
 │                                                                     ?overwrite_if_exists=false&wait_for_processing=true
 │ (again api/archive, now with the uploaded file paths)
 │ for each file (samples first, then the logbook) ───────────────►  PUT raw/?file_name=…
 │                                                                     &overwrite_if_exists=…
 │                                                                     &wait_for_processing=true
 │ show NOMAD's processing errors and warnings; delete the draft ──►  DELETE raw/<draft>
```

`<file_dir>` and `<draft_dir>` come from the `client` part of the spec
(`pld_files`/`pld_drafts` for PLD, `sps_files`/`sps_drafts` for SPS). Drafts
are written with `wait_for_processing=false`: NOMAD does not process them into
entries. Drafts are the form state as `<draft_dir>/<run>.draft.json`;
no parser reads them, so they are never entries (see
[Drafts](explanation.md#drafts)).

### Configuration

| Setting | Where | What |
| --- | --- | --- |
| `database_upload_id` | `nomad.yaml` at the distribution root (or of the Oasis), under the options of `differ_pld4e_schemas.schema_packages:schema_package_entry_point` | The upload that holds the lab's target and substrate database. For now a user may choose their own on the page instead (`applyDatabaseChoice` in `lookups.js`, kept in the browser): the choice replaces the spec's `database_upload_id` on the page and is sent as `database_upload_id` with `api/archive` (`with_database` in `common/app.py`). Without either the dashboards cannot offer targets or substrates. See [Set up the target and substrate database](../how_to/use_this_plugin.md#set-up-the-target-and-substrate-database). The tests set a placeholder (`tests/conftest.py`). |
| `lab_time_zone` | Same place as `database_upload_id` | The IANA time zone of the lab (default `Europe/Amsterdam`). Run and step times are entered and shown on its clock, and sample IDs use it (`time_zone.py`). |
| `dashboards.enabled` | NOMAD's `nomad.yaml` | Dashboards are on by default; with `false` NOMAD serves none. |
| `dashboards.frame_ancestors` | NOMAD's `nomad.yaml` | Origins allowed to show the dashboards in a frame (default: NOMAD itself). Add the origin of another GUI, e.g. the GUI development server, to embed them there. |

The options `database_upload_id` and `lab_time_zone` are defined on the schema
entry point (`schema_packages/__init__.py`) and read by `database.py` and
`time_zone.py`, which pass them into the form definition of both dashboards.

### When the dashboard does not load

- NOMAD mounts each dashboard when it starts. If a dashboard fails to load
  (an exception in its `spec.py`, `rules.py` or `convert.py`), NOMAD logs an
  error that names the entry point, skips that dashboard, and its URL answers
  404. Look for that error in NOMAD's log.
- The page compares a version of its files (a hash of `static/`) with the
  version the running server took at its start: after a change to `static/`
  it shows "The dashboard was updated, but NOMAD still runs the previous
  version of it" until NOMAD is restarted (`uv run poe start`). A change to
  Python is not detected: restart NOMAD after it as well.

### What is trusted, and what is checked

The page runs with the user's own NOMAD permissions, so NOMAD decides which
uploads a user can write to. Within that, drafts are files in uploads that
co-authors can change, and the server cannot see which upload the page writes
to, so both sides check:

| Risk | Checked by |
| --- | --- |
| A draft that sends the save into another upload | The page: `checkedEdit` keeps a draft's logbook only if it is in the draft's own upload and has a name the dashboard makes; checked again before every save. |
| Overwriting a file that is not the opened logbook | The server: `is_logbook_file` (`common/logbook_files.py`) allows only `{system}_{date}_{hhmm}[_{name}].archive.json`; anything else is saved as a new logbook. |
| A target or substrate from outside the database | The page and the server (`database_reference_error`), against the database the page sends. That is a check of the logbook's content, not of rights: a user may name any upload as their database, and NOMAD's permissions decide what they can read and write. |
| Overwriting another sample's file | The server: `own_sample_file` (`common/sample_files.py`) allows a Sample file only if it is the file of that sample's ID; else the link is kept and a warning shown. |
| Paths that leave the upload or change the request | The page: `uploadPath` (`util.js`) checks the upload id and encodes every part. |
| Forms of the wrong shape | The server: 400 or 422 instead of 500 (`malformed_request` in `common/app.py`). |
| Injected HTML | The page builds every element with `el()` and text nodes; there is no `innerHTML`. |

## Part 3: the publication dashboard

The publication dashboard (`dashboards/publication/`) exports an upload as one
ZIP for the central NOMAD; see
[Publishing on the central NOMAD](explanation.md#publishing-on-the-central-nomad)
for why, and [Export an upload for publication](../how_to/export_for_publication.md)
for its use. It is not a logbook dashboard: it has its own small app and page,
and borrows only `common/static/` (style, `config.js`, `nomad-api.js`), which
it serves at `common/static/`, as its own files at `publication/static/`:
the same paths as on disk below `dashboards/`, so the imports in
`publication.js` resolve in the browser and in the type check alike.

| Endpoint | Does |
| --- | --- |
| `GET /` | The page: lists the user's uploads through the NOMAD API, starts an export and polls it. |
| `POST /api/exports` | Checks that the user may read the upload, starts the export in the background and answers at once (202) with its `job_id`. |
| `GET /api/exports/{job_id}` | The state of the export: `running`, `done` or `failed` with the reasons. |
| `GET /api/exports/{job_id}/download` | The ZIP. |

- **The user.** NOMAD's GUI keeps the session in a cookie whose path is
  NOMAD's API (`<base>/api`), so the browser does not send it to a dashboard.
  Before each request to its own endpoints the page therefore gets a signature
  token from the API (`/auth/signature_token`, valid for 10 s) and sends it as
  `Authorization: Bearer`; the endpoints check it with NOMAD's own
  `get_current_user`. The user never enters a token. The download is fetched
  the same way and saved from a blob, since a plain link cannot carry the
  header.
- **Reading as the user.** `source.py` reads uploads on the server, not
  through the API. Before it reads anything of an upload it checks NOMAD's
  rule for reading uploads (`get_upload_with_read_access`, published uploads
  included), for the exported upload and for every upload a reference leads
  to, and then reads the files as NOMAD's raw-file API does
  (`upload.upload_files`). Without that check the export would hand out files
  of uploads the user cannot see. An upload that is being processed is not
  exported (409).
- **In the background.** `jobs.py` runs each export in a thread pool
  (`MAX_RUNNING` at a time per NOMAD process), so a large upload does not hold
  up other requests; the endpoints are plain functions, which FastAPI runs in
  its thread pool. The state of each export is a folder under
  `<fs.tmp>/publication-exports/` with `job.json` and the ZIP, not memory:
  NOMAD may run several API processes, and a later request can reach another
  one. Only the user who started an export sees it, and a user has one export
  running at a time (409). A process cannot tell whether another process
  still runs an export, so one running for longer than `STUCK_AFTER` (2 h)
  counts as interrupted (e.g. by a restart of NOMAD), and the page stops
  waiting. Exports older than a day are deleted when the next one starts.
- **The copy itself** is `snapshot.py`, which knows nothing of NOMAD's server:
  it reads through a `Source` (here `source.py`; in the tests, uploads in
  memory) and fails with every problem listed rather than make a ZIP with
  references that lead nowhere.
- **The processed data** of each archive comes from the archive NOMAD stored
  for its entry (`source.py`, `upload_files.read_archive`). An archive file
  whose entry failed, or has no stored data, stops the export: falling back to
  the file would put an entry on the central NOMAD without its values.
- **The schemas** come along as YAML schemas from `yaml_schema.py`, one file
  per plugin, made at export time from the schema packages the entries use.
  The sections are found by their `m_def`s among the modules NOMAD has
  imported, so nothing named in an upload is imported. A section in another
  plugin's file is named by its file (`../upload/raw/schema/<plugin>.archive.yaml#<section>`).
  NOMAD 2.0's `m_to_dict` writes a reference
  quantity's target as a path in the target's own package, which inside
  another package names the wrong section. `yaml_schema.py` therefore writes
  every reference from the definition objects, not from those paths. It writes
  each section after its base sections, because NOMAD sets up a YAML schema's
  sections in the order they are written.
- **Memory.** An export holds all files of the upload in memory while it
  rewrites the references, then writes them into the ZIP on disk one by one.
  That is fine for logbook uploads; uploads of many gigabytes would need a
  streaming version.

## Tests and CI

| Tests | Cover |
| --- | --- |
| `tests/test_pld_schema.py`, `test_sputter_schema.py` | The schemas: sections, save logic, recipes, exported data files. |
| `tests/test_database.py`, `test_native_search.py` | The target and substrate database; the native sections NOMAD searches. |
| `tests/test_sample_creation.py` | The Sample entries the logbook normalizer writes into an upload. |
| `tests/schema_packages/` | The schema package loads, with an example entry. |
| `tests/dashboards/test_pld_logbook.py`, `test_sputter_logbook.py` | Each dashboard: spec against the schemas, validation, conversion, the app. |
| `tests/dashboards/test_spec_contract.py` | The form definitions' keys, kinds, conditions and computed values; every number field's unit against the unit of its schema quantity. |
| `tests/dashboards/test_processing.py` | The files each dashboard writes, processed as NOMAD processes an upload (archive parser and all normalizers), with no errors or warnings. |
| `tests/dashboards/test_js_parity.py` | Writes and checks `tests/js/fixtures/parity.json`. |
| `tests/dashboards/test_dashboard_input.py` | Which files a save may overwrite. |
| `tests/dashboards/test_malformed_input.py` | Malformed requests get a 400, 422 or a 200 listing the problems, never a 500. |
| `tests/dashboards/test_page.py` | The page, versioned and revalidated static files, no blocked dialogs. |
| `tests/test_snapshot.py` | The copy for publication: which entries are copied, the processed data in the archives, how references and `m_def`s are rewritten (checked with NOMAD's own `parse_path`), and every reference that cannot be kept working. |
| `tests/test_yaml_schema.py` | The YAML schemas: one file per plugin, every section matches its Python definition, they name nothing outside NOMAD and each other, and exported examples (and a spectrum of another plugin, `tests/helpers/eds_plugin.py`) read the same in a NOMAD without the plugins. |
| `tests/dashboards/test_publication_dashboard.py` | The publication dashboard: exports in the background, seen only by their user, no files of uploads the user cannot read. |
| `tests/helpers/` | Shared by the tests: the complete forms (`pld_forms`, `sputter_forms`), the entries they refer to (`database`), and `nomad_harness`, which processes a file like a NOMAD server without mongo or Elasticsearch. `tests/` is on the pytest `pythonpath`. |
| `tests/js/*.test.js` | The scripts: `rules`, `parity`, `charts`, `nomad-api`, `pdf`. |

Test data: `tests/data/example_*.archive.yaml` are example entries;
`tests/data/exports/` holds small RHEED and MIC exports, kept byte for byte
(`.gitattributes`). `tests/data/raw_data/` is for large local files and is not
in the repository.

Run everything from the plugin folder. In the distribution, `uv` uses the
distribution's environment. For the plugin repository on its own (e.g. in the
devcontainer, which has Python and Node but not uv), install
[uv](https://docs.astral.sh/uv/) and run `uv sync --all-extras` in the plugin
folder first, as CI does.


```sh
uv run pytest                 # Python: schemas and dashboards
uv run ruff check src tests
npm ci && npm run typecheck && npm test    # the page's scripts (Node 22+)
```

CI (`.github/workflows/actions.yml`) runs on every push and pull request:
`install-and-test` (pytest with coverage), `dashboard-scripts` (type check and
JS tests) and `ruff-linting` (`ruff check .` on the whole repository, so run
`uv run ruff check .` locally to see the same). Note that CI installs the newest `nomad-lab`
without its infrastructure extras: NOMAD then logs with the standard `logging`
module instead of structlog, which tests that check log messages must allow for.
`mkdocs-deploy.yml` publishes this documentation on every push to `main`.
Dependabot proposes updates of the GitHub Actions, npm and devcontainer
dependencies weekly.

## Conventions

- **Units.** Archives store SI units; forms show lab units. A form field's
  `unit` is converted to the schema quantity's unit with pint (`archive.py`).
- **Python is the reference** for rules shared with the page.
- **No build step** for the page, and no runtime dependencies in it.
- **Line endings.** Keep a file's line endings (most files use LF); a change of
  line endings makes the whole file show as changed.
- **Tests come with changes**: Python tests in `tests/`, JS tests in
  `tests/js/`, the parity fixture regenerated when the rules change.

## Where do I change …?

| I want to … | Change | See |
| --- | --- | --- |
| add a field to an entry type | the section in its module; `docs/reference` | [Adding or changing a section](../how_to/contribute_to_this_plugin.md#adding-or-changing-a-section) |
| show a schema field in a dashboard | `<name>/spec.py` | [Add or change a dashboard field](../how_to/contribute_to_this_plugin.md#add-or-change-a-dashboard-field) |
| add a process step type | the schema module (step class of its system) and a variant in `step_variants` (`pld_logbook/step_fields.py`, `sputter_logbook/spec.py`) | [Steps and sections](../how_to/contribute_to_this_plugin.md#steps-and-sections) |
| add a computed value | the dashboard's `rules.py` (`extra_computed`) and `COMPUTED` in `static/rules.js`; regenerate the parity fixture | [The rules exist twice](#the-rules-exist-twice-and-must-agree) |
| add a field kind or a field key | `common/fields.py` (`KNOWN_KINDS`, `FIELD_KEYS`, docstring), `values.py`/`rules.py`, `static/rules.js` and `fields.js` (rendering) | [The form definition is the contract](#the-form-definition-is-the-contract) |
| add a section or step variant key | `pld_logbook/spec.py` (docstring), `SECTION_KEYS`/`VARIANT_KEYS` in `tests/dashboards/test_spec_contract.py`, and the code that reads it | [The form definition is the contract](#the-form-definition-is-the-contract) |
| set up the database upload, or turn dashboards off | `nomad.yaml` at the distribution root | [Configuration](#configuration) |
| change validation | `common/rules.py` and `static/rules.js`; regenerate the parity fixture | [The rules exist twice](#the-rules-exist-twice-and-must-agree) |
| change what is saved | `common/convert.py` (or the dashboard's `convert.py`), `common/sample_files.py` | [What happens when a logbook is saved](#what-happens-when-a-logbook-is-saved) |
| change the page | `static/app.js`, or the module the code belongs to | [The page](#the-page-es-modules-without-a-build-step) |
| plot a new kind of data file | the field's `chart` in `spec.py`; reading in `in_situ/` and `static/readers.js`; its axes in `AXES` (`in_situ/plotting.py`) | `FILE_CHARTS` in `common/in_situ_form.py` |
| add an in-situ setting | the quantity in its technique's settings section (`in_situ/`), and a row with its label in `SETTINGS_LAYOUT` (`common/in_situ_form.py`): kind and unit come from the quantity | `SETTINGS_LAYOUT` |
| add a dashboard for another system | a new folder like `sputter_logbook/` (spec, rules, convert, app, `__init__.py` with the entry point), export the entry point from `dashboards/__init__.py`, and register it under `[project.entry-points."nomad.plugin"]` in `pyproject.toml` | `dashboards/__init__.py` |
| change what an export for publication holds, or how it rewrites references | `snapshot.py` | [Part 3: the publication dashboard](#part-3-the-publication-dashboard) |
| change the docs | `docs/`, `mkdocs.yml` | [Contribute to the documentation](../how_to/contribute_to_the_documentation.md) |
