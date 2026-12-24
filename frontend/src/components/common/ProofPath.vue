<script setup lang="ts">
import type { Proof } from '@/types/api'
defineProps<{proof:Proof; registered?:string}>()
function short(hash:string) { return hash.length > 18 ? hash.slice(0,8)+'…'+hash.slice(-6) : hash }
</script>
<template>
  <div class="proof-graph" :class="{warn:!proof.proof_ok || registered && registered !== proof.root}">
    <strong>第 {{ proof.chunk }} 段 · 叶节点</strong>
    <code>{{ short(proof.leaf) }}</code>
    <div v-for="(step,i) in proof.path" :key="i" class="level">
      <span>第 {{ i+1 }} 层合并</span>
      <small :class="{left:step.side==='left'}">{{ step.side==='left'?'左侧':'右侧' }}节点<br>{{ short(step.hash) }}</small>
    </div>
    <b>证明根</b><code>{{ short(proof.root) }}</code>
    <span v-if="registered">与登记根{{ registered===proof.root?'一致':'不一致' }}</span>
  </div>
</template>
<style scoped>
.proof-graph{text-align:center;color:#155b4d;background:#f0f8f4;border-radius:12px;padding:15px 4px;margin:14px 0;font-size:13px;overflow-wrap:anywhere}
.warn{background:#fff6e9;color:#904c10}
code{display:block;margin:4px 0}
.level{display:grid;grid-template-columns:1fr 1fr 1fr;align-items:center;min-height:70px}
.level span{grid-column:2;grid-row:1}
.level span:before,.level span:after{content:'↓';display:block;font-size:16px}
.level small{grid-column:3;grid-row:1;color:#485f58;border-left:2px solid #99b7ae}
.level .left{grid-column:1;border:0;border-right:2px solid #99b7ae}
</style>
