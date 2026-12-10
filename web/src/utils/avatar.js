const SAFE_HTTP_URL_PATTERN = /^https?:\/\//i
const SAFE_DATA_IMAGE_PATTERN = /^data:image\/(?:png|jpeg|jpg|gif|webp);base64,/i
const SAFE_BLOB_URL_PATTERN = /^blob:/i

export const resolveAvatarUrl = (avatar) => {
  if (!avatar || typeof avatar !== 'string') {
    return ''
  }

  const trimmed = avatar.trim()
  if (!trimmed) {
    return ''
  }

  if (
    SAFE_HTTP_URL_PATTERN.test(trimmed) ||
    SAFE_DATA_IMAGE_PATTERN.test(trimmed) ||
    SAFE_BLOB_URL_PATTERN.test(trimmed)
  ) {
    return trimmed
  }

  // Keep /static/... relative so both Vite dev proxy and same-origin production serving work consistently.
  if (trimmed.startsWith('/static/') || (trimmed.startsWith('/') && !trimmed.startsWith('//'))) {
    return trimmed
  }

  return ''
}
