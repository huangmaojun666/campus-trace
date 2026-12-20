<script setup lang="ts">
import { isMock, environmentLabel } from '@/config'
const scenario = sessionStorage.getItem('zhiyuan.mock.scenario') || 'normal'
function change(event: Event) { sessionStorage.setItem('zhiyuan.mock.scenario', (event.target as HTMLSelectElement).value); window.location.reload() }
</script>
<template>
  <div class="environment-bar" :class="{ mock: isMock }">
    <span><i class="status-dot" />{{ environmentLabel }}<span class="environment-note"> · 本地模拟不代表真实联盟链</span></span>
    <label v-if="isMock" class="scenario-switch">演示场景
      <select aria-label="演示场景" :value="scenario" @change="change">
        <option value="normal">正常 · V1 生效</option><option value="revised">换版 · V2 生效</option><option value="refused">无依据 · 拒答</option><option value="unavailable">断链 · 暂不可核验</option><option value="empty">空数据</option><option value="error">服务失败</option><option value="processing">待确认</option><option value="stream-error">流式生成失败</option>
      </select>
    </label>
  </div>
</template>
