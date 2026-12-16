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

"""BUDs that built or changed a feature.

A feature reaches a BUD in two ways: the BUD authored it (the feature's
``source_ref`` is that BUD's number), or the BUD touched it through a
``bud_feature_link`` row. The bug linker uses this to pin a production
bug on the BUD whose release it most likely came from.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bud import BUDDocument, BUDStatus
from app.models.bud_feature_link import BUDFeatureLink
from app.repositories.base import BaseRepository


class FeatureBudRepository(BaseRepository[BUDDocument]):
    """Org-scoped reads of the BUDs behind a feature."""

    def __init__(self, db: AsyncSession, *, org_id: uuid.UUID) -> None:
        """Initialise with an async session and organisation scope."""
        super().__init__(BUDDocument, db, org_id=org_id)

    async def closest_bud_for_feature(
        self,
        feature_id: uuid.UUID,
        *,
        statuses: Sequence[BUDStatus],
        own_bud_number: int | None = None,
        vector: list[float] | None = None,
    ) -> BUDDocument | None:
        """The best BUD behind ``feature_id`` whose status is in ``statuses``.

        Candidates are BUDs linked through ``bud_feature_link`` plus the
        BUD numbered ``own_bud_number`` (the feature's author, when known).
        With ``vector`` the candidate closest to it wins; BUDs without an
        embedding sort last. Ties, and calls without a vector, go to the
        newest BUD.
        """
        belongs = _behind(feature_id, own_bud_number)
        stmt = self._scoped(select(BUDDocument).where(belongs, BUDDocument.status.in_(statuses)))
        if vector is not None:
            distance = BUDDocument.embedding.cosine_distance(vector)
            stmt = stmt.order_by(distance.asc().nulls_last())
        stmt = stmt.order_by(BUDDocument.bud_number.desc()).limit(1)

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def is_behind_feature(
        self,
        bud_id: uuid.UUID,
        feature_id: uuid.UUID,
        *,
        own_bud_number: int | None = None,
    ) -> bool:
        """Whether ``bud_id`` authored or touched ``feature_id``, in any status."""
        stmt = self._scoped(
            select(BUDDocument.id).where(
                BUDDocument.id == bud_id, _behind(feature_id, own_bud_number)
            )
        )
        result = await self._db.execute(stmt)
        return result.scalar_one_or_none() is not None


def _behind(feature_id: uuid.UUID, own_bud_number: int | None) -> ColumnElement[bool]:
    """BUDs linked to ``feature_id``, plus the BUD numbered ``own_bud_number``."""
    linked = select(BUDFeatureLink.bud_id).where(BUDFeatureLink.feature_id == feature_id)
    belongs: ColumnElement[bool] = BUDDocument.id.in_(linked)
    if own_bud_number is not None:
        belongs = or_(belongs, BUDDocument.bud_number == own_bud_number)
    return belongs
