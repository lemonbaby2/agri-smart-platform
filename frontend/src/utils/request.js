import axios from 'axios'
import router from '@/router'
import { clearStoredAuth, getStoredUserRaw } from '@/utils/authStorage'
import { bridgeRequest } from '@/utils/cloudBridge'

function normalizeLocalApiBaseURL(baseURL) {
  if (typeof window === 'undefined' || !baseURL) {
    return baseURL
  }
  try {
    const url = new URL(baseURL)
    const pageHost = window.location.hostname
    const isLocalApi = url.hostname === 'localhost' || url.hostname === '127.0.0.1'
    const isLocalPage = pageHost === 'localhost' || pageHost === '127.0.0.1'
    if (isLocalApi && isLocalPage) {
      url.hostname = pageHost
      return url.toString().replace(/\/$/, '')
    }
  } catch (e) {
    return baseURL
  }
  return baseURL
}

// 基址解析规则：
//   未定义  -> 开发默认 http://localhost:9090（vite dev 直连后端）
//   空字符串 -> 同源相对路径（安装包内前端由 Spring Boot 托管，见 .env.production）
//   App 壳  -> 绝对地址，且允许运行时切换（见 .env.capacitor）
const ENV_API_BASE = import.meta.env.VUE_APP_API_BASE_URL
const RESOLVED_API_BASE = (ENV_API_BASE === undefined || ENV_API_BASE === null)
  ? 'http://localhost:9090'
  : ENV_API_BASE

// 当前是否跑在 Capacitor 原生壳里。
// 构建期标记负责常规情况；运行时探测兜住「网页版被塞进壳」的场景。
export const IS_NATIVE_APP = import.meta.env.VUE_APP_CAPACITOR === 'true' ||
  (typeof window !== 'undefined' &&
    !!window.Capacitor &&
    typeof window.Capacitor.isNativePlatform === 'function' &&
    window.Capacitor.isNativePlatform())

const APP_API_STORAGE_KEY = 'agri_api_base'
const CLOUD_SHARECODE = 'QQTKP5VRM6'
const CLOUD_HOST_RE = /app\.workbuddy\.host/i

// 云端网关 sharecode：优先取地址栏 ?sharecode=，其次 sessionStorage 记住的值，
// 最后回退默认值（兼容旧链接与 App 内固定云端地址）。
function getCloudSharecode() {
  try {
    const fromUrl = new URLSearchParams(window.location.search).get('sharecode')
    if (fromUrl) {
      sessionStorage.setItem('agri_sharecode', fromUrl)
      return fromUrl
    }
    const saved = sessionStorage.getItem('agri_sharecode')
    if (saved) return saved
  } catch (e) { /* 隐私模式忽略 */ }
  return CLOUD_SHARECODE
}

function isCloudApiBase(base) {
  return CLOUD_HOST_RE.test(String(base || '')) || CLOUD_HOST_RE.test(String(window.location.href || ''))
}

// WorkBuddy .host 网关只允许 Content-Type / Authorization 两个自定义头，
// 自定义 token 头会被 CORS 预检拦掉；云端 Flask 同时接受 Authorization: Bearer。
// 本地 Java 后端仍沿用 token 头，避免改动既有部署。
function appendCloudSharecode(config) {
  const base = String(config.baseURL || '')
  if (!isCloudApiBase(base)) return
  const url = String(config.url || '')
  if (/[?&]sharecode=/.test(url)) return
  config.url = url + (url.indexOf('?') >= 0 ? '&' : '?') + 'sharecode=' + encodeURIComponent(getCloudSharecode())
}

// App 里没有「同源后端」，必须有一个绝对地址兜底。
// 默认走云端 .host：本机可关机，任何手机/电脑都能注册登录；
// 用户可在设置页改成局域网 IP 或固定 .ts.net 地址（现场无外网时用）。
function fallbackAppApiBase() {
  const v = import.meta.env.VUE_APP_API_BASE_URL
  if (v && /^https?:\/\//i.test(v)) {
    return v.replace(/\/$/, '')
  }
  return 'https://brics-agent-prep.app.workbuddy.host'
}

export function getAppApiBase() {
  if (typeof localStorage !== 'undefined') {
    try {
      const saved = localStorage.getItem(APP_API_STORAGE_KEY)
      if (saved && /^https?:\/\//i.test(saved)) {
        return saved.replace(/\/$/, '')
      }
    } catch (e) {
      // 隐私模式禁用 storage 时直接走兜底
    }
  }
  return fallbackAppApiBase()
}

export function setAppApiBase(url) {
  if (typeof localStorage === 'undefined') return
  const clean = String(url || '').trim().replace(/\/$/, '')
  if (!/^https?:\/\//i.test(clean)) {
    throw new Error('后端地址必须以 http:// 或 https:// 开头')
  }
  localStorage.setItem(APP_API_STORAGE_KEY, clean)
}

export function resetAppApiBase() {
  if (typeof localStorage === 'undefined') return
  localStorage.removeItem(APP_API_STORAGE_KEY)
}

const request = axios.create({
  baseURL: IS_NATIVE_APP ? getAppApiBase() : normalizeLocalApiBaseURL(RESOLVED_API_BASE),
  timeout: 12000
})

// 账号 / 好友 / 在线人数走托管云数据库（不随重新发布清空）。
// 桥接未命中的接口（社区帖子、农田数据等）继续走原来的 axios 通道。
const baseAdapter = axios.getAdapter(request.defaults.adapter)
request.defaults.adapter = async config => {
  try {
    const bridged = await bridgeRequest(config)
    if (bridged) {
      return { data: bridged, status: 200, statusText: 'OK', headers: {}, config }
    }
  } catch (e) {
    const msg = (e && e.message) || '云端服务暂时不可用，请稍后重试'
    return { data: { code: '500', msg }, status: 200, statusText: 'OK', headers: {}, config }
  }
  return baseAdapter(config)
}

let isRedirectingToLogin = false

// 认证类接口自己返回的业务 401（用户名或密码错误、账号不存在）不能被全局
// 「登录态过期」拦截器吃掉，否则用户看到的是「接口未授权(401)」而不是后端
// 的「用户名或密码错误」，也无法判断到底是密码错还是账号丢了。
const AUTH_ENDPOINTS = /\/user\/(login|register)(\?|$)/i

function isAuthEndpoint(config) {
  const url = String((config && config.url) || '')
  return AUTH_ENDPOINTS.test(url)
}

function clearAuthAndGoLogin() {
  if (isRedirectingToLogin) return
  isRedirectingToLogin = true
  clearStoredAuth()
  if (router.currentRoute && router.currentRoute.value.path !== '/login') {
    router.replace('/login').catch(err => { console.error('Router redirect failed:', err) })
  }
  setTimeout(() => { isRedirectingToLogin = false }, 1000)
}

function handle401(config) {
  if (config && config.silentAuth) {
    return
  }
  console.warn('[Auth] 接口返回 401,清理登录态并跳转登录')
  clearAuthAndGoLogin()
}

request.interceptors.request.use(
  config => {
    // App 内每次请求都重新解析基址：用户在设置页改完地址后无需重启应用
    if (IS_NATIVE_APP && !config.__baseLocked) {
      config.baseURL = getAppApiBase()
    }
    appendCloudSharecode(config)

    if (!(config.data instanceof FormData)) {
      config.headers['Content-Type'] = 'application/json;charset=utf-8'
    } else {
      delete config.headers['Content-Type']
    }

    let user = null
    const userStr = getStoredUserRaw()
    if (userStr) {
      try {
        user = JSON.parse(userStr)
      } catch (e) {
        clearStoredAuth()
      }
    }

    if (user && user.token) {
      if (isCloudApiBase(config.baseURL)) {
        config.headers.Authorization = 'Bearer ' + user.token
        // 不能同时发 token：.host 网关 CORS 白名单不含该头，预检会失败。
        delete config.headers.token
        // 兜底：.host 网关转发到后端时会摘掉 Authorization，
        // 后端 token_sub() 因此要能从 query / body 里取到 token。
        // GET 放 query，其它方法放请求体（FormData 不动）。
        const method = String(config.method || 'get').toLowerCase()
        if (method === 'get' || method === 'head' || method === 'delete') {
          config.params = { ...(config.params || {}), token: user.token }
        } else if (config.data && typeof config.data === 'object'
                   && !(config.data instanceof FormData)
                   && !Array.isArray(config.data)) {
          config.data = { ...config.data, token: user.token }
        }
      } else {
        config.headers.token = user.token
      }
    }

    return config
  },
  error => Promise.reject(error)
)

request.interceptors.response.use(
  response => {
    let res = response.data

    if (response.config.responseType === 'blob') {
      return res
    }

    if (typeof res === 'string') {
      try {
        res = res ? JSON.parse(res) : res
      } catch (e) {
        // keep raw response string when JSON parse fails
      }
    }

    if (res && String(res.code) === '401') {
      // 认证接口的业务 401 保留后端 msg（如「用户名或密码错误」），不清登录态、不跳转
      if (isAuthEndpoint(response.config)) {
        return Promise.reject(new Error(res.msg || res.message || '用户名或密码错误'))
      }
      handle401(response.config)
      return Promise.reject(new Error(res.msg || res.message || '接口未授权(401)'))
    }

    return res
  },
  error => {
    const status = error && error.response ? error.response.status : 0
    const config = (error && error.config) || {}

    if (!status) {
      if (error && error.code === 'ECONNABORTED') {
        return Promise.reject(new Error('请求超时,请稍后重试'))
      }
      return Promise.reject(new Error('网络连接失败，请检查后端服务是否启动'))
    }

    if (status === 401) {
      // 网关层 401（如带错 sharecode）也走正常提示；认证接口不误伤
      if (!isAuthEndpoint(config)) handle401(config)
    }

    return Promise.reject(error)
  }
)

export default request
