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

"""HR marks leave as LOP, takes the mark off, or records unasked days off as LOP.

leave:configure, like balance adjustments, plus seeing the member's
balances: the answer shows their leave. The member is told after commit.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import PermissionSet, get_db, get_permission_set, require_permissions
from app.models.leave_request import LeaveRequest
from app.models.user import User
from app.schemas.leave import LeaveRequestRead
from app.schemas.leave_views import MarkLopBody, RecordLopBody
from app.services.leave import hr_lop, hr_lop_record
from app.services.leave.hr_lop_notify import LopChange, stage_lop_change
from app.services.leave.lifecycle import load_request
from app.services.leave.member_balances import may_view_balances, require_member
from app.services.leave.permissions import CONFIGURE
from app.services.leave.type_privacy import sees_restricted
from app.services.leave.views import request_reads

router = APIRouter(tags=["leave"])


def _actor(user: User, perms: PermissionSet) -> hr_lop.LopActor:
    return hr_lop.LopActor(org_id=user.org_id, user_id=user.id, is_owner=perms.is_owner)


async def _require_access(
    db: AsyncSession, user: User, perms: PermissionSet, member_id: uuid.UUID
) -> None:
    """404 for strangers, 403 unless HR may see this person's leave."""
    await require_member(db, user.org_id, member_id)
    if not await may_view_balances(db, user, perms, member_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can't see this person's leave."
        )


async def _done(
    db: AsyncSession, request: LeaveRequest, user: User, perms: PermissionSet, change: LopChange
) -> LeaveRequestRead:
    """Commit, tell the member, and answer with the request as it is now."""
    notice = stage_lop_change(
        db, org_id=user.org_id, request=request, actor_name=user.name, change=change
    )
    # Commit, then tell them: nobody hears about a change that rolled back.
    await db.commit()
    notice.send()
    (read,) = await request_reads(
        db,
        user.org_id,
        [request],
        viewer=user.id,
        today=datetime.now(UTC).date(),
        private_ok=lambda _r: True,
        sees_restricted=sees_restricted(perms),
    )
    return read


@router.post("/requests/{request_id}/mark-lop", response_model=LeaveRequestRead)
async def mark_lop(
    request_id: uuid.UUID,
    body: MarkLopBody,
    current_user: User = Depends(require_permissions(CONFIGURE)),
    perms: PermissionSet = Depends(get_permission_set),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestRead:
    """Make every day of this leave unpaid, with a note (HR; not your own)."""
    found = await load_request(db, current_user.org_id, request_id)
    await _require_access(db, current_user, perms, found.user_id)
    request = await hr_lop.mark(db, _actor(current_user, perms), request_id, body.note)
    return await _done(db, request, current_user, perms, "marked")


@router.post("/requests/{request_id}/unmark-lop", response_model=LeaveRequestRead)
async def unmark_lop(
    request_id: uuid.UUID,
    current_user: User = Depends(require_permissions(CONFIGURE)),
    perms: PermissionSet = Depends(get_permission_set),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestRead:
    """Take the LOP mark off: the leave uses the balance again."""
    found = await load_request(db, current_user.org_id, request_id)
    await _require_access(db, current_user, perms, found.user_id)
    request = await hr_lop.unmark(db, _actor(current_user, perms), request_id)
    return await _done(db, request, current_user, perms, "unmarked")


@router.post(
    "/lop/{user_id}", response_model=LeaveRequestRead, status_code=status.HTTP_201_CREATED
)
async def record_lop(
    user_id: uuid.UUID,
    body: RecordLopBody,
    current_user: User = Depends(require_permissions(CONFIGURE)),
    perms: PermissionSet = Depends(get_permission_set),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestRead:
    """Record days they took off without asking, as approved LOP leave."""
    await _require_access(db, current_user, perms, user_id)
    days = hr_lop_record.MissedDays(
        user_id=user_id,
        leave_type_id=body.leave_type_id,
        start=body.start_date,
        end=body.end_date,
        half_day=body.half_day,
        note=body.note,
    )
    request = await hr_lop_record.record(
        db, _actor(current_user, perms), days, sees_restricted=sees_restricted(perms)
    )
    return await _done(db, request, current_user, perms, "recorded")
