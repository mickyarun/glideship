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

"""Embed old bugs and give production bugs the BUD behind their feature.

Usage:
    cd backend && python -m scripts.backfill_bug_bud_links            # dry run
    cd backend && python -m scripts.backfill_bug_bud_links --apply    # write

A dry run is the default. It walks every step, prints each bug it would
change, and rolls back. Read that list before running with ``--apply``.
Take a database backup before applying on production.

Safe to run twice: it never overwrites a bug's BUD or embedding.
See :mod:`app.services.bug_link_backfill` for the rules.
"""

import argparse
import asyncio
import uuid

from app.database import AsyncSessionLocal
from app.repositories.organization import OrganizationRepository
from app.services.bug_link_backfill import BackfillRow, backfill_org


def _format_row(row: BackfillRow) -> str:
    if row.embed_failed:
        action = "embedding FAILED"
    else:
        parts = ["embed"] if row.embedded else []
        if row.bud_number is not None:
            parts.append(f"-> BUD-{row.bud_number:03d}")
        action = ", ".join(parts)
    return f"  BUG-{row.bug_number:<5} {row.bug_type:<10} {row.title[:60]:<60}  {action}"


async def _org_ids(only: uuid.UUID | None) -> list[uuid.UUID]:
    if only is not None:
        return [only]
    async with AsyncSessionLocal() as db:
        return await OrganizationRepository(db).list_all_ids()


async def _main(*, apply: bool, org: uuid.UUID | None) -> None:
    print("Bug -> BUD backfill", "(APPLY: writes to the database)" if apply else "(dry run)")
    totals = {"bugs": 0, "embedded": 0, "linked": 0, "failed": 0}
    for org_id in await _org_ids(org):
        async with AsyncSessionLocal() as db:
            rows = await backfill_org(db, org_id, apply=apply)
        if not rows:
            continue
        print(f"\nOrg {org_id}: {len(rows)} bugs")
        for row in rows:
            print(_format_row(row))
        totals["bugs"] += len(rows)
        totals["embedded"] += sum(r.embedded for r in rows)
        totals["linked"] += sum(r.bud_number is not None for r in rows)
        totals["failed"] += sum(r.embed_failed for r in rows)

    verb = "Changed" if apply else "Would change"
    print(f"\n{verb} {totals['bugs']} bugs.")
    print(f"  Embedded:          {totals['embedded']}")
    print(f"  Linked to a BUD:   {totals['linked']}")
    if totals["failed"]:
        print(f"  Embedding failed:  {totals['failed']} (left as they were)")
    if not apply:
        print("\nDry run. Nothing was written. Re-run with --apply to write.")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the changes. Without it the script only prints what it would do.",
    )
    parser.add_argument("--org", type=uuid.UUID, help="Run for one organisation id only.")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    asyncio.run(_main(apply=args.apply, org=args.org))
