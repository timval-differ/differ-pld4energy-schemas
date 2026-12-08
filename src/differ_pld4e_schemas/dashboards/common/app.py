"""
FastAPI app of a logbook dashboard.

The browser page (`static/`) talks to the NOMAD API directly for everything
that needs the user's session (uploads, searching targets, writing files). This
app only serves the page and the form logic that must be the same everywhere:
the form definition, validation and the conversion to archive files. Every
logbook dashboard serves the same page; what differs comes with its form
definition (`client` holds the page's texts and settings).

The endpoints that take a form need a logged-in user, checked as in the
publication dashboard: NOMAD's session cookie only reaches NOMAD's API, so the
page sends a short-lived signature token from the API with each request. Their
request bodies are limited in size (`MAX_BODY_BYTES`).
"""

from __future__ import annotations

import hashlib
import html
import logging
import re
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .archive import SpecError
from .logbook_files import NotALogbook, UnsafeLogbookFile
from .rules import step_time_warnings

STATIC = Path(__file__).parent / 'static'

logger = logging.getLogger(__name__)

# A form with the archive files a save overwrites is some hundred kB; the limit
# leaves ample room and only stops requests no page sends.
MAX_BODY_BYTES = 10 * 1024 * 1024
TOO_LARGE = f'The request is larger than {MAX_BODY_BYTES // (1024 * 1024)} MB.'


def current_user() -> Callable:
    """The logged-in user: NOMAD's own check of the token."""
    from nomad.app.v1.routers.auth import get_current_user
    from nomad.auth.scopes import Scope as AuthScope

    return get_current_user([AuthScope.UPLOADS_READ], allow_anonymous=False)


class LimitBodySize:
    """
    Answers a request whose body is larger than `max_bytes` with a 413: at
    once when its Content-Length says so, else once that much has arrived (an
    HTTPException while FastAPI reads the body, which it answers as such).
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        length = dict(scope['headers']).get(b'content-length', b'')
        if length.isdigit() and int(length) > self.max_bytes:
            response = JSONResponse({'detail': TOO_LARGE}, status_code=413)
            await response(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message['type'] == 'http.request':
                received += len(message.get('body', b''))
                if received > self.max_bytes:
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)


# What reading a form of the wrong shape raises, e.g. a list where an object is
# expected. The form comes from the browser or from a draft in an upload.
MALFORMED = (
    TypeError,
    AttributeError,
    KeyError,
    IndexError,
    ValueError,
    ArithmeticError,
)


@contextmanager
def malformed_request(endpoint: str):
    """Answer a form or archive of the wrong shape with a 400, not a 500."""
    try:
        yield
    except SpecError:
        # A bug in the plugin: answered with a 500, and logged in full.
        logger.exception('%s: the form definition does not fit the schema', endpoint)
        raise
    except MALFORMED as error:
        # With the traceback: a bug that raises one of these looks the same.
        # The answer names only the kind of error; the details are in the log.
        logger.warning('%s: malformed request: %r', endpoint, error, exc_info=True)
        raise HTTPException(
            status_code=400,
            detail=(
                f'Malformed form ({type(error).__name__}). If it came from this '
                'page, ask a maintainer to check the NOMAD log.'
            ),
        ) from error


def asset_version(name: str) -> str:
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:12]


def static_version() -> str:
    """
    A version of all static files together. The page and the server compare it
    to tell when NOMAD has to be restarted after an update, so a change to any
    script (not only app.js) counts.
    """
    digest = hashlib.sha256()
    for path in sorted(STATIC.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + b'\0' + path.read_bytes() + b'\0')
    return digest.hexdigest()[:12]


def index_page(title: str) -> str:
    """
    The page, linking every static file it names (`static/<name>"`) with a
    version taken from its content. Browsers cache static files, so without it
    an updated dashboard could run an old app.js against a new form definition.
    """
    page = (STATIC / 'index.html').read_text(encoding='utf-8')
    page = re.sub(
        r'static/([\w.-]+)"',
        lambda match: f'static/{match[1]}?v={asset_version(match[1])}"',
        page,
    )
    page = page.replace('{{title}}', html.escape(title))
    return page.replace('{{script_version}}', static_version())


class RevalidatedStaticFiles(StaticFiles):
    """
    Static files the browser asks about again on every use (answered with 304
    while unchanged). Scripts loaded by other scripts get no `?v=`, so they must
    not be cached by guesswork either.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers['Cache-Control'] = 'no-cache'
        return response


class ExistingFiles(BaseModel):
    """
    The files a save overwrites, as they are in the upload: their archive
    `data`, the samples by file name (convert.form_to_files).
    """

    logbook: dict | None = None
    samples: dict[str, dict] = Field(default_factory=dict)


class FormRequest(BaseModel):
    form: dict
    logbook_file: str | None = Field(None, max_length=255)
    existing: ExistingFiles | None = None
    # The target and substrate database the user chose on the page, instead of
    # the lab's (prototype: every user may use one of their own uploads). It
    # only decides which targets and substrates count as from the database;
    # NOMAD's permissions still decide what the user can read and write.
    # As validUploadId in static/util.js (ASCII only).
    database_upload_id: str | None = Field(
        None, max_length=64, pattern=r'^[A-Za-z0-9_-]+$'
    )


def with_database(spec: dict, request: FormRequest) -> dict:
    """The spec with the database the page chose, if it chose one."""
    if not request.database_upload_id:
        return spec
    return {**spec, 'database_upload_id': request.database_upload_id}


class ArchiveRequest(BaseModel):
    data: dict
    mode: Literal['edit', 'recipe'] = 'edit'


def archive_files(request: FormRequest, spec: dict, rules, converter) -> dict:
    """
    The answer of `api/archive`: the errors of the form, or the archive files
    to write (`converter.form_to_files`).
    """
    errors = rules.validate(request.form, spec)
    if errors:
        return {'errors': errors, 'files': []}
    try:
        result = converter.form_to_files(
            request.form,
            spec,
            request.logbook_file,
            request.existing.model_dump() if request.existing else None,
        )
    except UnsafeLogbookFile as error:
        return {
            'errors': [{'path': 'logbook_file', 'message': str(error)}],
            'files': [],
        }
    return {'errors': [], **result}


def create_app(
    form_spec: dict,
    rules,
    converter,
    user_dependency: Callable | None = None,
) -> FastAPI:
    """
    `rules` is the dashboard's `LogbookRules`, `converter` its
    `LogbookConverter`. `user_dependency` replaces NOMAD's login check (tests).
    """
    title = form_spec['client']['title']
    app = FastAPI(title=f'{title} dashboard')
    app.add_middleware(LimitBodySize, max_bytes=MAX_BODY_BYTES)
    logged_in = [Depends(user_dependency or current_user())]
    # The static files are read from disk on every request, but the Python code
    # only on start. The page compares this version with its own to tell when
    # NOMAD has to be restarted after an update.
    spec = {**form_spec, 'script_version': static_version()}

    @app.get('/', include_in_schema=False)
    async def index():
        # Never cached, so a new version always loads its matching assets.
        return HTMLResponse(index_page(title), headers={'Cache-Control': 'no-cache'})

    app.mount('/static', RevalidatedStaticFiles(directory=STATIC), name='static')

    @app.get('/api/spec')
    async def get_spec():
        return spec

    @app.post('/api/validate', dependencies=logged_in)
    async def post_validate(request: FormRequest):
        with malformed_request('validate'):
            return {
                'errors': rules.validate(request.form, with_database(spec, request)),
                'warnings': step_time_warnings(request.form),
            }

    @app.post('/api/archive', dependencies=logged_in)
    async def post_archive(request: FormRequest):
        with malformed_request('archive'):
            return archive_files(
                request, with_database(spec, request), rules, converter
            )

    @app.post('/api/draft-name', dependencies=logged_in)
    async def post_draft_name(request: FormRequest):
        """
        Where a draft of the form is kept in the upload. Drafts are plain files,
        not entries: only a complete logbook becomes an entry.
        """
        with malformed_request('draft-name'):
            errors = rules.validate_draft(request.form, spec)
            if errors:
                return {'errors': errors, 'path': None}
            return {'errors': [], 'path': converter.draft_path(request.form)}

    @app.post('/api/form-from-archive', dependencies=logged_in)
    async def post_form_from_archive(request: ArchiveRequest):
        with malformed_request('form-from-archive'):
            try:
                if request.mode == 'recipe':
                    return converter.recipe_to_form(request.data, spec)
                return converter.archive_to_form(request.data, spec)
            except NotALogbook as error:
                raise HTTPException(status_code=400, detail=str(error)) from error

    return app
