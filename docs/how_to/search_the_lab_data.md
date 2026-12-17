# Search the lab's data

The plugin adds six search pages to NOMAD. They are in the **Explore** menu,
in the **PLD lab** group:

| App | Finds | Filter on |
| --- | --- | --- |
| **PLD runs** | SA-PLD and LA-PLD logbooks | system, operator, date, carrier; target, substrate and film materials, elements; substrate temperature, pressure, laser fluence and frequency, pulses and gases of the deposition steps; in-situ techniques |
| **SPS runs** | SPS sputter logbooks | operator, date, carrier, mask; target, substrate and film materials, elements; plasma type and power, pressure, gases, sputter time and film thickness of the sputtering steps; in-situ techniques |
| **PLD samples** | Sample entries | sample ID, system, origin, date; substrate, film materials and thicknesses, elements |
| **PLD targets** | PLD target entries | in stock, material, formula, elements, manufacturer, purity, shape, purchase date, diameter |
| **Sputter targets** | Sputter target entries | in stock, material, formula, elements, manufacturer, purity, purchase date, diameter (inch) |
| **Substrate types** | Substrate type entries | in stock, material, formula, elements, supplier, size |

Each page shows only entries of its own type. The filters are in the menu on
the left; the charts above the results are filters too: click a bar or a term
to filter on it.

## Filtering on the deposition parameters

A run can have several deposition steps, e.g. a buffer layer and a film. When
a logbook is saved, the main parameters of each deposition step (PLD) or
sputtering step (SPS) are copied into its **deposition summary**, and the PLD
runs and SPS runs apps filter on that copy.

- A run matches a range (e.g. 650 to 750 °C) when **any** of its deposition
  steps is in that range. Two ranges together (temperature *and* fluence) may
  be met by two different steps of the same run.
- The summary is read-only: change the step, not the summary.

!!! note "Logbooks saved before version 0.9.0"
    Older logbooks have no deposition summary, so they are left out by the
    deposition filters until they are processed again. Reprocess their uploads
    once after installing 0.9.0, or save the logbook again. An administrator
    can reprocess uploads with `nomad admin uploads process <upload_id>`.
    SPS logbooks have a deposition summary from version 0.12.0: reprocess
    them in the same way.

## Why the carrier has two filters

The SA-PLD and the LA-PLD have different substrate carriers, so the carrier is
a separate filter per system. The same goes for the targets and the substrate
types: they are separate entry types in NOMAD, which is why they have separate
apps.
