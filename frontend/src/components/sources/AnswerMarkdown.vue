<script setup lang="ts">
import { computed } from 'vue'
import { renderAnswer } from '@/utils/markdown'

const props = withDefaults(defineProps<{ text: string; sourceCount?: number }>(), { sourceCount: 0 })
const emit = defineEmits<{ source: [index: number] }>()
const html = computed(() => {
  return renderAnswer(props.text, props.sourceCount)
})
function click(event: MouseEvent) {
  const button = (event.target as Element).closest<HTMLButtonElement>('button[data-citation]')
  if (!button) return
  const index = Number(button.dataset.citation)
  if (Number.isInteger(index) && index >= 0 && index < props.sourceCount) emit('source', index)
}
</script>
<template><div class="answer-body answer-markdown" @click="click" v-html="html" /></template>
<style>
.answer-markdown { white-space: normal; overflow-wrap: anywhere; }
.answer-markdown p + p,.answer-markdown ul,.answer-markdown ol { margin-top: 12px; }
.answer-markdown h1,.answer-markdown h2,.answer-markdown h3 { font-size: 1.15em; margin: 16px 0 8px; }
.answer-markdown pre { background: #f0f4f1; padding: 14px; border-radius: 8px; overflow-x: auto; max-width: 100%; white-space: pre; }
.answer-markdown code { font-family: Consolas,monospace; font-size: .92em; }
.answer-markdown table { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; margin: 12px 0; }
.answer-markdown th,.answer-markdown td { border: 1px solid var(--color-border); padding: 7px 12px; }
.answer-markdown blockquote { border-left: 3px solid #b8d2c3; margin: 12px 0; padding-left: 14px; }
.answer-markdown a { color: var(--color-primary); text-decoration: underline; }
.inline-citation { border: 1px solid #d7e5d7; background: #eef5eb; color: var(--color-primary); padding: 0 5px; margin: 0 3px; border-radius: 4px; font-size: .9em; line-height: 1.5; }
</style>
