"""The NOMAD entry point of a logbook dashboard."""

from __future__ import annotations

from importlib import import_module
from types import ModuleType
from typing import TYPE_CHECKING

from nomad.config.models.plugins import DashboardEntryPoint
from pydantic import Field

if TYPE_CHECKING:
    from fastapi import FastAPI


class LogbookDashboardEntryPoint(DashboardEntryPoint):
    """
    A logbook dashboard made from the modules of its `package`: `spec`
    (`form_spec`), `rules` (`RULES`) and `convert` (`CONVERTER`). They are
    imported only when NOMAD loads the dashboard.
    """

    package: str = Field(
        description='The dashboard package, e.g. '
        "'differ_pld4e_schemas.dashboards.pld_logbook'."
    )

    def load(self) -> FastAPI:
        from .app import create_app

        def module(name: str) -> ModuleType:
            return import_module(f'{self.package}.{name}')

        return create_app(
            module('spec').form_spec(),
            module('rules').RULES,
            module('convert').CONVERTER,
        )
