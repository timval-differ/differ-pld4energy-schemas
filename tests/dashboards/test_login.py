"""
The logbook dashboards' endpoints that take a form need a logged-in user and
refuse a request body that is too large; the page and the form definition do
not need a login.
"""

import json
from http import HTTPStatus
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from differ_pld4e_schemas.dashboards.common import app as logbook_app
from differ_pld4e_schemas.dashboards.pld_logbook.convert import CONVERTER
from differ_pld4e_schemas.dashboards.pld_logbook.rules import RULES
from differ_pld4e_schemas.dashboards.pld_logbook.spec import form_spec

POSTS = {
    'api/validate': {'form': {}},
    'api/archive': {'form': {}},
    'api/draft-name': {'form': {}},
    'api/form-from-archive': {'data': {}},
}


def nobody():
    raise HTTPException(status_code=HTTPStatus.UNAUTHORIZED)


def test_the_form_endpoints_need_a_login():
    client = TestClient(
        logbook_app.create_app(form_spec(), RULES, CONVERTER, user_dependency=nobody)
    )
    for path, body in POSTS.items():
        assert client.post(path, json=body).status_code == HTTPStatus.UNAUTHORIZED, path
    assert client.get('').status_code == HTTPStatus.OK
    assert client.get('api/spec').status_code == HTTPStatus.OK


def test_nomad_checks_the_login(nomad_login):
    """By default NOMAD's own check: no token, no answer."""
    client = TestClient(logbook_app.create_app(form_spec(), RULES, CONVERTER))
    for path, body in POSTS.items():
        assert client.post(path, json=body).status_code == HTTPStatus.UNAUTHORIZED, path


def test_the_signature_token_of_the_page_is_accepted(nomad_login, monkeypatch):
    """The page sends a token from NOMAD's /auth/signature_token as Bearer."""
    from nomad.auth.tokens import generate_simple_token
    from nomad.config import config
    from nomad.datamodel import User
    from pydantic import SecretStr

    monkeypatch.setattr(
        config.services, 'api_secret', SecretStr('a test secret of 32 characters!!')
    )
    user = SimpleNamespace(user_id='alice', email='a@lab', username='alice')

    async def a_get(**query):
        return user if query.get('user_id') == 'alice' else None

    monkeypatch.setattr(User, 'a_get', a_get)
    client = TestClient(logbook_app.create_app(form_spec(), RULES, CONVERTER))
    token = generate_simple_token('alice', expires_in=10)
    response = client.post(
        'api/validate',
        json={'form': {}},
        headers={'Authorization': f'Bearer {token}'},
    )
    assert response.status_code == HTTPStatus.OK
    assert 'errors' in response.json()


@pytest.fixture
def small_limit_client(monkeypatch):
    monkeypatch.setattr(logbook_app, 'MAX_BODY_BYTES', 1000)
    return TestClient(logbook_app.create_app(form_spec(), RULES, CONVERTER))


def test_a_request_body_over_the_limit_is_refused(small_limit_client):
    big = json.dumps({'form': {'comment': 'x' * 2000}}).encode()
    response = small_limit_client.post(
        'api/validate', content=big, headers={'Content-Type': 'application/json'}
    )
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert 'larger than' in response.json()['detail']
    # Below the limit it is answered as usual.
    response = small_limit_client.post('api/validate', json={'form': {}})
    assert response.status_code == HTTPStatus.OK


def test_a_streamed_body_over_the_limit_is_refused(small_limit_client):
    """Without a Content-Length, refused once more than the limit has arrived."""

    def chunks():
        yield b'{"form": {"comment": "'
        for _ in range(10):
            yield b'x' * 200
        yield b'"}}'

    response = small_limit_client.post(
        'api/validate', content=chunks(), headers={'Content-Type': 'application/json'}
    )
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_a_body_over_the_limit_is_refused_before_the_login_is_checked(monkeypatch):
    monkeypatch.setattr(logbook_app, 'MAX_BODY_BYTES', 1000)
    client = TestClient(
        logbook_app.create_app(form_spec(), RULES, CONVERTER, user_dependency=nobody)
    )
    response = client.post('api/archive', json={'form': {'comment': 'x' * 2000}})
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_an_unknown_mode_is_refused():
    client = TestClient(logbook_app.create_app(form_spec(), RULES, CONVERTER))
    response = client.post('api/form-from-archive', json={'data': {}, 'mode': 'x'})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
