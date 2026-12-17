"""
Search apps of the PLD lab: PLD and SPS runs, samples, PLD and sputter
targets and substrate types.
"""

from nomad.config.models.plugins import AppEntryPoint

from differ_pld4e_schemas.apps.inventory import sputter_targets, substrates, targets
from differ_pld4e_schemas.apps.pld_runs import pld_runs
from differ_pld4e_schemas.apps.samples import samples
from differ_pld4e_schemas.apps.sps_runs import sps_runs

pld_runs_app = AppEntryPoint(
    name='PLD runs',
    description='Search the SA-PLD and LA-PLD logbooks.',
    app=pld_runs,
)
pld_samples_app = AppEntryPoint(
    name='PLD samples',
    description='Search the samples of the PLD lab.',
    app=samples,
)
pld_targets_app = AppEntryPoint(
    name='PLD targets',
    description='Search the PLD targets.',
    app=targets,
)
sputter_targets_app = AppEntryPoint(
    name='Sputter targets',
    description='Search the sputter targets.',
    app=sputter_targets,
)
pld_substrates_app = AppEntryPoint(
    name='Substrate types',
    description='Search the substrate types of the PLD lab.',
    app=substrates,
)
sps_runs_app = AppEntryPoint(
    name='SPS runs',
    description='Search the SPS sputter logbooks.',
    app=sps_runs,
)
