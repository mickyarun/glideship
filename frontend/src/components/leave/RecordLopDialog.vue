<!--
 * Copyright 2025-2026 Arun Rajkumar
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 -->

<!-- HR records days someone took off without asking. They're saved as
     approved leave, all LOP, so the balance doesn't move. Only days before
     today (the API refuses today). The note goes to the person. -->
<template>
  <v-dialog :model-value="modelValue" max-width="480" @update:model-value="emit('update:modelValue', $event)">
    <v-card class="pa-0">
      <div class="d-flex align-center justify-space-between pa-6 pb-2">
        <h2 class="text-h6 font-weight-bold">Record LOP days</h2>
        <v-btn icon="mdi-close" variant="text" size="small" aria-label="Close" @click="close" />
      </div>
      <v-form class="px-6 d-flex flex-column ga-3" @submit.prevent="submit">
        <p class="text-body-2 text-medium-emphasis">
          For days they took off without asking, up to yesterday. These days are unpaid and won't use their
          balance.
        </p>
        <v-select v-model="typeId" :items="typeItems" label="Leave type" v-bind="field" />
        <div class="d-flex ga-3">
          <v-text-field v-model="start" label="From" type="date" :max="yesterday" v-bind="field" />
          <v-text-field v-model="end" label="To" type="date" :min="start" :max="yesterday" v-bind="field" />
        </div>
        <v-select v-if="oneDay" v-model="halfDay" :items="HALF_DAY_ITEMS" label="Part of the day" v-bind="field" />
        <v-textarea
          v-model="note"
          label="Why is it unpaid?"
          hint="They'll see this note."
          persistent-hint
          rows="2"
          auto-grow
          counter="500"
          maxlength="500"
          v-bind="field"
        />
        <AppCallout v-if="error" variant="error">{{ error }}</AppCallout>
      </v-form>
      <div class="d-flex justify-end ga-2 pa-6 pt-4">
        <v-btn variant="text" @click="close">Cancel</v-btn>
        <v-btn color="primary" :loading="saving" :disabled="!valid" @click="submit">Record days</v-btn>
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppCallout from '@/components/common/AppCallout.vue'
import type { Balance, HalfDay, RecordLop } from '@/types/leave'
import { HALF_DAY_LABELS } from '@/utils/leave'
import { addDays } from '@/utils/leaveDates'

const MIN_NOTE = 3
const HALF_DAY_ITEMS = (Object.keys(HALF_DAY_LABELS) as HalfDay[]).map(value => ({
  title: HALF_DAY_LABELS[value],
  value,
}))

const props = defineProps<{
  modelValue: boolean
  balances: Balance[]
  save: (body: RecordLop) => Promise<string | null>
}>()
const emit = defineEmits<(e: 'update:modelValue', value: boolean) => void>()

const field = { variant: 'outlined', density: 'compact', hideDetails: 'auto' } as const
const today = new Date().toLocaleDateString('en-CA') // YYYY-MM-DD, local
const yesterday = addDays(today, -1)
const typeId = ref<string | null>(null)
const start = ref('')
const end = ref('')
const halfDay = ref<HalfDay>('none')
const note = ref('')
const saving = ref(false)
const error = ref('')

const typeItems = computed(() =>
  props.balances.map(b => ({ title: b.leave_type.name, value: b.leave_type.id })),
)
const oneDay = computed(() => !!start.value && start.value === end.value)
const valid = computed(
  () =>
    !!typeId.value &&
    !!start.value &&
    !!end.value &&
    start.value <= end.value &&
    end.value <= yesterday &&
    note.value.trim().length >= MIN_NOTE,
)

// A half day only makes sense for one day.
watch(oneDay, single => {
  if (!single) halfDay.value = 'none'
})
// Picking a first day fills the last day, the usual case being one day.
watch(start, value => {
  if (value && (!end.value || end.value < value)) end.value = value
})

watch(
  () => props.modelValue,
  open => {
    if (!open) return
    typeId.value = props.balances[0]?.leave_type.id ?? null
    start.value = ''
    end.value = ''
    halfDay.value = 'none'
    note.value = ''
    error.value = ''
  },
)

function close(): void {
  emit('update:modelValue', false)
}

async function submit(): Promise<void> {
  if (!valid.value || !typeId.value) return
  saving.value = true
  error.value =
    (await props.save({
      leave_type_id: typeId.value,
      start_date: start.value,
      end_date: end.value,
      half_day: oneDay.value ? halfDay.value : 'none',
      note: note.value.trim(),
    })) ?? ''
  saving.value = false
  if (!error.value) close()
}
</script>
