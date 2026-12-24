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

<!-- For a manager or HR: hand a check-in sent by mistake back to its
     writer. Shows nothing unless the server says the caller may. -->
<template>
  <div v-if="checkIn.can_reopen" class="reopen">
    <AppCallout v-if="problem" variant="error">{{ problem }}</AppCallout>
    <div class="reopen__row">
      <span class="reopen__hint">Sent by mistake? {{ who }} can change it once you reopen it.</span>
      <v-btn variant="tonal" color="primary" @click="confirming = true">Reopen</v-btn>
    </div>
    <AppConfirmDialog v-model="confirming" title="Reopen this check-in?" :body="`${who} can change it and send it again. Until then, only ${who} can read it.`" action="Reopen" :busy="busy" @confirm="reopen" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppCallout from '@/components/common/AppCallout.vue'
import AppConfirmDialog from '@/components/common/AppConfirmDialog.vue'
import { useCheckInsStore } from '@/stores/checkIns'
import type { CheckInRead } from '@/types/appraisal'
import { firstName } from '@/utils/appraisalReview'

const props = defineProps<{ checkIn: CheckInRead }>()
const emit = defineEmits<{ reopened: [] }>()
const store = useCheckInsStore()
const confirming = ref(false)
const busy = ref(false)
const problem = ref('')
const who = computed(() => firstName(props.checkIn.person_name, 'They'))

watch(() => props.checkIn.id, () => {
  confirming.value = false
  problem.value = ''
})

async function reopen(): Promise<void> {
  busy.value = true
  problem.value = (await store.reopen(props.checkIn.id)) ?? ''
  busy.value = false
  confirming.value = false
  if (!problem.value) emit('reopened')
}
</script>

<style scoped>
.reopen {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}
.reopen__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.reopen__hint {
  font-size: 13px;
  color: rgb(var(--v-theme-on-surface-variant));
}
</style>
