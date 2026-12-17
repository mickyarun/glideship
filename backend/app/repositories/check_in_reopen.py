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
"""Check-ins that closed unsent while their cycle still runs.

Unsent check-ins now stay open until the self-review is due. Ones the
old rule closed earlier are listed here so a one-off script can reopen
them. Reads only; the service decides what to write.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appraisal import Appraisal
from app.models.appraisal_check_in import AppraisalCheckIn
from app.models.appraisal_cycle import AppraisalCycle
from app.models.appraisal_enums import AppraisalStatus, CycleStatus
from app.repositories.base import BaseRepository


class CheckInReopenRepository(BaseRepository[AppraisalCheckIn]):
    """Org-scoped reads for the one-off check-in reopen."""

    def __init__(self, db: AsyncSession, *, org_id: uuid.UUID) -> None:
        """Initialise with an async session and organisation scope."""
        super().__init__(AppraisalCheckIn, db, org_id=org_id)

    async def closed_unsent(self, today: date) -> list[AppraisalCheckIn]:
        """Closed, never sent, in a running cycle whose self-review isn't due yet.

        A withdrawn appraisal's check-ins stay closed. Oldest period first.
        """
        stmt = (
            self._scoped(select(AppraisalCheckIn))
            .join(AppraisalCycle, AppraisalCycle.id == AppraisalCheckIn.cycle_id)
            .join(
                Appraisal,
                (Appraisal.cycle_id == AppraisalCheckIn.cycle_id)
                & (Appraisal.profile_id == AppraisalCheckIn.profile_id),
            )
            .where(
                AppraisalCheckIn.closed_at.is_not(None),
                AppraisalCheckIn.sent_at.is_(None),
                AppraisalCycle.status != CycleStatus.CLOSED,
                AppraisalCycle.self_due > today,
                Appraisal.status != AppraisalStatus.WITHDRAWN,
            )
            .order_by(AppraisalCheckIn.period_start.asc())
        )
        result = await self._db.execute(stmt)
        return list(result.scalars().all())
