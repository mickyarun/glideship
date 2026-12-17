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

<!-- HR marks one leave as LOP: every day of it unpaid, whatever the
     balance. The note goes to the person. -->
<template>
  <v-dialog :model-value="modelValue" max-width="480" @update:model-value="emit('update:modelValue', $event)">
    <v-card class="pa-0">
      <div class="d-flex align-center justify-space-between pa-6 pb-2">
        <h2 class="text-h6 font-weight-bold">Mark as LOP</h2>
        <v-btn icon="mdi-close" variant="text" size="small" aria-label="Close" @click="close" />
      </div>
      <v-form class="px-6 d-flex flex-column ga-3" @submit.prevent="submit">
        <p v-if="row" class="text-body-2">
          {{ formatDayRange(row.start_date, row.end_date) }} ({{ pluralDays(toNumber(row.days)) }}) will be unpaid.
          It won't use their leave balance.
        </p>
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
        <v-btn color="primary" :loading="saving" :disabled="!valid" @click="submit">Mark as LOP</v-btn>
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppCallout from '@/components/common/AppCallout.vue'
import type { RegisterRow } from '@/types/leaveReports'
import { pluralDays, toNumber } from '@/utils/leave'
import { formatDayRange } from '@/utils/leaveDates'

const MIN_NOTE = 3

const props = defineProps<{
  modelValue: boolean
  row: RegisterRow | null
  save: (note: string) => Promise<string | null>
}>()
const emit = defineEmits<(e: 'update:modelValue', value: boolean) => void>()

const field = { variant: 'outlined', density: 'compact', hideDetails: 'auto' } as const
const note = ref('')
const saving = ref(false)
const error = ref('')
const valid = computed(() => note.value.trim().length >= MIN_NOTE)

watch(
  () => props.modelValue,
  open => {
    if (!open) return
    note.value = ''
    error.value = ''
  },
)

function close(): void {
  emit('update:modelValue', false)
}

async function submit(): Promise<void> {
  if (!valid.value) return
  saving.value = true
  error.value = (await props.save(note.value.trim())) ?? ''
  saving.value = false
  if (!error.value) close()
}
</script>
