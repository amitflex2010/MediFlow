"""Opening the same visit twice at the same moment, as two tabs or a doubled page load do."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from threading import Barrier, BrokenBarrierError

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.modules.consultations import service as consultations
from app.modules.prescriptions import service as prescriptions
from tests.test_appointments import API
from tests.test_consultations import finalize, in_room, ready, url

AT_ONCE = 6


@pytest.fixture
def all_look_first(monkeypatch):
    """Makes the requests that found no row wait for each other, so that they all go on to create one.

    Where the app lets only one request look at a time, the wait simply times out.
    """

    def install(module, name):
        find = getattr(module, name)
        everyone = Barrier(AT_ONCE)

        def find_and_wait(*args):
            found = find(*args)
            if found is None:
                with suppress(BrokenBarrierError):
                    everyone.wait(timeout=8)
            return found

        monkeypatch.setattr(module, name, find_and_wait)

    return install


def together(path, headers):
    gate = Barrier(AT_ONCE)

    def open_it(_):
        own = TestClient(app, raise_server_exceptions=False)
        gate.wait()
        return own.post(path, headers=headers)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(open_it, range(AT_ONCE)))


def test_opening_a_consultation_at_the_same_moment_gives_one_consultation(
    client, two_tenants, db, all_look_first
):
    w, a = in_room(client, two_tenants, db)
    all_look_first(consultations, "_consultation")
    results = together(url(a), w["dhead"])
    assert [r.status_code for r in results] == [200] * AT_ONCE, [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    assert db.scalar(text("select count(*) from consultations")) == 1


def test_opening_a_prescription_at_the_same_moment_gives_one_draft(client, two_tenants, db, all_look_first):
    w, a = in_room(client, two_tenants, db)
    finalize(client, w, a, ready(client, w, a)["version"], complete_appointment=False)
    all_look_first(prescriptions, "_current")
    results = together(f"{API}/appointments/{a['id']}/prescription", w["dhead"])
    assert [r.status_code for r in results] == [200] * AT_ONCE, [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    assert db.scalar(text("select count(*) from prescriptions")) == 1
