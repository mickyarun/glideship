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
"""Reopening check-ins the old rule closed before they were sent."""

import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.models.appraisal_check_in import AppraisalCheckIn
from app.models.appraisal_enums import CheckInStatus
from app.models.appraisal_manager_feedback import AppraisalManagerFeedback
from app.models.employee_profile import EmployeeProfile
from app.services.appraisals.check_in_reopen import reopen_org
from app.services.file_storage import FileStorage
from tests.integration.appraisal_month import october, send_check_in
from tests.integration.hr_support import configure_hr_storage
from tests.integration.leave_support import Factory

pytestmark = pytest.mark.integration
DEC_16 = date(2026, 12, 16)
CLOSED = datetime(2026, 12, 3, 6, tzinfo=UTC)


@pytest.fixture
def hr_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FileStorage:
    """The shared test HR key (see ``hr_support``)."""
    return configure_hr_storage(monkeypatch, tmp_path)


async def _close_all_october(factory: Factory, org: uuid.UUID) -> None:
    """Close October as the old rule did: unsent and empty ones as missed."""
    async with factory() as db:
        await db.execute(
            update(AppraisalCheckIn)
            .where(AppraisalCheckIn.org_id == org, AppraisalCheckIn.sent_at.is_(None))
            .values(closed_at=CLOSED, status=CheckInStatus.MISSED)
        )
        await db.execute(
            update(AppraisalCheckIn)
            .where(AppraisalCheckIn.org_id == org, AppraisalCheckIn.sent_at.is_not(None))
            .values(closed_at=CLOSED)
        )
        await db.execute(
            update(AppraisalManagerFeedback)
            .where(AppraisalManagerFeedback.org_id == org)
            .values(due_on=date(2026, 12, 10))
        )
        await db.commit()


async def _profile(factory: Factory, org: uuid.UUID, user: uuid.UUID) -> uuid.UUID:
    async with factory() as db:
        profile = await db.scalar(
            select(EmployeeProfile.id).where(
                EmployeeProfile.org_id == org, EmployeeProfile.user_id == user
            )
        )
        assert profile is not None
        return profile


async def _state(
    factory: Factory, org: uuid.UUID, profile: uuid.UUID
) -> tuple[AppraisalCheckIn, AppraisalManagerFeedback | None]:
    async with factory() as db:
        check_in = await db.scalar(
            select(AppraisalCheckIn).where(
                AppraisalCheckIn.org_id == org, AppraisalCheckIn.profile_id == profile
            )
        )
        note = await db.scalar(
            select(AppraisalManagerFeedback).where(
                AppraisalManagerFeedback.org_id == org,
                AppraisalManagerFeedback.profile_id == profile,
            )
        )
        assert check_in is not None
        return check_in, note


async def test_reopens_only_unsent_check_ins_and_a_dry_run_writes_nothing(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory)
    await send_check_in(client, m, "emp")
    await _close_all_october(pg_session_factory, m.org)
    quiet_profile = await _profile(pg_session_factory, m.org, m.people["quiet"])
    emp_profile = await _profile(pg_session_factory, m.org, m.people["emp"])

    async with pg_session_factory() as db:
        dry = await reopen_org(db, m.org, apply=False, today=DEC_16)
    assert [r.profile_id for r in dry] == [quiet_profile]
    assert dry[0].was_missed
    quiet, _ = await _state(pg_session_factory, m.org, quiet_profile)
    assert quiet.closed_at is not None, "a dry run writes nothing"

    async with pg_session_factory() as db:
        await reopen_org(db, m.org, apply=True, today=DEC_16)
    quiet, quiet_note = await _state(pg_session_factory, m.org, quiet_profile)
    assert quiet.closed_at is None and quiet.status is CheckInStatus.OPEN
    assert quiet_note is None or quiet_note.due_on is None
    sent, _ = await _state(pg_session_factory, m.org, emp_profile)
    assert sent.closed_at is not None, "a sent check-in stays closed"

    async with pg_session_factory() as db:
        assert await reopen_org(db, m.org, apply=True, today=DEC_16) == []


async def test_nothing_reopens_once_the_self_review_is_due(
    client: AsyncClient, pg_session_factory: Factory, hr_key: FileStorage
) -> None:
    m = await october(client, pg_session_factory)
    await _close_all_october(pg_session_factory, m.org)
    async with pg_session_factory() as db:
        assert await reopen_org(db, m.org, apply=False, today=date(2027, 1, 7)) == []
