import { createRouter, createWebHashHistory, createWebHistory } from 'vue-router'
import { useAppStore } from '@/store'
import {
  clearStoredAuth,
  getStoredMenusRaw,
  getStoredUser,
  getStoredUserRaw,
  purgeLegacyAuth,
  setCurrentPathName
} from '@/utils/authStorage'

function decodeJwtPayload(token) {
  const payload = token.split('.')[1]
  const normalized = payload.replace(/-/g, '+').replace(/_/g, '/')
  const padded = normalized.padEnd(normalized.length + ((4 - normalized.length % 4) % 4), '=')
  const json = atob(padded)
  try {
    return JSON.parse(decodeURIComponent(escape(json)))
  } catch (e) {
    return JSON.parse(json)
  }
}

function hasUsableToken(user) {
  if (!user || !user.token || typeof user.token !== 'string') {
    return false
  }
  const parts = user.token.split('.')
  if (parts.length === 3) {
    // 旧版 JWT：本地校验过期时间
    try {
      const payload = decodeJwtPayload(user.token)
      return !payload.exp || payload.exp * 1000 > Date.now()
    } catch (e) {
      return false
    }
  }
  // 云端会话令牌是服务端签发的不透明字符串（不含 JWT 结构）。
  // 它的有效性由云数据库每次 RPC 校验，本地只做长度下限检查，
  // 否则登录成功后会被这里判定为「无 token」直接踢回登录页。
  return user.token.length >= 16
}

// SPA 挂载基址。
// 安装包内前端与后端同源部署（由 Spring Boot 托管静态资源），
// 后端有 /inventory、/notice、/role 等大量与页面同名的接口，
// 因此把整个前端挂到 /app/ 子路径下，彻底隔离页面路由与 API 路由。
// 开发态（vite dev）不设该变量，仍为 /，行为不变。
const SPA_BASE = import.meta.env.VUE_APP_SPA_BASE || '/'
const withBase = (p) => `${SPA_BASE}${p}`.replace(/\/{2,}/g, '/')

const ResetAuthPage = {
  name: 'ResetAuth',
  mounted() {
    clearStoredAuth()
    if (navigator.serviceWorker) {
      navigator.serviceWorker.getRegistrations()
        .then(registrations => Promise.all(registrations.map(item => item.unregister())))
        .finally(() => {
          window.location.replace(withBase('login'))
        })
      return
    }
    window.location.replace(withBase('login'))
  },
  template: '<div style="padding:24px;font-family:sans-serif;">正在清理登录缓存...</div>'
}

const baseRoutes = [
  {
    path: '/reset-auth',
    name: 'ResetAuth',
    component: ResetAuthPage
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue')
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('../views/Register.vue')
  },
  {
    path: '/404',
    name: '404',
    component: () => import('../views/404.vue')
  }
]

const staticManageChildren = [
  { path: 'chat', name: 'Chat', component: () => import('../views/Chat.vue') },
  { path: 'person', name: 'Person', component: () => import('../views/Person.vue') },
  { path: 'password', name: 'Password', component: () => import('../views/Password.vue') },
  { path: 'home', name: 'Home', component: () => import('../views/Home.vue') },
  { path: 'aether-monitor', name: 'AetherMonitor', component: () => import('../views/AetherMonitor.vue') },
  { path: 'greenhouse-link', name: 'GreenhouseLink', meta: { title: '大棚蓝牙接入' }, component: () => import('../views/GreenhouseLink.vue') },
  { path: 'live-field', name: 'LiveField', meta: { title: '现场监控与语音助手' }, component: () => import('../views/LiveField.vue') },
  { path: 'fruit-detect', name: 'FruitDetect', component: () => import('../views/FruitDetect.vue') },
  { path: 'crop-diagnosis', name: 'CropDiagnosis', component: () => import('../views/CropDiagnosis.vue') },
  { path: 'field-inspection', name: 'FieldInspection', component: () => import('../views/FieldInspection.vue') },
  { path: 'farm-map-gaode', name: 'FarmMapGaode', component: () => import('../views/FarmMapGaode.vue') },
  { path: 'farmmap3d', name: 'FarmMap3D', component: () => import('../views/FarmMap3D.vue') },
  { path: 'guangdong-data', name: 'GuangdongFarmData', meta: { title: '广东农田实景' }, component: () => import('../views/GuangdongFarmData.vue') },
  { path: 'satellite-live', name: 'SatelliteLive', meta: { title: '卫星实景·最近过境' }, component: () => import('../views/SatelliteLive.vue') },
  { path: 'township-farm', name: 'TownshipFarm', meta: { title: '乡镇农田实景' }, component: () => import('../views/TownshipFarm.vue') },
  { path: 'reality-twin', name: 'RealityTwin', component: () => import('../views/RealityTwin.vue') },
  { path: 'community', name: 'AgriCircle', component: () => import('../views/Community.vue') },
  { path: 'online-farmers', name: 'OnlineFarmers', component: () => import('../views/OnlineFarmers.vue') },
  { path: 'user-home/:id', name: 'AgriUserHome', component: () => import('../views/UserHome.vue') },
  { path: 'alert-center', name: '预警与研判中心', component: () => import('../views/BusinessAnalysis.vue') },
  { path: 'auto-patrol', name: '无人农场指挥中心', component: () => import('../views/AutoPatrol.vue') },
  { path: 'unmanned-dashboard', name: '无人农场总控仪表盘', component: () => import('../views/UnmannedFarmDashboard.vue') },
  { path: 'business-analysis', redirect: '/alert-center' },
  { path: 'dashbordnew', name: '监测分析看板', component: () => import('../views/DashbordNew.vue') },
  { path: 'statistic', name: '地块数据总览', component: () => import('../views/Statistic.vue') },
  { path: 'farmland', name: '地块资产图谱', component: () => import('../views/Farmland.vue') },
  { path: 'supply-center', name: '供给协同中心', component: () => import('../views/SupplyCenter.vue') },
  { path: 'market-center', name: '产销协同中心', component: () => import('../views/MarketCenter.vue') },
  // 旧供应链路径兼容: 跳转到聚合后的新页面
  { path: 'inventory', redirect: '/supply-center' },
  { path: 'purchase', redirect: '/supply-center' },
  { path: 'sales', redirect: '/market-center' },
  { path: 'online-sale', redirect: '/market-center' },
  { path: 'notice', name: '系统公告', component: () => import('../views/Notice.vue') },
  { path: 'user', name: '用户管理', component: () => import('../views/User.vue') },
  { path: 'role', name: '数据报表中心', component: () => import('../views/Role.vue') }
  // 已清理: iot/ 子目录的 4 个备用页面(IoTDashboard / IoTMonitor / IoTVision / IoTAlertCenter)
  // 已清理: 4 个旧供应链页面文件(Inventory / Purchase / Sales / OnlineSale),路径通过上方 redirect 兼容
]

const viewModules = import.meta.glob('../views/**/*.vue')

function resolveViewComponent(pagePath) {
  const cleanPath = String(pagePath || '').trim()
  if (!cleanPath || cleanPath.includes('..') || cleanPath.startsWith('/') || cleanPath.includes('\\')) {
    return null
  }
  return viewModules[`../views/${cleanPath}.vue`] || null
}

function buildManageRoute() {
  return {
    path: '/',
    name: 'Manage',
    component: () => import('../views/Manage.vue'),
    redirect: '/home',
    children: [...staticManageChildren]
  }
}

const router = createRouter({
  history: import.meta.env.VUE_APP_ROUTER_MODE === 'hash'
    ? createWebHashHistory(SPA_BASE)
    : createWebHistory(SPA_BASE),
  routes: baseRoutes
})

// 记录已动态添加的路由名称，用于 resetRouter
const dynamicRouteNames = new Set()

export const resetRouter = () => {
  dynamicRouteNames.forEach(name => {
    router.removeRoute(name)
  })
  dynamicRouteNames.clear()
}

export const setRoutes = () => {
  const manageRoute = buildManageRoute()

  const currentRouteNames = router.getRoutes().map(item => item.name)
  if (!currentRouteNames.includes('Manage')) {
    router.addRoute(manageRoute)
    dynamicRouteNames.add('Manage')
  }

  const storeMenus = getStoredMenusRaw()
  if (!storeMenus) {
    return
  }

  let menus = []
  try {
    menus = JSON.parse(storeMenus)
  } catch (error) {
    console.error('解析菜单数据失败:', error)
    return
  }

  const existingPaths = manageRoute.children.map(item => item.path)
  const existingNames = manageRoute.children.map(item => item.name)

  menus.forEach(item => {
    if (item.path) {
      const routePath = item.path.replace('/', '')
      const pagePath = String(item.pagePath || '')
      const isDeprecatedBigScreen = routePath === 'bigscreen' || /BigScreen/i.test(pagePath)
      if (isDeprecatedBigScreen) {
        return
      }
      const component = resolveViewComponent(pagePath)
      if (!component) {
        return
      }
      if (!existingPaths.includes(routePath) && !existingNames.includes(item.name)) {
        manageRoute.children.push({
          path: routePath,
          name: item.name,
          component
        })
        existingPaths.push(routePath)
        existingNames.push(item.name)
      }
    } else if (item.children && item.children.length) {
      item.children.forEach(subItem => {
        if (!subItem.path) {
          return
        }
        const routePath = subItem.path.replace('/', '')
        const pagePath = String(subItem.pagePath || '')
        const isDeprecatedBigScreen = routePath === 'bigscreen' || /BigScreen/i.test(pagePath)
        if (isDeprecatedBigScreen) {
          return
        }
        const component = resolveViewComponent(pagePath)
        if (!component) {
          return
        }
        if (!existingPaths.includes(routePath) && !existingNames.includes(subItem.name)) {
          manageRoute.children.push({
            path: routePath,
            name: subItem.name,
            component
          })
          existingPaths.push(routePath)
          existingNames.push(subItem.name)
        }
      })
    }
  })
}

// 仅在已登录状态下初始化路由（页面刷新场景）
purgeLegacyAuth()

const storedMenus = getStoredMenusRaw()
if (storedMenus) {
  setRoutes()
}

router.beforeEach((to, from, next) => {
  if (to.path === '/reset-auth') {
    next()
    return
  }

  setCurrentPathName(to.name || '')
  const store = useAppStore()
  store.setPath()

  // 公开页面无需认证
  const publicPages = ['/login', '/register', '/404', '/reset-auth']
  const isPublic = publicPages.includes(to.path)

  // 检查 token 是否存在（getStoredUser 会从本地镜像还原，刷新/新标签页不掉登录）
  let hasToken = false
  try {
    const user = getStoredUser()
    if (user) {
      hasToken = hasUsableToken(user)
    }
  } catch (e) {
    hasToken = false
  }

  if (!isPublic && !hasToken) {
    // 未登录访问受保护页面，清除残留数据并跳转登录
    clearStoredAuth()
    next('/login')
    return
  }

  if (!to.matched.length) {
    const menus = getStoredMenusRaw()
    if (!menus) {
      next('/login')
    } else {
      // 死循环修复: 重定向前记录是否已尝试过,setRoutes 失败时不再无限重试
      if (from.fullPath === to.fullPath) {
        console.warn('[Router] 重复匹配失败,跳 404 防止死循环')
        next('/404')
        return
      }
      try {
        setRoutes()
      } catch (e) {
        console.error('[Router] setRoutes 失败:', e)
        next('/login')
        return
      }
      next({ ...to, replace: true })
    }
  } else {
    next()
  }
})

export default router
