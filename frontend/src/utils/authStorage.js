const AUTH_KEYS = ['user', 'menus', 'currentPathName']
// 登录态镜像：sessionStorage 只在本标签页有效，刷新/换标签就要重登。
// 这里额外存一份到 localStorage，打开页面时自动还原，避免「每次都要重新登录」。
const PERSIST_KEY = 'user_persist'
const CLOUD_TOKEN_KEY = 'agri_cloud_token'

export function purgeLegacyAuth() {
  AUTH_KEYS.forEach(key => localStorage.removeItem(key))
}

export function clearStoredAuth() {
  AUTH_KEYS.forEach(key => {
    sessionStorage.removeItem(key)
    localStorage.removeItem(key)
  })
  try {
    localStorage.removeItem(PERSIST_KEY)
    localStorage.removeItem(CLOUD_TOKEN_KEY)
  } catch (e) {
    /* 隐私模式忽略 */
  }

  document.cookie.split(';').forEach(cookie => {
    const name = cookie.split('=')[0].trim()
    if (name) {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`
    }
  })
}

export function setStoredAuth(user, menus) {
  purgeLegacyAuth()
  sessionStorage.setItem('user', JSON.stringify(user || {}))
  sessionStorage.setItem('menus', JSON.stringify(menus || []))
  try {
    localStorage.setItem(PERSIST_KEY, JSON.stringify(user || {}))
  } catch (e) {
    /* 隐私模式忽略 */
  }
}

export function getStoredUserRaw() {
  return sessionStorage.getItem('user')
}

export function getStoredUser() {
  let userStr = getStoredUserRaw()
  if (!userStr) {
    // 新标签页 / 刷新后从本地镜像还原登录态
    try {
      const persisted = localStorage.getItem(PERSIST_KEY)
      if (persisted) {
        sessionStorage.setItem('user', persisted)
        userStr = persisted
      }
    } catch (e) {
      /* 忽略 */
    }
  }
  if (!userStr) return null
  try {
    return JSON.parse(userStr)
  } catch (e) {
    clearStoredAuth()
    return null
  }
}

export function setStoredUser(user) {
  purgeLegacyAuth()
  sessionStorage.setItem('user', JSON.stringify(user || {}))
  try {
    localStorage.setItem(PERSIST_KEY, JSON.stringify(user || {}))
  } catch (e) {
    /* 隐私模式忽略 */
  }
}

export function getStoredMenusRaw() {
  return sessionStorage.getItem('menus')
}

export function setCurrentPathName(name) {
  purgeLegacyAuth()
  sessionStorage.setItem('currentPathName', name || '')
}

export function getCurrentPathName() {
  return sessionStorage.getItem('currentPathName') || ''
}
