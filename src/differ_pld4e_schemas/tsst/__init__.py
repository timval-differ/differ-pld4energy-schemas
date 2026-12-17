"""
TSST logs: the logfiles of the PLD and SPS systems' software. Read from the
system logfiles of a PLD or SPS logbook, cropped to the run
(`sections.TSSTLogs`), and as
entries of their own when uploaded alone (`parser`).

One module each for the file format (`format`), reading it (`reader`), the
channels (`channels`), the log and the logbook part (`sections`) and the parser
(`parser`). Import from those modules: this package only re-exports the format,
so that the parser's entry point, read when NOMAD loads its configuration, does
not import NOMAD's datamodel or pandas. Archives name the sections by the schema
package (`schema_packages.schema_package`), which imports them.
"""

from .format import TSST, TSST_FILES, TSST_HEADER_RE, TSST_TIME_FORMAT, column_key

__all__ = ['TSST', 'TSST_FILES', 'TSST_HEADER_RE', 'TSST_TIME_FORMAT', 'column_key']
