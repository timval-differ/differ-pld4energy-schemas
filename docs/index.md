# Welcome to the `DIFFER-PLD4E-schemas` documentation

A NOMAD plugin with the electronic lab notebook (ELN) schemas of the PLD4Energy
lab at DIFFER.

## Introduction

The plugin adds these entry types to NOMAD:

| Entry type | Use it for |
| --- | --- |
| **SA-PLD Logbook** | One run on the SA-PLD system: the samples it makes or processes, system details, laser calibration, targets, process steps and in-situ data. |
| **LA-PLD Logbook** | One run on the LA-PLD system. Same as SA-PLD, plus the larger carriers, the particle reduction plate and polar/cartesian heater scans. |
| **SPS Logbook** | One run on the SPS sputter system: the samples, substrate carrier and mask, targets (positions 1 to 3) and process steps (pre-sputtering, heating, sputtering, cool-down). |
| **PLD Target** | One physical PLD target (the PLD target database). |
| **Sputter Target** | One physical sputter target, with its diameter (the sputter target database). |
| **Substrate type** | One kind of substrate, e.g. SrTiO3 10x10 mm (the substrate database, shared by all systems). |
| **Sample** | One sample: a substrate with the films grown on it, with its sample ID. Usually created for you by a logbook; not specific to one system. |
| **PLD In-situ Techniques** | In-situ measurements (RHEED, MIC, SE, LA-EDS; OES and SHG are placeholders until they are installed) that are not part of a new deposition run, e.g. post-processing of an older sample. |
| **TSST log** | One logfile of the TSST software of the PLD and SPS systems, made by NOMAD when the logfile is uploaded. Logbooks read the part of their run from it. |

It also adds two **logbook dashboards**, the *PLD logbook* (SA-PLD and LA-PLD)
and the *Sputter logbook* (SPS): guided forms that start from the samples, show
only the fields that apply, and only save complete logbooks (unfinished runs can
be kept as drafts). See [Use the logbook dashboards](how_to/use_the_dashboard.md).

<div markdown="block" class="home-grid">
<div markdown="block">

### Tutorial

Record your first PLD run from start to finish.

- [Tutorial: your first SA-PLD run](tutorial/tutorial.md)

</div>
<div markdown="block">

### How-to guides

Step-by-step instructions for specific tasks:

- [Use the PLD logbooks](how_to/use_this_plugin.md)
- [Use the logbook dashboards](how_to/use_the_dashboard.md)
- [Reproduce a run with a recipe](how_to/reuse_a_recipe.md)
- [Export an upload for publication](how_to/export_for_publication.md)
- [Install this plugin](how_to/install_this_plugin.md)
- [Contribute to this plugin](how_to/contribute_to_this_plugin.md)
- [Contribute to the documentation](how_to/contribute_to_the_documentation.md)

</div>

<div markdown="block">

### Explanation

How the schemas are put together and why: entries and references, generated
(read-only) fields, units and calculations. For developers: the map of the
code, what is checked where, the tests, and where to make a change.

- [Explanation](explanation/explanation.md)
- [Plugin structure (for developers)](explanation/plugin_structure.md)

</div>
<div markdown="block">

### Reference

Every section and field, with its unit and whether you can edit it.

- [Reference](reference/references.md)

</div>
</div>
