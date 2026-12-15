# CLAUDE.md

Rules for working in `differ_pld4e_schemas`. Paths are under `src/differ_pld4e_schemas/`
unless they start with `tests/`, `docs/` or `scripts/`.

Most problems here come from adding a feature to a file without first pulling out
the code it shares with features that already exist. The rules below are meant to
stop that from happening again.

## Before adding a feature

- **Look for an existing copy first.** Before you write a figure, search app, spec
  section, banner, date parser or constant, grep for one that already does the job and
  reuse it. If you would be writing the **second** copy of something, pull the shared
  part out into a helper in the same change.
- **Don't copy a sibling file to start a new one.** PLD and SPS, and the RHEED, MIC,
  LA-EDS and SE techniques, are siblings. For a new system or technique, build it on
  the shared helpers and only add the parts that really differ. If no shared helper
  exists yet, write it first, then build the new file on it.
- **File size:** if a Python module is over about 400 lines, or a JS module over about
  300, and your change makes it bigger, say so and suggest where to split it before
  you go on. Don't add another technique, system or job to a file that already holds
  several. When you split a module that defines sections or is named in the
  `pyproject.toml` entry points, keep every public name importable from the old path:
  archives store section paths such as `differ_pld4e_schemas.in_situ.<Section>`. Other
  modules (e.g. the dashboard internals) need no re-exports: update their importers.
- **Complexity:** don't raise `max-complexity` in `pyproject.toml`, and don't add
  `# noqa: C901`. Split the function instead.

## One source of truth

- **Settings, units and axis titles are defined in the schema.** The dashboard
  reads them from there, not writing them out again: `SETTINGS_LAYOUT`
  (`dashboards/common/in_situ_form.py`) takes each setting's kind and unit from its
  schema quantity, and `FILE_CHARTS` takes its axes from `AXES`
  (`in_situ/plotting.py`), as the schema's figures do. If the dashboard has to list
  one by hand, check it against the schema (as the dropdown options are) or add a
  test that fails when the two go out of step.
- **Don't keep a hand-written list of a class's quantities next to that class** (for
  example a `*_KEYS` list). Build it from the section definition.
- **Sample ID format:** keep it in one place, in `sample.py`. Validation should use
  that definition, not a regex of its own.
- **Don't write domain strings as literals.** System names (`'SA-PLD'`, `'LA-PLD'`,
  `'SPS'`), option values such as `EXISTING_SAMPLE` (`sample.py`), and sentinels such
  as `'__new__'` in the JS belong in named constants. Use the constant if it exists;
  if it doesn't, add one and use it everywhere in the same change.
- **Units:** keep each quantity in one unit wherever it is plotted or stored (for
  example LA-EDS energy in keV, whether it came from a file or was typed in). A new
  plot gets a test that checks its axis unit.
- **Dates and times:** parse them with the shared helper
  (`dashboards/common/values.py` `parse_datetime`), not with a new
  `fromisoformat`/`strptime` call. The package needs Python ≥ 3.11, so
  `fromisoformat` already accepts a trailing `Z`; don't add `.replace('Z', ...)`.
  The one exception is a column of times in a large file (the TSST logs), which
  is parsed in one go with pandas in `tsst/reader.py`, with its format in a named
  constant.

## Python and JS rules

- The validation rules exist twice on purpose: `dashboards/common/rules.py` (server)
  and `dashboards/common/static/rules.js` (browser). Change both in the same commit, keep their function
  and message names the same, and extend the parity test data (`parity.json`) to
  cover the new rule (`tests/js/fixtures/parity.json`).
- In JS, import shared things from the module that owns them (`constants.js`,
  `util.js`, `dom.js`, `nomad-api.js`). Don't import a constant from an unrelated
  feature module such as `report.js`. Status banners and NOMAD API error handling
  each have one implementation; don't write another.
- Styling goes in `static/style.css`, using CSS custom properties for colours and
  shadows. Don't set inline styles from JS.
- For branching on a field `kind` or similar, use a lookup table built once at module
  level, not a long `if kind == ...` chain or a dict of lambdas rebuilt on every call.

## Deliberate duplication (leave it)

- The Python/JS rules pair (see above).
- The written-out `SAPLD*Step` / `LAPLD*Step` classes and the technique subsections
  on `InSituTechniques`: NOMAD needs real classes for them.
- The documented circular imports between JS modules (only declarations run at load
  time).

## Checks before saying a change is done

Run all of these from the package root; CI runs the same ones:

```sh
ruff check . && ruff format --check .
mypy            # use the nomad-distro-dev .venv's mypy; CI fails on it
pytest
npm run typecheck && npm test   # needed if anything in static/ changed
```

When a change touches a schema, also update the matching page under `docs/`, and raise
the version in `pyproject.toml`.
