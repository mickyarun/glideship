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

"""HR records days someone took off without asking, as approved LOP leave."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.services.leave.summary import build_summary
from tests.integration.leave_support import Factory, as_user, team

pytestmark = pytest.mark.integration
D = Decimal


def _last_weekday() -> date:
    """The latest Mon-Fri before today: a day that has passed."""
    day = date.today() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _body(
    casual: uuid.UUID, start: date, end: date, note: str = "Didn't turn up"
) -> dict[str, str]:
    return {
        "leave_type_id": str(casual),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "note": "Didn't turn up",
    }


async def test_hr_records_missed_days_as_unpaid_leave(
    client: AsyncClient, pg_session_factory: Factory
) -> None:
    org, p, casual = await team(pg_session_factory)
    day = _last_weekday()
    url = f"/api/v1/leave/lop/{p['emp']}"
    by_mgr = await client.post(url, json=_body(casual, day, day), headers=as_user(p["mgr"], org))
    assert by_mgr.status_code == 403
    made = await client.post(url, json=_body(casual, day, day), headers=as_user(p["hr"], org))
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["status"] == "approved" and body["marked_lop"] is True
    assert (D(body["days"]), D(body["lop_days"])) == (D(1), D(1))
    async with pg_session_factory() as db:
        summary = await build_summary(db, org, p["emp"], day.year)
        # The balance doesn't move: every recorded day is unpaid.
        assert summary.balances[0].available == D(5)
    clash = await client.post(url, json=_body(casual, day, day), headers=as_user(p["hr"], org))
    assert clash.status_code == 409


async def test_only_working_days_before_today_can_be_recorded(
    client: AsyncClient, pg_session_factory: Factory
) -> None:
    org, p, casual = await team(pg_session_factory)
    headers = as_user(p["hr"], org)
    url = f"/api/v1/leave/lop/{p['emp']}"
    # Not today either: the person could still cancel leave that isn't over.
    today = date.today()
    ahead = await client.post(url, json=_body(casual, today, today), headers=headers)
    assert ahead.status_code == 422
    saturday = _last_weekday() - timedelta(days=_last_weekday().weekday() + 2)
    weekend = await client.post(
        url, json=_body(casual, saturday, saturday + timedelta(1)), headers=headers
    )
    assert weekend.status_code == 422
    mine = await client.post(
        f"/api/v1/leave/lop/{p['hr']}",
        json=_body(casual, _last_weekday(), _last_weekday()),
        headers=headers,
    )
    assert mine.status_code == 403
