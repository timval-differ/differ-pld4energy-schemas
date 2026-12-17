"""The plugin's parsers: TSST logs uploaded on their own."""

from nomad.config.models.plugins import ParserEntryPoint

from differ_pld4e_schemas.tsst.format import TSST, TSST_HEADER_RE


class TSSTParserEntryPoint(ParserEntryPoint):
    def load(self):
        # The schema package first: it names the plugin's sections after
        # itself, so that archives refer to them as
        # 'differ_pld4e_schemas.schema_packages.schema_package.<Section>'
        # however NOMAD loads them (here before any schema).
        from differ_pld4e_schemas.schema_packages import schema_package  # noqa: F401
        from differ_pld4e_schemas.tsst.parser import TSSTParser

        return TSSTParser(**self.model_dump())


tsst_parser_entry_point = TSSTParserEntryPoint(
    name='TSSTParser',
    description=f'Logfiles of the {TSST} software of the PLD and SPS systems.',
    # The logs have no extension: they are recognised by their header.
    mainfile_contents_re=TSST_HEADER_RE,
    mainfile_mime_re=r'text/.*',
)
