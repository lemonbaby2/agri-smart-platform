import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import request from '@/utils/request'
import { assetUrl } from '@/utils/assetUrl'
import { installLegacyElementIcons, mountLegacyElementIconFallbacks } from '@/utils/legacyElementIcons'
import { handleApiError } from '@/utils/errorHandler'
import { getStoredUser } from '@/utils/authStorage'
import './assets/gloable.css'
import './assets/green-theme.css'
import './assets/showcase-operations.css'
import './assets/legacy-element-icons.css'
import './assets/mobile-shell.css'
import './assets/native-app-shell.css'

// 原生安卓壳标记：让适配样式只在 APK WebView 内生效，桌面端零影响
try {
  const cap = window.Capacitor
  const native = !!(cap && typeof cap.isNativePlatform === 'function' && cap.isNativePlatform())
  if (native) document.body.classList.add('native-app')
} catch (e) { /* 非原生环境忽略 */ }

const app = createApp(App)

app.config.errorHandler = (err, vm, info) => {
  console.error('Vue Error:', err, info)
  handleApiError(err, '系统发生异常', { showConsole: false })
}

app.use(createPinia())
app.use(router)
app.use(ElementPlus, { size: 'small' })
installLegacyElementIcons(app)

app.config.globalProperties.request = request
app.config.globalProperties.$assetUrl = assetUrl

app.mount('#app')
mountLegacyElementIconFallbacks()

// ---- 全局在线心跳 -------------------------------------------------------
// 登录后每 20 秒上报一次，农户在线看板按 90 秒窗口展示在线状态。
// 心跳是「尽力而为」的后台请求：失败不弹错、不打断业务、401 不踢用户。
function isCloudBackend() {
  const base = String(request.defaults.baseURL || '')
  return /app\.workbuddy\.host/i.test(base) || /app\.workbuddy\.host/i.test(window.location.href)
}

function sendHeartbeat() {
  if (isCloudBackend()) return
  const user = getStoredUser()
  if (!user || !user.token) return
  request.post('/community/presence/heartbeat', {
    page: window.location.pathname,
    client: navigator.userAgent.indexOf('Android') >= 0 ? 'app' : 'web'
  }, { silentAuth: true, timeout: 5000 }).catch(() => {})
}

setTimeout(sendHeartbeat, 3000)
setInterval(sendHeartbeat, 20000)
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) sendHeartbeat()
})
