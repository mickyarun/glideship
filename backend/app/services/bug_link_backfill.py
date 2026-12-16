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

"""One-off backfill: embed old bugs and give production bugs their BUD.

Two gaps came from the old bug create path:

- Bugs filed with a hand-picked link were embedded by a background task
  that ran before the request saved the bug, so it found nothing and
  never stored an embedding.
- Production bugs were matched to a feature only; nothing turned that
  feature into the BUD that shipped it.

The backfill closes both, and nothing else. It does not guess a feature
or a BUD from text for old bugs; it only takes the BUD behind a feature
that is already set, using the same rule as new bugs
(:func:`app.services.bug_bud_from_feature.link_bud_from_feature`).

The dry run walks the exact same steps and then rolls back, so its list
is what an apply run writes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bug import Bug
from app.repositories.bug_link_backfill import BugLinkBackfillRepository
from app.services.bug_bud_from_feature import link_bud_from_feature
from app.services.bug_linker import bug_embedding_text
from app.services.embedding_service import embedding_service

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class BackfillRow:
    """What the backfill did, or would do, to one bug."""

    bug_number: int
    title: str
    bug_type: str
    embedded: bool
    bud_number: int | None
    embed_failed: bool = False


async def _vector_for(bug: Bug) -> tuple[list[float] | None, bool, bool]:
    """Return ``(vector, newly_embedded, failed)`` for ``bug``."""
    if bug.embedding is not None:
        return [float(x) for x in bug.embedding], False, False
    try:
        vector = await embedding_service.embed(bug_embedding_text(bug))
    except Exception:
        logger.warning("bug_backfill_embed_failed", bug_id=str(bug.id), exc_info=True)
        return None, False, True
    bug.embedding = vector
    return vector, True, False


async def backfill_org(db: AsyncSession, org_id: uuid.UUID, *, apply: bool) -> list[BackfillRow]:
    """Fill missing embeddings and production-bug BUDs for one org.

    Commits only when ``apply`` is true; otherwise rolls back, leaving
    the database exactly as it was. Returns one row per bug that changed
    (or would change).
    """
    bugs = await BugLinkBackfillRepository(db, org_id=org_id).list_needing_backfill()
    rows: list[BackfillRow] = []
    for bug in bugs:
        vector, embedded, failed = await _vector_for(bug)
        bud = await link_bud_from_feature(db, org_id, bug, vector)
        if not (embedded or failed or bud):
            continue
        rows.append(
            BackfillRow(
                bug_number=bug.bug_number,
                title=bug.title,
                bug_type=bug.bug_type.value,
                embedded=embedded,
                bud_number=bud.bud_number if bud else None,
                embed_failed=failed,
            )
        )

    if apply:
        await db.commit()
    else:
        await db.rollback()
    return rows
