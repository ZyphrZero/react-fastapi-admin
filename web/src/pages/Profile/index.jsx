import {
  ActivityIcon,
  BadgeCheckIcon,
  CheckCircle2Icon,
  CopyIcon,
  EyeIcon,
  EyeOffIcon,
  KeyRoundIcon,
  MailIcon,
  RefreshCcwIcon,
  RotateCcwIcon,
  SaveIcon,
  ShieldCheckIcon,
  ShieldIcon,
  Trash2Icon,
  UploadIcon,
  UserIcon,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import api from '@/api'
import AvatarEditorDialog from '@/components/AvatarEditorDialog'
import PasswordStrengthIndicator from '@/components/PasswordStrengthIndicator'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { usePasswordPolicy } from '@/hooks/usePasswordPolicy'
import { cn } from '@/lib/utils'
import { resolveAvatarUrl } from '@/utils/avatar'
import { getHttpStatusBadgeClass, getLatencyClass, getMethodBadgeClass } from '@/utils/httpMeta'
import {
  checkPasswordStrength,
  getPasswordChecks,
  validatePasswordAgainstPolicy,
} from '@/utils/passwordStrength'
import { clearSession, setStoredUserInfo } from '@/utils/session'

const phonePattern = /^1[3-9]\d{9}$/
const maxAvatarFileSize = 10 * 1024 * 1024

const formatDate = (dateString) => {
  if (!dateString) return '暂无数据'
  const parsed = new Date(dateString)
  if (Number.isNaN(parsed.getTime())) return String(dateString)
  return parsed.toLocaleString('zh-CN')
}

const getUserInitials = (userInfo) => {
  const source = userInfo?.nickname || userInfo?.username || '用户'
  return String(source).replace(/\s+/g, '').slice(0, 2).toUpperCase()
}

const formatShortUuid = (uuidValue) => {
  if (!uuidValue) return '-'
  const text = String(uuidValue)
  if (text.length <= 14) return text
  return `${text.slice(0, 8)}…${text.slice(-4)}`
}

const validateProfileForm = (values) => {
  const errors = {}

  if (values.nickname && values.nickname.trim().length > 30) {
    errors.nickname = '昵称不能超过 30 个字符'
  }

  if (values.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) {
    errors.email = '请输入有效的邮箱地址'
  }

  if (values.phone && !phonePattern.test(values.phone.trim())) {
    errors.phone = '请输入正确的 11 位手机号码'
  }

  return errors
}

const validatePasswordForm = (values, passwordPolicy) => {
  const errors = {}

  if (!values.oldPassword) {
    errors.oldPassword = '请输入当前密码'
  }

  if (!values.newPassword) {
    errors.newPassword = '请输入新密码'
  } else {
    const passwordError = validatePasswordAgainstPolicy(values.newPassword, passwordPolicy)
    if (passwordError) errors.newPassword = passwordError
  }

  if (!values.confirmPassword) {
    errors.confirmPassword = '请确认新密码'
  } else if (values.confirmPassword !== values.newPassword) {
    errors.confirmPassword = '两次输入的密码不一致'
  }

  return errors
}

const ProfileSkeleton = () => (
  <div className="flex flex-col gap-5">
    <div className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-center md:justify-between">
      <div className="flex items-center gap-4">
        <Skeleton className="size-14 rounded-full" />
        <div className="flex flex-col gap-2">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-4 w-64" />
        </div>
      </div>
      <div className="flex gap-2">
        <Skeleton className="h-6 w-20 rounded-full" />
        <Skeleton className="h-9 w-20 rounded-lg" />
      </div>
    </div>

    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 4 }).map((_, index) => (
        <Card key={index} size="sm">
          <CardContent className="flex items-center justify-between pt-1">
            <div className="flex flex-col gap-2">
              <Skeleton className="h-3.5 w-20" />
              <Skeleton className="h-6 w-28" />
              <Skeleton className="h-3 w-36" />
            </div>
            <Skeleton className="size-10 rounded-xl" />
          </CardContent>
        </Card>
      ))}
    </div>

    <div className="grid gap-4 xl:grid-cols-[0.88fr_1.12fr]">
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-32" />
          <Skeleton className="h-4 w-48" />
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-48 w-full rounded-xl" />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-32" />
          <Skeleton className="h-4 w-48" />
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Skeleton className="h-64 w-full rounded-xl" />
        </CardContent>
      </Card>
    </div>
  </div>
)

const Profile = () => {
  const [initialLoading, setInitialLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [userInfo, setUserInfo] = useState({})
  const [roles, setRoles] = useState([])
  const [permissionSummary, setPermissionSummary] = useState({
    is_superuser: false,
    role_count: 0,
    menu_count: 0,
    api_count: 0,
    scope_label: '',
  })
  const [recentActivities, setRecentActivities] = useState([])

  const [loading, setLoading] = useState(false)
  const [avatarUploading, setAvatarUploading] = useState(false)
  const [avatarEditorOpen, setAvatarEditorOpen] = useState(false)
  const [avatarEditorSrc, setAvatarEditorSrc] = useState('')
  const [avatarEditorFileName, setAvatarEditorFileName] = useState('')
  const [pendingAvatarFile, setPendingAvatarFile] = useState(null)
  const [pendingAvatarPreviewUrl, setPendingAvatarPreviewUrl] = useState('')

  const [passwordLoading, setPasswordLoading] = useState(false)
  const [passwordStrength, setPasswordStrength] = useState(null)
  const [showPasswords, setShowPasswords] = useState({
    oldPassword: false,
    newPassword: false,
    confirmPassword: false,
  })

  const [profileValues, setProfileValues] = useState({
    avatar: '',
    nickname: '',
    email: '',
    phone: '',
  })
  const [passwordValues, setPasswordValues] = useState({
    oldPassword: '',
    newPassword: '',
    confirmPassword: '',
  })
  const [profileErrors, setProfileErrors] = useState({})
  const [passwordErrors, setPasswordErrors] = useState({})
  const avatarInputRef = useRef(null)

  const navigate = useNavigate()
  const { handleError, handleBusinessError, showSuccess, showWarning, message } = useErrorHandler()
  const passwordPolicy = usePasswordPolicy()

  const applyUserSnapshot = useCallback((nextUserInfo, syncForm = true) => {
    setUserInfo(nextUserInfo)
    setStoredUserInfo(nextUserInfo)
    if (syncForm) {
      setProfileValues({
        avatar: nextUserInfo.avatar || '',
        nickname: nextUserInfo.nickname || '',
        email: nextUserInfo.email || '',
        phone: nextUserInfo.phone || '',
      })
    }
  }, [])

  const fetchProfileOverview = useCallback(
    async ({ syncForm = true, isManualRefresh = false } = {}) => {
      if (isManualRefresh) {
        setRefreshing(true)
      }
      try {
        const response = await api.auth.getProfileOverview()
        const payload = response.data || {}
        const nextUser = payload.user || {}

        applyUserSnapshot(nextUser, syncForm)
        setRoles(Array.isArray(payload.roles) ? payload.roles : [])
        if (payload.permission_summary) {
          setPermissionSummary(payload.permission_summary)
        }
        setRecentActivities(
          Array.isArray(payload.recent_activities) ? payload.recent_activities : [],
        )
      } catch (error) {
        handleError(error, '获取个人中心信息失败')
      } finally {
        setInitialLoading(false)
        setRefreshing(false)
      }
    },
    [applyUserSnapshot, handleError],
  )

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchProfileOverview({ syncForm: true })
    })
    return () => {
      active = false
    }
  }, [fetchProfileOverview])

  useEffect(
    () => () => {
      if (pendingAvatarPreviewUrl.startsWith('blob:')) {
        URL.revokeObjectURL(pendingAvatarPreviewUrl)
      }
    },
    [pendingAvatarPreviewUrl],
  )

  useEffect(
    () => () => {
      if (avatarEditorSrc.startsWith('blob:')) {
        URL.revokeObjectURL(avatarEditorSrc)
      }
    },
    [avatarEditorSrc],
  )

  const isProfileDirty =
    Boolean(pendingAvatarFile) ||
    (profileValues.avatar || '') !== (userInfo.avatar || '') ||
    (profileValues.nickname || '') !== (userInfo.nickname || '') ||
    (profileValues.email || '') !== (userInfo.email || '') ||
    (profileValues.phone || '') !== (userInfo.phone || '')

  const completedFieldsCount = [
    userInfo.avatar,
    userInfo.nickname,
    userInfo.email,
    userInfo.phone,
  ].filter((item) => Boolean(String(item || '').trim())).length
  const completenessPercent = Math.round((completedFieldsCount / 4) * 100)

  const policyChecks = getPasswordChecks(passwordPolicy)
  const livePasswordCheck = checkPasswordStrength(passwordValues.newPassword, passwordPolicy)
  const passedRuleKeys = new Set(livePasswordCheck.passed || [])

  const handleCopyText = async (text, label) => {
    if (!text) return
    try {
      await navigator.clipboard.writeText(String(text))
      showSuccess(`已复制${label}`)
    } catch {
      showWarning('复制失败，请手动选择复制')
    }
  }

  const updateProfileValue = (field, value) => {
    setProfileValues((current) => ({ ...current, [field]: value }))
    setProfileErrors((current) => ({ ...current, [field]: undefined }))
  }

  const handleResetProfileChanges = () => {
    setPendingAvatarFile(null)
    setPendingAvatarPreviewUrl((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return ''
    })
    setProfileValues({
      avatar: userInfo.avatar || '',
      nickname: userInfo.nickname || '',
      email: userInfo.email || '',
      phone: userInfo.phone || '',
    })
    setProfileErrors({})
  }

  const avatarPreviewUrl = pendingAvatarPreviewUrl || resolveAvatarUrl(profileValues.avatar)

  const triggerAvatarUpload = () => {
    avatarInputRef.current?.click()
  }

  const closeAvatarEditor = () => {
    setAvatarEditorOpen(false)
    if (avatarEditorSrc.startsWith('blob:')) {
      URL.revokeObjectURL(avatarEditorSrc)
    }
    setAvatarEditorSrc('')
    setAvatarEditorFileName('')
  }

  const handleRemoveAvatar = () => {
    setPendingAvatarFile(null)
    setPendingAvatarPreviewUrl((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return ''
    })
    updateProfileValue('avatar', '')
  }

  const handleAvatarChange = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''

    if (!file) {
      return
    }

    if (!file.type.startsWith('image/')) {
      showWarning('请选择图片文件')
      return
    }

    if (file.size > maxAvatarFileSize) {
      showWarning('头像图片不能超过 10MB')
      return
    }

    setAvatarEditorSrc((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return URL.createObjectURL(file)
    })
    setAvatarEditorFileName(file.name)
    setAvatarEditorOpen(true)
  }

  const handleConfirmAvatar = async (blob) => {
    const baseName = avatarEditorFileName.replace(/\.[^.]+$/, '') || 'avatar'
    const avatarFile = new File([blob], `${baseName}.webp`, { type: 'image/webp' })

    setPendingAvatarFile(avatarFile)
    setPendingAvatarPreviewUrl((current) => {
      if (current.startsWith('blob:')) {
        URL.revokeObjectURL(current)
      }
      return URL.createObjectURL(avatarFile)
    })
    closeAvatarEditor()
    showSuccess('头像已裁剪，点击「保存更改」后生效')
  }

  const updatePasswordValue = (field, value) => {
    setPasswordValues((current) => ({ ...current, [field]: value }))
    setPasswordErrors((current) => ({ ...current, [field]: undefined }))
  }

  const togglePasswordVisibility = (field) => {
    setShowPasswords((current) => ({ ...current, [field]: !current[field] }))
  }

  const handleUpdateProfile = async (event) => {
    event.preventDefault()

    const nextErrors = validateProfileForm(profileValues)
    if (Object.keys(nextErrors).length > 0) {
      setProfileErrors(nextErrors)
      return
    }

    setLoading(true)
    setAvatarUploading(Boolean(pendingAvatarFile))
    try {
      const formData = new FormData()
      formData.append('nickname', profileValues.nickname.trim())
      formData.append('email', profileValues.email.trim())
      formData.append('phone', profileValues.phone.trim())
      formData.append(
        'avatar_mode',
        pendingAvatarFile ? 'replace' : profileValues.avatar.trim() ? 'keep' : 'remove',
      )
      if (pendingAvatarFile) {
        formData.append('avatar_file', pendingAvatarFile)
      }

      await api.auth.updateProfile(formData)
      showSuccess('个人信息更新成功')

      setPendingAvatarFile(null)
      setPendingAvatarPreviewUrl((current) => {
        if (current.startsWith('blob:')) {
          URL.revokeObjectURL(current)
        }
        return ''
      })
      await fetchProfileOverview({ syncForm: true })
    } catch (error) {
      handleBusinessError(error, '更新失败，请重试')
    } finally {
      setLoading(false)
      setAvatarUploading(false)
    }
  }

  const handleUpdatePassword = async (event) => {
    event.preventDefault()

    const nextErrors = validatePasswordForm(passwordValues, passwordPolicy)
    if (Object.keys(nextErrors).length > 0) {
      setPasswordErrors(nextErrors)
      return
    }

    if (passwordStrength && passwordStrength.score < 40) {
      showWarning('密码强度太弱，请设置更强的密码')
      return
    }

    setPasswordLoading(true)
    try {
      await api.auth.updatePassword({
        old_password: passwordValues.oldPassword,
        new_password: passwordValues.newPassword,
      })

      showSuccess('密码修改成功，请重新登录')
      setPasswordValues({
        oldPassword: '',
        newPassword: '',
        confirmPassword: '',
      })
      setPasswordStrength(null)

      window.setTimeout(() => {
        clearSession()
        navigate('/login')
      }, 1500)
    } catch (error) {
      handleBusinessError(error, '密码修改失败，请重试', (standardError) => {
        if (
          standardError.message.includes('旧密码') ||
          standardError.message.includes('密码验证')
        ) {
          showWarning('当前密码输入错误，请重新输入')
        } else {
          message.error(standardError.message)
        }
        return standardError
      })
    } finally {
      setPasswordLoading(false)
    }
  }

  if (initialLoading && !userInfo.uuid && !userInfo.username) {
    return <ProfileSkeleton />
  }

  return (
    <TooltipProvider>
      <div className="flex flex-col gap-5">
        <section className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-4">
            <Avatar size="lg" className="size-14 border">
              <AvatarImage
                src={avatarPreviewUrl}
                alt={userInfo.nickname || userInfo.username || '用户头像'}
              />
              <AvatarFallback>{getUserInitials(userInfo)}</AvatarFallback>
            </Avatar>
            <div className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-semibold tracking-tight">个人中心</h1>
                {userInfo.uuid ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        onClick={() => void handleCopyText(userInfo.uuid, '用户 UID')}
                        className="inline-flex items-center gap-1 rounded-full border bg-muted/40 px-2.5 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:text-foreground"
                      >
                        <span>UID {formatShortUuid(userInfo.uuid)}</span>
                        <CopyIcon className="size-3" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>点击复制用户 UID：{userInfo.uuid}</TooltipContent>
                  </Tooltip>
                ) : null}
                <Badge variant={userInfo.is_active !== false ? 'secondary' : 'destructive'}>
                  {userInfo.is_active !== false ? '账户正常' : '账户禁用'}
                </Badge>
                {userInfo.is_superuser ? <Badge>超级管理员</Badge> : null}
              </div>
              <p className="text-sm text-muted-foreground">
                管理您的账户资料、登录密码、角色授权视图与近期操作轨迹
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              disabled={refreshing}
              onClick={() =>
                void fetchProfileOverview({ syncForm: !isProfileDirty, isManualRefresh: true })
              }
            >
              <RefreshCcwIcon
                data-icon="inline-start"
                className={cn(refreshing && 'animate-spin')}
              />
              刷新数据
            </Button>
          </div>
        </section>

        <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex min-w-0 flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">当前账户</span>
                <span className="truncate text-lg font-semibold">
                  {userInfo.nickname || userInfo.username || '未设置'}
                </span>
                <span className="truncate font-mono text-xs text-muted-foreground">
                  @{userInfo.username || '-'} · UID {formatShortUuid(userInfo.uuid)}
                </span>
              </div>
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <UserIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex min-w-0 flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">授权范围</span>
                <span className="truncate text-lg font-semibold">
                  {permissionSummary.is_superuser
                    ? '全量系统权限'
                    : `已绑定 ${roles.length} 个角色`}
                </span>
                <span className="text-xs text-muted-foreground">
                  页面菜单 {permissionSummary.menu_count || 0} 项 · 接口{' '}
                  {permissionSummary.api_count || 0} 项
                </span>
              </div>
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-400">
                <ShieldCheckIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex min-w-0 flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">绑定联系渠道</span>
                <span className="truncate text-base font-semibold">
                  {userInfo.email || '未绑定邮箱'}
                </span>
                <span className="truncate text-xs text-muted-foreground">
                  手机：{userInfo.phone || '未绑定手机号'}
                </span>
              </div>
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-sky-500/10 text-sky-600 dark:text-sky-400">
                <MailIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex min-w-0 flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">资料完整度</span>
                <span className="text-2xl font-semibold tabular-nums">{completenessPercent}%</span>
                <span className="text-xs text-muted-foreground">
                  {completenessPercent === 100
                    ? '头像与联系方式均已完善'
                    : `已完善 ${completedFieldsCount} / 4 项基础资料`}
                </span>
              </div>
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <BadgeCheckIcon className="size-5" />
              </div>
            </CardContent>
          </Card>
        </section>

        <div className="grid gap-4 xl:grid-cols-[0.88fr_1.12fr]">
          <Card>
            <CardHeader>
              <CardTitle>账户档案与角色权限</CardTitle>
              <CardDescription>当前登录账户的身份标识、绑定角色与时间戳信息</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-5">
              <div className="flex items-center gap-4 rounded-xl border bg-muted/20 p-3.5">
                <Avatar size="lg" className="size-16 border">
                  <AvatarImage
                    src={avatarPreviewUrl}
                    alt={userInfo.nickname || userInfo.username || '用户头像'}
                  />
                  <AvatarFallback>{getUserInitials(userInfo)}</AvatarFallback>
                </Avatar>
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-base font-semibold">
                      {userInfo.nickname || userInfo.username || '未设置'}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 text-sm text-muted-foreground">
                    <span className="truncate font-mono">@{userInfo.username || '未设置'}</span>
                    {userInfo.username ? (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-sm"
                            className="size-6"
                            onClick={() => void handleCopyText(userInfo.username, '用户名')}
                          >
                            <CopyIcon className="size-3.5" />
                            <span className="sr-only">复制用户名</span>
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>复制用户名</TooltipContent>
                      </Tooltip>
                    ) : null}
                  </div>
                </div>
              </div>

              <div className="flex flex-col gap-2 rounded-xl border p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-muted-foreground">
                    所属角色与权限范围
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {permissionSummary.scope_label || '按角色聚合授权'}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {userInfo.is_superuser ? (
                    <Badge className="gap-1">
                      <ShieldIcon className="size-3" />
                      超级管理员
                    </Badge>
                  ) : null}
                  {roles.length > 0 ? (
                    roles.map((role) => (
                      <Tooltip key={role.name}>
                        <TooltipTrigger asChild>
                          <Badge variant="secondary">{role.name}</Badge>
                        </TooltipTrigger>
                        <TooltipContent>
                          {role.desc ? `${role.name}：${role.desc}` : role.name}
                        </TooltipContent>
                      </Tooltip>
                    ))
                  ) : !userInfo.is_superuser ? (
                    <span className="text-xs text-muted-foreground">暂未绑定业务角色</span>
                  ) : null}
                </div>
              </div>

              <div className="grid gap-2.5 text-sm">
                <div className="flex items-center justify-between gap-3 border-b pb-2.5">
                  <span className="shrink-0 text-muted-foreground">用户 UID</span>
                  {userInfo.uuid ? (
                    <button
                      type="button"
                      onClick={() => void handleCopyText(userInfo.uuid, '用户 UID')}
                      className="group inline-flex min-w-0 items-center gap-1.5 font-mono text-xs text-foreground hover:text-primary"
                      title="点击复制用户 UID"
                    >
                      <span className="truncate">{userInfo.uuid}</span>
                      <CopyIcon className="size-3.5 shrink-0 text-muted-foreground transition-colors group-hover:text-primary" />
                    </button>
                  ) : (
                    <span className="font-mono text-xs">-</span>
                  )}
                </div>
                <div className="flex items-center justify-between gap-3 border-b pb-2.5">
                  <span className="text-muted-foreground">邮箱地址</span>
                  <span className="truncate">{userInfo.email || '未设置'}</span>
                </div>
                <div className="flex items-center justify-between gap-3 border-b pb-2.5">
                  <span className="text-muted-foreground">手机号码</span>
                  <span className="font-mono text-xs">{userInfo.phone || '未设置'}</span>
                </div>
                <div className="flex items-center justify-between gap-3 border-b pb-2.5">
                  <span className="text-muted-foreground">注册时间</span>
                  <span className="text-xs">{formatDate(userInfo.created_at)}</span>
                </div>
                <div className="flex items-center justify-between gap-3 border-b pb-2.5">
                  <span className="text-muted-foreground">资料更新时间</span>
                  <span className="text-xs">{formatDate(userInfo.updated_at)}</span>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <span className="text-muted-foreground">最后登录时间</span>
                  <span className="text-xs">{formatDate(userInfo.last_login)}</span>
                </div>
              </div>
            </CardContent>
          </Card>

          <Tabs defaultValue="profile" className="flex flex-col gap-3">
            <TabsList className="w-fit">
              <TabsTrigger value="profile">基本资料</TabsTrigger>
              <TabsTrigger value="password">修改密码</TabsTrigger>
              <TabsTrigger value="activities">
                近期操作记录
                {recentActivities.length > 0 ? (
                  <span className="ml-1.5 rounded-full bg-muted px-1.5 py-0.2 font-mono text-[11px]">
                    {recentActivities.length}
                  </span>
                ) : null}
              </TabsTrigger>
            </TabsList>

            <TabsContent value="profile">
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>修改基本资料</CardTitle>
                      <CardDescription>更新头像、显示昵称、联系邮箱与手机号码</CardDescription>
                    </div>
                    {isProfileDirty ? (
                      <Badge
                        variant="outline"
                        className="border-amber-500/40 text-amber-600 dark:text-amber-400"
                      >
                        有未保存的修改
                      </Badge>
                    ) : null}
                  </div>
                </CardHeader>
                <CardContent>
                  <form className="flex flex-col gap-4" onSubmit={handleUpdateProfile}>
                    <input
                      ref={avatarInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/jpg,image/gif,image/webp"
                      className="hidden"
                      onChange={(event) => void handleAvatarChange(event)}
                    />

                    <div className="flex flex-col gap-4 rounded-xl border bg-muted/20 p-4 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex items-center gap-4">
                        <Avatar size="lg" className="size-20 border">
                          <AvatarImage
                            src={avatarPreviewUrl}
                            alt={userInfo.nickname || userInfo.username || '用户头像'}
                          />
                          <AvatarFallback>{getUserInitials(userInfo)}</AvatarFallback>
                        </Avatar>
                        <div className="flex flex-col gap-1">
                          <div className="text-sm font-medium">个人头像</div>
                          <div className="text-xs text-muted-foreground">
                            支持 JPG、PNG、GIF、WebP，单张不超过 10MB，上传后支持裁剪与压缩
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          disabled={avatarEditorOpen || loading}
                          onClick={triggerAvatarUpload}
                        >
                          <UploadIcon data-icon="inline-start" />
                          更换头像
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          disabled={loading || (!profileValues.avatar && !pendingAvatarPreviewUrl)}
                          onClick={handleRemoveAvatar}
                        >
                          <Trash2Icon data-icon="inline-start" />
                          移除
                        </Button>
                      </div>
                    </div>

                    <FieldGroup className="grid gap-4 md:grid-cols-2">
                      <Field>
                        <FieldLabel htmlFor="profile-username">登录用户名（不可修改）</FieldLabel>
                        <Input id="profile-username" value={userInfo.username || ''} disabled />
                      </Field>
                      <Field data-invalid={Boolean(profileErrors.nickname)}>
                        <FieldLabel htmlFor="profile-nickname">显示昵称</FieldLabel>
                        <Input
                          id="profile-nickname"
                          placeholder="最多 30 个字符"
                          value={profileValues.nickname}
                          onChange={(event) => updateProfileValue('nickname', event.target.value)}
                          aria-invalid={Boolean(profileErrors.nickname)}
                        />
                        <FieldError>{profileErrors.nickname}</FieldError>
                      </Field>
                    </FieldGroup>

                    <FieldGroup className="grid gap-4 md:grid-cols-2">
                      <Field data-invalid={Boolean(profileErrors.email)}>
                        <FieldLabel htmlFor="profile-email">邮箱地址</FieldLabel>
                        <Input
                          id="profile-email"
                          type="email"
                          autoComplete="email"
                          placeholder="name@example.com"
                          value={profileValues.email}
                          onChange={(event) => updateProfileValue('email', event.target.value)}
                          aria-invalid={Boolean(profileErrors.email)}
                        />
                        <FieldError>{profileErrors.email}</FieldError>
                      </Field>
                      <Field data-invalid={Boolean(profileErrors.phone)}>
                        <FieldLabel htmlFor="profile-phone">手机号码</FieldLabel>
                        <Input
                          id="profile-phone"
                          autoComplete="tel"
                          maxLength={11}
                          placeholder="11 位中国大陆手机号"
                          value={profileValues.phone}
                          onChange={(event) =>
                            updateProfileValue('phone', event.target.value.replace(/[^\d]/g, ''))
                          }
                          aria-invalid={Boolean(profileErrors.phone)}
                        />
                        <FieldError>{profileErrors.phone}</FieldError>
                      </Field>
                    </FieldGroup>

                    <div className="flex flex-wrap justify-end gap-2 pt-1">
                      {isProfileDirty ? (
                        <Button
                          type="button"
                          variant="outline"
                          disabled={loading}
                          onClick={handleResetProfileChanges}
                        >
                          <RotateCcwIcon data-icon="inline-start" />
                          重置修改
                        </Button>
                      ) : null}
                      <Button type="submit" disabled={loading}>
                        <SaveIcon data-icon="inline-start" />
                        {loading ? '保存中...' : '保存更改'}
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="password">
              <Card>
                <CardHeader>
                  <CardTitle>修改登录密码</CardTitle>
                  <CardDescription>
                    密码更新成功后当前会话将自动失效，需使用新密码重新登录
                  </CardDescription>
                </CardHeader>
                <CardContent className="flex flex-col gap-4">
                  <form className="flex flex-col gap-4" onSubmit={handleUpdatePassword}>
                    <Input
                      tabIndex={-1}
                      aria-hidden="true"
                      className="sr-only"
                      name="username"
                      autoComplete="username"
                      value={userInfo.username || ''}
                      readOnly
                    />
                    <FieldGroup>
                      <Field data-invalid={Boolean(passwordErrors.oldPassword)}>
                        <FieldLabel htmlFor="old-password" required>
                          当前密码
                        </FieldLabel>
                        <div className="relative">
                          <Input
                            id="old-password"
                            name="current-password"
                            type={showPasswords.oldPassword ? 'text' : 'password'}
                            required
                            autoComplete="current-password"
                            className="pr-10"
                            value={passwordValues.oldPassword}
                            onChange={(event) =>
                              updatePasswordValue('oldPassword', event.target.value)
                            }
                            aria-invalid={Boolean(passwordErrors.oldPassword)}
                          />
                          <button
                            type="button"
                            tabIndex={-1}
                            onClick={() => togglePasswordVisibility('oldPassword')}
                            className="absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                          >
                            {showPasswords.oldPassword ? (
                              <EyeOffIcon className="size-4" />
                            ) : (
                              <EyeIcon className="size-4" />
                            )}
                          </button>
                        </div>
                        <FieldError>{passwordErrors.oldPassword}</FieldError>
                      </Field>

                      <Field data-invalid={Boolean(passwordErrors.newPassword)}>
                        <FieldLabel htmlFor="new-password" required>
                          新密码
                        </FieldLabel>
                        <div className="relative">
                          <Input
                            id="new-password"
                            name="new-password"
                            type={showPasswords.newPassword ? 'text' : 'password'}
                            required
                            autoComplete="new-password"
                            className="pr-10"
                            value={passwordValues.newPassword}
                            onChange={(event) =>
                              updatePasswordValue('newPassword', event.target.value)
                            }
                            aria-invalid={Boolean(passwordErrors.newPassword)}
                          />
                          <button
                            type="button"
                            tabIndex={-1}
                            onClick={() => togglePasswordVisibility('newPassword')}
                            className="absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                          >
                            {showPasswords.newPassword ? (
                              <EyeOffIcon className="size-4" />
                            ) : (
                              <EyeIcon className="size-4" />
                            )}
                          </button>
                        </div>
                        <FieldError>{passwordErrors.newPassword}</FieldError>
                      </Field>

                      <PasswordStrengthIndicator
                        password={passwordValues.newPassword}
                        policy={passwordPolicy}
                        onStrengthChange={setPasswordStrength}
                        showSuggestions
                      />

                      <Field data-invalid={Boolean(passwordErrors.confirmPassword)}>
                        <FieldLabel htmlFor="confirm-password" required>
                          确认新密码
                        </FieldLabel>
                        <div className="relative">
                          <Input
                            id="confirm-password"
                            name="confirm-new-password"
                            type={showPasswords.confirmPassword ? 'text' : 'password'}
                            required
                            autoComplete="new-password"
                            className="pr-10"
                            value={passwordValues.confirmPassword}
                            onChange={(event) =>
                              updatePasswordValue('confirmPassword', event.target.value)
                            }
                            aria-invalid={Boolean(passwordErrors.confirmPassword)}
                          />
                          <button
                            type="button"
                            tabIndex={-1}
                            onClick={() => togglePasswordVisibility('confirmPassword')}
                            className="absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                          >
                            {showPasswords.confirmPassword ? (
                              <EyeOffIcon className="size-4" />
                            ) : (
                              <EyeIcon className="size-4" />
                            )}
                          </button>
                        </div>
                        <FieldError>{passwordErrors.confirmPassword}</FieldError>
                      </Field>
                    </FieldGroup>

                    <div className="rounded-xl border bg-muted/20 p-3.5 text-sm text-muted-foreground">
                      <div className="mb-2 flex items-center gap-2 font-medium text-foreground">
                        <BadgeCheckIcon className="size-4 text-primary" />
                        系统当前密码复杂度策略
                      </div>
                      <ul className="grid gap-1.5 sm:grid-cols-2">
                        {policyChecks.map((rule) => {
                          const passed =
                            Boolean(passwordValues.newPassword) && passedRuleKeys.has(rule.key)
                          return (
                            <li
                              key={rule.key}
                              className={cn(
                                'flex items-center gap-2 text-xs',
                                passed && 'font-medium text-emerald-600 dark:text-emerald-400',
                              )}
                            >
                              <CheckCircle2Icon
                                className={cn(
                                  'size-3.5 shrink-0',
                                  passed
                                    ? 'text-emerald-600 dark:text-emerald-400'
                                    : 'text-muted-foreground/50',
                                )}
                              />
                              <span>{rule.text}</span>
                            </li>
                          )
                        })}
                      </ul>
                    </div>

                    <div className="flex justify-end">
                      <Button type="submit" disabled={passwordLoading}>
                        <KeyRoundIcon data-icon="inline-start" />
                        {passwordLoading ? '修改中...' : '确认修改密码'}
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="activities">
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>我的近期操作记录</CardTitle>
                      <CardDescription>展示当前账户最近 10 条受审计接口操作轨迹</CardDescription>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={refreshing}
                      onClick={() =>
                        void fetchProfileOverview({
                          syncForm: !isProfileDirty,
                          isManualRefresh: true,
                        })
                      }
                    >
                      <RefreshCcwIcon
                        data-icon="inline-start"
                        className={cn('size-3.5', refreshing && 'animate-spin')}
                      />
                      刷新记录
                    </Button>
                  </div>
                </CardHeader>
                <CardContent>
                  {recentActivities.length > 0 ? (
                    <div className="overflow-auto rounded-lg border">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead className="w-24">追踪码</TableHead>
                            <TableHead>操作与接口</TableHead>
                            <TableHead>状态</TableHead>
                            <TableHead>耗时</TableHead>
                            <TableHead>来源 IP / 时间</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {recentActivities.map((item, index) => (
                            <TableRow key={item.request_id || `${item.created_at}-${index}`}>
                              <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                                {item.request_id ? (
                                  <Tooltip>
                                    <TooltipTrigger asChild>
                                      <button
                                        type="button"
                                        onClick={() =>
                                          void handleCopyText(item.request_id, '请求追踪码')
                                        }
                                        className="inline-flex items-center gap-1 hover:text-foreground"
                                      >
                                        <span>{String(item.request_id).slice(0, 8)}</span>
                                        <CopyIcon className="size-3 opacity-60" />
                                      </button>
                                    </TooltipTrigger>
                                    <TooltipContent>
                                      点击复制 Request ID：{item.request_id}
                                    </TooltipContent>
                                  </Tooltip>
                                ) : (
                                  '-'
                                )}
                              </TableCell>
                              <TableCell className="whitespace-normal">
                                <div className="flex flex-col gap-1">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge variant="outline" className="text-[11px]">
                                      {item.module || '基础模块'}
                                    </Badge>
                                    <span className="text-sm font-medium">
                                      {item.summary || item.operation_type || '接口调用'}
                                    </span>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge
                                      variant="outline"
                                      className={cn(
                                        'px-1.5 py-0 font-mono text-[10px]',
                                        getMethodBadgeClass(item.method),
                                      )}
                                    >
                                      {item.method}
                                    </Badge>
                                    <code className="font-mono text-xs text-muted-foreground">
                                      {item.path}
                                    </code>
                                  </div>
                                </div>
                              </TableCell>
                              <TableCell>
                                <Badge
                                  variant="outline"
                                  className={cn(
                                    'font-mono text-xs',
                                    getHttpStatusBadgeClass(item.status),
                                  )}
                                >
                                  {item.status}
                                </Badge>
                              </TableCell>
                              <TableCell>
                                <span
                                  className={cn(
                                    'whitespace-nowrap font-mono text-xs tabular-nums',
                                    getLatencyClass(item.response_time),
                                  )}
                                >
                                  {item.response_time ?? 0} ms
                                </span>
                              </TableCell>
                              <TableCell className="whitespace-nowrap">
                                <div className="flex flex-col gap-0.5 text-xs">
                                  <span className="font-mono text-muted-foreground">
                                    {item.ip_address || '-'}
                                  </span>
                                  <span className="text-muted-foreground">
                                    {item.created_at || '-'}
                                  </span>
                                </div>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  ) : (
                    <Empty className="border bg-muted/20 py-10">
                      <EmptyHeader>
                        <EmptyMedia variant="icon">
                          <ActivityIcon />
                        </EmptyMedia>
                        <EmptyTitle>暂无近期操作记录</EmptyTitle>
                        <EmptyDescription>
                          当前账户尚未产生可展示的写操作或关键审计轨迹。
                        </EmptyDescription>
                      </EmptyHeader>
                    </Empty>
                  )}
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </div>

        <AvatarEditorDialog
          key={avatarEditorSrc || 'avatar-editor'}
          open={avatarEditorOpen}
          imageSrc={avatarEditorSrc}
          fallback={getUserInitials(userInfo)}
          submitting={avatarUploading}
          onOpenChange={(open) => {
            if (!open) {
              closeAvatarEditor()
            }
          }}
          onConfirm={handleConfirmAvatar}
        />
      </div>
    </TooltipProvider>
  )
}

export default Profile
