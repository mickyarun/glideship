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
"""Reopen check-ins the old rule closed before they were sent.

Unsent check-ins now stay open until the self-review is due (see
:func:`app.services.appraisals.check_in_lifecycle.should_close`). This
reopens the ones closed earlier, so people can still write and send
them. A missed one goes back to open. The manager's note on it loses
the due date the close gave it, unless the note is sent or done; sending the
check-in dates it again.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appraisal_enums import CheckInStatus, FeedbackStatus
from app.repositories.appraisal_feedback import AppraisalFeedbackRepository
from app.repositories.check_in_reopen import CheckInReopenRepository
from app.services.appraisals.org_clock import org_today


@dataclass(frozen=True)
class ReopenRow:
    """One check-in the reopen changed (or would change, on a dry run)."""

    check_in_id: uuid.UUID
    profile_id: uuid.UUID
    period_start: date
    was_missed: bool
    note_undated: bool


async def reopen_org(
    db: AsyncSession, org_id: uuid.UUID, *, apply: bool, today: date | None = None
) -> list[ReopenRow]:
    """Reopen one org's closed, unsent check-ins; commit only if ``apply``.

    ``today`` defaults to the org's own date.
    """
    today = today or await org_today(db, org_id)
    notes = AppraisalFeedbackRepository(db, org_id=org_id)
    rows: list[ReopenRow] = []
    for check_in in await CheckInReopenRepository(db, org_id=org_id).closed_unsent(today):
        was_missed = check_in.status is CheckInStatus.MISSED
        note = await notes.covering(check_in.cycle_id, check_in.profile_id, check_in.period_end)
        undate = (
            note is not None
            and note.status is not FeedbackStatus.DONE
            and note.sent_at is None
            and note.due_on is not None
        )
        rows.append(
            ReopenRow(check_in.id, check_in.profile_id, check_in.period_start, was_missed, undate)
        )
        if was_missed:
            check_in.status = CheckInStatus.OPEN
        check_in.closed_at = None
        if undate and note is not None:
            note.due_on = None
    if apply:
        await db.commit()
    else:
        await db.rollback()
    return rows
