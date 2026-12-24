import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { ElButton, ElInput, ElSelect, ElOption, ElCheckbox, ElDrawer, ElDialog, ElTag, ElSkeleton, ElMessage } from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import { router } from './router'
import { configureRequest, errorText } from './api/request'
import { useAuthStore } from './stores/auth'
import './styles/tokens.css'
import './styles/global.css'
import './styles/workspace.css'

const app = createApp(App).use(createPinia())
for (const component of [ElButton, ElInput, ElSelect, ElOption, ElCheckbox, ElDrawer, ElDialog, ElTag, ElSkeleton]) app.component(component.name!, component)
configureRequest({
  unauthorized() {
    const redirect = router.currentRoute.value.fullPath
    useAuthStore().clear()
    if (router.currentRoute.value.path !== '/login') void router.replace({ path: '/login', query: { redirect, expired: '1' } })
  },
  forbidden(error) { ElMessage.error(errorText(error)) },
})
app.use(router).mount('#app')
