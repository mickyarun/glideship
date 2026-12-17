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

// The date chip a board card shows: its due date (overdue in the error
// tone, done in the success tone), else its start date. Icon plus text,
// never colour alone. A due date is a whole local day: the card is overdue
// only once that day has ended. It is done once ticked or in a done stage;
// a canceled card's date is shown plainly.

import type { CardSummary, StageCategory } from '@/types/boards'
import type { StatusTone } from '@/utils/budBoard'
import { daysUntilDay } from '@/utils/cardDates'
import { formatShortDate } from '@/utils/date'

export interface DateChip {
  text: string
  tone: StatusTone
  icon: string
}

const TONE_ICONS: Record<StatusTone, string> = {
  error: 'mdi-alert-circle-outline',
  warning: 'mdi-clock-alert-outline',
  success: 'mdi-check-circle-outline',
  muted: 'mdi-calendar-blank-outline',
}

export function dateChip(
  card: Pick<CardSummary, 'due_at' | 'due_done' | 'start_at'>,
  now: Date,
  category: StageCategory | null = null,
): DateChip | null {
  if (card.due_at) {
    const date = formatShortDate(card.due_at)
    if (card.due_done || category === 'done') {
      return { text: `Done · ${date}`, tone: 'success', icon: TONE_ICONS.success }
    }
    if (category === 'canceled') {
      return { text: `Canceled · ${date}`, tone: 'muted', icon: TONE_ICONS.muted }
    }
    const tone = dueTone(daysUntilDay(card.due_at, now))
    const text = tone === 'error' ? `Overdue · ${date}` : `Due ${date}`
    return { text, tone, icon: TONE_ICONS[tone] }
  }
  if (card.start_at) {
    return { text: `Starts ${formatShortDate(card.start_at)}`, tone: 'muted', icon: TONE_ICONS.muted }
  }
  return null
}

/** Past its day reads as an error; due today or tomorrow as a warning. */
function dueTone(days: number): StatusTone {
  if (days < 0) return 'error'
  if (days <= 1) return 'warning'
  return 'muted'
}
