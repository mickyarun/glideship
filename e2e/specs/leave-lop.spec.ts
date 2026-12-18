// Copyright 2025-2026 Arun Rajkumar
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

/**
 * HR marking leave as loss of pay (LOP) from someone's profile: marking a
 * request, the approver seeing why it's unpaid, taking the mark off, and
 * recording days they took off without asking.
 */
import type { Page } from '@playwright/test'
import { requestLeave } from '../fixtures/api.ts'
import type { StackClient } from '../fixtures/client.ts'
import { pastWeekdayThisYear, weekdayThisYear } from '../fixtures/dates.ts'
import { expect, test } from '../fixtures/test.ts'
import { pickOption } from '../screens/forms.ts'
import { openApproval } from '../screens/leave.ts'

function team(stack: StackClient) {
  return stack.seedOrg({
    members: [
      { key: 'hr', role: 'hr', name: 'Hana People' },
      { key: 'mgr', role: 'manager', name: 'Maya Manager' },
      { key: 'emp', role: 'developer', name: 'Eli Employee', manager: 'mgr' },
    ],
  })
}

async function openLeaveTab(page: Page, userId: string): Promise<void> {
  await page.goto(`/people/${userId}`)
  await page.getByRole('tab', { name: 'Leave' }).click()
  await expect(page.getByRole('heading', { name: 'Leave history' })).toBeVisible()
}

/** Opens the "⋯" menu on the only request in the history and picks `item`. */
async function fromRowMenu(page: Page, item: string): Promise<void> {
  await page.getByRole('button', { name: /^Options for leave/ }).click()
  await page.getByRole('menuitem', { name: item, exact: true }).click()
}

test('HR marks leave as LOP, the approver sees why, and HR takes it off', async ({ signedIn, stack }) => {
  // The history shows this leave year, so the day must fall in it.
  const days = weekdayThisYear()
  test.skip(days === null, 'No working weekday left this year to book')
  if (days === null) return
  const org = await team(stack)
  await requestLeave(await stack.api(org.members.emp), org.leaveTypes.CL, days, 'Client visit')

  const hr = await signedIn(org.members.hr)
  await openLeaveTab(hr, org.members.emp.id)
  await fromRowMenu(hr, 'Mark as LOP')
  const dialog = hr.getByRole('dialog').filter({ hasText: 'Mark as LOP' })
  await dialog.getByLabel('Why is it unpaid?').fill('Took the day without telling the team')
  await dialog.getByRole('button', { name: 'Mark as LOP' }).click()
  await expect(dialog).toBeHidden()
  await expect(hr.getByText('1 LOP · by HR')).toBeVisible()
  // None of it uses the balance, so nothing is pending against Casual leave.
  await expect(hr.getByText('0 used · of 10', { exact: true }).first()).toBeVisible()

  const manager = await signedIn(org.members.mgr)
  await openApproval(manager, 'Eli Employee')
  await expect(manager.getByText('HR marked this leave as LOP, so all of it is unpaid.')).toBeVisible()
  await expect(manager.getByText('Took the day without telling the team')).toBeVisible()

  await fromRowMenu(hr, 'Remove LOP')
  const confirm = hr.getByRole('dialog').filter({ hasText: 'Remove the LOP mark?' })
  await confirm.getByRole('button', { name: 'Remove LOP' }).click()
  await expect(confirm).toBeHidden()
  await expect(hr.getByText(/by HR/)).toBeHidden()
})

test('HR records a day someone took off without asking', async ({ signedIn, stack }) => {
  const day = pastWeekdayThisYear()
  test.skip(day === null, 'Yesterday was last leave year')
  if (day === null) return
  const org = await team(stack)

  const hr = await signedIn(org.members.hr)
  await openLeaveTab(hr, org.members.emp.id)
  await hr.getByRole('button', { name: 'Record LOP days' }).click()
  const dialog = hr.getByRole('dialog').filter({ hasText: 'Record days' })
  await pickOption(dialog, 'Leave type', /Casual leave/)
  await dialog.getByLabel('From', { exact: true }).fill(day.from)
  await expect(dialog.getByLabel('To', { exact: true })).toHaveValue(day.from)
  await dialog.getByLabel('Why is it unpaid?').fill('Did not come in or call')
  await dialog.getByRole('button', { name: 'Record days' }).click()
  await expect(dialog).toBeHidden()
  await expect(hr.getByText('1 LOP · by HR')).toBeVisible()
  await expect(hr.getByRole('cell', { name: 'Hana People' })).toBeVisible()
})
