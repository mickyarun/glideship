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
"""Reopen check-ins that closed before they were sent.

Usage:
    cd backend && python -m scripts.reopen_unsent_check_ins            # dry run
    cd backend && python -m scripts.reopen_unsent_check_ins --apply    # write

A dry run is the default. It prints each check-in it would reopen and
rolls back. Read that list before running with ``--apply``. Take a
database backup before applying on production.

Safe to run twice: a reopened check-in is open, so it isn't listed again.
See :mod:`app.services.appraisals.check_in_reopen` for the rules.
"""

import argparse
import asyncio
import uuid

from app.database import AsyncSessionLocal
from app.repositories.organization import OrganizationRepository
from app.services.appraisals.check_in_reopen import ReopenRow, reopen_org


def _format_row(row: ReopenRow) -> str:
    parts = ["missed -> open" if row.was_missed else "reopen"]
    if row.note_undated:
        parts.append("manager note undated")
    return f"  {row.period_start}  profile {row.profile_id}  {', '.join(parts)}"


async def _org_ids(only: uuid.UUID | None) -> list[uuid.UUID]:
    if only is not None:
        return [only]
    async with AsyncSessionLocal() as db:
        return await OrganizationRepository(db).list_all_ids()


async def _main(*, apply: bool, org: uuid.UUID | None) -> None:
    print("Reopen unsent check-ins", "(APPLY: writes to the database)" if apply else "(dry run)")
    total = 0
    for org_id in await _org_ids(org):
        async with AsyncSessionLocal() as db:
            rows = await reopen_org(db, org_id, apply=apply)
        if not rows:
            continue
        print(f"\nOrg {org_id}: {len(rows)} check-ins")
        for row in rows:
            print(_format_row(row))
        total += len(rows)
    print(f"\n{'Reopened' if apply else 'Would reopen'} {total} check-ins.")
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
