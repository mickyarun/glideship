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

"""Bugs the bug-link backfill still has work on.

A bug needs the backfill when it has no embedding, or when it is a
production bug with a feature but no BUD. Reads only; the service
decides what to write.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bug import Bug, BugType
from app.repositories.base import BaseRepository


class BugLinkBackfillRepository(BaseRepository[Bug]):
    """Org-scoped reads for the one-off bug-link backfill."""

    def __init__(self, db: AsyncSession, *, org_id: uuid.UUID) -> None:
        """Initialise with an async session and organisation scope."""
        super().__init__(Bug, db, org_id=org_id)

    async def list_needing_backfill(self) -> list[Bug]:
        """Bugs with no embedding, or production bugs with a feature and no BUD.

        Oldest first, so the printed list reads in bug-number order.
        """
        bud_from_feature = and_(
            Bug.bug_type == BugType.PRODUCTION,
            Bug.feature_id.is_not(None),
            Bug.bud_id.is_(None),
        )
        stmt = self._scoped(
            select(Bug).where(or_(Bug.embedding.is_(None), bud_from_feature))
        ).order_by(Bug.bug_number.asc())
        result = await self._db.execute(stmt)
        return list(result.scalars().all())
