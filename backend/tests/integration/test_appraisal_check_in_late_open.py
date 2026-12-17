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

"""A cycle opened late: October keeps its own window after November opens."""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.appraisal_check_in import AppraisalCheckIn
from app.services.file_storage import FileStorage
from tests.integration.appraisal_month import october, run_tick, send_check_in
from tests.integration.hr_support import configure_hr_storage
from tests.integration.leave_support import Factory

pytestmark = pytest.mark.integration

NOV_24 = datetime(2026, 11, 24, 6, tzinfo=UTC)  # the cycle is opened late


@pytest.fixture
def hr_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FileStorage:
    """The shared test HR key (see ``hr_support``)."""
    return configure_hr_storage(monkeypatch, tmp_path)


async def _by_month(factory: Factory, org: uuid.UUID) -> dict[date, list[AppraisalCheckIn]]:
    async with factory() as db:
        rows = await db.scalars(select(AppraisalCheckIn).where(AppraisalCheckIn.org_id == org))
        months: dict[date, list[AppraisalCheckIn]] = {}
        for row in rows:
            months.setdefault(row.period_start, []).append(row)
        return months


async def test_a_sent_october_stays_open_until_its_due_date_after_november_opens(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory, first_tick=NOV_24)
    for who in ("emp", "quiet"):
        await send_check_in(client, m, who)
    opened = (await _by_month(pg_session_factory, m.org))[date(2026, 10, 1)]
    due = opened[0].due_on
    # A fresh window from the late opening reaches into December.
    assert due is not None and due >= date(2026, 12, 1)

    await run_tick(pg_session_factory, m.org, datetime.combine(due, NOV_24.timetz()))
    months = await _by_month(pg_session_factory, m.org)
    assert months.get(date(2026, 11, 1)), "November opened"
    assert all(r.closed_at is None for r in months[date(2026, 10, 1)])

    next_day = datetime.combine(due + timedelta(days=1), NOV_24.timetz())
    await run_tick(pg_session_factory, m.org, next_day)
    months = await _by_month(pg_session_factory, m.org)
    assert all(r.closed_at is not None for r in months[date(2026, 10, 1)])
    assert all(r.closed_at is None for r in months[date(2026, 11, 1)])
