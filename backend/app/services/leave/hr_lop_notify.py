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

"""Tell the member when HR makes their leave unpaid, or takes that back.

Staged in the caller's transaction like every leave notice (see
:mod:`app.services.leave.notify`). Like the other leave messages it never
names the leave type. Recorded days are new approved leave, so their
calendar and Slack status are brought in line too.
"""

import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.leave_request import LeaveRequest
from app.models.notification import NotificationType
from app.services.leave.messages import days_text, format_range
from app.services.leave.notify import Notice, stage_rows
from app.services.notifications import NotificationCategory
from app.services.slack_mrkdwn import escape_mrkdwn

LopChange = Literal["marked", "unmarked", "recorded"]

_TITLES: dict[LopChange, str] = {
    "marked": "Leave marked as LOP",
    "unmarked": "LOP mark removed",
    "recorded": "Days off recorded as LOP",
}


def compose_lop_message(request: LeaveRequest, actor: str, change: LopChange) -> str:
    """Member-facing text, with HR's note when there is one."""
    when = f"{format_range(request.start_date, request.end_date)} ({days_text(request.days)})"
    if change == "marked":
        text = f"{actor} marked your leave {when} as LOP. These days are unpaid."
    elif change == "recorded":
        text = f"{actor} recorded {when} as LOP leave. These days are unpaid."
    else:
        text = f"{actor} took the LOP mark off your leave {when}. It uses your balance again."
    note = request.marked_lop_note
    return f"{text} Note: {note}" if note else text


def stage_lop_change(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    request: LeaveRequest,
    actor_name: str,
    change: LopChange,
) -> Notice:
    """The member hears what HR did and why."""
    message = compose_lop_message(request, actor_name, change)
    notice = Notice(
        org_id=org_id,
        user_ids={request.user_id},
        category=NotificationCategory.LEAVE_UPDATES,
        slack_text=f"{escape_mrkdwn(message)} <{settings.frontend_url}/leave|See details>",
        sync_request_id=request.id if change == "recorded" else None,
    )
    return stage_rows(
        db,
        notice,
        kind=NotificationType.LEAVE_DECIDED,
        title=_TITLES[change],
        message=message,
        link="/leave",
    )
