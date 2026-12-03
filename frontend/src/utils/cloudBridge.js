/**
 * 云桥：把账号 / 好友 / 在线人数从「沙箱内 SQLite」搬到「托管云数据库」。
 *
 * 为什么要这层：
 *   WorkBuddy 每次重新发布都会重建容器，容器内的 *.db 会被清空 —— 这是
 *   「注册完过两天就登不上」的真正原因。云数据库不随发布重置，所以把
 *   账号与好友写进云库，登录状态用 token 记住，才能根本解决。
 *
 * 安全边界：
 *   云库里 app_user / app_session / app_friend_request / app_friendship
 *   全部开启 RLS 且不建任何策略，客户端无法直接读写；唯一入口是
 *   SECURITY DEFINER 函数 app_api / app_social。密码在浏览器用 PBKDF2
 *   派生后才出网，库里存的是派生值，且没有任何读取路径能把它取回来。
 */
import { getCloud } from './cloud'

const TOKEN_KEY = 'agri_cloud_token'
// 只有 WorkBuddy 发布域名（*.workbuddy.host）才走托管云数据库。
// 判断依据从"是不是 localhost"改成"是不是 workbuddy.host"，原因：
//   - 本机安装版（localhost）要能断网用自有后端；
//   - 第二条公网地址（Tailscale Funnel 的 *.ts.net）同样是自有后端在跑，
//     走云库会跨域 401，本该直接打本地 /user/*；
//   - .host 网关只放行 /app/* 与 /.cloud/*，根路径 API 会被 403，
//     所以在 .host 上必须走云库。
const useCloudBridge = () => /\.workbuddy\.host$/i.test(window.location.hostname)

export function getCloudToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || ''
  } catch (e) {
    return ''
  }
}

export function setCloudToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch (e) {
    /* 隐私模式下忽略 */
  }
}

// ---------------- 密码派生 ----------------
const ITERATIONS = 120000

function bytesToHex(bytes) {
  return Array.from(bytes).map(b => b.toString(16).padStart(2, '0')).join('')
}

function hexToBytes(hex) {
  const clean = String(hex || '').replace(/[^0-9a-f]/gi, '')
  const out = new Uint8Array(clean.length / 2)
  for (let i = 0; i < out.length; i += 1) {
    out[i] = parseInt(clean.substr(i * 2, 2), 16)
  }
  return out
}

function randomSalt() {
  const buf = new Uint8Array(16)
  crypto.getRandomValues(buf)
  return bytesToHex(buf)
}

async function deriveVerifier(password, saltHex) {
  const enc = new TextEncoder()
  const key = await crypto.subtle.importKey('raw', enc.encode(String(password)), 'PBKDF2', false, ['deriveBits'])
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt: hexToBytes(saltHex), iterations: ITERATIONS, hash: 'SHA-256' },
    key,
    256
  )
  return bytesToHex(new Uint8Array(bits))
}

// ---------------- RPC ----------------
async function rpc(fn, action, payload) {
  const cloud = getCloud()
  const body = Object.assign({}, payload || {})
  const token = getCloudToken()
  if (token) body.token = token
  const { data, error } = await cloud.database.rpc(fn, { p_action: action, p_payload: body })
  if (error) {
    const msg = error.message || '云数据库暂时不可用'
    throw new Error(msg)
  }
  return data && typeof data === 'object' ? data : { code: '500', msg: '云端返回为空' }
}

const api = (action, payload) => rpc('app_api', action, payload)
const social = (action, payload) => rpc('app_social', action, payload)

function ok(data, msg) {
  return { code: '200', data: data === undefined ? null : data, msg: msg || '操作成功' }
}

function fail(msg, code) {
  return { code: String(code || '400'), msg: msg || '操作失败' }
}

function userFromCard(card) {
  if (!card) return null
  return {
    id: card.id,
    userId: card.userId,
    username: card.username,
    nickname: card.nickname,
    avatarUrl: card.avatarUrl || card.avatar || null,
    role: card.role || 'ROLE_USER',
    token: card.token || getCloudToken(),
    menus: []
  }
}

// ---------------- 各接口实现 ----------------
async function doLogin(payload) {
  const username = String((payload && payload.username) || '').trim()
  const password = (payload && payload.password) || ''
  if (!username || !password) return fail('请输入用户名和密码', '400')
  const s = await api('salt', { username })
  if (String(s.code) !== '200') return fail(s.msg || '用户不存在', s.code)
  const verifier = await deriveVerifier(password, s.data.salt)
  const r = await api('login', { username, verifier })
  if (String(r.code) !== '200') return fail(r.msg, r.code)
  setCloudToken(r.data.token)
  return ok(userFromCard(r.data), r.msg)
}

async function doRegister(payload) {
  const username = String((payload && payload.username) || '').trim()
  const password = (payload && payload.password) || ''
  const confirm = payload && payload.confirmPassword
  if (!username || !password) return fail('用户名和密码不能为空', '400')
  if (username.length < 2 || username.length > 20) return fail('用户名长度需在 2 到 20 个字符之间', '400')
  if (password.length < 6 || password.length > 20) return fail('密码长度需在 6 到 20 个字符之间', '400')
  if (confirm !== undefined && confirm !== password) return fail('两次输入的密码不一致', '400')
  const salt = randomSalt()
  const verifier = await deriveVerifier(password, salt)
  const r = await api('register', { username, salt, verifier, nickname: payload.nickname })
  if (String(r.code) !== '200') return fail(r.msg, r.code)
  setCloudToken(r.data.token)
  return ok(userFromCard(r.data), r.msg)
}

async function doResetByAnswer(payload) {
  const username = String((payload && payload.username) || '').trim()
  const password = (payload && payload.newPassword) || ''
  if (!username || !password) return fail('参数不完整', '400')
  if (password.length < 6 || password.length > 20) return fail('新密码长度需在 6 到 20 个字符之间', '400')
  const salt = randomSalt()
  const verifier = await deriveVerifier(password, salt)
  const r = await api('reset_by_answer', {
    username,
    answer: (payload && payload.answer) || '',
    newSalt: salt,
    newVerifier: verifier
  })
  return String(r.code) === '200' ? ok(null, r.msg) : fail(r.msg, r.code)
}

async function doChangePassword(payload) {
  const body = payload || {}
  if (!getCloudToken()) return fail('请先登录', '401')
  const username = String(body.username || '').trim()
  if (!username) return fail('参数不完整', '400')
  const newPassword = body.newPassword || ''
  if (!newPassword) return fail('新密码不能为空', '400')
  // 旧密码用于校验：先取 salt 派生一次
  const s = await api('salt', { username })
  if (String(s.code) !== '200') return fail(s.msg || '用户不存在', s.code)
  const oldVerifier = await deriveVerifier(body.password || '', s.data.salt)
  const newSalt = randomSalt()
  const newVerifier = await deriveVerifier(newPassword, newSalt)
  const r = await api('change_password', { oldVerifier, newSalt, newVerifier })
  return String(r.code) === '200' ? ok(null, r.msg) : fail(r.msg, r.code)
}

function parsePath(url) {
  const raw = String(url || '')
  const q = raw.indexOf('?')
  const path = (q >= 0 ? raw.slice(0, q) : raw).replace(/\/+$/, '') || '/'
  const query = {}
  if (q >= 0) {
    raw.slice(q + 1).split('&').forEach(pair => {
      if (!pair) return
      const [k, v] = pair.split('=')
      query[decodeURIComponent(k)] = decodeURIComponent(v || '')
    })
  }
  return { path, query }
}

function bodyOf(config) {
  const data = config && config.data
  if (!data) return {}
  if (typeof data === 'string') {
    try {
      return JSON.parse(data)
    } catch (e) {
      return {}
    }
  }
  return data
}

function paramsOf(config) {
  return (config && config.params) || {}
}

/**
 * 命中则返回 {code,data,msg} 信封；未命中返回 null，交给原来的 axios。
 * 只在云端发布域名下接管：本机安装版仍走自有后端，避免工厂断网时不可用。
 */
export async function bridgeRequest(config) {
  if (!useCloudBridge()) return null
  const { path, query } = parsePath(config && config.url)
  const method = String((config && config.method) || 'get').toLowerCase()
  const body = bodyOf(config)
  const params = paramsOf(config)
  const merged = Object.assign({}, query, params, body)

  // ---------- 账号 ----------
  if (path === '/user/login' && method === 'post') return doLogin(body)
  if (path === '/user/register' && method === 'post') return doRegister(body)
  if (path === '/user/password' && method === 'post') return doChangePassword(body)
  if (path === '/user/reset-by-question' && method === 'post') return doResetByAnswer(body)

  if (path === '/user/security-question' && method === 'get') {
    const r = await api('security_get', { username: merged.username })
    return String(r.code) === '200' ? ok(r.data) : fail(r.msg, r.code)
  }
  if (path === '/user/security-question' && method === 'post') {
    const r = await api('security_set', { question: body.question, answer: body.answer })
    return String(r.code) === '200' ? ok(null, r.msg) : fail(r.msg, r.code)
  }

  if (path.startsWith('/user/username/')) {
    const username = decodeURIComponent(path.slice('/user/username/'.length))
    const r = await social('user_get', { username })
    return String(r.code) === '200' ? ok(r.data) : fail(r.msg, r.code)
  }

  if (path === '/user/page' && method === 'get') {
    const r = await social('list_users', { keyword: merged.username || merged.keyword, limit: 500 })
    if (String(r.code) !== '200') return fail(r.msg, r.code)
    const rows = (r.data || []).map(u => ({
      id: u.id,
      username: u.username,
      nickname: u.nickname,
      avatarUrl: u.avatarUrl,
      role: u.role,
      createTime: u.createTime,
      friendCount: u.friendCount,
      online: u.online
    }))
    return ok({ records: rows, total: rows.length, current: 1, size: rows.length, pages: 1 })
  }

  if (path === '/user/stats' && method === 'get') {
    const r = await api('stats', {})
    const d = (r && r.data) || {}
    return ok({
      attendanceRate: 100,
      totalUsers: d.totalUsers || 0,
      todayUsers: d.todayUsers || 0,
      onlineUsers: d.onlineUsers || 0
    })
  }

  if (path === '/user/score' && method === 'get') return ok({ score: 0, userId: merged.userId })

  const banMatch = path.match(/^\/user\/(\d+)\/(ban|unban)$/)
  if (banMatch) {
    const r = await social('admin_patch', { userId: Number(banMatch[1]), banned: banMatch[2] === 'ban' })
    return String(r.code) === '200' ? ok(null, r.msg) : fail(r.msg, r.code)
  }

  if (path === '/user' && method === 'post') {
    return fail('后台建号已停用：请让对方在「注册」页自行注册，账号会存进云数据库不会丢', '400')
  }
  if (/^\/user\/\d+$/.test(path) && method === 'delete') {
    return fail('暂不支持删除账号，可改为停用', '400')
  }

  // ---------- 好友 ----------
  if (path === '/friendship/list' || path === '/friendship/friends') {
    const r = await social('friends', {})
    return String(r.code) === '200' ? ok(r.data || []) : fail(r.msg, r.code)
  }
  if (path === '/friendship/requests') {
    const r = await social('requests_in', {})
    return String(r.code) === '200' ? ok(r.data || []) : fail(r.msg, r.code)
  }
  if (path === '/friendship/sent') {
    const r = await social('requests_out', {})
    return String(r.code) === '200' ? ok(r.data || []) : fail(r.msg, r.code)
  }
  if (path === '/friendship/search') {
    const r = await social('user_get', { username: merged.uid || merged.username })
    if (String(r.code) !== '200') return fail(r.msg, r.code)
    return ok(r.data)
  }
  if (path === '/friendship/request' && method === 'post') {
    const r = await social('friend_request', {
      toUserId: body.toUserId || body.toId,
      toUsername: body.toUsername,
      message: body.message
    })
    return String(r.code) === '200' ? ok(r.data, r.msg) : fail(r.msg, r.code)
  }

  const respMatch = path.match(/^\/friendship\/requests\/(\d+)\/(accept|reject)$/)
  if (respMatch) {
    const r = await social('respond', { requestId: Number(respMatch[1]), accept: respMatch[2] === 'accept' })
    return String(r.code) === '200' ? ok(r.data, r.msg) : fail(r.msg, r.code)
  }
  if (path === '/friendship/accept' || path === '/friendship/reject') {
    const r = await social('respond', { requestId: body.requestId, accept: path.endsWith('accept') })
    return String(r.code) === '200' ? ok(r.data, r.msg) : fail(r.msg, r.code)
  }
  if (path === '/friendship/remove' && method === 'post') {
    const r = await social('remove', { friendId: body.friendId || body.userId })
    return String(r.code) === '200' ? ok(null, r.msg) : fail(r.msg, r.code)
  }

  // ---------- 社区里与「人」有关的接口 ----------
  if (path === '/community/presence/public') {
    const r = await api('stats', {})
    return String(r.code) === '200' ? ok(r.data) : fail(r.msg, r.code)
  }
  if (path === '/community/stats') {
    const r = await api('stats', {})
    if (String(r.code) !== '200') return fail(r.msg, r.code)
    const d = r.data || {}
    return ok({
      totalUsers: d.totalUsers || 0,
      todayUsers: d.todayUsers || 0,
      onlineUsers: d.onlineUsers || 0,
      friendPairs: d.friendPairs || 0,
      myFriends: d.myFriends || 0,
      pendingIn: d.pendingIn || 0,
      hotTags: []
    })
  }
  if (path === '/community/presence/farmers') {
    const r = await social('list_users', { keyword: merged.keyword, limit: merged.limit || 200 })
    return String(r.code) === '200' ? ok(r.data || []) : fail(r.msg, r.code)
  }
  if (path === '/community/presence/heartbeat') {
    const r = await api('heartbeat', {})
    return String(r.code) === '200' ? ok(r.data) : fail(r.msg, r.code)
  }
  if (path.startsWith('/community/user/')) {
    const id = decodeURIComponent(path.slice('/community/user/'.length))
    const r = await social('user_get', /^\d+$/.test(id) ? { userId: Number(id) } : { username: id })
    return String(r.code) === '200' ? ok(r.data) : fail(r.msg, r.code)
  }

  return null
}

export { deriveVerifier, randomSalt }
