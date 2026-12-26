<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Blocks, Network, FlaskConical, Layers, Library, LayoutDashboard, Users, ScrollText, FileText, ArrowUpRight, LogOut } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { errorText } from '@/api/request'
import { roleLabels } from '@/utils/format'
import './admin.css'

const auth = useAuthStore(), router = useRouter()
async function logout() {
  try { await auth.logout() }
  catch (error) { ElMessage.warning(errorText(error) + '，本机会话已清理') }
  finally { await router.replace('/login') }
}
</script>
<template>
  <div class="admin-shell">
    <aside class="admin-sidebar">
      <div class="brand light"><span class="brand-mark"><Layers /></span><span><strong>知源.</strong><small>校园可信知识库</small></span></div>
      <nav aria-label="管理导航">
        <template v-if="auth.hasRole(['admin'])">
          <RouterLink to="/admin/overview"><LayoutDashboard />管理概览</RouterLink>
          <RouterLink to="/admin/users"><Users />账号与机构</RouterLink>
          <RouterLink to="/admin/audit-logs"><ScrollText />审计日志</RouterLink>
          <RouterLink to="/admin/experiments"><FlaskConical />实验对比</RouterLink>
        </template>
        <RouterLink v-if="auth.hasRole(['publisher','admin'])" to="/admin/kb"><Library />知识库管理</RouterLink>
        <RouterLink to="/admin/chain"><Blocks />链浏览器</RouterLink>
        <RouterLink v-if="auth.hasRole(['admin'])" to="/admin/nodes"><Network />节点状态</RouterLink>
        <RouterLink to="/admin/documents"><FileText />文档管理</RouterLink>
        <RouterLink v-if="auth.hasRole(['reviewer'])" to="/admin/reviews"><ScrollText />文档审核</RouterLink>
        <RouterLink to="/ask"><ArrowUpRight />学生端预览</RouterLink>
      </nav>
      <div v-if="auth.user" class="admin-profile">
        <div><strong>{{ auth.user.display_name }}</strong><small>{{ roleLabels[auth.user.role] }}</small></div>
        <button aria-label="退出登录" @click="logout"><LogOut :size="18" /></button>
      </div>
    </aside>
    <main class="admin-workspace"><RouterView :key="$route.fullPath" /></main>
  </div>
</template>
