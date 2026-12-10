const ACCESS_TOKEN_KEY = 'accessToken'
const REFRESH_SESSION_KEY = 'refreshSession'
const USER_INFO_KEY = 'userInfo'
const USER_MENUS_KEY = 'userMenus'
const USER_API_PERMISSIONS_KEY = 'userApiPermissions'
const SESSION_UPDATED_EVENT = 'app:session-updated'
const SESSION_SYNC_CHANNEL = 'app:session-sync'
const storage = window.sessionStorage

// Keep short-lived access tokens strictly in JS module memory rather than Web Storage;
// page reloads silently exchange the HttpOnly refresh cookie using the refreshSession flag.
let inMemoryAccessToken = null
try {
  storage.removeItem(ACCESS_TOKEN_KEY)
} catch {
  // Ignore storage cleanup failures in restricted browser contexts.
}

const sessionChannel =
  typeof window !== 'undefined' && typeof window.BroadcastChannel === 'function'
    ? new window.BroadcastChannel(SESSION_SYNC_CHANNEL)
    : null

const emitSessionUpdated = (broadcastType = null) => {
  window.dispatchEvent(new Event(SESSION_UPDATED_EVENT))
  if (broadcastType && sessionChannel) {
    try {
      sessionChannel.postMessage({ type: broadcastType })
    } catch {
      // Ignore BroadcastChannel errors in restricted contexts.
    }
  }
}

const clearLocalSessionOnly = () => {
  inMemoryAccessToken = null
  storage.removeItem(ACCESS_TOKEN_KEY)
  storage.removeItem(REFRESH_SESSION_KEY)
  storage.removeItem(USER_INFO_KEY)
  storage.removeItem(USER_MENUS_KEY)
  storage.removeItem(USER_API_PERMISSIONS_KEY)
}

if (sessionChannel) {
  sessionChannel.addEventListener('message', (event) => {
    if (event.data?.type === 'logout') {
      clearLocalSessionOnly()
      window.dispatchEvent(new Event(SESSION_UPDATED_EVENT))
    }
  })
}

export const getAccessToken = () => inMemoryAccessToken

export const setAccessToken = (token) => {
  inMemoryAccessToken = token ? String(token) : null
  try {
    storage.removeItem(ACCESS_TOKEN_KEY)
  } catch {
    // Ignore storage cleanup failures in restricted browser contexts.
  }
  emitSessionUpdated()
}

export const hasRefreshSession = () => storage.getItem(REFRESH_SESSION_KEY) === '1'

export const markRefreshSession = (enabled) => {
  if (enabled) {
    storage.setItem(REFRESH_SESSION_KEY, '1')
  } else {
    storage.removeItem(REFRESH_SESSION_KEY)
  }
  emitSessionUpdated()
}

export const getStoredUserInfo = () => {
  const raw = storage.getItem(USER_INFO_KEY)
  if (!raw) {
    return null
  }

  try {
    return JSON.parse(raw)
  } catch {
    storage.removeItem(USER_INFO_KEY)
    return null
  }
}

export const setStoredUserInfo = (userInfo) => {
  if (userInfo) {
    storage.setItem(USER_INFO_KEY, JSON.stringify(userInfo))
  } else {
    storage.removeItem(USER_INFO_KEY)
  }
  emitSessionUpdated()
}

export const getStoredMenus = () => {
  const raw = storage.getItem(USER_MENUS_KEY)
  if (!raw) {
    return []
  }

  try {
    return JSON.parse(raw)
  } catch {
    storage.removeItem(USER_MENUS_KEY)
    return []
  }
}

export const setStoredMenus = (menus) => {
  if (Array.isArray(menus) && menus.length > 0) {
    storage.setItem(USER_MENUS_KEY, JSON.stringify(menus))
  } else {
    storage.removeItem(USER_MENUS_KEY)
  }
  emitSessionUpdated()
}

export const getStoredApiPermissions = () => {
  const raw = storage.getItem(USER_API_PERMISSIONS_KEY)
  if (!raw) {
    return []
  }

  try {
    return JSON.parse(raw)
  } catch {
    storage.removeItem(USER_API_PERMISSIONS_KEY)
    return []
  }
}

export const setStoredApiPermissions = (permissions) => {
  if (Array.isArray(permissions) && permissions.length > 0) {
    storage.setItem(USER_API_PERMISSIONS_KEY, JSON.stringify(permissions))
  } else {
    storage.removeItem(USER_API_PERMISSIONS_KEY)
  }
  emitSessionUpdated()
}

export const hasSession = () => Boolean(getAccessToken() || hasRefreshSession())

export const clearSession = () => {
  clearLocalSessionOnly()
  emitSessionUpdated('logout')
}

export const subscribeSessionChange = (listener) => {
  window.addEventListener(SESSION_UPDATED_EVENT, listener)

  return () => {
    window.removeEventListener(SESSION_UPDATED_EVENT, listener)
  }
}
