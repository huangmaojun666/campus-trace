<script setup lang="ts">
import { computed, ref } from 'vue'
import { Server, Radio } from 'lucide-vue-next'
import type { ChainNode } from '@/api/admin'
const props = defineProps<{ nodes: ChainNode[] }>()
const focus = ref('')
const selected = computed(() => props.nodes.find(n => n.id === focus.value))
const points = computed(() => {
  const sorted = [...props.nodes].sort((a,b) => a.org_name.localeCompare(b.org_name) || a.id.localeCompare(b.id))
  const rows = Math.ceil(sorted.length / 2)
  return sorted.map((node,i) => ({
    node, x: sorted.length === 1 ? 50 : i < rows ? 23 : 77,
    y: 100 * ((i % rows) + .5) / (i < rows ? rows : sorted.length - rows),
  }))
})
const links = computed(() => points.value.flatMap((a,i) => points.value.slice(i+1)
  .filter(b => a.node.peers.includes(b.node.id) || b.node.peers.includes(a.node.id))
  .map(b => ({a,b, live:a.node.online && b.node.online, related: !selected.value || [a.node,b.node].includes(selected.value)}))))
</script>
<template>
  <div class="topology" :style="{height: Math.max(180, Math.ceil(nodes.length/2)*106)+'px'}">
    <svg aria-hidden="true" width="100%" height="100%">
      <line v-for="({a,b,live,related},i) in links" :key="i"
        :x1="a.x+'%'" :x2="b.x+'%'" :y1="a.y+'%'" :y2="b.y+'%'"
        :stroke="live ? '#359886' : '#b48255'" :opacity="related ? 1 : .15" stroke-width="1.6" :stroke-dasharray="live ? 'none' : '4 4'" />
    </svg>
    <button v-for="{node:n,x,y} in points" :key="n.id" :style="{left:x+'%',top:y+'%'}"
      :aria-pressed="focus === n.id" :class="{offline:!n.online}" :title="n.id+' · '+n.org_name"
      @click="focus=focus===n.id?'':n.id">
      <Server :size="18"/><b>{{ n.org_name }}</b>
      <small>{{ n.id.length > 9 ? '…'+n.id.slice(-6) : n.id }} · {{ n.online ? '在线' : '离线' }}</small>
    </button>
  </div>
  <div class="map-caption"><Radio :size="16"/>
    <span v-if="selected">{{ selected.id }} · 高度 {{ selected.height < 0 ? '未知' : '#'+selected.height }} · 已连接 {{ selected.peers.join('、') || '无' }}</span>
    <span v-else>本页 {{ links.length }} 对连接 · 选择节点查看高度与邻接节点</span>
  </div>
</template>
<style scoped>
.topology{position:relative;background:radial-gradient(#cfe0da 1px,transparent 1px) 0 0/15px 15px,#f5faf7;border-radius:10px}
button{position:absolute;transform:translate(-50%,-50%);width:min(40%,164px);display:grid;grid-template-columns:auto minmax(0,1fr);text-align:left;align-items:center;gap:3px 9px;padding:11px 13px;background:white;color:#10574c;border:1px solid #9bcaba;box-shadow:0 4px 10px #1642330d;border-radius:10px}
button:is(:hover,[aria-pressed=true]){outline:2px solid currentColor;background:#effbf6}
button.offline{color:#964e17;border-color:#e8b18b}
b,small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
small{grid-column:1/-1;font-size:12px}
.map-caption{display:flex;align-items:center;gap:8px;color:#4a6860;font-size:13px;margin-top:12px;overflow-wrap:anywhere}
.map-caption svg{flex:none}
</style>
