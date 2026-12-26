<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { roleLabels } from '@/utils/format'
import { errorText } from '@/api/request'
import { landing } from '@/router/access'
import AppIcon from '@/components/common/AppIcon.vue'
const auth = useAuthStore(), route = useRoute(), router = useRouter()
const origin = sessionStorage.getItem('zhiyuan.preview.from')
const previewFrom = auth.user?.role !== 'student' && origin?.startsWith('/admin/') ? origin : ''
const menuOpen = ref(false)
const newChatKey = ref(Date.now())
watch(() => route.fullPath, () => { menuOpen.value = false })
async function logout() { try { await auth.logout() } catch (error) { ElMessage.warning(errorText(error) + '，本机会话已清理') } finally { await router.replace('/login') } }
</script>
<template>
  <div class="app-shell">
    <div v-if="menuOpen" class="sidebar-scrim" @click="menuOpen = false" />
    <aside class="sidebar" :class="{ open: menuOpen }">
      <RouterLink to="/ask" class="brand"><span class="brand-mark"><AppIcon name="layers" :size="27" /></span><span><strong>知源<span class="brand-dot">.</span></strong><small>校园可信知识库</small></span></RouterLink>
      <div class="sidebar-main"><RouterLink :to="{ path: '/ask', query: { new: newChatKey } }" class="new-chat" @click="newChatKey = Date.now()"><AppIcon name="plus" :size="18" />开启新问答<AppIcon name="up" :size="16" /></RouterLink><p class="nav-label">我的工作空间</p><nav aria-label="主导航"><RouterLink to="/ask"><AppIcon name="ask" />智能问答<span class="nav-current" /></RouterLink><RouterLink to="/chats"><AppIcon name="history" />历史会话</RouterLink><RouterLink to="/library"><AppIcon name="library" />知识库浏览</RouterLink><RouterLink v-if="auth.user?.role !== 'student'" :to="landing(auth.user?.role)"><AppIcon name="dashboard" />管理工作台</RouterLink></nav>
        <div class="trust-note"><span class="trust-icon"><AppIcon name="shield" :size="22" /></span><h3>每一个回答，有据可查。</h3><p>从制度原文到来源核验，<br>让知识的来处清晰可见。</p><span class="trust-mini">检索 → 校验 → 引用</span></div>
      </div>
      <div class="sidebar-bottom"><div class="user-avatar">{{ auth.user?.display_name.slice(0, 1) }}</div><div class="user-info"><strong>{{ auth.user?.display_name }}</strong><small>{{ auth.user ? roleLabels[auth.user.role] : '' }}工作空间</small></div><button class="icon-button" aria-label="退出登录" @click="logout"><AppIcon name="logout" :size="18" /></button></div>
    </aside>
    <div class="workspace"><header class="workspace-header"><button class="icon-button mobile-menu" aria-label="展开导航" @click="menuOpen = !menuOpen"><AppIcon name="menu" /></button><div class="breadcrumbs">工作空间<AppIcon name="chevron" :size="14" /><strong>{{ route.meta.title }}</strong></div><div class="header-right"><el-button v-if="previewFrom" plain size="small" @click="router.push(previewFrom)">← 返回{{ router.resolve(previewFrom).meta.title || '管理端' }}</el-button><template v-else><span class="header-course">联盟链 × RAG</span><span class="header-divider" /><span class="small muted">校园制度助手</span></template></div></header><main id="main-content" class="page-content"><RouterView :key="route.path === '/library' ? route.path : route.fullPath" /></main><footer class="workspace-footer"><AppIcon name="shield" :size="14" />有来源，可追溯。请结合现行原文核对回答。<span>知源 · 课程研究原型</span></footer></div>
  </div>
</template>
