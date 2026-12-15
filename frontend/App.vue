<script setup>
import {ref,onMounted} from 'vue'
import Library from './Library.vue'
const page=ref(0), docs=ref([]), ledger=ref('连接中'), error=ref(''), busy=ref(false)
const question=ref(''), result=ref(null), asked=ref('')
const examples=['奖学金申请条件是什么？','请假超过几天需要审批？','实验室开放时间']
const user=ref(null), registering=ref(false), displayName=ref(''), confirmPassword=ref(''), username=ref(''), password=ref(''), org=ref('')
const roles={student:'学生',publisher:'发布员',reviewer:'审核员',admin:'管理员'}
function clearSession(){
  sessionStorage.removeItem('access_token')
  user.value=null;docs.value=[];result.value=null;question.value='';page.value=0;org.value=''
}
async function api(path,body){
  const headers={'Content-Type':'application/json'}
  const token=sessionStorage.getItem('access_token')
  if(token) headers.Authorization='Bearer '+token
  const response=await fetch('/api/'+path,{headers,method:body?'POST':'GET',body:JSON.stringify(body)})
  const data=await response.json()
  if(response.status===401) clearSession()
  if(!response.ok) throw Error(data.message||data.detail||'请检查输入内容')
  return data
}
async function enter(identity){
  if(identity.role==='publisher'){
    let n=1
    while(true){
      const list=await api('v1/orgs?size=100&page='+n)
      const own=list.items.find(o=>o.id===identity.org_id)
      if(own){org.value=own.name;break}
      if(n++*100>=list.total) throw Error('未找到所属机构')
    }
  }
  await refresh()
  user.value=identity
}
function switchForm(){
  registering.value=!registering.value
  error.value=password.value=confirmPassword.value=''
}
function login(){
  if(busy.value)return
  run(async()=>{
    const body={username:username.value.trim(), password:password.value}
    if(registering.value){
      if(password.value!==confirmPassword.value)throw Error('两次输入的密码不一致')
      body.display_name=displayName.value.trim()
    }
    const session=await api(registering.value?'v1/auth/register':'v1/auth/login',body)
    password.value=confirmPassword.value=displayName.value=''
    registering.value=false
    sessionStorage.setItem('access_token',session.access_token)
    await enter(session.user)
  })
}
function logout(){
  run(async()=>{try{await api('v1/auth/logout',{})}finally{clearSession()}})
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
onMounted(()=>run(async()=>{
  if(sessionStorage.getItem('access_token')) await enter(await api('v1/auth/me'))
}))
</script>
<template>
<header><strong><b>知</b> 知源</strong><nav v-if="user"><button v-for="(s,i) in (user.role==='student'?['制度问答']:['制度问答','文档与审核'])" :class="{on:i===page}" @click="page=i">{{s}}</button></nav><small v-if="user">{{user.display_name}} · {{roles[user.role]}} · {{ledger}} <button :disabled="busy" @click="logout">退出</button></small></header>
<main>
<p v-if="error" role="alert">{{error}}</p>
<template v-if="!user">
<form class="auth" @submit.prevent="login">
<h1>{{registering?'注册学生账号':'登录知源'}}</h1>
<label>用户名<input v-model="username" autocomplete="username" maxlength="120" required></label>
<label v-if="registering">姓名<input v-model="displayName" autocomplete="name" maxlength="120" required></label>
<label>密码<input type="password" v-model="password" :autocomplete="registering?'new-password':'current-password'"
  :minlength="registering?8:1" maxlength="256" :placeholder="registering?'至少 8 个字符':''" required></label>
<label v-if="registering">确认密码<input type="password" v-model="confirmPassword" autocomplete="new-password" maxlength="256" required></label>
<button class="primary" :disabled="busy">{{registering?'注册并登录':'登录'}}</button>
<button type="button" :disabled="busy" @click="switchForm">{{registering?'已有账号？返回登录':'还没有账号？注册学生账号'}}</button>
</form>
</template>
<template v-else-if="!page">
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
<Library v-else :role="user.role" :org-name="org" :docs="docs" :busy="busy" @change="change"/>
<footer>校验仅说明内容与登记记录一致。</footer>
</main>
</template>
