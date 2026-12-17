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

"""Pin a production bug on the released BUD behind its feature.

A production bug is found in a shipped feature. The BUD that shipped it
is read from the feature's own links, not guessed from text: a nearest-
BUD vector search over the whole org picks the wrong BUD about two times
in three, because almost every BUD sits within the 0.40 cutoff.

Only released BUDs (UAT, prod, closed) count. A BUD still in development
or testing has not shipped anything a user could hit. The testing gate
counts only testing bugs, so a prod bug here never blocks a retest.
"""

from __future__ import annotations

import re
import uuid

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bud import BUDDocument, BUDStatus
from app.models.bug import Bug, BugType
from app.models.feature import Feature
from app.repositories.feature import FeatureRepository
from app.repositories.feature_buds import FeatureBudRepository

logger = structlog.get_logger(__name__)

RELEASED_BUD_STATUSES = (BUDStatus.UAT, BUDStatus.PROD, BUDStatus.CLOSED)

# BUD-authored features carry ``source_ref = "BUD-NNN"``; see
# ``app.services.feature_lifecycle``.
_BUD_REF = re.compile(r"^BUD-(\d+)$")


def own_bud_number(feature: Feature) -> int | None:
    """The number of the BUD that authored ``feature``, if a BUD did."""
    if feature.source != "bud" or not feature.source_ref:
        return None
    match = _BUD_REF.match(feature.source_ref)
    return int(match.group(1)) if match else None


async def link_bud_from_feature(
    db: AsyncSession,
    org_id: uuid.UUID,
    bug: Bug,
    vector: list[float] | None,
) -> BUDDocument | None:
    """Set ``bug.bud_id`` from ``bug.feature_id`` when a released BUD is found.

    Leaves the bug alone when it already has a BUD, has no feature, or the
    feature has no released BUD behind it. The caller flushes.
    """
    if bug.bud_id is not None or bug.feature_id is None:
        return None
    feature = await FeatureRepository(db, org_id=org_id).get_by_id(bug.feature_id)
    if feature is None:
        return None

    bud = await FeatureBudRepository(db, org_id=org_id).closest_bud_for_feature(
        feature.id,
        statuses=RELEASED_BUD_STATUSES,
        own_bud_number=own_bud_number(feature),
        vector=vector,
    )
    if bud is None:
        return None

    bug.bud_id = bud.id
    logger.info(
        "bug_linked_bud_from_feature",
        bug_id=str(bug.id),
        feature_id=str(feature.id),
        bud_number=bud.bud_number,
    )
    return bud


async def relink_bud_after_feature_change(
    db: AsyncSession,
    org_id: uuid.UUID,
    bug: Bug,
    old_feature_id: uuid.UUID | None,
) -> None:
    """Move a production bug's BUD along when its feature is changed.

    A BUD that came from the old feature (it authored or touched it) is
    dropped and the new feature's released BUD takes its place. A BUD
    set by hand that has nothing to do with the old feature is kept.
    The caller flushes.
    """
    if bug.bug_type != BugType.PRODUCTION:
        return
    if bug.bud_id is not None and await _came_from(db, org_id, bug.bud_id, old_feature_id):
        bug.bud_id = None
    vector = [float(x) for x in bug.embedding] if bug.embedding is not None else None
    await link_bud_from_feature(db, org_id, bug, vector)


async def _came_from(
    db: AsyncSession, org_id: uuid.UUID, bud_id: uuid.UUID, feature_id: uuid.UUID | None
) -> bool:
    """Whether ``bud_id`` authored or touched ``feature_id``."""
    if feature_id is None:
        return False
    feature = await FeatureRepository(db, org_id=org_id).get_by_id(feature_id)
    if feature is None:
        return False
    return await FeatureBudRepository(db, org_id=org_id).is_behind_feature(
        bud_id, feature_id, own_bud_number=own_bud_number(feature)
    )
