<script setup lang="ts">
import { ref } from 'vue'
import { ArrowLeftRight } from 'lucide-vue-next'
import type { Version } from '@/types/api'
import ChangeList from './ChangeList.vue'
import VersionBadge from './VersionBadge.vue'
// 版本历史按版本号降序排列，默认对照最近两版。
const props = defineProps<{ versions: Version[] }>()
defineEmits<{ close: [] }>()
const from = ref(props.versions[1].v), to = ref(props.versions[0].v)
function swap() {
  const previous = from.value
  from.value = to.value
  to.value = previous
}

</script>
<template>
  <el-dialog :model-value="true" title="版本对比" width="min(860px, 94vw)" align-center @close="$emit('close')">
    <section class="compare">
      <h2>{{ versions[0].title }}</h2>
      <div class="choices">
        <div>基准版本
          <el-select v-model="from" aria-label="基准版本">
            <el-option v-for="item in versions" :key="item.v" :value="item.v" :label="'V' + item.v" :disabled="item.v === to">
              <VersionBadge :version="item" />
            </el-option>
          </el-select>
        </div>
        <el-button circle aria-label="交换版本" title="交换版本" @click="swap"><ArrowLeftRight :size="16" /></el-button>
        <div>对照版本
          <el-select v-model="to" aria-label="对照版本">
            <el-option v-for="item in versions" :key="item.v" :value="item.v" :label="'V' + item.v" :disabled="item.v === from">
              <VersionBadge :version="item" />
            </el-option>
          </el-select>
        </div>
      </div>
      <ChangeList :id="versions[0].doc_id" :from="from" :to="to" />
    </section>
  </el-dialog>
</template>
<style scoped>
.compare { overflow-wrap:anywhere; line-height:1.7 }
h2 { color:var(--color-text); font-size:16px }
.choices { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); gap:12px; align-items:end; margin:16px 0 }
.choices .el-select { display:block; margin-top:4px }
.choices .el-button svg { margin:0 }
</style>
