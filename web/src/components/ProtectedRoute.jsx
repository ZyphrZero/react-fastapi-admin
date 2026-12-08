import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { hasSession, subscribeSessionChange } from '@/utils/session'

const ProtectedRoute = ({ children }) => {
  const [authenticated, setAuthenticated] = useState(() => hasSession())

  useEffect(() => subscribeSessionChange(() => setAuthenticated(hasSession())), [])

  if (!authenticated) {
    return <Navigate to="/login" replace />
  }

  return children
}

export default ProtectedRoute
