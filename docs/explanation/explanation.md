# Explanation

This page explains how the PLD schemas are put together and why. It is
background for users who want to understand the behaviour, and for maintainers
who change the schemas.

## From the mock-up to NOMAD

The schemas started from the PLD4Energy ELN mock-up (an HTML form) and the
users' feedback on it. The mock-up is a form, not a data model, so repeated
parts of the form became reusable sections:

| In the mock-up | In the schema |
| --- | --- |
| The gas checkboxes and flow fields, repeated in every step | One `BackgroundGas` section, repeated per gas in every step; the shared valve and the `UHV` / `Background gas` choice on the step |
| Laser fields, repeated in pre-ablation and deposition | One `LaserParameters` section (`laser`) |
| "Substrate stage start x/y/z/tilt/spin-position" | One `HeaterStagePosition` section with `x`, `y`, `z`, `tilt`, `spin` |
| Target stage fields | One `TargetStage` section |
| Laser details in the system details | `LaserCalibration` (`laser_details`) |
| Fields shown only for a choice (scan yes/no, polar/cartesian) | Optional sub-sections, added on save for the chosen option |
| "Number of targets/samples" counters | Repeating sub-sections: add as many as you need |
| In-situ techniques inside the deposition step | Separate `in_situ_measurements` and a stand-alone entry type |

NOMAD forms cannot show or hide a field depending on another field. Conditional
fields are therefore optional sub-sections. The section for the chosen option is
added on save, so its fields appear without having to add it by hand.

## Entries and how they refer to each other

```
SA-PLD / LA-PLD Logbook (entry)
├── samples[]
│   ├── substrate ──────────► Substrate type (entry)
│   ├── layers[] ── target ─► PLD Target (entry)
│   └── reference ──────────► Sample (entry; new and external samples: created on save)
│                               ├── substrate ──► Substrate type
│                               └── layers[] ── target ──► PLD Target
├── laser_details
├── targets[] ── target ────► PLD Target
├── load_recipe ── recipe ──► earlier logbook of the same system
├── steps[]
│   ├── Pre-ablation step ── target ──► PLD Target
│   ├── Heating step
│   ├── Annealing step
│   ├── Pulsed laser deposition step ── target, samples[] ──► PLD Target, Sample
│   └── Cool-down step
└── in_situ_measurements[] ── sample, process_steps[] ──► Sample, steps of this logbook

PLD In-situ Techniques (entry) ── sample ──► Sample
```

Targets, substrate types, samples and logbooks are separate entries because each one has its
own life:

- A **target** is used in many runs. Storing it once means its material,
  manufacturer and purchase date are entered once, and every run that used it
  can be found from the target.
- A **sample** outlives the run that made it: it is measured later,
  post-processed, gets another film in a later run, or is used with a recipe.
  In-situ measurements and later runs refer to it.
- A **logbook** is one run.

NOMAD's reference picker searches for other entries; it cannot pick a section
inside the entry being edited. This is a second reason why targets and
samples are their own entries: steps can then pick them from a drop-down.

### Samples and substrates

A substrate is the template a film is grown on; after the deposition the
**sample** is the substrate with its films. Researchers start a run from the
samples they will make or process, so a logbook starts with a list of
`samples` (`SampleInRun`). Each is one of:

- a **new sample**: a substrate from the substrate database;
- an **external sample**: prepared elsewhere, without a sample ID, so its
  substrate can also be described freely, together with the films it already
  has (`prior_layers`);
- an **existing sample**: made earlier in a PLD4Energy system and referenced, for
  an extra deposition, an annealing or only characterisation.

New and external samples get a sample ID `<system>_<yyyy-mm-dd>_<hh:mm>_S<nn>`
from the start of the run on the lab clock, numbered in the order of the
list after the highest number already given (a removed sample's number is not
given again, so it cannot take over that sample's entry), and a name made
from the substrate and films (`SrTiO3_YSZ-20nm_SrRuO3-50nm`). The ID identifies
the sample and never changes once its entry exists; the name describes it. On
save the logbook creates a **Sample** entry for each of them (using
`create_archive` from `nomad-material-processing`) and links it. The file is
named after the sample ID and records the logbook file that made it
(`made_in`). If a file with that name already exists, it is linked rather than
overwritten, so Sample entries are never replaced by accident; but only if this
logbook made it: a file made by another logbook is not linked, and an error is
logged. Files from before `made_in` existed are linked with a warning. A
sample ID that an earlier version made from the start in UTC is kept when its
file exists. An
existing sample's entry is never changed by a logbook: it may be in another or
in a published upload. The films grown on it in this run are recorded in the
logbook.

Substrates and film materials come from databases, like the targets: a
**Substrate type** entry per kind of substrate (material and size), and each
film refers to the target it is grown from, which gives its material.

The films are not entered with the samples: each deposition step grows one film
on its samples, from the step's target and with its film thickness. The
dashboard derives the films of every sample from the steps, in order. The
targets of a run are therefore selected once, under *Targets*, and the sample
name always follows what was deposited. New
substrates and targets can so be added by the users, without a change to the
plugin, and the sample names always use the materials as entered there.

The `Sample` section (`sample.py`) knows nothing about PLD: it records the
system it was made in as text. The same section and the `SampleRun` base of the
logbook are therefore also used by the SPS logbook, and can be used by later diagnostics,
so a sample made in one system can be processed and measured in another.

### Publishing on the central NOMAD

References between entries suit the work in the lab: each target and substrate
type is stored once, in the database upload that only the maintainers change,
and every run can be traced back to it. They do not suit publication. A
publication on the central NOMAD is one upload; references from it into the
lab's database would point at entries that are not on the central NOMAD.

Publishing the database on the central NOMAD as well would not help: a
published upload gets a new upload ID, and so do all its entries (an entry's
ID is a hash of its upload's ID and its file), so the references would break
all the same.

The [publication dashboard](../how_to/export_for_publication.md) therefore
makes a self-contained copy (`snapshot.py`), as the NOMAD developers advise for
publishing interconnected data:

- It copies every entry the upload refers to in another upload into
  `referenced/<upload id>/`, and follows the references of the copies too (a
  target may refer to further entries).
- It rewrites every reference into the form
  `../upload/archive/mainfile/<file>#<path>`. That form names the entry by its
  file in the same upload, so it holds in any NOMAD the ZIP is uploaded to,
  under any upload ID.
- It writes each archive with the data NOMAD stored for its entry when it
  processed it, in place of the data in the file. The central NOMAD does not
  run the Oasis's plugins, so what their normalizers filled in (values read
  from data files, plots) would otherwise be missing there. The processed data
  is standardised NOMAD data, which the central NOMAD can show and search as
  it is.
- It adds the schemas of the plugins the entries use as YAML schemas
  (`yaml_schema.py`), one file per plugin, `schema/<plugin>.archive.yaml`, and
  rewrites every `m_def` that names a section by its Python name into
  `../upload/raw/schema/<plugin>.archive.yaml#<section>`. Sections that the
  plugins build on from other plugins (nomad-material-processing) get a file
  of their own, and a section in another file is named by its file, so
  together the files refer only to NOMAD's own sections. They are made from the
  definitions at export time, so they always match the versions that wrote the
  data. Normalizers are code and do not come along.
- It refuses to make a ZIP with a reference it cannot keep working: an entry
  that is gone, an upload the user cannot see, an entry in another NOMAD, a
  form of reference it cannot rewrite. A published upload with references
  that lead nowhere would be worse than none.
- It reads only what the user may read, as the user who asks for it.

The lab's own data stays as it is: the copies exist only in the ZIP, so the
database keeps one entry per target and substrate type, and the history of
each target stays in the Oasis.

The central NOMAD does not run this plugin, so it does not know its schemas;
the copied entries are kept complete, and NOMAD plans to read schemas from
uploads themselves (version 2.1).

## SA-PLD and LA-PLD

Both logbooks share the `PLDLogbook` base: samples, system details, laser
details, targets, recipe, in-situ techniques and all step logic. They differ
only in:

| | SA-PLD | LA-PLD |
| --- | --- | --- |
| Substrate carriers | Omicron, 1" | Omicron, 1", 4" wafer, sample select |
| Particle reduction plate | – | `in use` / `not in use` |
| Samples of a deposition step | the samples ticked in its sample mask (all by default) | the chosen sample |
| Deposition step scan | substrate stage scan yes/no + scan width and speed | heater scan type: polar (default) or cartesian |

Each system has its own step classes (`SAPLDStep` and `LAPLDStep` and their
subclasses). When you add a step, NOMAD offers all sections that inherit from
the step type of the `steps` sub-section. Separate step classes mean an SA-PLD
logbook offers only SA-PLD steps. The SPS logbook works the same way with
`SPSStep`, so a sputter step is never offered in a PLD logbook and a PLD step
never in the SPS logbook. The shared content of the steps (pre-ablation,
heating, annealing, deposition, cool-down) lives in common base classes, so it
is defined only once; the parts every system has (pressure, background gases,
heating and cool-down) are in `process_steps.py` and shared with the SPS.

## The SPS logbook

The `SPSLogbook` (`sps_deposition.py`) follows the PLD logbooks: it is a
`SampleRun`, so its samples, sample IDs (`SPS_...`) and names work the same,
and its targets come from a database, the *Sputter Target* entries. These are
separate from the PLD targets: a sputter target is a different object, with a
diameter that decides which of the three positions it fits (1 and 2: 2", 3:
4"). Each pre-sputtering or sputtering step records the plasma (DC, RF or both)
in its own `SputterPlasma` sub-section. Every sputtering step grows a film on
the samples ticked in its sample mask (all by default), like an SA-PLD
deposition.

The SPS shares its chamber with the PLDs, so its logbook has the same in-situ
measurements (`in_situ_measurements`, one form section defined once in
`dashboards/common/in_situ_form.py`), the same system logfiles field
(`dashboards/common/logfiles_form.py`) and the same recipe loader
(`recipes.py`). Both read their TSST logs within the run (`system_logs`,
through `TSSTLogs` in `tsst/sections.py`, listed first among their bases).
The rest of what the two logbooks share is in
`Logbook` (`logbook.py`), which both list next among their bases: those
fields and the save logic of the run and its targets. Each logbook only says
which of its steps use a target and grow a film, its target positions, and what
is copied from a target entry (manufacturer and purchase date for a PLD
target; the diameter for a sputter target, which is also checked against its
position).

The power ramps are noted in the lab per 5 minutes. pint, which converts the
units, cannot express "per 5 minutes", so they are stored as rates (W/s, shown
in W/min) and the dashboard converts from W/5 min with a `scale` on the form
field.

## Generated (read-only) fields

Some fields have no input box: they are filled in by the plugin on save. This is
on purpose: these values are derived from other fields or from another entry,
and typing them by hand would let them disagree with their source.

| Field | Where | Why it is read-only | How to change it |
| --- | --- | --- | --- |
| PVD system | logbook | Fixed by the logbook type. A free choice would allow an "SA-PLD" logbook with LA-PLD carriers and steps. | Use the other logbook type. |
| Sample ID | samples in the logbook, Sample | Built as `<system>_<yyyy-mm-dd>_<hh:mm>_S<nn>`, so IDs always follow the same pattern. Kept once filled in, because labels and later runs refer to it. | Before the first save: change the system, start or order of the samples. |
| Sample UUID | samples in the logbook, Sample | Derived from the sample ID (UUID version 5), so it is the same however often the entry is processed, and kept once stored, because it is printed on QR labels. The Sample entry owns it: a run copies it from there. Editing it would break the link between a label and its sample. | Not changeable. |
| Substrate material and size | Sample | Taken from the substrate. | Change the substrate. |
| Material, manufacturer, purchase date | targets in the logbook | Copied from the PLD Target entry, for checking your selection. | Correct the PLD Target entry. |
| Target number | pre-ablation and deposition steps | Copied from the target details, so the steps always show the number the target has in this run. | Change it in the target details. |
| Data status | in-situ techniques | Whether a data file has been added, and whether the files that are read could be read. | Add a data file, or replace one that cannot be read. |
| Elemental composition | targets, substrate types | Follows from the chemical formula. | Correct the chemical formula. |
| Elements of a film or sample | samples, films | Those of the targets and the substrate type. | Correct the formula on the target or substrate type. |
| `sources`, `environment`, `sample_parameters` | process steps | The native NOMAD view of what was entered (see [Search](#search)). | Change the step's own fields. |
| Applied recipe | load recipe | A record of what was applied. | Apply a recipe. |
| Spectra (energy, intensity, header settings) | LA-EDS | Read from the `.sp0` files. | Replace the file. |
| Energy, intensity | LA-EDS, without a file | Calculated from the intensity entered, E0 and the energy per channel. | Change E0 or the energy per channel. |
| Psi, Delta, depolarization, acquisition settings | SE | Read from the exported `.dat` files. | Replace the file. |

The sample **name** is generated too, but can be overwritten: it only describes
the sample.

!!! note
    The 1st window transmission is calculated but **not** read-only: you can
    override it, see [below](#laser-calibration).

## Search

NOMAD's search (*Explore*) only knows what is stored in its own, native
sections. A material typed as text, e.g. `material: SrTiO3`, is a string to
NOMAD: it cannot be searched by element or formula. Every entry type of the
plugin therefore extends a native NOMAD section, and the plugin fills the
native parts from what is entered:

| Entry | Native section | Searchable as |
| --- | --- | --- |
| PLD / Sputter Target | `CompositeSystem` (PLD: nomad-material-processing `PLDTarget`) | elements and formula, from `chemical_formula`; the engraved ID as lab ID |
| Substrate type | nomad-material-processing `CrystallineSubstrate` | elements and formula, from `chemical_formula` |
| Sample | `CompositeSystem` | elements of the substrate and of the films (from their targets); the sample ID as lab ID |
| SA-PLD / LA-PLD logbook | nomad-material-processing `PulsedLaserDeposition` | method *Pulsed Laser Deposition*; elements of the films grown |
| SPS logbook | nomad-material-processing `SputterDeposition` | method *Sputter Deposition*; elements of the films grown |
| In-situ measurement | `Measurement` | methods *In-situ diagnostics* and the techniques used (e.g. *RHEED*) |

**Chemical formula.** Lab names are not formulas: NOMAD reads `8YSZ` as yttrium,
sulfur and an unknown element, and `STO` as sulfur and oxygen. Targets and
substrate types therefore have a `chemical_formula` next to the material name,
e.g. `(Y2O3)0.08(ZrO2)0.92` for 8YSZ; the name stays what the lab calls it and
is used in sample names. A formula with unknown element symbols is rejected
with an error on save, and the entry then has no elements. A wrong formula made
of real element symbols cannot be detected, so check the formula when adding a
target.

**Films and samples.** A film (`Layer`, a native `ThinFilm`) takes the elements
of its target, without fractions: a sample combines several films and a
substrate, whose fractions would not add up. A film is part of its Sample entry
rather than an entry of its own, so the sample's elements never depend on other
entries being processed first. A logbook contains the films grown in the run
under its samples, so it is found by those elements too.

**Steps.** The process steps are native vapour deposition steps. Besides their
own fields, the plugin fills in their native `environment` (pressure, gas
flows), `sources` (the target and the laser or plasma power) and
`sample_parameters` (substrate temperature). These are read-only copies:
change the step's own fields.

**Workflow.** The workflow graph on the entry's overview shows every process
step, each linked to the step before it in the order they were recorded, and
each in-situ measurement, linked to the steps it was taken during. NOMAD itself
links the steps only when every step has a start and an end time and none
overlap; a logbook links them whatever their times.

## Laser calibration

The laser energy is measured before and after the chamber, so the beam passes
both windows between the two readings:

```
E_after = E_before × T1 × T2   →   T1 = E_after / (E_before × T2)
```

T2 (the 2nd window) is 92 % by default. T1 is calculated on every save unless
**transmission window 1 manual** is ticked and a value is entered; then the
typed value is kept. With a missing energy, or an energy before the chamber of
0, nothing is calculated.

The calibration and the targets are only needed when a step of the run uses the
laser. See [Laser and targets follow the process steps](#laser-and-targets-follow-the-process-steps).

!!! warning "Formula to be confirmed"
    The mock-up wrote the formula as `E_after / E_before × T₂`. Read literally
    (`(E_after / E_before) × T2`) that contradicts `E_after = E_before × T1 × T2`,
    so the schema uses `E_after / (E_before × T2)`. If the literal formula is
    meant, change `transmission_window_1()` in `laser.py`.

## Recipes

A recipe is not a separate entry type: any earlier logbook of the same system
can be used as one. Applying it copies the process steps into the current
logbook. Copying a snapshot, rather than linking to the recipe, means:

- the new logbook records exactly what was done in this run, even if the recipe
  logbook is edited later;
- the copied steps can be changed for this run without changing the recipe.

The `recipe` field keeps the link to where the steps came from.

The copy keeps references to targets, but replaces the samples of deposition
steps with the samples of this run (or the one chosen in the recipe loader).
This is how "do not copy the sample identity" is implemented. References to
entries in the recipe's upload are rewritten to absolute references, so they
still point to the right entry when the recipe comes from another upload.

The copy is triggered by a tick box (`apply_recipe`) that is unticked after the
copy. Saving again therefore does not copy again. See
[Reproduce a run with a recipe](../how_to/reuse_a_recipe.md) for the details.

## Units

Values are stored in SI units (Pa, J, m, K, s, ...) and shown in the units of
the lab (mbar, mJ, mm, nm, °C, min, ...). You type values in the shown unit in
the form. In archive files (YAML/JSON) values must be given in the SI unit.

Exceptions, stored as plain numbers:

- percentages (window transmissions, attenuator position, heater output,
  control box output), in %;
- the valve position, from 0 (closed) to 1000 (open);
- gas flows are stored in cm³/min, which is the same number as sccm.

Ramp rates are in K/min, which is the same number as °C/min. Temperatures are
stored in K and shown in °C.

## In-situ techniques

In-situ techniques are their own section and not part of a deposition step,
because a sample can be measured outside a deposition run, e.g. during
post-processing of an older sample. They can be recorded in the logbook of the
run or in a stand-alone **PLD In-situ Techniques** entry. In a logbook each
measurement names its sample and the process steps it was taken during; the
stand-alone entry has optional links to a sample and to a run.

For each technique the native file (which only the instrument software can
open) and the exported file (which other programs can read) are stored
separately where both exist. The data are often collected from several computers
after the run, so a technique can be saved without files: its `data_status` is
then `awaiting data`, with a warning on every save, until a file is added. The
run's metadata is safe in NOMAD in the meantime, and the missing data stays
visible. A file that is read (RHEED ROI intensities, MIC curvature, LA-EDS
spectra, SE exports) but cannot be read is reported, and makes the status `unreadable
data`; data read from it before is not kept, as it may no longer be right.

LA-EDS `.sp0` files are read with the
[laeds_tools](https://github.com/timval-differ/la-eds-tools) plugin, which also
turns each `.sp0` file of an upload into an editable spectrum entry of its own,
where the run conditions are filled in. In the logbook each file becomes a
spectrum under `spectra`, with the settings of the file's header, and links to
that entry. The file has no energy axis: it is rebuilt from the calibration in
the file, E = CalZero + channel number × CalGain. An E0 or energy per channel
entered by hand that differs from the file gets a warning; the file decides.
Without a file, a spectrum can still be entered by hand. The LA-EDS spectrum
supplier changes from RSX1000 to RaySpec RSX2000; its format is read by
laeds_tools, not here.

SE exports (`.dat`) of J.A. Woollam's CompleteEASE are read in
`woollam.py`, which has no NOMAD code in it, so that an ellipsometry reader
such as [pynxtools-ellips](https://github.com/FAIRmat-NFDI/pynxtools-ellips)
can take its place later. Each file becomes an `SE data` section whose
quantities are named and shaped after the
[NXellipsometry](https://manual.nexusformat.org/classes/applications/NXellipsometry.html)
application definition: `measured_data` holds Psi and Delta as [angle of
incidence, (Psi, Delta), wavelength], with `measured_data_errors`,
`wavelength_spectrum` (nm), `angle_of_incidence` and `depolarization` (%).
The acquisition and calibration settings of the export's `VASEmethod[...]`
line go into an `SE settings` section, one quantity per key (e.g. `FixedPol`
as `fixed_polarizer_angle`, `WinRet1` as `window_retardance_1`); keys not
known are kept as text in `other_settings`.
Exports of CompleteEASE 4 (untagged Psi/Delta rows, interleaved with the
other rows) and 6 (rows tagged `E`, grouped) are both read, for any number of
angles. A file with a wavelength that is not positive, or an angle of
incidence not between 0 and 90°, is not read. Psi outside 0 to 90°, negative
errors of Psi or Delta, and an acquisition time that is not positive cannot be
right either: they get a warning and are kept as exported. Delta is not
checked, as conventions differ in its range. A depolarization below 0 is not physical (noise where the signal is
weak) and is kept as exported. The `uR` rows are kept as `u_r`; their meaning
is not confirmed. The native `.SE` and `.iSE` files are closed binary formats
and are only stored.

## The logbook dashboards

The dashboards live in `src/differ_pld4e_schemas/dashboards/` (`pld_logbook/`,
`sputter_logbook/` and the shared `common/`). They are part of this plugin, so
the forms and the schemas they write are always released together. This section
explains why they exist and how they behave; [Plugin structure](plugin_structure.md)
maps their code, endpoints and checks for developers.

### Why a dashboard

The NOMAD entry editor shows every field of a schema section and lets you save
at any time. It cannot hide a field depending on another field, and it cannot
refuse to save an incomplete entry. For the PLD logbooks this means users see
LA-PLD fields on SA-PLD runs, polar and cartesian scan fields at the same time,
and logbooks can be saved half-empty.

A dashboard plugin is a FastAPI app that NOMAD mounts under
`<NOMAD URL>/dashboards/<id>/`, so it runs on the same origin as NOMAD and can
use the NOMAD API with the user's session. The PLD logbook dashboard uses that
to offer its own form with conditional fields and a completeness check, and
then writes normal NOMAD entries of the PLD4Energy schemas.

### How it fits together

```
browser (static/*.js)                       dashboard app (FastAPI)
  form, live checks  ── GET  api/spec ──►     spec.py   form definition
                     ── POST api/archive ─►   rules.py  validation (again)
                     ◄─ archive files ────    convert.py form ⇄ archive (SI units)
                     ── POST api/draft-name   (where a draft is kept)
                     ── POST api/form-from-archive (open logbook / recipe)

browser ──► NOMAD API (with the user's session)
  /users/me, /uploads, /entries/query, /entries/archive/query,
  PUT/GET/DELETE /uploads/<id>/raw/...  (in-situ files, drafts, archives)
  GET /uploads/<id>/rawdir/<draft_dir>  (list drafts)
```

- **`spec.py`** is the single definition of the form: sections, fields, units,
  choices, which fields are required and when a field is shown (`visible_if`).
  The browser renders the form from it and the server validates against it.
- **`rules.py`** computes values (1st window transmission, sample IDs and
  names), how much of a section the process steps need, and validates a form.
  `static/rules.js` contains the same rules so problems show while typing; the
  server always validates again before it builds anything.
- **`convert.py`** turns a complete form into archive files and reads saved
  logbooks back into a form.

The sputter logbook dashboard (`dashboards/sputter_logbook/`) has its own
`spec.py` and `rules.py` (and a `convert.py` with no sections of its own), and shares everything else with the PLD
logbook in `dashboards/common/`: the same page (`static/`) and FastAPI app
(`app.py`), the rules (`LogbookRules` in `rules.py`), the conversion of the
parts every logbook has (`LogbookConverter` in `convert.py`) and the field
groups every system has (`steps.py`). The page itself knows no system: what
differs (title, texts, draft folder, which steps grow films) comes from the
`client` part of the form definition. Also shared:

- `fields.py` builds field definitions;
- `values.py` evaluates conditions and reads form values;
- `archive.py` maps form values to archive quantities, converting from the unit
  of the form field to the unit of the schema quantity with pint;
- `sample_spec.py`, `samples.py` and `sample_files.py` are the *Samples*
  section: its fields, the sample IDs and names, and the Sample files.

### Laser and targets follow the process steps

Each step type declares whether it needs the laser: `required` (pre-ablation,
deposition), `optional` or `none` (heating, annealing, cool-down). A section with
`requirement: {'from_steps': 'laser'}`, the laser details and the targets, is
needed as much as the step that needs it most:

| Steps of the run | Laser details and targets |
| --- | --- |
| at least one step needs the laser | required |
| a step may use the laser | optional: saved if filled in |
| no step uses the laser | not needed: not checked and not saved |

A step type with an optional laser gets a *Laser used* switch in front of its
laser fields; once switched on, that step counts as needing the laser. No PLD
step uses this yet; it is there for step types to come.

### Completeness

A field is required when it is visible and marked `required`. Hidden fields are
never required, so choosing *Cartesian scan* makes the cartesian fields required
and the polar fields irrelevant. Lists have a minimum number of items and unique
values (targets, target numbers, sample IDs, existing samples). In-situ data
files are not required: a technique without files is saved as awaiting data.

The save button stays disabled while anything is missing, and `api/archive`
refuses to build archive files for an incomplete form, so incomplete logbooks
cannot be written through the dashboard.

### Drafts

Users must log every step of a run, also external users of the facility, but a
run is often filled in on several computers. Saving incomplete logbooks would
let half-logged runs end up in NOMAD as data. Instead, an unfinished run can be
saved as a **draft**: the form state as a plain JSON file,
`<draft dir>/<system>_<date>_<hhmm>[_<run name>].draft.json`, in the upload
(`pld_drafts` for the PLD logbook, `sps_drafts` for the sputter logbook).

- No NOMAD parser reads `.draft.json` files, so a draft is never an entry: it is
  not searchable, creates no Sample entries and does not count as logged.
- Any computer can continue it (the start page lists the drafts in the user's
  unpublished uploads). In-situ files picked for a draft are uploaded with it.
- Before a draft is overwritten, it is read again: if another computer saved it
  in the meantime, the user chooses which version to keep.
- The final save creates the entries and deletes the draft.

A draft only needs the system, date and start time, which name the file. The
form is also kept in the browser's local storage, as a safeguard on the same
computer.

### Saving

1. The page checks that the NOMAD session is still valid. The form, without
   the files not uploaded yet, is validated by the server, which also returns
   the file name of the logbook (`<system>_<date>_<hhmm>[_<run name>].archive.json`).
   A new logbook whose file already exists stops the save here, before
   anything is uploaded.
2. In-situ and log files are uploaded, one request per file (NOMAD only waits
   for processing of a request with a single file), to
   `<file dir>/<system>_<date>_<hhmm>[_<run name>]/<section>/<field>/`, e.g.
   `.../in_situ/rheed_roi_intensity_export_files/` (`<file dir>` is
   `pld_files` for the PLD logbook, `sps_files` for the sputter logbook). Each
   technique has its own folder, and a file never replaces another: a name
   already in the folder (or added twice) gets a number, `step1 (2).txt`.
   The server validates the form again, now with the uploaded file paths.
3. One Sample archive is written per new or external sample, named after its
   sample ID, and the logbook archive refers to it by file name. A Sample that
   this logbook created before is written again (overwritten), so corrections
   made in the dashboard reach it, but only through the file its sample ID
   gives; existing samples of other runs are never written.
4. The logbook is written. A new logbook never overwrites an existing file; an
   opened logbook is overwritten if it was made by the dashboard (its file is
   named `<system>_<date>_<hhmm>[_<run name>].archive.json`). Other logbooks,
   e.g. hand-written `.archive.yaml` files, are saved as a new logbook in the
   same upload instead.
5. The draft of the run, if any, is deleted.

Data files, Sample and logbook archives are written with
`wait_for_processing=true`, so the next write does not find the upload busy and
NOMAD's processing errors and warnings are shown in the log. Drafts are written
without waiting: NOMAD does not make entries of them.

A file chosen in the form is kept in the form's list as `pending:<id>/<name>`
until it is uploaded (`static/files.js`), so it stays with its measurement when
measurements are moved or removed. The server refuses a form that still holds
one. A save that ends after another logbook was put in the form leaves that
logbook as it is.

Run and step times are on the lab's clock: its time zone (`lab_time_zone`,
default Europe/Amsterdam) turns a date and hh:mm into an instant, with the
offset of that date (+01:00 in winter, +02:00 in summer). NOMAD stores the
instants in UTC; opening a logbook turns them back into the lab's clock, so a
logbook reads and saves the same wherever it is opened. Durations are real
elapsed times, also over a clock change. A run time the clock skipped (02:00 to
03:00 on the last Sunday of March) is refused. The sample IDs use the lab's
clock and are kept once their entries exist.

### Conditional fields

Conditions are small JSON objects, evaluated in the browser and on the server:

```python
{'key': 'heater_scan_type', 'equals': 'Polar scan'}  # same step
{'key': '/run/system', 'equals': 'LA-PLD'}  # anywhere in the form
{'key': 'origin', 'in': ['New sample', 'External sample']}
{'key': '/steps', 'has_type': ['deposition']}  # a step of a type exists
{'all': [...]} / {'any': [...]}  # combinations
```

Choices can also depend on another field (`options_by`), e.g. the substrate
carriers depend on the PVD system.
