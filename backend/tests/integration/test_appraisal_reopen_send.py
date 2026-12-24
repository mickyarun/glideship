# Copyright 2025-2026 Arun Rajkumar
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Reopening a sent check-in: managers and HR may, the person may not."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.models.appraisal_check_in import AppraisalCheckIn
from app.models.appraisal_cycle import AppraisalCycle
from app.services.file_storage import FileStorage
from tests.integration.appraisal_month import Month, october, send_check_in
from tests.integration.appraisal_review_support import BASE, end_period_early
from tests.integration.hr_support import configure_hr_storage
from tests.integration.leave_support import Factory, as_user

pytestmark = pytest.mark.integration
CHECK_INS = "/api/v1/check-ins"


@pytest.fixture
def hr_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FileStorage:
    """The shared test HR key (see ``hr_support``)."""
    return configure_hr_storage(monkeypatch, tmp_path)


async def _set_self_due(factory: Factory, m: Month, days_from_today: int) -> None:
    """Pin the self-review date, so these tests don't depend on the real calendar."""
    async with factory() as db:
        due = datetime.now(UTC).date() + timedelta(days=days_from_today)
        # The three review dates must stay in order, so they move together.
        await db.execute(
            update(AppraisalCycle)
            .where(AppraisalCycle.org_id == m.org)
            .values(self_due=due, manager_due=due, ack_due=due)
        )
        await db.commit()


@pytest.mark.parametrize("who", ["mgr", "hr"])
async def test_a_manager_or_hr_reopens_a_sent_check_in_that_had_closed(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage, who: str
) -> None:
    m = await october(client, pg_session_factory)
    await _set_self_due(pg_session_factory, m, 30)
    emp, other = as_user(m.people["emp"], m.org), as_user(m.people[who], m.org)
    url = f"{CHECK_INS}/{await send_check_in(client, m, 'emp')}"
    async with pg_session_factory() as db:
        await db.execute(
            update(AppraisalCheckIn)
            .where(AppraisalCheckIn.id == uuid.UUID(url.rsplit("/", 1)[1]))
            .values(closed_at=datetime.now(UTC), status="missed")
        )
        await db.commit()
    assert (await client.get(url, headers=other)).json()["can_reopen"]

    reopened = await client.post(f"{url}/reopen", headers=other)

    assert reopened.status_code == 200, reopened.text
    # Unsent again, so what was written is the person's alone once more.
    assert reopened.json()["content_hidden"] and not reopened.json()["can_reopen"]
    own = (await client.get(url, headers=emp)).json()
    assert own["can_send"] and own["can_edit"] and own["sent_at"] is None
    assert own["status"] == "open" and not own["closed"]
    # It was long past due, so it gets a fresh date and isn't late at once.
    assert own["due_on"] > "2026-11-06" and not own["late"]
    assert (await client.post(f"{url}/reopen", headers=other)).status_code == 409
    assert (await client.post(f"{url}/send", headers=emp)).status_code == 200


async def test_the_person_and_strangers_cannot_reopen(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory)
    await _set_self_due(pg_session_factory, m, 30)
    emp = as_user(m.people["emp"], m.org)
    url = f"{CHECK_INS}/{await send_check_in(client, m, 'emp')}"
    assert not (await client.get(url, headers=emp)).json()["can_reopen"]
    assert (await client.post(f"{url}/reopen", headers=emp)).status_code == 409
    for who in ("stranger", "quiet"):
        refused = await client.post(f"{url}/reopen", headers=as_user(m.people[who], m.org))
        assert refused.status_code == 404, who


async def test_nobody_reopens_once_the_self_review_is_due(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory)
    url = f"{CHECK_INS}/{await send_check_in(client, m, 'emp')}"
    # A review date can't come before its period ends.
    await end_period_early(pg_session_factory, m.org)
    await _set_self_due(pg_session_factory, m, 0)
    mgr = as_user(m.people["mgr"], m.org)
    assert not (await client.get(url, headers=mgr)).json()["can_reopen"]
    assert (await client.post(f"{url}/reopen", headers=mgr)).status_code == 409


async def test_nobody_reopens_once_the_review_has_started(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory)
    url = f"{CHECK_INS}/{await send_check_in(client, m, 'emp')}"
    hr = as_user(m.people["hr"], m.org)
    cycle = (await client.get(f"{BASE}/cycles", headers=hr)).json()[0]
    await end_period_early(pg_session_factory, m.org)
    started = await client.post(f"{BASE}/cycles/{cycle['id']}/start-review", headers=hr)
    assert started.status_code == 202, started.text
    await _set_self_due(pg_session_factory, m, 30)
    mgr = as_user(m.people["mgr"], m.org)
    assert not (await client.get(url, headers=mgr)).json()["can_reopen"]
    assert (await client.post(f"{url}/reopen", headers=mgr)).status_code == 409
