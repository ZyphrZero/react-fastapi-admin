import { createElement } from 'react'
import {
  ClipboardListIcon,
  FileTextIcon,
  FolderTreeIcon,
  LayoutDashboardIcon,
  Settings2Icon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  SlidersHorizontalIcon,
  UserCircle2Icon,
  UsersIcon,
  WebhookIcon,
} from 'lucide-react'

export const SIDEBAR_COOKIE_NAME = 'sidebar_state'
export const SIDEBAR_WIDTH_STORAGE_KEY = 'react-fastapi-admin-sidebar-width'
export const SIDEBAR_DEFAULT_WIDTH = 252
export const SIDEBAR_MIN_WIDTH = 204
export const SIDEBAR_MAX_WIDTH = 380
export const SIDEBAR_COLLAPSED_WIDTH = 72
export const SIDEBAR_COLLAPSE_THRESHOLD = 148
export const SIDEBAR_EXPAND_THRESHOLD = 132

export const clampSidebarWidth = (width) =>
  Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, Math.round(width)))

export const getInitialSidebarWidth = () => {
  if (typeof window === 'undefined') {
    return SIDEBAR_DEFAULT_WIDTH
  }

  try {
    const rawValue = window.localStorage.getItem(SIDEBAR_WIDTH_STORAGE_KEY)
    const parsed = Number(rawValue)
    if (Number.isFinite(parsed) && parsed > 0) {
      return clampSidebarWidth(parsed)
    }
  } catch {
    return SIDEBAR_DEFAULT_WIDTH
  }

  return SIDEBAR_DEFAULT_WIDTH
}

export const saveSidebarWidth = (width) => {
  if (typeof window === 'undefined') {
    return
  }

  try {
    window.localStorage.setItem(SIDEBAR_WIDTH_STORAGE_KEY, String(clampSidebarWidth(width)))
  } catch {
    // Ignore storage quota or privacy mode errors.
  }
}

export const DEFAULT_TAB = {
  key: '/dashboard',
  label: '工作台',
  closable: false,
}

export const DEFAULT_BREADCRUMB_LABELS = {
  '/dashboard': '工作台',
  '/profile': '个人中心',
  '/system/settings': '系统设置',
  '/system/upload': '文件管理',
  '/forbidden': '无权限访问',
}

export const MENU_ICON_MAP = {
  'material-symbols:dashboard-outline': LayoutDashboardIcon,
  dashboard: LayoutDashboardIcon,
  'carbon:gui-management': SlidersHorizontalIcon,
  system: SlidersHorizontalIcon,
  'ph:user-list-bold': UsersIcon,
  users: UsersIcon,
  'carbon:user-role': ShieldCheckIcon,
  roles: ShieldCheckIcon,
  'ant-design:api-outlined': WebhookIcon,
  apis: WebhookIcon,
  'ph:clipboard-text-bold': ClipboardListIcon,
  audit: ClipboardListIcon,
  profile: UserCircle2Icon,
  settings: Settings2Icon,
}

const PATH_FALLBACK_ICON_MAP = {
  '/dashboard': LayoutDashboardIcon,
  '/system': SlidersHorizontalIcon,
  '/system/users': UsersIcon,
  '/system/roles': ShieldCheckIcon,
  '/system/apis': WebhookIcon,
  '/system/audit': ClipboardListIcon,
  '/system/settings': Settings2Icon,
  '/system/upload': FolderTreeIcon,
  '/profile': UserCircle2Icon,
  '/forbidden': ShieldAlertIcon,
}

export const ROUTE_SEARCH_KEYWORDS = {
  '/dashboard': ['dashboard', 'home', 'workbench', 'gzt', '首页', '仪表盘', '概览', '统计'],
  '/system/users': ['users', 'user', 'yh', 'yhgl', '账号', '成员', '管理员'],
  '/system/roles': ['roles', 'role', 'js', 'jsgl', '权限', 'rbac'],
  '/system/apis': ['apis', 'api', 'jk', '接口', '路由'],
  '/system/audit': ['audit', 'log', 'logs', 'sj', 'rz', '操作日志', '审计'],
  '/system/settings': ['settings', 'config', 'xtsz', '配置', '安全', '存储', '外观', '登录图'],
  '/system/upload': ['upload', 'file', 'files', 'wj', '文件', '存储'],
  '/profile': ['profile', 'account', 'me', 'grzx', '个人', '头像', '密码'],
}

export const getInitialSidebarOpen = () => {
  if (typeof document === 'undefined') {
    return true
  }

  const cookieEntry = document.cookie
    .split('; ')
    .find((entry) => entry.startsWith(`${SIDEBAR_COOKIE_NAME}=`))

  if (!cookieEntry) {
    return true
  }

  return cookieEntry.split('=')[1] !== 'false'
}

export const isMacPlatform = () => {
  if (typeof navigator === 'undefined') {
    return false
  }

  return /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent || '')
}

export const mapMenuTreeToItems = (menus = []) =>
  menus
    .filter((menu) => !menu.is_hidden)
    .sort((left, right) => (left.order || 0) - (right.order || 0))
    .map((menu) => ({
      key: menu.path,
      label: menu.name,
      redirect: menu.redirect,
      icon: menu.icon,
      children: mapMenuTreeToItems(menu.children || []),
    }))

export const resolveMenuTarget = (item) => item.redirect || item.key

export const buildLabelMap = (items, labelMap = {}) => {
  items.forEach((item) => {
    labelMap[item.key] = item.label

    if (item.redirect) {
      labelMap[item.redirect] = item.label
    }

    if (item.children?.length) {
      buildLabelMap(item.children, labelMap)
    }
  })

  return labelMap
}

export const buildIconMap = (items, iconMap = {}) => {
  items.forEach((item) => {
    if (item.icon) {
      iconMap[item.key] = item.icon
    }

    if (item.children?.length) {
      buildIconMap(item.children, iconMap)
    }
  })

  return iconMap
}

export const getMenuIconComponent = (iconName, fallbackPath = '') => {
  if (iconName && MENU_ICON_MAP[iconName]) {
    return MENU_ICON_MAP[iconName]
  }

  if (fallbackPath && PATH_FALLBACK_ICON_MAP[fallbackPath]) {
    return PATH_FALLBACK_ICON_MAP[fallbackPath]
  }

  return FileTextIcon
}

export const NavIcon = ({ iconName, fallbackPath = '', className }) =>
  createElement(getMenuIconComponent(iconName, fallbackPath), { className })

export const findItemTrail = (items, targetPath, parentTrail = []) => {
  for (const item of items) {
    if (item.key === targetPath) {
      return [...parentTrail, item]
    }

    if (item.children?.length) {
      const childTrail = findItemTrail(item.children, targetPath, [...parentTrail, item])
      if (childTrail.length > 0) {
        return childTrail
      }

      if (item.redirect === targetPath) {
        return [...parentTrail, item]
      }
    }

    if (item.redirect === targetPath) {
      return [...parentTrail, item]
    }
  }

  return []
}

export const buildBreadcrumbItems = (menuItems, targetPath) => {
  const matchedTrail = findItemTrail(menuItems, targetPath)

  if (matchedTrail.length > 0) {
    return matchedTrail.map((item) => ({
      key: item.key,
      label: item.label,
      path: resolveMenuTarget(item),
      icon: item.icon,
    }))
  }

  if (DEFAULT_BREADCRUMB_LABELS[targetPath]) {
    return [
      {
        key: targetPath,
        label: DEFAULT_BREADCRUMB_LABELS[targetPath],
        path: targetPath,
      },
    ]
  }

  return [
    {
      key: targetPath,
      label: targetPath,
      path: targetPath,
    },
  ]
}

export const findOpenKeys = (items, targetKey, parentKeys = []) => {
  for (const item of items) {
    if (item.key === targetKey) {
      return parentKeys
    }

    if (item.children?.length) {
      const childKeys = findOpenKeys(item.children, targetKey, [...parentKeys, item.key])
      if (childKeys.length > 0) {
        return childKeys
      }

      if (item.redirect === targetKey) {
        return [...parentKeys, item.key]
      }
    }

    if (item.redirect === targetKey) {
      return parentKeys
    }
  }

  return []
}

export const hasActiveChild = (item, targetPath) => {
  if (item.key === targetPath || item.redirect === targetPath) {
    return true
  }

  return item.children?.some((child) => hasActiveChild(child, targetPath)) || false
}

export const flattenLeafMenuItems = (items = [], parentLabels = []) => {
  const result = []

  items.forEach((item) => {
    if (item.children?.length) {
      result.push(...flattenLeafMenuItems(item.children, [...parentLabels, item.label]))
      return
    }

    const path = resolveMenuTarget(item)
    result.push({
      key: path,
      path,
      label: item.label,
      icon: item.icon,
      groupPath: parentLabels.join(' / '),
      keywords: ROUTE_SEARCH_KEYWORDS[path] || [],
    })
  })

  return result
}

export const getUserInitials = (userInfo) => {
  const source = userInfo?.nickname || userInfo?.username || '用户'
  return source.replace(/\s+/g, '').slice(0, 2).toUpperCase()
}
