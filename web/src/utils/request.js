import ky from 'ky'

import { handleAuthError, isBusinessError, isBusinessSuccess } from '@/utils/errorHandler'
import {
  clearSession,
  getAccessToken,
  hasRefreshSession,
  markRefreshSession,
  setAccessToken,
} from '@/utils/session'

const API_BASE_URL = '/api/v1'
const DEFAULT_TIMEOUT = 10000

const httpClient = ky.create({
  prefix: API_BASE_URL,
  timeout: DEFAULT_TIMEOUT,
  retry: 0,
  throwHttpErrors: false,
})

const refreshClient = ky.create({
  prefix: API_BASE_URL,
  timeout: DEFAULT_TIMEOUT,
  retry: 0,
  credentials: 'include',
  headers: {
    'X-Requested-With': 'XMLHttpRequest',
  },
  throwHttpErrors: false,
})

let refreshPromise = null
let authErrorHandled = false

const triggerAuthRedirectOnce = () => {
  if (authErrorHandled) {
    return
  }
  authErrorHandled = true
  clearSession()
  handleAuthError(401)
  window.setTimeout(() => {
    authErrorHandled = false
  }, 1000)
}

const normalizePath = (url) => String(url || '').replace(/^\/+/, '')

const buildSearchParams = (params) => {
  if (!params) {
    return undefined
  }
  if (params instanceof URLSearchParams) {
    return params
  }

  const searchParams = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) {
      continue
    }
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item !== undefined && item !== null) {
          searchParams.append(key, String(item))
        }
      }
    } else {
      searchParams.append(key, String(value))
    }
  }
  return searchParams
}

const createHttpError = (response, message) => {
  const error = new Error(message)
  error.response = response
  return error
}

const parseResponsePayload = async (rawResponse, responseType) => {
  if (responseType === 'blob' && rawResponse.ok) {
    return rawResponse.blob()
  }

  if (rawResponse.status === 204) {
    return null
  }

  const contentType = (rawResponse.headers.get('content-type') || '').toLowerCase()
  if (contentType.includes('application/json')) {
    try {
      return await rawResponse.json()
    } catch {
      return null
    }
  }

  const text = await rawResponse.text()
  if (!text) {
    return null
  }
  try {
    return JSON.parse(text)
  } catch {
    if (contentType.includes('text/html') || text.trimStart().startsWith('<!')) {
      return { code: 404, msg: '接口不存在或返回了非 JSON 响应', data: null }
    }
    return text
  }
}

const refreshAccessToken = async () => {
  if (!hasRefreshSession()) {
    throw new Error('Missing refresh token')
  }

  const rawResponse = await refreshClient.post('base/refresh_token')
  const data = await parseResponsePayload(rawResponse)
  const wrapped = { status: rawResponse.status, data, headers: rawResponse.headers }

  if (!isBusinessSuccess(wrapped)) {
    throw createHttpError(wrapped, 'Refresh token rejected')
  }

  const payload = data?.data
  if (!payload?.access_token) {
    throw new Error('Invalid refresh token response')
  }

  setAccessToken(payload.access_token)
  markRefreshSession(true)
  return payload.access_token
}

const getRefreshPromise = () => {
  if (!refreshPromise) {
    refreshPromise = refreshAccessToken().finally(() => {
      refreshPromise = null
    })
  }

  return refreshPromise
}

const executeRequest = async (config = {}) => {
  const {
    url = '',
    method = 'GET',
    params,
    data,
    headers: customHeaders,
    responseType,
    noNeedToken = false,
    noAuthRefresh = false,
    timeout = DEFAULT_TIMEOUT,
    withCredentials = false,
    _retry = false,
  } = config

  const headers = new Headers(customHeaders || {})

  let requestToken = null
  if (!noNeedToken) {
    let token = getAccessToken()
    if (!token && hasRefreshSession()) {
      try {
        token = await getRefreshPromise()
      } catch (error) {
        triggerAuthRedirectOnce()
        throw error
      }
    }

    if (token) {
      requestToken = token
      headers.set('Authorization', `Bearer ${token}`)
    }
  }

  const kyOptions = {
    method: method.toUpperCase(),
    headers,
    timeout,
    searchParams: buildSearchParams(params),
  }

  if (withCredentials) {
    kyOptions.credentials = 'include'
  }

  if (data !== undefined) {
    if (data instanceof FormData) {
      // Let the browser generate the multipart boundary automatically.
      headers.delete('Content-Type')
      kyOptions.body = data
    } else if (data instanceof Blob || data instanceof ArrayBuffer || typeof data === 'string') {
      kyOptions.body = data
    } else {
      kyOptions.json = data
    }
  }

  const rawResponse = await httpClient(normalizePath(url), kyOptions)
  const payload = await parseResponsePayload(rawResponse, responseType)
  const response = {
    status: rawResponse.status,
    data: payload,
    headers: rawResponse.headers,
    config,
  }

  if (response.status === 401 && !noNeedToken && !noAuthRefresh && !_retry && hasRefreshSession()) {
    try {
      const latestToken = getAccessToken()
      // If another concurrent request already rotated the access token, reuse it instead of triggering duplicate rotation.
      const token =
        latestToken && latestToken !== requestToken ? latestToken : await getRefreshPromise()
      const retryHeaders = new Headers(customHeaders || {})
      retryHeaders.set('Authorization', `Bearer ${token}`)
      return executeRequest({
        ...config,
        headers: retryHeaders,
        _retry: true,
      })
    } catch (refreshError) {
      triggerAuthRedirectOnce()
      throw refreshError
    }
  }

  if (!rawResponse.ok) {
    if (response.status === 401) {
      triggerAuthRedirectOnce()
    }
    throw createHttpError(response, `HTTP ${response.status}`)
  }

  if (responseType === 'blob') {
    return response
  }

  if (isBusinessSuccess(response)) {
    return response.data
  }

  if (isBusinessError(response)) {
    throw createHttpError(response, 'Business Error')
  }

  return response.data
}

const request = (config) => executeRequest(config)

request.get = (url, config = {}) => executeRequest({ ...config, url, method: 'GET' })
request.delete = (url, config = {}) => executeRequest({ ...config, url, method: 'DELETE' })
request.post = (url, data, config = {}) => executeRequest({ ...config, url, data, method: 'POST' })
request.put = (url, data, config = {}) => executeRequest({ ...config, url, data, method: 'PUT' })
request.patch = (url, data, config = {}) =>
  executeRequest({ ...config, url, data, method: 'PATCH' })

export default request
