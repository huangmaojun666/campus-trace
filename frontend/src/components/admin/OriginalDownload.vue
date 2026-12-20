<script setup lang="ts">
import { ref } from 'vue'
import { downloadSource } from '@/api/student'
import { errorText } from '@/api/request'
import type { Version } from '@/types/api'

const props = defineProps<{ version: Version }>()
const busy = ref(false), error = ref('')
async function download() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await downloadSource(props.version) }
  catch (e) { error.value = errorText(e) }
  finally { busy.value = false }
}
</script>
<template>
  <span class="download">
    <el-button link type="primary" :loading="busy" @click="download">下载 V{{ version.v }} 原件</el-button>
    <small v-if="error" role="alert">{{ error }}</small>
  </span>
</template>
<style scoped>
.download { display:inline-block; vertical-align:middle }
small { display:block; max-width:24em; white-space:normal; overflow-wrap:anywhere; color:var(--color-danger); margin-top:4px }
</style>
