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

"""HR records days someone took off without asking, as loss of pay.

The person didn't turn up and never sent a request. HR adds the days for
them: approved straight away, marked as LOP (every day unpaid, so the
balance doesn't move), with HR's note. Only days before today, from the
start of last leave year, and never on top of leave they already have.
Today is left out on purpose: leave that isn't over yet can still be
cancelled by the person or withdrawn by a manager, which would undo HR's record.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.leave_request import ApprovalMode, HalfDay, LeaveKind, LeaveRequest, LeaveStatus
from app.repositories.leave_policy import LeavePolicyRepository
from app.repositories.leave_request import LeaveRequestRepository
from app.repositories.leave_type import LeaveTypeRepository
from app.services.leave.balances import balances_for, find_line
from app.services.leave.calendar_math import (
    count_days,
    leave_year_bounds,
    leave_year_by_label,
    same_leave_year,
)
from app.services.leave.errors import LeaveConflictError, LeaveInvalidError
from app.services.leave.evaluation_steps import Evaluation, check_overlap
from app.services.leave.hr_lop import LopActor, require_not_self, require_note
from app.services.leave.policies import (
    MemberPolicy,
    mandatory_holidays,
    resolve_member_policy,
    today_for,
)
from app.services.leave.type_privacy import shown


@dataclass(frozen=True)
class MissedDays:
    """The days HR is recording, and why."""

    user_id: uuid.UUID
    leave_type_id: uuid.UUID
    start: date
    end: date
    half_day: HalfDay
    note: str | None


def _check_dates(days: MissedDays, member: MemberPolicy) -> None:
    """Days before today, in one leave year, no further back than last leave year."""
    if days.end < days.start:
        raise LeaveInvalidError("The last day can't be before the first day.")
    if days.half_day != HalfDay.NONE and days.start != days.end:
        raise LeaveInvalidError("A half day can only be one day.")
    policy = member.policy
    today = today_for(policy)
    if days.end >= today:
        raise LeaveInvalidError("Pick days before today. You can only record days that are over.")
    current = leave_year_bounds(today, policy.year_start_month).label
    earliest = leave_year_by_label(current - 1, policy.year_start_month).start
    if days.start < earliest:
        raise LeaveInvalidError(f"Pick days from {earliest:%d %b %Y} on.")
    if not same_leave_year(days.start, days.end, policy.year_start_month):
        year_end = leave_year_bounds(days.start, policy.year_start_month).end
        raise LeaveInvalidError(
            f"These days cross two leave years. Split them at {year_end:%d %b}."
        )


async def _check_type(
    db: AsyncSession, member: MemberPolicy, days: MissedDays, *, sees_restricted: bool
) -> None:
    """The type must be one this person can take on their policy, and visible to HR."""
    policy = member.policy
    lines = await balances_for(
        db,
        policy=policy,
        profile=member.profile,
        user_id=days.user_id,
        year=leave_year_bounds(days.start, policy.year_start_month),
        on=days.start,
    )
    leave_type = await LeaveTypeRepository(db, org_id=policy.org_id).get_by_id(days.leave_type_id)
    usable = find_line(lines, days.leave_type_id) is not None
    if leave_type is None or not usable or not shown(leave_type, sees_all=sees_restricted):
        raise LeaveInvalidError("Pick a leave type from their policy.")


async def _count(db: AsyncSession, member: MemberPolicy, days: MissedDays) -> Evaluation:
    """Working days in the range, refused if they already have leave then."""
    policy = member.policy
    result = Evaluation(start=days.start, end=days.end)
    holidays = await mandatory_holidays(db, policy, days.start, days.end)
    result.days = count_days(
        days.start,
        days.end,
        days.half_day,
        working_days=policy.working_days,
        holidays=holidays,
    ).days
    if result.days == 0:
        raise LeaveInvalidError("These dates are all weekends or holidays.")
    await check_overlap(db, policy.org_id, days.user_id, result, LeaveKind.LEAVE, days.half_day)
    if result.problems:
        raise LeaveConflictError(
            "They already have leave on some of these days. Mark that leave as LOP instead."
        )
    return result


async def record(
    db: AsyncSession, actor: LopActor, days: MissedDays, *, sees_restricted: bool
) -> LeaveRequest:
    """Add the days as approved leave, all of it LOP. Runs under the member's lock."""
    note = require_note(days.note)
    require_not_self(actor, days.user_id)
    repo = LeaveRequestRepository(db, org_id=actor.org_id)
    # Policy before member, as submit does: no deadlock.
    policy_id = (await resolve_member_policy(db, actor.org_id, days.user_id)).policy.id
    await LeavePolicyRepository(db, org_id=actor.org_id).lock(policy_id, shared=True)
    await repo.lock_member(days.user_id)
    member = await resolve_member_policy(db, actor.org_id, days.user_id)
    _check_dates(days, member)
    await _check_type(db, member, days, sees_restricted=sees_restricted)
    counted = await _count(db, member, days)
    now = datetime.now(UTC)
    return await repo.create(
        LeaveRequest(
            org_id=actor.org_id,
            user_id=days.user_id,
            policy_id=member.policy.id,
            kind=LeaveKind.LEAVE,
            leave_type_id=days.leave_type_id,
            start_date=days.start,
            end_date=days.end,
            half_day=days.half_day,
            days=counted.days,
            lop_days=counted.days,
            status=LeaveStatus.APPROVED,
            approval_mode=ApprovalMode.MANUAL,
            decided_by=actor.user_id,
            decided_at=now,
            marked_lop_at=now,
            marked_lop_by=actor.user_id,
            marked_lop_note=note,
        )
    )
