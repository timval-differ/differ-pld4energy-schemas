import pytest

from differ_pld4e_schemas.dashboards.common import app as logbook_app

LOGBOOK_USER = {'user_id': 'alice'}
# NOMAD's own login check, taken before the stand-in below replaces it.
NOMAD_CURRENT_USER = logbook_app.current_user


@pytest.fixture(scope='session', autouse=True)
def logged_in_to_the_logbook_dashboards():
    """
    The logbook dashboards with a user logged in, instead of NOMAD's login
    check, which needs nomad-lab[infrastructure]. Session-scoped, as some test
    modules build their dashboards once per module; so it stays in place for
    the rest of the run, also outside this folder. `nomad_login` puts NOMAD's
    check back for one test (the publication dashboard's tests pass their own
    user).
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(logbook_app, 'current_user', lambda: lambda: LOGBOOK_USER)
        yield


@pytest.fixture
def nomad_login(monkeypatch):
    """The logbook dashboards made in this test check the login with NOMAD."""
    pytest.importorskip(
        'mongoengine', reason="NOMAD's login check needs nomad-lab[infrastructure]"
    )
    monkeypatch.setattr(logbook_app, 'current_user', NOMAD_CURRENT_USER)
