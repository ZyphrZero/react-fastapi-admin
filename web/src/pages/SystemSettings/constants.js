import { LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM } from '@/utils/loginPageImageLayout'

export const defaultApplicationValues = {
  app_title: 'React FastAPI Admin',
  project_name: 'React FastAPI Admin',
  app_description: 'React FastAPI Admin Description',
  debug: false,
  environment: 'dev',
  login_page_image_url: '',
  login_page_image_mode: 'contain',
  login_page_image_zoom: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.zoom,
  login_page_image_position_x: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionX,
  login_page_image_position_y: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionY,
  notification_position: 'top-right',
  notification_duration: '4000',
  notification_visible_toasts: '3',
}

export const defaultLoginPageImage = '/login-panel-illustration.svg'

export const loginPageImageModeOptions = [
  { value: 'contain', label: '适应', hint: '完整显示图片' },
  { value: 'cover', label: '填充', hint: '铺满裁剪边缘' },
  { value: 'fill', label: '拉伸', hint: '按比例拉伸' },
  { value: 'repeat', label: '平铺', hint: '纹理重复铺满' },
]

export const notificationPositionOptions = [
  { value: 'top-left', label: '左上角' },
  { value: 'top-center', label: '顶部居中' },
  { value: 'top-right', label: '右上角' },
  { value: 'bottom-left', label: '左下角' },
  { value: 'bottom-center', label: '底部居中' },
  { value: 'bottom-right', label: '右下角' },
]

export const logRotationPresets = ['1 day', '12 hours', '00:00']
export const logFileSizePresets = ['10 MB', '50 MB', '100 MB']

export const defaultLoggingValues = {
  logs_root: 'app/logs',
  log_retention_days: '7',
  log_rotation: '1 day',
  log_max_file_size: '10 MB',
  log_enable_access_log: true,
  access_log_requires_restart: false,
}

export const defaultSecurityValues = {
  registration_enabled: false,
  password_min_length: '8',
  password_require_uppercase: true,
  password_require_lowercase: true,
  password_require_digits: true,
  password_require_special: true,
  rate_limit_enabled: true,
  rate_limit_max_requests: '60',
  rate_limit_window_seconds: '60',
  ip_whitelist: '',
}

export const defaultStorageValues = {
  provider: 'local',
  local_upload_dir: 'uploads',
  local_full_url: '',
  oss_access_key_id: '',
  oss_access_key_secret: '',
  oss_access_key_secret_configured: false,
  oss_bucket_name: '',
  oss_endpoint: '',
  oss_bucket_domain: '',
  oss_upload_dir: 'uploads',
}

export const maxLoginPageImageSize = 10 * 1024 * 1024

export const localFieldConfig = [
  {
    key: 'local_upload_dir',
    label: '本地上传目录',
    placeholder: '例如 uploads',
    hint: '相对于项目存储根目录的子路径，用于保存本地上传文件',
  },
  {
    key: 'local_full_url',
    label: '公开访问前缀',
    placeholder: '可选，例如 https://files.example.com',
    hint: '留空时自动拼接当前站点的 /static 静态路径',
  },
]

export const ossFieldConfig = [
  { key: 'oss_access_key_id', label: 'AccessKey ID', placeholder: '请输入 AccessKey ID' },
  {
    key: 'oss_access_key_secret',
    label: 'AccessKey Secret',
    placeholder: '请输入密钥',
    type: 'password',
  },
  { key: 'oss_bucket_name', label: 'Bucket 名称', placeholder: '例如 media-assets' },
  { key: 'oss_endpoint', label: 'Endpoint', placeholder: '请输入 Endpoint 节点地址' },
  {
    key: 'oss_bucket_domain',
    label: '自定义 CDN 域名',
    placeholder: '可选，如 cdn.example.com',
  },
  { key: 'oss_upload_dir', label: '对象存储目录前缀', placeholder: '例如 uploads' },
]

export const normalizeWhitelistItems = (value = '') =>
  String(value)
    .replace(/\r\n/g, '\n')
    .split(/[\n,;]/)
    .map((item) => item.trim())
    .filter(Boolean)

export const isSectionDirty = (current, baseline) => {
  if (!baseline) return false
  const keys = new Set([...Object.keys(current), ...Object.keys(baseline)])
  for (const key of keys) {
    if (current[key] !== baseline[key]) {
      return true
    }
  }
  return false
}

export const formatFileSize = (bytes) => {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export const validateApplicationSettings = (values) => {
  const errors = {}
  const notificationDuration = Number(values.notification_duration)
  const notificationVisibleToasts = Number(values.notification_visible_toasts)
  if (!values.app_title.trim()) errors.app_title = '请填写应用标题'
  if (!values.project_name.trim()) errors.project_name = '请填写项目名称'
  if (!values.app_description.trim()) errors.app_description = '请填写应用描述'
  if (
    !Number.isInteger(notificationDuration) ||
    notificationDuration < 1000 ||
    notificationDuration > 60000
  ) {
    errors.notification_duration = '通知时长必须为 1000 到 60000 之间的整数'
  }
  if (
    !Number.isInteger(notificationVisibleToasts) ||
    notificationVisibleToasts < 1 ||
    notificationVisibleToasts > 10
  ) {
    errors.notification_visible_toasts = '同时显示数量必须为 1 到 10 之间的整数'
  }
  return errors
}

export const validateLoggingSettings = (values) => {
  const errors = {}
  const retentionDays = Number(values.log_retention_days)

  if (!values.logs_root.trim()) errors.logs_root = '请填写日志目录'
  if (!Number.isInteger(retentionDays) || retentionDays < 1 || retentionDays > 3650) {
    errors.log_retention_days = '日志保留天数必须为 1 到 3650 之间的整数'
  }
  if (!values.log_rotation.trim()) errors.log_rotation = '请填写日志轮转周期'
  if (!values.log_max_file_size.trim()) errors.log_max_file_size = '请填写单个日志文件大小限制'
  return errors
}

export const validateSecuritySettings = (values) => {
  const errors = {}
  const passwordMinLength = Number(values.password_min_length)
  const maxRequests = Number(values.rate_limit_max_requests)
  const windowSeconds = Number(values.rate_limit_window_seconds)

  if (!Number.isInteger(passwordMinLength) || passwordMinLength < 6 || passwordMinLength > 72) {
    errors.password_min_length = '密码最小长度必须为 6 到 72 之间的整数'
  }
  if (!Number.isInteger(maxRequests) || maxRequests < 1 || maxRequests > 100000) {
    errors.rate_limit_max_requests = '最大请求数必须为 1 到 100000 之间的整数'
  }
  if (!Number.isInteger(windowSeconds) || windowSeconds < 1 || windowSeconds > 86400) {
    errors.rate_limit_window_seconds = '时间窗口必须为 1 到 86400 之间的整数'
  }
  return errors
}

export const validateStorageSettings = (values) => {
  const errors = {}
  if (!values.local_upload_dir.trim()) errors.local_upload_dir = '请填写本地上传目录'

  if (values.provider === 'oss') {
    if (!values.oss_upload_dir.trim()) {
      errors.oss_upload_dir = '请填写上传目录'
    }
    if (!values.oss_access_key_id.trim()) {
      errors.oss_access_key_id = '启用对象存储时必须填写 AccessKey ID'
    }
    if (!values.oss_access_key_secret.trim() && !values.oss_access_key_secret_configured) {
      errors.oss_access_key_secret = '启用对象存储时必须填写 AccessKey Secret'
    }
    if (!values.oss_bucket_name.trim()) {
      errors.oss_bucket_name = '启用对象存储时必须填写 Bucket 名称'
    }
    if (!values.oss_endpoint.trim()) {
      errors.oss_endpoint = '启用对象存储时必须填写 Endpoint'
    }
  }

  return errors
}
