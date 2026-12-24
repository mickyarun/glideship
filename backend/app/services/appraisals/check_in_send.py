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

"""Sending a check-in: from then on the manager and HR read what it says.

Only the person sends their own, while it is open. Sending starts the
clock on the manager's note that answers it (:mod:`.note_clock`).

A manager or HR can reopen one sent by mistake, until the review starts:
after that the review quotes it. It is then unsent again, so only its
writer reads it until they send it once more.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appraisal_enums import AppraisalStatus, CheckInStatus, FeedbackStatus
from app.models.employee_audit_event import EmployeeAuditAction
from app.repositories.appraisal_feedback import AppraisalFeedbackRepository
from app.services.appraisals import audit
from app.services.appraisals.context import CheckInContext
from app.services.appraisals.due_dates import check_in_due
from app.services.appraisals.errors import AppraisalConflictError
from app.services.appraisals.note_clock import start_on_send
from app.services.appraisals.org_clock import org_today
from app.services.appraisals.work_calendar import load_calendars


async def send_check_in(db: AsyncSession, ctx: CheckInContext, actor_id: uuid.UUID) -> None:
    """Send the caller's own open check-in."""
    check_in = ctx.check_in
    if not (ctx.is_open and ctx.profile.user_id == actor_id):
        raise AppraisalConflictError("Only the person can send their open check-in.")
    if check_in.sent_at is not None:
        raise AppraisalConflictError("This check-in was already sent.")
    check_in.sent_at = datetime.now(UTC)
    await start_on_send(db, check_in)
    await db.flush()


def may_reopen(ctx: CheckInContext, today: date) -> bool:
    """A sent check-in the caller may hand back, before the review starts.

    Once the self-review is due, every check-in closes on the next tick,
    so reopening would do nothing.
    """
    return (
        ctx.access.reopen_check_ins
        and ctx.check_in.sent_at is not None
        and ctx.appraisal is not None
        and ctx.appraisal.status is AppraisalStatus.ENROLLED
        and ctx.cycle is not None
        and today < ctx.cycle.self_due
    )


async def reopen_check_in(db: AsyncSession, ctx: CheckInContext, actor_id: uuid.UUID) -> None:
    """Make a sent check-in open and unsent again, keeping what was written."""
    check_in = ctx.check_in
    # Locked and reloaded, so the hourly tick can't close it under us.
    await db.refresh(check_in, with_for_update=True)
    today = await org_today(db, check_in.org_id)
    if ctx.cycle is None or not may_reopen(ctx, today):
        raise AppraisalConflictError("This check-in can't be reopened.")
    if check_in.due_on is not None and check_in.due_on < today:
        # A fresh window, so it isn't already late and reminders go out again.
        calendars = await load_calendars(db, check_in.org_id, {ctx.profile.user_id}, today)
        check_in.due_on = check_in_due(
            check_in.period_end,
            today,
            ctx.cycle.checkin_due_days,
            calendars.of(ctx.profile.user_id),
        )
    check_in.sent_at = None
    check_in.edited_after_send_at = None
    check_in.closed_at = None
    if check_in.status is CheckInStatus.MISSED:
        check_in.status = CheckInStatus.OPEN
    # An unwritten note waits for the check-in again, so it gets a new date.
    note = await AppraisalFeedbackRepository(db, org_id=check_in.org_id).covering(
        check_in.cycle_id, check_in.profile_id, check_in.period_end
    )
    if note is not None and note.status is not FeedbackStatus.DONE and note.sent_at is None:
        note.due_on = None
    audit.record(
        db,
        org_id=check_in.org_id,
        actor_id=actor_id,
        subject_user_id=ctx.profile.user_id,
        profile_id=ctx.profile.id,
        action=EmployeeAuditAction.APPRAISAL_CHANGED,
        target=check_in.id,
    )
    await db.flush()
