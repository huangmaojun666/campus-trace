<script setup>
import {ref,onMounted} from 'vue'
import Library from './Library.vue'
const page=ref(0), docs=ref([]), ledger=ref('连接中'), error=ref(''), busy=ref(false)
const question=ref(''), result=ref(null), asked=ref('')
const examples=['奖学金申请条件是什么？','请假超过几天需要审批？','实验室开放时间']
async function api(path,body){
  const response=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
  const data=await response.json()
  if(!response.ok) throw Error(typeof data.detail==='string'?data.detail:'请检查输入内容')
  return data
}
async function run(fn){
  error.value='';busy.value=true
  try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}
}
async function refresh(){
  const d=await api('documents')
  docs.value=d.items;ledger.value=d.ledger
}
function ask(){
  if(busy.value||question.value.trim().length<2)return
  asked.value=question.value.trim();result.value=null
  run(async()=>{result.value=await api('ask',{question:asked.value})})
}
function change(path,body,done){
  run(async()=>{await api(path,body);result.value=null;await refresh();done?.()})
}
onMounted(()=>run(refresh))
</script>
<template>
<header><strong><b>知</b> 知源</strong><nav><button v-for="(s,i) in ['制度问答','文档与审核']" :class="{on:i===page}" @click="page=i">{{s}}</button></nav><small>● {{ledger}}</small></header>
<main>
<p v-if="error" role="alert">{{error}}</p>
<template v-if="!page">
<label>校园制度库　/　{{docs.filter(d=>d.valid&&d.status==='active').length}} 份有效文件</label>
<h1>你想了解哪项校园制度？</h1>
<form class="search" @submit.prevent="ask"><input aria-label="问题" v-model="question" placeholder="输入问题，查找条文和出处…" minlength="2" maxlength="300" required><button class="primary" :disabled="busy">{{busy?'查询中':'提问 ↗'}}</button></form>
<div class="examples"><button v-for="q in examples" @click="question=q;ask()">{{q}}</button></div>
<section v-if="result">
<label>{{result.mode}}　/　{{asked}}</label><p class="answer">{{result.answer}}</p>
<details v-for="(s,i) in result.sources">
<summary>[{{i+1}}] {{s.title}} · V{{s.v}}　<small>✓ 校验通过</small></summary>
<p>{{s.org}} · 第 {{s.chunk}} 段 · {{s.reviewer}} 已审核</p><p>{{s.text}}</p>
<code>SHA-256　{{s.file_hash}}<br>Merkle Root　{{s.merkle}}</code>
</details></section>
<section v-else><label>可查询的制度</label><p v-for="d in docs.filter(x=>x.status==='active'&&x.valid)">{{d.title}}　<small>{{d.org}} · V{{d.v}}</small></p></section>
</template>
<Library v-else :docs="docs" :busy="busy" @change="change"/>
<footer>课程原型 · 预置条文均为虚构示例。校验仅说明内容与登记记录一致。</footer>
</main>
</template>
