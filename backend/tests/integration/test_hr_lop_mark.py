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

"""HR marks leave as LOP: every day unpaid, whatever the balance, until unmarked."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.leave_type import LeaveType
from app.models.notification import Notification
from app.models.policy_holiday import PolicyHoliday
from app.repositories.policy_holiday import PolicyHolidayRepository
from app.services.leave import hr_lop
from app.services.leave.errors import LeaveForbiddenError
from app.services.leave.holidays import recount_requests
from app.services.leave.lifecycle import decide, submit
from app.services.leave.policies import ensure_default_policy, resolve_member_policy
from app.services.leave.reschedule import reschedule
from app.services.leave.summary import build_summary
from tests.integration.leave_support import (
    NOBODY,
    Factory,
    as_user,
    future_monday,
    leave_body,
    report_to,
    team,
)

pytestmark = pytest.mark.integration
D = Decimal


async def _titles(factory: Factory, user: uuid.UUID) -> list[str]:
    async with factory() as db:
        return list(
            await db.scalars(select(Notification.title).where(Notification.user_id == user))
        )


async def test_hr_marks_paid_leave_as_lop_and_takes_it_back(
    client: AsyncClient, pg_session_factory: Factory
) -> None:
    org, p, casual = await team(pg_session_factory)
    mon = future_monday()
    async with pg_session_factory() as db:
        request, _ = await submit(db, org, p["emp"], leave_body(casual, mon, mon + timedelta(1)))
        await decide(
            db, org_id=org, actor=p["mgr"], perms=NOBODY, request_id=request.id,
            approve=True, note=None,
        )  # fmt: skip
        await db.commit()
        assert request.lop_days == D(0)
    url = f"/api/v1/leave/requests/{request.id}"
    note = {"note": "Didn't tell anyone"}
    # Managers ask HR; they can't do it themselves.
    by_mgr = await client.post(f"{url}/mark-lop", json=note, headers=as_user(p["mgr"], org))
    assert by_mgr.status_code == 403
    no_note = await client.post(f"{url}/mark-lop", json={}, headers=as_user(p["hr"], org))
    assert no_note.status_code == 422
    marked = await client.post(f"{url}/mark-lop", json=note, headers=as_user(p["hr"], org))
    assert marked.status_code == 200, marked.text
    body = marked.json()
    assert body["marked_lop"] is True and D(body["lop_days"]) == D(2)
    assert body["marked_lop_note"] == "Didn't tell anyone"
    async with pg_session_factory() as db:
        # Unpaid leave uses none of the balance.
        summary = await build_summary(db, org, p["emp"], mon.year)
        assert summary.balances[0].available == D(5) and summary.lop_days == D(2)
    again = await client.post(f"{url}/mark-lop", json=note, headers=as_user(p["hr"], org))
    assert again.status_code == 409
    undone = await client.post(f"{url}/unmark-lop", headers=as_user(p["hr"], org))
    assert undone.status_code == 200, undone.text
    assert undone.json()["marked_lop"] is False and D(undone.json()["lop_days"]) == D(0)
    titles = await _titles(pg_session_factory, p["emp"])
    assert "Leave marked as LOP" in titles and "LOP mark removed" in titles


async def test_marking_frees_balance_for_later_unpaid_leave(pg_session_factory: Factory) -> None:
    org, p, casual = await team(pg_session_factory)
    mon = future_monday()
    actor = hr_lop.LopActor(org_id=org, user_id=p["hr"], is_owner=False)
    async with pg_session_factory() as db:
        # Mon-Thu (4 paid) then next Mon-Wed (1 paid, 2 unpaid) on a balance of 5.
        first, _ = await submit(db, org, p["emp"], leave_body(casual, mon, mon + timedelta(3)))
        later = mon + timedelta(7)
        second, _ = await submit(
            db, org, p["emp"], leave_body(casual, later, later + timedelta(2))
        )
        await db.commit()
        assert (first.lop_days, second.lop_days) == (D(0), D(2))
        await hr_lop.mark(db, actor, first.id, "No-show")
        await db.commit()
        await db.refresh(second)
        assert (first.lop_days, second.lop_days) == (D(4), D(0))
        # Approving keeps the mark, even though the balance could pay for it.
        approved = await decide(
            db, org_id=org, actor=p["mgr"], perms=NOBODY, request_id=first.id,
            approve=True, note=None,
        )  # fmt: skip
        await db.commit()
        assert approved.lop_days == D(4)


async def test_a_holiday_keeps_marked_leave_all_unpaid(pg_session_factory: Factory) -> None:
    org, p, casual = await team(pg_session_factory)
    mon = future_monday()
    actor = hr_lop.LopActor(org_id=org, user_id=p["hr"], is_owner=False)
    async with pg_session_factory() as db:
        request, _ = await submit(db, org, p["emp"], leave_body(casual, mon, mon + timedelta(2)))
        await hr_lop.mark(db, actor, request.id, "No-show")
        await db.commit()
        policy = (await resolve_member_policy(db, org, p["emp"])).policy
        await PolicyHolidayRepository(db, org_id=org).create(
            PolicyHoliday(org_id=org, policy_id=policy.id, date=mon + timedelta(1), name="Diwali")
        )
        assert await recount_requests(db, policy, mon) == 1
        await db.commit()
        await db.refresh(request)
        assert (request.days, request.lop_days) == (D(2), D(2))


async def test_hr_cant_mark_their_own_leave(pg_session_factory: Factory) -> None:
    org, p, casual = await team(pg_session_factory)
    await report_to(pg_session_factory, org, p["hr"], p["boss"])
    mon = future_monday()
    async with pg_session_factory() as db:
        request, _ = await submit(db, org, p["hr"], leave_body(casual, mon, mon))
        await db.commit()
        actor = hr_lop.LopActor(org_id=org, user_id=p["hr"], is_owner=False)
        with pytest.raises(LeaveForbiddenError):
            await hr_lop.mark(db, actor, request.id, "My own day")


async def test_marked_leave_can_grow_after_its_type_runs_out(pg_session_factory: Factory) -> None:
    org, p, _casual = await team(pg_session_factory)
    async with pg_session_factory() as db:
        policy = await ensure_default_policy(db, org)
        sick = LeaveType(
            org_id=org, policy_id=policy.id, name="Sick", code="SL",
            annual_quota_days=D(2), stops_at_balance=True,
        )  # fmt: skip
        db.add(sick)
        await db.commit()
    mon = future_monday()
    actor = hr_lop.LopActor(org_id=org, user_id=p["hr"], is_owner=False)
    async with pg_session_factory() as db:
        marked, _ = await submit(db, org, p["emp"], leave_body(sick.id, mon, mon + timedelta(1)))
        await hr_lop.mark(db, actor, marked.id, "No-show")
        # The freed Sick days go to other leave, so none are left.
        later = mon + timedelta(7)
        await submit(db, org, p["emp"], leave_body(sick.id, later, later + timedelta(1)))
        await decide(
            db, org_id=org, actor=p["mgr"], perms=NOBODY, request_id=marked.id,
            approve=True, note=None,
        )  # fmt: skip
        await db.commit()
        # Unpaid anyway, so running out of Sick doesn't stop it growing a day.
        grown = await reschedule(
            db, org_id=org, actor=p["mgr"], perms=NOBODY, request_id=marked.id,
            start=mon, end=mon + timedelta(2), half_day=marked.half_day, note=None,
        )  # fmt: skip
        await db.commit()
        assert (grown.days, grown.lop_days, grown.marked_lop) == (D(3), D(3), True)
