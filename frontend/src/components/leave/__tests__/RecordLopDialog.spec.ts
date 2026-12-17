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

import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import RecordLopDialog from '../RecordLopDialog.vue'
import type { Balance, RecordLop } from '@/types/leave'

const BALANCES = [{ leave_type: { id: 'casual', name: 'Casual' } }] as Balance[]

// Fields that keep v-model and show their label, and buttons that honour
// disabled: enough to fill the form in like HR would.
const field = (tag: string) => ({
  props: ['modelValue', 'label'],
  emits: ['update:modelValue'],
  template:
    `<label>{{ label }}<${tag} :value="modelValue" ` +
    `@input="$emit('update:modelValue', $event.target.value)" /></label>`,
})
const stubs = {
  'v-dialog': { template: '<div><slot /></div>' },
  'v-card': { template: '<div><slot /></div>' },
  'v-form': { template: '<form><slot /></form>' },
  'v-select': field('input'),
  'v-text-field': field('input'),
  'v-textarea': field('textarea'),
  'v-btn': {
    props: ['disabled'],
    emits: ['click'],
    template: '<button type="button" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  AppCallout: { template: '<div class="callout"><slot /></div>' },
}

async function open(save: (body: RecordLop) => Promise<string | null>) {
  const wrapper = mount(RecordLopDialog, {
    props: { modelValue: false, balances: BALANCES, save },
    global: { stubs },
  })
  await wrapper.setProps({ modelValue: true })
  return wrapper
}

function input(wrapper: Awaited<ReturnType<typeof open>>, label: string) {
  const found = wrapper.findAll('label').find(l => l.text().startsWith(label))
  if (!found) throw new Error(`No "${label}" field`)
  return found.find('input, textarea')
}

function recordButton(wrapper: Awaited<ReturnType<typeof open>>) {
  const found = wrapper.findAll('button').find(b => b.text() === 'Record days')
  if (!found) throw new Error('No "Record days" button')
  return found
}

describe('RecordLopDialog', () => {
  it('waits for a note, then sends one day with its part of the day', async () => {
    const save = vi.fn(async () => null)
    const wrapper = await open(save)
    await input(wrapper, 'From').setValue('2026-12-14')
    expect(recordButton(wrapper).attributes('disabled')).toBeDefined()
    await input(wrapper, 'Part of the day').setValue('first_half')
    await input(wrapper, 'Why is it unpaid?').setValue('  Did not turn up  ')
    await recordButton(wrapper).trigger('click')
    await flushPromises()
    expect(save).toHaveBeenCalledOnce()
    expect(save).toHaveBeenCalledWith({
      leave_type_id: 'casual',
      start_date: '2026-12-14',
      end_date: '2026-12-14',
      half_day: 'first_half',
      note: 'Did not turn up',
    })
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
  })

  it('drops the half day for more than one day and keeps the error open', async () => {
    const save = vi.fn(async () => 'They already have leave on some of these days.')
    const wrapper = await open(save)
    await input(wrapper, 'From').setValue('2026-12-14')
    await input(wrapper, 'Part of the day').setValue('second_half')
    await input(wrapper, 'To').setValue('2026-12-15')
    expect(wrapper.findAll('label').some(l => l.text().startsWith('Part of the day'))).toBe(false)
    await input(wrapper, 'Why is it unpaid?').setValue('No-show')
    await recordButton(wrapper).trigger('click')
    await flushPromises()
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ end_date: '2026-12-15', half_day: 'none' }))
    expect(wrapper.find('.callout').text()).toContain('already have leave')
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })
})
