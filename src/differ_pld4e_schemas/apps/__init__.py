"""Search apps of the PLD lab: runs, samples, targets and substrate types."""

from nomad.config.models.plugins import AppEntryPoint

from differ_pld4e_schemas.apps.inventory import substrates, targets
from differ_pld4e_schemas.apps.pld_runs import pld_runs
from differ_pld4e_schemas.apps.samples import samples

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
pld_substrates_app = AppEntryPoint(
    name='Substrate types',
    description='Search the substrate types of the PLD lab.',
    app=substrates,
)
