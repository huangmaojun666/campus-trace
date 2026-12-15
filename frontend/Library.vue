<script setup>
import {ref} from 'vue'
const props=defineProps(['docs','busy'])
const emit=defineEmits(['change'])
const title=ref(''),org=ref('学生处'),body=ref(''),id=ref(''),file=ref()
const statuses={pending:'待审核',active:'生效中',expired:'已替换',revoked:'已废止',rejected:'已驳回'}
function select(){
  const row=props.docs.find(x=>x.id===id.value)
  title.value=row?.title||'';org.value=row?.org||'学生处'
}
function send(){
  const input=file.value.files[0]
  if(input?.size>2097152)return alert('文件上限 2 MiB')
  const reader=new FileReader()
  reader.onload=()=>emit('change','documents',{title:title.value,org:org.value,id:id.value||null,
    content:reader.result.split(',')[1],pdf:!!input?.name.toLowerCase().endsWith('.pdf')},
    ()=>{id.value='';select();body.value='';file.value.value=''})
  reader.readAsDataURL(input||new Blob([body.value]))
}
function review(d,action){
  if(confirm('确认操作《'+d.title+'》V'+d.v+' → '+statuses[action]+'？'))
    emit('change','documents/'+d.id+'/'+d.v+'/review',{action})
}
</script>
<template>
<label>模拟发布员 / 校级审核员</label><h1>文档与审核</h1>
<form @submit.prevent="send">
<select v-model="id" @change="select"><option value="">新建文档</option><option v-for="d in docs.filter((x,i)=>docs.findIndex(y=>y.id===x.id)===i)" :value="d.id">更新 · {{d.title}}（{{d.org}}）</option></select>
<select v-model="org" :disabled="!!id"><option v-for="o in ['学生处','教务处','计算机学院']">{{o}}</option></select>
<input placeholder="文件标题" v-model="title" :disabled="!!id" required maxlength="80">
<textarea rows="4" placeholder="粘贴制度正文，或选择文件（优先采用文件）" v-model="body"></textarea>
<input type="file" ref="file" accept=".txt,.md,.pdf"><button class="primary" :disabled="busy">提交审核</button>
</form>
<section><details v-for="d in docs" :key="d.id+d.v" :open="d.status==='pending'">
<summary>{{d.title}} · V{{d.v}}　<small>{{statuses[d.status]}} / {{d.valid?'校验通过':'校验失败'}}</small></summary>
<p>{{d.author}} · {{d.created}} UTC · {{d.reviewer||'尚未审核'}}</p>
<p class="answer">{{d.preview}}</p>
<code>登记 SHA-256　{{d.file_hash}}<br>当前 SHA-256　{{d.actual_hash}}<br>登记 Merkle Root　{{d.merkle}}<br>当前 Merkle Root　{{d.actual_root}}</code>
<template v-if="d.status==='pending'"><button :disabled="busy||!d.valid" @click="review(d,'active')">通过</button><button :disabled="busy" @click="review(d,'rejected')">驳回</button></template>
<button v-if="d.status==='active'" :disabled="busy" @click="review(d,'revoked')">废止</button>
</details></section>
</template>
