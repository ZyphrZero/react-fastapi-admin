import { useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { canAccessPath } from '@/utils/permission'
import {
  getStoredMenus,
  getStoredUserInfo,
  hasSession,
  subscribeSessionChange,
} from '@/utils/session'

const readAuthSnapshot = () => ({
  authenticated: hasSession(),
  userInfo: getStoredUserInfo(),
  menus: getStoredMenus(),
})

const PermissionRoute = ({ children, requiredPath }) => {
  const location = useLocation()
  const [snapshot, setSnapshot] = useState(() => readAuthSnapshot())

  useEffect(() => subscribeSessionChange(() => setSnapshot(readAuthSnapshot())), [])

  if (!snapshot.authenticated) {
    return <Navigate to="/login" replace />
  }

  if (snapshot.userInfo?.is_superuser) {
    return children
  }

  if (!canAccessPath(requiredPath, snapshot.menus)) {
    return <Navigate to="/forbidden" replace state={{ from: location.pathname }} />
  }

  return children
}

export default PermissionRoute
