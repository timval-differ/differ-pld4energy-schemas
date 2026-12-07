"""
Sputter logbook dashboard: a guided form for runs in the SPS sputter system,
built like the PLD logbook dashboard (see `dashboards.pld_logbook`).
"""

from ..common.entry_point import LogbookDashboardEntryPoint

sputter_logbook_dashboard_entry_point = LogbookDashboardEntryPoint(
    package=__name__,
    name='Sputter logbook',
    id_url_safe='differ_pld4e_schemas-sputter-logbook',
    description=(
        'Fill in the logbook of an SPS sputter run step by step, starting from its '
        'samples. Only the fields that apply are shown, and the logbook is saved '
        'only when it is complete; until then it can be kept as a draft.'
    ),
    launch_modes=['embedded', 'tab'],
)
