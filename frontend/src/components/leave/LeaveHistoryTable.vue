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

<!-- Profile Leave tab: the member's requests in a leave year, any status,
     with CSV export. No reasons: the same columns as the requests report.
     With canMarkLop (HR), leave can be marked as LOP or have the mark taken
     off, and days taken off without asking can be recorded as LOP. -->
<template>
  <section>
    <div class="d-flex align-center justify-space-between flex-wrap ga-3 mb-3">
      <h3 class="text-subtitle-2 font-weight-bold">Leave history</h3>
      <div class="d-flex align-center flex-wrap ga-3">
        <v-select v-model="year" :items="years" label="Leave year" v-bind="FIELD" />
        <v-select v-model="kind" :items="KIND_OPTIONS" label="Kind" clearable v-bind="FIELD" />
        <v-btn variant="text" size="small" prepend-icon="mdi-download" :loading="exporting" @click="exportCsv">
          Export CSV
        </v-btn>
        <v-btn v-if="canMarkLop" variant="tonal" size="small" prepend-icon="mdi-calendar-remove" @click="recording = true">
          Record LOP days
        </v-btn>
      </div>
    </div>
    <AppCallout v-if="history.error.value || exportError || lopError" variant="error" class="mb-3">
      {{ lopError || exportError || history.error.value }}
    </AppCallout>
    <v-card color="surface" rounded="lg" variant="outlined">
      <v-progress-linear v-if="history.loading.value" indeterminate color="primary" />
      <ReportRegisterTable :report="history.data.value" :show-employee="false" :show-actions="canMarkLop">
        <template #actions="{ row }">
          <v-menu v-if="markable(row)" location="bottom end">
            <template #activator="{ props: menu }">
              <v-btn
                v-bind="menu"
                icon="mdi-dots-horizontal"
                variant="text"
                size="small"
                :aria-label="`Options for leave ${formatDayRange(row.start_date, row.end_date)}`"
              />
            </template>
            <v-list density="compact" role="menu" aria-label="Leave options">
              <v-list-item v-if="row.marked_lop" title="Remove LOP" role="menuitem" @click="unmarking = row" />
              <v-list-item v-else title="Mark as LOP" role="menuitem" @click="marking = row" />
            </v-list>
          </v-menu>
        </template>
      </ReportRegisterTable>
    </v-card>
    <MarkLopDialog v-model="markOpen" :row="marking" :save="note => afterLop(history.markLop(marking!.request_id, note))" />
    <RecordLopDialog v-model="recording" :balances="balances" :save="body => afterLop(history.recordLop(body))" />
    <AppConfirmDialog
      v-model="unmarkOpen"
      title="Remove the LOP mark?"
      body="This leave will use their balance again. Any days the balance can't cover stay unpaid."
      action="Remove LOP"
      :busy="unmarkBusy"
      @confirm="unmark"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppCallout from '@/components/common/AppCallout.vue'
import AppConfirmDialog from '@/components/common/AppConfirmDialog.vue'
import MarkLopDialog from '@/components/leave/MarkLopDialog.vue'
import RecordLopDialog from '@/components/leave/RecordLopDialog.vue'
import ReportRegisterTable from '@/components/leave/reports/ReportRegisterTable.vue'
import { useMemberHistory } from '@/composables/useMemberHistory'
import type { Balance, LeaveKind } from '@/types/leave'
import type { RegisterRow } from '@/types/leaveReports'
import { formatDayRange } from '@/utils/leaveDates'
import { KIND_OPTIONS, leaveYearOptions } from '@/utils/leaveFilterOptions'

// currentYear: the member's current leave-year label, from their policy.
// balances: their leave types, for recording LOP days.
const props = withDefaults(
  defineProps<{ userId: string; currentYear: number; canMarkLop?: boolean; balances?: Balance[] }>(),
  { canMarkLop: false, balances: () => [] },
)
// Marking changes their balance, so the parent reloads it.
const emit = defineEmits<(e: 'changed') => void>()

const FIELD = { density: 'compact', variant: 'outlined', hideDetails: true, class: 'field' } as const
const years = computed(() => leaveYearOptions([props.currentYear]))

const history = useMemberHistory(() => props.userId)
const year = ref<number | null>(null)
const kind = ref<LeaveKind | null>(null)
const exporting = ref(false)
const exportError = ref('')

async function exportCsv(): Promise<void> {
  exporting.value = true
  exportError.value = (await history.exportCsv(year.value, kind.value)) ?? ''
  exporting.value = false
}

const marking = ref<RegisterRow | null>(null)
const unmarking = ref<RegisterRow | null>(null)
const recording = ref(false)
const unmarkBusy = ref(false)
const lopError = ref('')
const markOpen = computed({
  get: () => marking.value !== null,
  set: open => {
    if (!open) marking.value = null
  },
})
const unmarkOpen = computed({
  get: () => unmarking.value !== null,
  set: open => {
    if (!open) unmarking.value = null
  },
})

/** Leave HR can mark or unmark: pending or approved, with a type (as the API checks). */
function markable(row: RegisterRow): boolean {
  return row.kind === 'leave' && (row.status === 'pending' || row.status === 'approved')
}

/** After a change: reload the history and tell the parent. Passes the error through. */
async function afterLop(call: Promise<string | null>): Promise<string | null> {
  lopError.value = ''
  const failed = await call
  if (!failed) {
    emit('changed')
    await history.load(year.value, kind.value)
  }
  return failed
}

async function unmark(): Promise<void> {
  if (!unmarking.value) return
  unmarkBusy.value = true
  lopError.value = (await afterLop(history.unmarkLop(unmarking.value.request_id))) ?? ''
  unmarkBusy.value = false
  unmarking.value = null
}

watch([() => props.userId, year, kind], () => void history.load(year.value, kind.value), { immediate: true })
</script>

<style scoped>
.field {
  min-width: 150px;
  max-width: 200px;
}
</style>
