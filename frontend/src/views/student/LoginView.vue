<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { isMock } from '@/config'
import { errorText } from '@/api/request'
import { landing, safeRedirect } from '@/router/access'
import AppIcon from '@/components/common/AppIcon.vue'
const auth = useAuthStore(), router = useRouter(), route = useRoute()
const username = ref(''), password = ref(''), registering = ref(false), busy = ref(false), error = ref('')
async function submit() {
  if (busy.value) return
  error.value = ''
  if (!username.value.trim() || !password.value) { error.value = '请填写用户名和密码'; return }
  if (registering.value && password.value.length < 8) { error.value = '注册密码至少 8 个字符'; return }
  busy.value = true
  try {
    await auth.login({ username: username.value.trim(), password: password.value }, registering.value)
    await router.replace(safeRedirect(route.query.redirect, landing(auth.user?.role)))
  } catch (reason) { error.value = errorText(reason) }
  finally { busy.value = false; password.value = '' }
}
function switchForm() { registering.value = !registering.value; error.value = ''; password.value = '' }
</script>
<template>
  <div class="login-page"><section class="login-story"><div class="brand light"><span class="brand-mark"><AppIcon name="layers" :size="28" /></span><span><strong>知源.</strong><small>校园可信知识库</small></span></div><div class="login-story-main"><span class="story-kicker">KNOWLEDGE, WITH A SOURCE.</span><h1>让每一个答案，<br>都能找到来处<span>。</span></h1><p>连接校园制度与智能问答，<br>从可靠的知识出发，走向有据可查的答案。</p><div class="evidence-illustration" aria-hidden="true"><div class="illustration-label"><AppIcon name="file" :size="18" />校园制度原文<span>01</span></div><div class="illustration-lines"><i /><i /><i /></div><div class="illustration-path"><span /><span /><span /></div><div class="illustration-proof"><span class="proof-circle"><AppIcon name="shield" :size="24" /></span><div><strong>来源可核验</strong><small>版本 · 摘要 · 发布机构</small></div><AppIcon name="link" :size="20" /></div></div></div><div class="story-bottom"><span>联盟链 × 检索增强生成</span><span>课程研究原型 / 2026</span></div></section>
    <section class="login-form-area"><div class="login-form-wrap"><span class="eyebrow">WELCOME TO ZHIYUAN</span><h2>{{ registering ? '创建学生账号' : '欢迎回到知源' }}</h2><p class="muted">{{ registering ? '注册后即可查询校园制度与可信来源。' : '登录后，开始你的校园制度问答。' }}</p><div v-if="route.query.expired" class="notice warning">登录已过期，请重新登录。</div><div v-if="route.query.service" class="notice warning">身份服务暂不可用，请确认后端已启动后登录重试。</div><div v-if="isMock" class="notice">Mock 演示：学生账号任意填写；管理端使用 admin、publisher 或 reviewer。密码任意非空，仅用于本地演示。</div>
      <form @submit.prevent="submit"><label class="form-field"><span>用户名</span><el-input v-model="username" aria-label="用户名" autocomplete="username" placeholder="输入你的用户名" maxlength="120" :disabled="busy" /></label><label class="form-field"><span>密码</span><el-input v-model="password" aria-label="密码" type="password" show-password :autocomplete="registering ? 'new-password' : 'current-password'" :placeholder="registering ? '至少 8 个字符' : '输入登录密码'" maxlength="256" :disabled="busy" /></label><p v-if="error" class="form-error" role="alert">{{ error }}</p><el-button class="login-submit" type="primary" native-type="submit" :loading="busy">{{ registering ? '注册并登录' : '登 录' }}<AppIcon name="arrow" :size="18" /></el-button></form><p class="login-switch">{{ registering ? '已经有账号？' : '第一次使用？' }}<button class="text-link" :disabled="busy" @click="switchForm">{{ registering ? '返回登录' : '注册学生账号' }}</button></p><div class="login-fineprint"><AppIcon name="shield" :size="17" /><p>学生可自主注册。发布员、审核员与管理员账号由管理员配置。</p></div></div><p class="login-copyright">知源 · 基于联盟链的可信 RAG 知识库问答系统</p></section></div>
</template>
