import { Navigate } from 'react-router-dom'

import { findFirstAccessiblePath } from '@/utils/permission'
import { getStoredMenus, getStoredUserInfo, hasSession } from '@/utils/session'

const LoginRedirect = () => {
  const authenticated = hasSession()

  if (authenticated) {
    const userInfo = getStoredUserInfo()
    const target = userInfo?.is_superuser ? '/dashboard' : findFirstAccessiblePath(getStoredMenus())
    return <Navigate to={target} replace />
  }

  return <Navigate to="/login" replace />
}

export default LoginRedirect
