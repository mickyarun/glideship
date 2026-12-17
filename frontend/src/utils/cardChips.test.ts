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

import { describe, expect, it } from 'vitest'
import { dateChip } from './cardChips'
import { fromDateInput } from './cardDates'

const NOW = new Date('2026-10-20T12:00:00Z')

describe('dateChip', () => {
  it('reads overdue in the error tone, with an icon and the date', () => {
    const chip = dateChip({ due_at: '2026-10-18T09:00:00Z', due_done: false, start_at: null }, NOW)
    expect(chip?.tone).toBe('error')
    expect(chip?.text).toMatch(/^Overdue · /)
    expect(chip?.icon).toBeTruthy()
  })

  it('is a warning when due within two days, and success once done', () => {
    expect(dateChip({ due_at: '2026-10-21T09:00:00Z', due_done: false, start_at: null }, NOW)?.tone).toBe('warning')
    expect(dateChip({ due_at: '2026-10-18T09:00:00Z', due_done: true, start_at: null }, NOW)?.text).toMatch(/^Done · /)
  })

  it('falls back to the start date, and to nothing', () => {
    expect(dateChip({ due_at: null, due_done: false, start_at: '2026-11-02T09:00:00Z' }, NOW)?.text).toMatch(/^Starts /)
    expect(dateChip({ due_at: null, due_done: false, start_at: null }, NOW)).toBeNull()
  })

  it('stays due, not overdue, all through its due day', () => {
    const due = fromDateInput('2026-12-16')
    for (const hour of [0, 9, 23]) {
      const now = new Date(2026, 11, 16, hour, 30)
      const chip = dateChip({ due_at: due, due_done: false, start_at: null }, now)
      expect(chip?.text).toMatch(/^Due /)
      expect(chip?.tone).toBe('warning')
    }
  })

  it('is overdue from the day after its due day', () => {
    const due = fromDateInput('2026-12-16')
    const now = new Date(2026, 11, 17, 0, 5)
    expect(dateChip({ due_at: due, due_done: false, start_at: null }, now)?.text).toMatch(/^Overdue · /)
  })

  it('reads as done once the card is in a done stage, even after its due day', () => {
    const card = { due_at: fromDateInput('2026-12-16'), due_done: false, start_at: null }
    const now = new Date(2026, 11, 20, 12, 0)
    const chip = dateChip(card, now, 'done')
    expect(chip?.text).toMatch(/^Done · /)
    expect(chip?.tone).toBe('success')
    expect(dateChip(card, now, 'in_progress')?.text).toMatch(/^Overdue · /)
  })

  it('shows a canceled card\'s date plainly, never as done or overdue', () => {
    const card = { due_at: fromDateInput('2026-12-16'), due_done: false, start_at: null }
    const chip = dateChip(card, new Date(2026, 11, 20, 12, 0), 'canceled')
    expect(chip?.text).toMatch(/^Canceled · /)
    expect(chip?.tone).toBe('muted')
  })
})
