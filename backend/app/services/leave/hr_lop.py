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

"""HR marks leave as loss of pay (LOP), or records days off nobody asked for.

A manager can't make leave unpaid just because the person still has
balance: the leave would be priced against the balance like any other.
HR (leave:configure) can mark one request so every day of it is unpaid,
and take the mark off again. Marked leave uses none of the balance, so
the member's other leave of that type is re-priced: freed days reach
earlier loss of pay first (:mod:`app.services.leave.loss_of_pay`).

Like balance adjustments, nobody but the owner does this to their own leave.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.leave_request import LeaveKind, LeaveRequest, LeaveStatus
from app.repositories.leave_policy import LeavePolicyRepository
from app.repositories.leave_request import LeaveRequestRepository
from app.services.leave.errors import LeaveConflictError, LeaveForbiddenError, LeaveInvalidError
from app.services.leave.lifecycle import load_request
from app.services.leave.loss_of_pay import rebalance, reprice
from app.services.leave.policies import MemberPolicy, policy_for_request

MIN_NOTE = 3


@dataclass(frozen=True)
class LopActor:
    """Who is marking: HR, and whether they own the org."""

    org_id: uuid.UUID
    user_id: uuid.UUID
    is_owner: bool


def require_note(note: str | None) -> str:
    """The reason HR gives; the member sees it."""
    text = (note or "").strip()
    if len(text) < MIN_NOTE:
        raise LeaveInvalidError("Add a note so they know why it's unpaid.")
    return text


def require_not_self(actor: LopActor, user_id: uuid.UUID) -> None:
    """Nobody but the owner makes their own leave paid or unpaid."""
    if actor.user_id == user_id and not actor.is_owner:
        raise LeaveForbiddenError("You can't change LOP on your own leave.")


def markable(request: LeaveRequest) -> bool:
    """Leave that HR may mark as LOP or unmark: pending or approved leave with a type."""
    return (
        request.kind == LeaveKind.LEAVE
        and request.leave_type_id is not None
        and request.status in (LeaveStatus.PENDING, LeaveStatus.APPROVED)
    )


async def _locked(
    db: AsyncSession, actor: LopActor, request_id: uuid.UUID
) -> tuple[LeaveRequest, MemberPolicy]:
    """Lock as submit and approve do (policy, then member), then re-check the request."""
    request = await load_request(db, actor.org_id, request_id)
    require_not_self(actor, request.user_id)
    member = await policy_for_request(db, actor.org_id, request)
    await LeavePolicyRepository(db, org_id=actor.org_id).lock(member.policy.id, shared=True)
    await LeaveRequestRepository(db, org_id=actor.org_id).lock_member(request.user_id)
    await db.refresh(request)
    if not markable(request):
        raise LeaveConflictError("Only pending or approved leave can be marked as LOP.")
    return request, member


async def _reprice_all(db: AsyncSession, member: MemberPolicy, request: LeaveRequest) -> None:
    """Price this request, then the member's other leave of the type that year."""
    await reprice(db, member, request)
    if request.leave_type_id is not None:
        await rebalance(db, member, request.user_id, request.leave_type_id, request.start_date)
    await db.refresh(request)


async def mark(
    db: AsyncSession, actor: LopActor, request_id: uuid.UUID, note: str | None
) -> LeaveRequest:
    """Make every day of this leave unpaid, with HR's reason."""
    text = require_note(note)
    request, member = await _locked(db, actor, request_id)
    if request.marked_lop:
        raise LeaveConflictError("This leave is already marked as LOP.")
    request.marked_lop_at = datetime.now(UTC)
    request.marked_lop_by = actor.user_id
    request.marked_lop_note = text
    await _reprice_all(db, member, request)
    return request


async def unmark(db: AsyncSession, actor: LopActor, request_id: uuid.UUID) -> LeaveRequest:
    """Take the LOP mark off: the leave is priced against the balance again."""
    request, member = await _locked(db, actor, request_id)
    if not request.marked_lop:
        raise LeaveConflictError("This leave isn't marked as LOP.")
    request.marked_lop_at = None
    request.marked_lop_by = None
    request.marked_lop_note = None
    await _reprice_all(db, member, request)
    return request
