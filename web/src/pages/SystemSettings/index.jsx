import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AppWindowIcon,
  CheckCircle2Icon,
  CloudIcon,
  LogsIcon,
  RefreshCwIcon,
  RotateCcwIcon,
  SaveIcon,
  ShieldIcon,
} from 'lucide-react'

import api from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { cn } from '@/lib/utils'
import { dispatchAppMetaUpdated } from '@/utils/appMeta'
import { LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM } from '@/utils/loginPageImageLayout'

import ApplicationSection from './components/ApplicationSection'
import LoggingSection from './components/LoggingSection'
import SecuritySection from './components/SecuritySection'
import StorageSection from './components/StorageSection'
import {
  defaultApplicationValues,
  defaultLoggingValues,
  defaultLoginPageImage,
  defaultSecurityValues,
  defaultStorageValues,
  isSectionDirty,
  maxLoginPageImageSize,
  validateApplicationSettings,
  validateLoggingSettings,
  validateSecuritySettings,
  validateStorageSettings,
} from './constants'

const SETTINGS_SECTIONS = [
  {
    key: 'application',
    title: '基础与外观',
    description: '品牌标识、通知偏好与登录图',
    saveLabel: '保存基础设置',
    icon: AppWindowIcon,
  },
  {
    key: 'logging',
    title: '日志配置',
    description: '目录、轮转周期与访问日志',
    saveLabel: '保存日志设置',
    icon: LogsIcon,
  },
  {
    key: 'security',
    title: '安全策略',
    description: '注册入口、密码强度与限流',
    saveLabel: '保存安全设置',
    icon: ShieldIcon,
  },
  {
    key: 'storage',
    title: '存储设置',
    description: '本地磁盘与对象存储引擎',
    saveLabel: '保存存储设置',
    icon: CloudIcon,
  },
]

const SettingsSkeleton = () => (
  <div className="flex flex-col gap-5">
    <div className="grid gap-5 xl:grid-cols-2">
      {Array.from({ length: 2 }).map((_, index) => (
        <Card key={`settings-skeleton-${index}`}>
          <CardHeader className="gap-2">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-4 w-64" />
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <Skeleton className="h-10 w-full rounded-lg" />
            <Skeleton className="h-10 w-full rounded-lg" />
            <Skeleton className="h-20 w-full rounded-lg" />
          </CardContent>
        </Card>
      ))}
    </div>
    <Card>
      <CardHeader className="gap-2">
        <Skeleton className="h-5 w-36" />
        <Skeleton className="h-4 w-72" />
      </CardHeader>
      <CardContent className="grid gap-5 xl:grid-cols-2">
        <Skeleton className="h-56 w-full rounded-xl" />
        <Skeleton className="h-56 w-full rounded-xl" />
      </CardContent>
    </Card>
  </div>
)

const SystemSettings = () => {
  const [activeSection, setActiveSection] = useState('application')

  const [applicationValues, setApplicationValues] = useState(defaultApplicationValues)
  const [savedApplicationValues, setSavedApplicationValues] = useState(defaultApplicationValues)
  const [loggingValues, setLoggingValues] = useState(defaultLoggingValues)
  const [savedLoggingValues, setSavedLoggingValues] = useState(defaultLoggingValues)
  const [securityValues, setSecurityValues] = useState(defaultSecurityValues)
  const [savedSecurityValues, setSavedSecurityValues] = useState(defaultSecurityValues)
  const [storageValues, setStorageValues] = useState(defaultStorageValues)
  const [savedStorageValues, setSavedStorageValues] = useState(defaultStorageValues)

  const [applicationErrors, setApplicationErrors] = useState({})
  const [loggingErrors, setLoggingErrors] = useState({})
  const [securityErrors, setSecurityErrors] = useState({})
  const [storageErrors, setStorageErrors] = useState({})

  const [loading, setLoading] = useState(true)
  const [savingSection, setSavingSection] = useState('')
  const [uploadingLoginImage, setUploadingLoginImage] = useState(false)
  const [pendingLoginImageFile, setPendingLoginImageFile] = useState(null)
  const [pendingLoginImagePreviewUrl, setPendingLoginImagePreviewUrl] = useState('')

  const loginImageInputRef = useRef(null)
  const activeFormRef = useRef(null)

  const { handleBusinessError, handleError, showSuccess, showWarning } = useErrorHandler()
  const provider = storageValues.provider || 'local'
  const loginPageImagePreview =
    pendingLoginImagePreviewUrl ||
    applicationValues.login_page_image_url?.trim() ||
    defaultLoginPageImage

  const clearPendingPreviewUrl = useCallback(() => {
    setPendingLoginImagePreviewUrl((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return ''
    })
  }, [])

  useEffect(
    () => () => {
      if (pendingLoginImagePreviewUrl.startsWith('blob:')) {
        URL.revokeObjectURL(pendingLoginImagePreviewUrl)
      }
    },
    [pendingLoginImagePreviewUrl],
  )

  const fetchSystemSettings = useCallback(async () => {
    setLoading(true)
    try {
      const [applicationResponse, loggingResponse, securityResponse, storageResponse] =
        await Promise.all([
          api.systemSettings.getApplicationSettings(),
          api.systemSettings.getLoggingSettings(),
          api.systemSettings.getSecuritySettings(),
          api.systemSettings.getStorageSettings(),
        ])

      const applicationData = applicationResponse.data || {}
      const loggingData = loggingResponse.data || {}
      const securityData = securityResponse.data || {}
      const storageData = storageResponse.data || {}

      const nextApplication = {
        app_title: applicationData.app_title || defaultApplicationValues.app_title,
        project_name: applicationData.project_name || defaultApplicationValues.project_name,
        app_description:
          applicationData.app_description || defaultApplicationValues.app_description,
        debug: Boolean(applicationData.debug),
        environment: applicationData.environment || defaultApplicationValues.environment,
        login_page_image_url: applicationData.login_page_image_url || '',
        login_page_image_mode:
          applicationData.login_page_image_mode || defaultApplicationValues.login_page_image_mode,
        login_page_image_zoom: Number(
          applicationData.login_page_image_zoom ?? defaultApplicationValues.login_page_image_zoom,
        ),
        login_page_image_position_x: Number(
          applicationData.login_page_image_position_x ??
            defaultApplicationValues.login_page_image_position_x,
        ),
        login_page_image_position_y: Number(
          applicationData.login_page_image_position_y ??
            defaultApplicationValues.login_page_image_position_y,
        ),
        notification_position:
          applicationData.notification_position || defaultApplicationValues.notification_position,
        notification_duration: String(
          applicationData.notification_duration || defaultApplicationValues.notification_duration,
        ),
        notification_visible_toasts: String(
          applicationData.notification_visible_toasts ||
            defaultApplicationValues.notification_visible_toasts,
        ),
      }

      const nextLogging = {
        logs_root: loggingData.logs_root || defaultLoggingValues.logs_root,
        log_retention_days: String(
          loggingData.log_retention_days || defaultLoggingValues.log_retention_days,
        ),
        log_rotation: loggingData.log_rotation || defaultLoggingValues.log_rotation,
        log_max_file_size: loggingData.log_max_file_size || defaultLoggingValues.log_max_file_size,
        log_enable_access_log:
          loggingData.log_enable_access_log ?? defaultLoggingValues.log_enable_access_log,
        access_log_requires_restart: loggingData.access_log_requires_restart ?? false,
      }

      const nextSecurity = {
        registration_enabled: Boolean(
          securityData.registration_enabled ?? defaultSecurityValues.registration_enabled,
        ),
        password_min_length: String(
          securityData.password_min_length || defaultSecurityValues.password_min_length,
        ),
        password_require_uppercase:
          securityData.password_require_uppercase ??
          defaultSecurityValues.password_require_uppercase,
        password_require_lowercase:
          securityData.password_require_lowercase ??
          defaultSecurityValues.password_require_lowercase,
        password_require_digits:
          securityData.password_require_digits ?? defaultSecurityValues.password_require_digits,
        password_require_special:
          securityData.password_require_special ?? defaultSecurityValues.password_require_special,
        rate_limit_enabled:
          securityData.rate_limit_enabled ?? defaultSecurityValues.rate_limit_enabled,
        rate_limit_max_requests: String(
          securityData.rate_limit_max_requests || defaultSecurityValues.rate_limit_max_requests,
        ),
        rate_limit_window_seconds: String(
          securityData.rate_limit_window_seconds || defaultSecurityValues.rate_limit_window_seconds,
        ),
        ip_whitelist: securityData.ip_whitelist || '',
      }

      const nextStorage = {
        provider: storageData.provider || defaultStorageValues.provider,
        local_upload_dir: storageData.local_upload_dir || defaultStorageValues.local_upload_dir,
        local_full_url: storageData.local_full_url || '',
        oss_access_key_id: storageData.oss_access_key_id || '',
        oss_access_key_secret: '',
        oss_access_key_secret_configured: Boolean(storageData.oss_access_key_secret_configured),
        oss_bucket_name: storageData.oss_bucket_name || '',
        oss_endpoint: storageData.oss_endpoint || '',
        oss_bucket_domain: storageData.oss_bucket_domain || '',
        oss_upload_dir: storageData.oss_upload_dir || defaultStorageValues.oss_upload_dir,
      }

      setApplicationValues(nextApplication)
      setSavedApplicationValues(nextApplication)
      setLoggingValues(nextLogging)
      setSavedLoggingValues(nextLogging)
      setSecurityValues(nextSecurity)
      setSavedSecurityValues(nextSecurity)
      setStorageValues(nextStorage)
      setSavedStorageValues(nextStorage)
      setApplicationErrors({})
      setLoggingErrors({})
      setSecurityErrors({})
      setStorageErrors({})
      setPendingLoginImageFile(null)
      clearPendingPreviewUrl()
    } catch (error) {
      handleError(error, '获取系统设置失败')
    } finally {
      setLoading(false)
    }
  }, [clearPendingPreviewUrl, handleError])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchSystemSettings()
    })
    return () => {
      active = false
    }
  }, [fetchSystemSettings])

  const dirtyMap = useMemo(
    () => ({
      application:
        Boolean(pendingLoginImageFile) || isSectionDirty(applicationValues, savedApplicationValues),
      logging: isSectionDirty(loggingValues, savedLoggingValues),
      security: isSectionDirty(securityValues, savedSecurityValues),
      storage: isSectionDirty(storageValues, savedStorageValues),
    }),
    [
      applicationValues,
      loggingValues,
      pendingLoginImageFile,
      savedApplicationValues,
      savedLoggingValues,
      savedSecurityValues,
      savedStorageValues,
      securityValues,
      storageValues,
    ],
  )

  const activeSectionMeta =
    SETTINGS_SECTIONS.find((section) => section.key === activeSection) || SETTINGS_SECTIONS[0]
  const isActiveSectionDirty = dirtyMap[activeSection]
  const totalDirtyCount = Object.values(dirtyMap).filter(Boolean).length

  useEffect(() => {
    const handleKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        if (!loading && !savingSection && isActiveSectionDirty) {
          activeFormRef.current?.requestSubmit()
        }
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isActiveSectionDirty, loading, savingSection])

  const updateApplicationField = (field, value) => {
    setApplicationValues((current) => ({ ...current, [field]: value }))
    setApplicationErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateLoginPageImageUrl = (value) => {
    setPendingLoginImageFile(null)
    clearPendingPreviewUrl()
    updateApplicationField('login_page_image_url', value)
  }

  const updateLoggingField = (field, value) => {
    setLoggingValues((current) => ({ ...current, [field]: value }))
    setLoggingErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateSecurityField = (field, value) => {
    setSecurityValues((current) => ({ ...current, [field]: value }))
    setSecurityErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateStorageField = (field, value) => {
    setStorageValues((current) => ({ ...current, [field]: value }))
    setStorageErrors((current) => ({ ...current, [field]: undefined }))
  }

  const handleImageFileSelected = (file) => {
    if (!file) return
    if (!file.type.startsWith('image/')) {
      showWarning('请选择图片文件')
      return
    }
    if (file.size > maxLoginPageImageSize) {
      showWarning('登录页图片不能超过 10MB')
      return
    }

    setPendingLoginImageFile(file)
    setPendingLoginImagePreviewUrl((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return URL.createObjectURL(file)
    })
    setApplicationValues((current) => ({
      ...current,
      login_page_image_zoom: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.zoom,
      login_page_image_position_x: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionX,
      login_page_image_position_y: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionY,
    }))
    showSuccess('图片已就绪，点击「保存基础设置」后生效')
  }

  const restoreDefaultLoginImage = () => {
    setPendingLoginImageFile(null)
    clearPendingPreviewUrl()
    setApplicationValues((current) => ({
      ...current,
      login_page_image_url: '',
      login_page_image_zoom: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.zoom,
      login_page_image_position_x: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionX,
      login_page_image_position_y: LOGIN_PAGE_IMAGE_DEFAULT_TRANSFORM.positionY,
    }))
  }

  const resetActiveSection = () => {
    if (activeSection === 'application') {
      setApplicationValues(savedApplicationValues)
      setApplicationErrors({})
      setPendingLoginImageFile(null)
      clearPendingPreviewUrl()
    } else if (activeSection === 'logging') {
      setLoggingValues(savedLoggingValues)
      setLoggingErrors({})
    } else if (activeSection === 'security') {
      setSecurityValues(savedSecurityValues)
      setSecurityErrors({})
    } else if (activeSection === 'storage') {
      setStorageValues(savedStorageValues)
      setStorageErrors({})
    }
  }

  const saveApplicationSettings = async (event) => {
    event.preventDefault()
    const nextErrors = validateApplicationSettings(applicationValues)
    if (Object.keys(nextErrors).length > 0) {
      setApplicationErrors(nextErrors)
      return
    }

    setSavingSection('application')
    setUploadingLoginImage(Boolean(pendingLoginImageFile))
    try {
      const payload = new FormData()
      payload.append('app_title', applicationValues.app_title.trim())
      payload.append('project_name', applicationValues.project_name.trim())
      payload.append('app_description', applicationValues.app_description.trim())
      payload.append('debug', String(applicationValues.debug))
      payload.append('login_page_image_url', applicationValues.login_page_image_url.trim())
      payload.append(
        'login_page_image_mode',
        applicationValues.login_page_image_mode || defaultApplicationValues.login_page_image_mode,
      )
      payload.append(
        'login_page_image_zoom',
        String(Number(applicationValues.login_page_image_zoom)),
      )
      payload.append(
        'login_page_image_position_x',
        String(Number(applicationValues.login_page_image_position_x)),
      )
      payload.append(
        'login_page_image_position_y',
        String(Number(applicationValues.login_page_image_position_y)),
      )
      payload.append(
        'notification_position',
        applicationValues.notification_position || defaultApplicationValues.notification_position,
      )
      payload.append(
        'notification_duration',
        String(Number(applicationValues.notification_duration)),
      )
      payload.append(
        'notification_visible_toasts',
        String(Number(applicationValues.notification_visible_toasts)),
      )
      if (pendingLoginImageFile) {
        payload.append('login_page_image_action', 'replace')
        payload.append('login_page_image_file', pendingLoginImageFile)
      } else if (!applicationValues.login_page_image_url.trim()) {
        payload.append('login_page_image_action', 'remove')
      } else {
        payload.append('login_page_image_action', 'keep')
      }

      const response = await api.systemSettings.updateApplicationSettings(payload)
      const data = response.data || {}

      const nextSaved = {
        ...applicationValues,
        app_title: data.app_title || applicationValues.app_title.trim(),
        project_name: data.project_name || applicationValues.project_name.trim(),
        app_description: data.app_description || applicationValues.app_description.trim(),
        debug: Boolean(data.debug),
        login_page_image_url: data.login_page_image_url || '',
        login_page_image_mode:
          data.login_page_image_mode || applicationValues.login_page_image_mode,
        login_page_image_zoom: Number(
          data.login_page_image_zoom ?? applicationValues.login_page_image_zoom,
        ),
        login_page_image_position_x: Number(
          data.login_page_image_position_x ?? applicationValues.login_page_image_position_x,
        ),
        login_page_image_position_y: Number(
          data.login_page_image_position_y ?? applicationValues.login_page_image_position_y,
        ),
        notification_position:
          data.notification_position || applicationValues.notification_position,
        notification_duration: String(
          data.notification_duration || applicationValues.notification_duration,
        ),
        notification_visible_toasts: String(
          data.notification_visible_toasts || applicationValues.notification_visible_toasts,
        ),
      }

      setApplicationValues(nextSaved)
      setSavedApplicationValues(nextSaved)
      setPendingLoginImageFile(null)
      clearPendingPreviewUrl()

      dispatchAppMetaUpdated({
        app_title: nextSaved.app_title,
        project_name: nextSaved.project_name,
        app_description: nextSaved.app_description,
        login_page_image_url: nextSaved.login_page_image_url,
        login_page_image_mode: nextSaved.login_page_image_mode,
        login_page_image_zoom: nextSaved.login_page_image_zoom,
        login_page_image_position_x: nextSaved.login_page_image_position_x,
        login_page_image_position_y: nextSaved.login_page_image_position_y,
        notification_position: nextSaved.notification_position,
        notification_duration: Number(nextSaved.notification_duration),
        notification_visible_toasts: Number(nextSaved.notification_visible_toasts),
      })
      showSuccess('基础设置已保存')
    } catch (error) {
      handleBusinessError(error, '保存基础设置失败')
    } finally {
      setSavingSection('')
      setUploadingLoginImage(false)
    }
  }

  const saveLoggingSettings = async (event) => {
    event.preventDefault()
    const nextErrors = validateLoggingSettings(loggingValues)
    if (Object.keys(nextErrors).length > 0) {
      setLoggingErrors(nextErrors)
      return
    }

    setSavingSection('logging')
    try {
      const payload = {
        logs_root: loggingValues.logs_root.trim(),
        log_retention_days: Number(loggingValues.log_retention_days),
        log_rotation: loggingValues.log_rotation.trim(),
        log_max_file_size: loggingValues.log_max_file_size.trim(),
        log_enable_access_log: loggingValues.log_enable_access_log,
      }
      const response = await api.systemSettings.updateLoggingSettings(payload)
      const data = response.data || payload

      const nextSaved = {
        logs_root: data.logs_root || payload.logs_root,
        log_retention_days: String(data.log_retention_days || payload.log_retention_days),
        log_rotation: data.log_rotation || payload.log_rotation,
        log_max_file_size: data.log_max_file_size || payload.log_max_file_size,
        log_enable_access_log: Boolean(data.log_enable_access_log),
        access_log_requires_restart: data.access_log_requires_restart ?? false,
      }
      setLoggingValues(nextSaved)
      setSavedLoggingValues(nextSaved)
      showSuccess('日志设置已保存')
    } catch (error) {
      handleBusinessError(error, '保存日志设置失败')
    } finally {
      setSavingSection('')
    }
  }

  const saveSecuritySettings = async (event) => {
    event.preventDefault()
    const nextErrors = validateSecuritySettings(securityValues)
    if (Object.keys(nextErrors).length > 0) {
      setSecurityErrors(nextErrors)
      return
    }

    setSavingSection('security')
    try {
      const payload = {
        registration_enabled: Boolean(securityValues.registration_enabled),
        password_min_length: Number(securityValues.password_min_length),
        password_require_uppercase: securityValues.password_require_uppercase,
        password_require_lowercase: securityValues.password_require_lowercase,
        password_require_digits: securityValues.password_require_digits,
        password_require_special: securityValues.password_require_special,
        rate_limit_enabled: securityValues.rate_limit_enabled,
        rate_limit_max_requests: Number(securityValues.rate_limit_max_requests),
        rate_limit_window_seconds: Number(securityValues.rate_limit_window_seconds),
        ip_whitelist: securityValues.ip_whitelist,
      }
      const response = await api.systemSettings.updateSecuritySettings(payload)
      const data = response.data || payload

      const nextSaved = {
        ...securityValues,
        registration_enabled: Boolean(data.registration_enabled),
        password_min_length: String(data.password_min_length || payload.password_min_length),
        password_require_uppercase: Boolean(data.password_require_uppercase),
        password_require_lowercase: Boolean(data.password_require_lowercase),
        password_require_digits: Boolean(data.password_require_digits),
        password_require_special: Boolean(data.password_require_special),
        rate_limit_enabled: Boolean(data.rate_limit_enabled),
        rate_limit_max_requests: String(
          data.rate_limit_max_requests || payload.rate_limit_max_requests,
        ),
        rate_limit_window_seconds: String(
          data.rate_limit_window_seconds || payload.rate_limit_window_seconds,
        ),
        ip_whitelist: data.ip_whitelist || '',
      }
      setSecurityValues(nextSaved)
      setSavedSecurityValues(nextSaved)
      dispatchAppMetaUpdated({
        registration_enabled: nextSaved.registration_enabled,
        password_policy: {
          password_min_length: Number(nextSaved.password_min_length),
          password_require_uppercase: nextSaved.password_require_uppercase,
          password_require_lowercase: nextSaved.password_require_lowercase,
          password_require_digits: nextSaved.password_require_digits,
          password_require_special: nextSaved.password_require_special,
        },
      })
      showSuccess('安全设置已保存')
    } catch (error) {
      handleBusinessError(error, '保存安全设置失败')
    } finally {
      setSavingSection('')
    }
  }

  const saveStorageSettings = async (event) => {
    event.preventDefault()
    const nextErrors = validateStorageSettings(storageValues)
    if (Object.keys(nextErrors).length > 0) {
      setStorageErrors(nextErrors)
      return
    }

    setSavingSection('storage')
    try {
      const { oss_access_key_secret_configured: _configured, ...restStorage } = storageValues
      const payload = { ...restStorage, provider }
      const response = await api.systemSettings.updateStorageSettings(payload)
      const data = response.data || payload

      const nextSaved = {
        provider: data.provider || defaultStorageValues.provider,
        local_upload_dir: data.local_upload_dir || defaultStorageValues.local_upload_dir,
        local_full_url: data.local_full_url || '',
        oss_access_key_id: data.oss_access_key_id || '',
        oss_access_key_secret: '',
        oss_access_key_secret_configured: Boolean(
          data.oss_access_key_secret_configured ?? Boolean(payload.oss_access_key_secret),
        ),
        oss_bucket_name: data.oss_bucket_name || '',
        oss_endpoint: data.oss_endpoint || '',
        oss_bucket_domain: data.oss_bucket_domain || '',
        oss_upload_dir: data.oss_upload_dir || defaultStorageValues.oss_upload_dir,
      }
      setStorageValues(nextSaved)
      setSavedStorageValues(nextSaved)
      showSuccess('存储设置已保存')
    } catch (error) {
      handleBusinessError(error, '保存存储设置失败')
    } finally {
      setSavingSection('')
    }
  }

  const submitHandlers = {
    application: saveApplicationSettings,
    logging: saveLoggingSettings,
    security: saveSecuritySettings,
    storage: saveStorageSettings,
  }

  const isProd = String(applicationValues.environment || '').toLowerCase() === 'prod'

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-4 border-b pb-5 md:flex-row md:items-end md:justify-between">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-2xl font-semibold tracking-tight">系统设置</h1>
          <p className="text-sm text-muted-foreground">
            按功能域集中管理应用品牌、日志落盘、安全策略与文件存储引擎
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={isProd ? 'destructive' : 'secondary'}>
            环境 {applicationValues.environment}
          </Badge>
          <Badge variant="outline">调试 {applicationValues.debug ? '开启' : '关闭'}</Badge>
          <Badge variant="outline">
            注册 {securityValues.registration_enabled ? '开放' : '关闭'}
          </Badge>
          <Badge variant="outline">存储 {provider === 'oss' ? 'OSS' : '本地'}</Badge>
          {totalDirtyCount > 0 ? (
            <Badge
              variant="outline"
              className="border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300"
            >
              {totalDirtyCount} 个分组未保存
            </Badge>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void fetchSystemSettings()}
            disabled={loading || Boolean(savingSection)}
          >
            <RefreshCwIcon className={cn('size-3.5', loading && 'animate-spin')} />
            重新加载
          </Button>
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-[232px_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-28 lg:self-start">
          <nav
            aria-label="系统设置分组"
            className="flex gap-2 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible lg:pb-0"
          >
            {SETTINGS_SECTIONS.map((section) => {
              const Icon = section.icon
              const active = activeSection === section.key
              const dirty = dirtyMap[section.key]
              return (
                <button
                  key={section.key}
                  type="button"
                  aria-current={active ? 'page' : undefined}
                  onClick={() => setActiveSection(section.key)}
                  className={cn(
                    'flex shrink-0 items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-all lg:w-full',
                    active
                      ? 'border-primary/40 bg-primary/8 text-foreground shadow-xs'
                      : 'border-transparent bg-card/60 text-muted-foreground hover:border-border/70 hover:bg-muted/40 hover:text-foreground',
                  )}
                >
                  <div
                    className={cn(
                      'flex size-8 shrink-0 items-center justify-center rounded-lg',
                      active
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground',
                    )}
                  >
                    <Icon className="size-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium">{section.title}</span>
                      {dirty ? (
                        <span
                          className="size-2 shrink-0 rounded-full bg-amber-500"
                          title="有未保存更改"
                        />
                      ) : null}
                    </div>
                    <p className="hidden truncate text-xs text-muted-foreground lg:block">
                      {section.description}
                    </p>
                  </div>
                </button>
              )
            })}
          </nav>
        </aside>

        <div className="min-w-0">
          {loading ? (
            <SettingsSkeleton />
          ) : (
            <form
              ref={activeFormRef}
              className="flex flex-col gap-5"
              onSubmit={submitHandlers[activeSection]}
            >
              {activeSection === 'application' ? (
                <ApplicationSection
                  values={applicationValues}
                  errors={applicationErrors}
                  loginImageInputRef={loginImageInputRef}
                  loginPageImagePreview={loginPageImagePreview}
                  pendingLoginImageFile={pendingLoginImageFile}
                  uploadingLoginImage={uploadingLoginImage}
                  onFieldChange={updateApplicationField}
                  onImageUrlChange={updateLoginPageImageUrl}
                  onImageFileSelected={handleImageFileSelected}
                  onRestoreDefaultImage={restoreDefaultLoginImage}
                  onImageTransformChange={(nextTransform) => {
                    setApplicationValues((current) => ({
                      ...current,
                      login_page_image_zoom: nextTransform.zoom,
                      login_page_image_position_x: nextTransform.positionX,
                      login_page_image_position_y: nextTransform.positionY,
                    }))
                  }}
                />
              ) : null}

              {activeSection === 'logging' ? (
                <LoggingSection
                  values={loggingValues}
                  errors={loggingErrors}
                  onFieldChange={updateLoggingField}
                />
              ) : null}

              {activeSection === 'security' ? (
                <SecuritySection
                  values={securityValues}
                  errors={securityErrors}
                  onFieldChange={updateSecurityField}
                />
              ) : null}

              {activeSection === 'storage' ? (
                <StorageSection
                  values={storageValues}
                  errors={storageErrors}
                  onFieldChange={updateStorageField}
                />
              ) : null}

              <div className="sticky bottom-0 z-20 -mx-1 bg-gradient-to-t from-background via-background/95 to-transparent px-1 pt-3 pb-2">
                <div
                  className={cn(
                    'flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 shadow-sm backdrop-blur-md transition-all',
                    isActiveSectionDirty
                      ? 'border-amber-500/40 bg-background/95 shadow-md'
                      : 'border-border/80 bg-background/90',
                  )}
                >
                  <div className="flex items-center gap-2 text-sm">
                    {isActiveSectionDirty ? (
                      <>
                        <span className="size-2 rounded-full bg-amber-500" />
                        <span className="font-medium text-foreground">
                          「{activeSectionMeta.title}」存在未保存的更改
                        </span>
                        <span className="hidden text-xs text-muted-foreground sm:inline">
                          · 按 Ctrl+S 可快速保存
                        </span>
                      </>
                    ) : (
                      <>
                        <CheckCircle2Icon className="size-4 text-muted-foreground" />
                        <span className="text-muted-foreground">
                          「{activeSectionMeta.title}」已与服务端同步
                        </span>
                      </>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={resetActiveSection}
                      disabled={!isActiveSectionDirty || Boolean(savingSection)}
                    >
                      <RotateCcwIcon data-icon="inline-start" />
                      还原更改
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={!isActiveSectionDirty || savingSection === activeSection}
                    >
                      <SaveIcon data-icon="inline-start" />
                      {savingSection === activeSection ? '保存中...' : activeSectionMeta.saveLabel}
                    </Button>
                  </div>
                </div>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}

export default SystemSettings
