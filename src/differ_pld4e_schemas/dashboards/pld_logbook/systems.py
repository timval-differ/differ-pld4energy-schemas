"""The two PLD systems: their logbooks, and conditions on the chosen one."""

from __future__ import annotations

# Importing the schema package fixes the package name that qualified section
# names (the m_def written into archive files) are built from.
import differ_pld4e_schemas.schema_packages.schema_package  # noqa: F401
from differ_pld4e_schemas.pld_deposition import (
    LA_PLD,
    SA_PLD,
    LAPLDLogbook,
    SAPLDLogbook,
)

SYSTEMS = (SA_PLD, LA_PLD)
LOGBOOK_SECTIONS = {SA_PLD: SAPLDLogbook, LA_PLD: LAPLDLogbook}

SA = {'key': '/run/system', 'equals': SA_PLD}
LA = {'key': '/run/system', 'equals': LA_PLD}
