<script setup lang="ts">
import { watch } from 'vue'
import type { Ledger } from '@/types/api'
import { transaction } from '@/api/admin'
import { useAsync } from '@/composables/useAsync'
import AsyncState from '@/components/common/AsyncState.vue'
import HashValue from '@/components/common/HashValue.vue'

const props = defineProps<{ txHash?: string; ledger: Ledger }>()
const { data, error, loading, run } = useAsync(async () =>
  props.ledger === 'fisco' && props.txHash ? transaction(props.txHash) : null)
watch(() => [props.ledger, props.txHash], run, { immediate: true })
</script>
<template>
  <p v-if="ledger === 'local'">本地模拟账本无联盟链交易回执。</p>
  <AsyncState v-else :loading="loading" :error="error" :empty="!data" empty-title="暂无交易回执" @retry="run">
    <section v-if="data">
      <strong>区块 #{{ data.block_number }} · 交易{{ data.success ? '成功' : '失败' }}</strong>
      <HashValue label="交易哈希" :value="data.hash" />
      <HashValue label="合约地址" :value="data.contract" />
      <HashValue label="发起地址" :value="data.actor" />
      <details><summary>合约事件（{{ data.events.length }}）</summary><pre>{{ JSON.stringify(data.events, null, 2) }}</pre></details>
    </section>
  </AsyncState>
</template>
<style scoped>pre { white-space:pre-wrap; overflow-wrap:anywhere }</style>
