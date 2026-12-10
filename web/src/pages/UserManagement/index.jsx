import {
  CheckCircle2Icon,
  ChevronsUpDownIcon,
  CopyIcon,
  Edit3Icon,
  EyeIcon,
  EyeOffIcon,
  KeyRoundIcon,
  PlusIcon,
  RefreshCcwIcon,
  SearchIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  Trash2Icon,
  UserIcon,
  UsersIcon,
  XIcon,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import api from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog'
import PasswordStrengthIndicator from '@/components/PasswordStrengthIndicator'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { usePasswordPolicy } from '@/hooks/usePasswordPolicy'
import { cn } from '@/lib/utils'
import { resolveAvatarUrl } from '@/utils/avatar'
import { validatePasswordAgainstPolicy } from '@/utils/passwordStrength'
import { hasApiPermission } from '@/utils/permission'
import { clearSession, getStoredApiPermissions, getStoredUserInfo } from '@/utils/session'

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZE_OPTIONS = ['10', '20', '50', '100']

const DEFAULT_SUMMARY = {
  total_users: 0,
  active_count: 0,
  inactive_count: 0,
  superuser_count: 0,
}

const createInitialSearchValues = () => ({
  keyword: '',
  status: 'all',
  identity: 'all',
  role_id: 'all',
})

const buildUserQueryParams = (values) => {
  const nextParams = {}
  if (values.keyword?.trim()) nextParams.keyword = values.keyword.trim()
  if (values.status === 'active') nextParams.is_active = true
  else if (values.status === 'inactive') nextParams.is_active = false
  if (values.identity === 'superuser') nextParams.is_superuser = true
  else if (values.identity === 'normal') nextParams.is_superuser = false
  if (values.role_id && values.role_id !== 'all') {
    nextParams.role_id = Number(values.role_id)
  }
  return nextParams
}

const createEmptyUserForm = () => ({
  id: '',
  username: '',
  email: '',
  nickname: '',
  phone: '',
  password: '',
  confirmPassword: '',
  role_ids: [],
  is_active: true,
  is_superuser: false,
})

const createEmptyResetPasswordForm = () => ({
  newPassword: '',
  confirmNewPassword: '',
})

const getUserInitials = (user) => {
  const source = user?.nickname || user?.username || 'U'
  return String(source).replace(/\s+/g, '').slice(0, 2).toUpperCase()
}

const isSameUser = (left, right) => {
  if (!left || !right) return false
  if (left.uuid && right.uuid) return left.uuid === right.uuid
  if (left.id && right.id) return left.id === right.id
  if (left.username && right.username) return left.username === right.username
  return false
}

const formatShortUuid = (uuidValue) => {
  if (!uuidValue) return ''
  const text = String(uuidValue)
  return text.length > 12 ? `${text.slice(0, 8)}…` : text
}

const formatDateTime = (value) => (value ? new Date(value).toLocaleString('zh-CN') : '-')

const validateUserForm = (values, editingUser, passwordPolicy) => {
  const errors = {}

  if (!values.username.trim()) {
    errors.username = '请输入用户名'
  } else if (values.username.trim().length < 3 || values.username.trim().length > 20) {
    errors.username = '用户名长度为 3-20 个字符'
  } else if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,19}$/.test(values.username.trim())) {
    errors.username = '用户名需以字母或数字开头，仅支持字母、数字、点、下划线和短横线'
  }

  if (values.nickname && values.nickname.trim().length > 30) {
    errors.nickname = '昵称不能超过 30 个字符'
  }

  if (values.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) {
    errors.email = '请输入正确的邮箱格式'
  }

  if (values.phone && !/^1[3-9]\d{9}$/.test(values.phone.trim())) {
    errors.phone = '请输入正确的 11 位手机号格式'
  }

  if (!editingUser) {
    const passwordError = validatePasswordAgainstPolicy(values.password, passwordPolicy)
    if (passwordError) {
      errors.password = passwordError
    }

    if (!values.confirmPassword) {
      errors.confirmPassword = '请确认密码'
    } else if (values.confirmPassword !== values.password) {
      errors.confirmPassword = '两次输入的密码不一致'
    }
  }

  return errors
}

const validateResetPasswordForm = (values, passwordPolicy) => {
  const errors = {}
  const passwordError = validatePasswordAgainstPolicy(values.newPassword, passwordPolicy)

  if (passwordError) {
    errors.newPassword = passwordError
  }

  if (!values.confirmNewPassword) {
    errors.confirmNewPassword = '请再次输入新密码'
  } else if (values.confirmNewPassword !== values.newPassword) {
    errors.confirmNewPassword = '两次输入的密码不一致'
  }

  return errors
}

const UserTableSkeleton = () => (
  <div className="flex flex-col gap-3">
    {Array.from({ length: 6 }).map((_, index) => (
      <div
        key={`user-skeleton-${index}`}
        className="grid grid-cols-[0.4fr_1.4fr_1.2fr_1fr_0.9fr_1fr_0.7fr] items-center gap-3 rounded-lg border border-border/60 p-3"
      >
        <Skeleton className="h-4 w-10" />
        <div className="flex items-center gap-2.5">
          <Skeleton className="size-8 rounded-full" />
          <div className="flex flex-col gap-1.5">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-3 w-16" />
          </div>
        </div>
        <Skeleton className="h-4 w-36" />
        <Skeleton className="h-5 w-20 rounded-full" />
        <Skeleton className="h-5 w-16 rounded-full" />
        <Skeleton className="h-4 w-28" />
        <Skeleton className="ml-auto h-7 w-20" />
      </div>
    ))}
  </div>
)

const RoleMultiPicker = ({ roles = [], selectedIds = [], onChange }) => {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds])
  const selectedRoles = useMemo(
    () => roles.filter((role) => selectedSet.has(role.id)),
    [roles, selectedSet],
  )

  const filteredRoles = useMemo(() => {
    const kw = query.trim().toLowerCase()
    if (!kw) return roles
    return roles.filter(
      (role) =>
        String(role.name || '')
          .toLowerCase()
          .includes(kw) ||
        String(role.desc || '')
          .toLowerCase()
          .includes(kw) ||
        String(role.id).includes(kw.replace(/^#/, '')),
    )
  }, [query, roles])

  const toggleRole = (roleId, checked) => {
    const next = checked
      ? selectedIds.includes(roleId)
        ? selectedIds
        : [...selectedIds, roleId]
      : selectedIds.filter((id) => id !== roleId)
    onChange?.(next)
  }

  return (
    <div className="flex flex-col gap-2.5 rounded-xl border bg-muted/15 p-3">
      <Popover
        open={open}
        onOpenChange={(nextOpen) => {
          setOpen(nextOpen)
          if (!nextOpen) setQuery('')
        }}
        modal
      >
        <PopoverTrigger asChild>
          <Button type="button" variant="outline" className="w-full justify-between font-normal">
            <span className="truncate">
              {selectedRoles.length > 0
                ? `已分配 ${selectedRoles.length} 个角色`
                : '选择要授予的角色（留空普通账户默认授予「普通用户」）'}
            </span>
            <ChevronsUpDownIcon data-icon="inline-end" className="text-muted-foreground" />
          </Button>
        </PopoverTrigger>
        <PopoverContent
          align="start"
          className="w-[var(--radix-popover-trigger-width)] min-w-72 p-2"
          onWheel={(event) => event.stopPropagation()}
        >
          <div className="relative">
            <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索角色 ID、名称或描述..."
              className="h-8 pr-7 pl-8 text-xs"
            />
            {query ? (
              <button
                type="button"
                onClick={() => setQuery('')}
                className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                <XIcon className="size-3.5" />
              </button>
            ) : null}
          </div>

          <div className="relative max-h-56 overflow-y-auto overscroll-contain pr-0.5">
            {filteredRoles.length > 0 ? (
              <div className="flex flex-col gap-0.5">
                {filteredRoles.map((role) => {
                  const checked = selectedSet.has(role.id)
                  return (
                    <label
                      key={role.id}
                      className={cn(
                        'relative flex cursor-pointer items-start gap-2.5 rounded-md px-2 py-1.5 text-xs transition-colors hover:bg-muted',
                        checked && 'bg-primary/5',
                      )}
                    >
                      <Checkbox
                        checked={checked}
                        className="mt-0.5"
                        onCheckedChange={(nextChecked) => toggleRole(role.id, Boolean(nextChecked))}
                      />
                      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[11px] text-muted-foreground">
                            #{role.id}
                          </span>
                          <span className="font-medium text-foreground">{role.name}</span>
                        </div>
                        <span className="truncate text-[11px] text-muted-foreground">
                          {role.desc || '暂无角色描述'}
                        </span>
                      </div>
                    </label>
                  )
                })}
              </div>
            ) : (
              <div className="py-5 text-center text-xs text-muted-foreground">未找到匹配角色</div>
            )}
          </div>
        </PopoverContent>
      </Popover>

      {selectedRoles.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {selectedRoles.map((role) => (
            <Badge key={role.id} variant="secondary" className="gap-1 pr-1">
              <span className="font-mono text-[10px] opacity-70">#{role.id}</span>
              <span>{role.name}</span>
              <button
                type="button"
                onClick={() => toggleRole(role.id, false)}
                className="ml-0.5 rounded-full p-0.5 hover:bg-foreground/10"
                aria-label={`移除角色 ${role.name}`}
              >
                <XIcon className="size-2.5" />
              </button>
            </Badge>
          ))}
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">当前未手动勾选角色</p>
      )}
    </div>
  )
}

const UserManagement = () => {
  const currentUser = getStoredUserInfo()
  const navigate = useNavigate()

  const [loading, setLoading] = useState(true)
  const [users, setUsers] = useState([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState(DEFAULT_SUMMARY)
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [searchValues, setSearchValues] = useState(createInitialSearchValues)
  const [searchParams, setSearchParams] = useState({})

  const [modalVisible, setModalVisible] = useState(false)
  const [modalLoading, setModalLoading] = useState(false)
  const [editingUser, setEditingUser] = useState(null)
  const [modalValues, setModalValues] = useState(createEmptyUserForm)
  const [modalErrors, setModalErrors] = useState({})
  const [showCreatePassword, setShowCreatePassword] = useState(false)
  const [passwordStrength, setPasswordStrength] = useState(null)

  const [resetPasswordVisible, setResetPasswordVisible] = useState(false)
  const [resetPasswordTarget, setResetPasswordTarget] = useState(null)
  const [resetPasswordLoading, setResetPasswordLoading] = useState(false)
  const [resetPasswordValues, setResetPasswordValues] = useState(createEmptyResetPasswordForm)
  const [resetPasswordErrors, setResetPasswordErrors] = useState({})
  const [showResetPassword, setShowResetPassword] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [roles, setRoles] = useState([])

  const { handleError, handleBusinessError, handleSilentError, showSuccess, showWarning } =
    useErrorHandler()
  const passwordPolicy = usePasswordPolicy()

  const isEditingCurrentUser = isSameUser(currentUser, editingUser)
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const hasActiveFilters = Object.keys(searchParams).length > 0

  const fetchUsers = useCallback(
    async (page = 1, size = DEFAULT_PAGE_SIZE, search = {}) => {
      setLoading(true)
      try {
        const response = await api.users.getList({
          page,
          page_size: size,
          ...search,
        })

        setUsers(response.data || [])
        setTotal(response.total || 0)
        setCurrentPage(response.page || page)
        setPageSize(response.page_size || size)
        if (response.summary) {
          setSummary({ ...DEFAULT_SUMMARY, ...response.summary })
        }
      } catch (error) {
        handleError(error, '获取用户列表失败')
      } finally {
        setLoading(false)
      }
    },
    [handleError],
  )

  const fetchRoles = useCallback(async () => {
    const actor = getStoredUserInfo()
    const apiPerms = getStoredApiPermissions()
    if (!hasApiPermission('get/api/v1/role/list', apiPerms, actor)) {
      setRoles([])
      return
    }
    try {
      const response = await api.roles.getList({ page: 1, page_size: 1000 })
      setRoles(response.data || [])
    } catch (error) {
      handleError(error, '获取角色列表失败')
    }
  }, [handleError])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchUsers(1, DEFAULT_PAGE_SIZE, {})
      void fetchRoles()
    })
    return () => {
      active = false
    }
  }, [fetchRoles, fetchUsers])

  const applyFilterValues = useCallback(
    async (nextValues) => {
      const nextParams = buildUserQueryParams(nextValues)
      setSearchValues(nextValues)
      setSearchParams(nextParams)
      setCurrentPage(1)
      await fetchUsers(1, pageSize, nextParams)
    },
    [fetchUsers, pageSize],
  )

  const openModal = (user = null) => {
    setEditingUser(user)
    setModalVisible(true)
    setModalErrors({})
    setPasswordStrength(null)
    setShowCreatePassword(false)

    if (user) {
      setModalValues({
        id: String(user.id),
        username: user.username || '',
        email: user.email || '',
        nickname: user.nickname || '',
        phone: user.phone || '',
        password: '',
        confirmPassword: '',
        role_ids: user.roles?.map((role) => role.id) || [],
        is_active: Boolean(user.is_active),
        is_superuser: Boolean(user.is_superuser),
      })
    } else {
      setModalValues(createEmptyUserForm())
    }
  }

  const closeModal = (open) => {
    setModalVisible(open)
    if (!open) {
      setEditingUser(null)
      setModalValues(createEmptyUserForm())
      setModalErrors({})
      setPasswordStrength(null)
      setShowCreatePassword(false)
    }
  }

  const openResetPassword = (user) => {
    if (!user || user.is_superuser || isSameUser(currentUser, user)) {
      return
    }
    setResetPasswordTarget(user)
    setResetPasswordVisible(true)
    setResetPasswordValues(createEmptyResetPasswordForm())
    setResetPasswordErrors({})
    setPasswordStrength(null)
    setShowResetPassword(false)
  }

  const closeResetPassword = (open) => {
    setResetPasswordVisible(open)
    if (!open) {
      setResetPasswordTarget(null)
      setResetPasswordValues(createEmptyResetPasswordForm())
      setResetPasswordErrors({})
      setPasswordStrength(null)
      setShowResetPassword(false)
    }
  }

  const updateModalField = (field, value) => {
    setModalValues((current) => ({ ...current, [field]: value }))
    setModalErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateResetPasswordField = (field, value) => {
    setResetPasswordValues((current) => ({ ...current, [field]: value }))
    setResetPasswordErrors((current) => ({ ...current, [field]: undefined }))
  }

  const handleSearch = async (event) => {
    event.preventDefault()
    await applyFilterValues(searchValues)
  }

  const handleClearSearch = async () => {
    await applyFilterValues(createInitialSearchValues())
  }

  const handlePageChange = async (page, size = pageSize) => {
    await fetchUsers(page, size, searchParams)
  }

  const handleCopyText = async (text, label) => {
    if (!text) return
    try {
      await navigator.clipboard.writeText(String(text))
      showSuccess(`${label}已复制`)
    } catch (error) {
      handleSilentError(error, `${label}复制失败`)
      showWarning(`${label}复制失败`)
    }
  }

  const handleSaveUser = async (event) => {
    event.preventDefault()

    const nextErrors = validateUserForm(modalValues, editingUser, passwordPolicy)
    if (Object.keys(nextErrors).length > 0) {
      setModalErrors(nextErrors)
      return
    }

    setModalLoading(true)
    try {
      const payload = {
        ...modalValues,
        username: modalValues.username.trim(),
        email: modalValues.email.trim() || null,
        nickname: modalValues.nickname.trim() || null,
        phone: modalValues.phone.trim() || null,
      }

      if (!editingUser) {
        payload.password = modalValues.password
      } else {
        delete payload.password
      }

      delete payload.confirmPassword
      delete payload.id

      if (editingUser) {
        await api.users.update({ ...payload, id: editingUser.id })
        showSuccess('用户更新成功')
      } else {
        await api.users.create(payload)
        showSuccess('用户创建成功')
      }

      closeModal(false)
      await fetchUsers(currentPage, pageSize, searchParams)
    } catch (error) {
      handleBusinessError(error, editingUser ? '用户更新失败' : '用户创建失败')
    } finally {
      setModalLoading(false)
    }
  }

  const handleDeleteUser = async () => {
    if (!deleteTarget) return

    try {
      await api.users.delete({ user_id: deleteTarget.id })
      showSuccess('用户删除成功')
      setDeleteTarget(null)
      const nextPage = users.length === 1 && currentPage > 1 ? currentPage - 1 : currentPage
      await fetchUsers(nextPage, pageSize, searchParams)
    } catch (error) {
      handleBusinessError(error, '用户删除失败')
    }
  }

  const handleResetPassword = async (event) => {
    event.preventDefault()

    if (!resetPasswordTarget) return

    const nextErrors = validateResetPasswordForm(resetPasswordValues, passwordPolicy)
    if (Object.keys(nextErrors).length > 0) {
      setResetPasswordErrors(nextErrors)
      return
    }

    setResetPasswordLoading(true)
    try {
      await api.users.resetPassword({
        user_id: resetPasswordTarget.id,
        new_password: resetPasswordValues.newPassword,
      })

      const isSelf = isSameUser(currentUser, resetPasswordTarget)
      showSuccess(isSelf ? '密码更新成功，请使用新密码重新登录' : '用户密码重置成功')
      closeResetPassword(false)

      if (isSelf) {
        window.setTimeout(() => {
          clearSession()
          navigate('/login')
        }, 1200)
      }
    } catch (error) {
      handleBusinessError(error, '密码重置失败')
    } finally {
      setResetPasswordLoading(false)
    }
  }

  const renderTableContent = () => {
    if (loading && users.length === 0) {
      return <UserTableSkeleton />
    }

    if (users.length === 0) {
      return (
        <Empty className="border bg-muted/20 py-10">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <UserIcon />
            </EmptyMedia>
            <EmptyTitle>{hasActiveFilters ? '没有匹配的用户账户' : '暂无用户数据'}</EmptyTitle>
            <EmptyDescription>
              {hasActiveFilters
                ? '当前筛选条件下未找到匹配账户，可重置筛选条件后重试。'
                : '点击右上角「新增用户」创建第一个系统账户。'}
            </EmptyDescription>
          </EmptyHeader>
          {hasActiveFilters ? (
            <Button variant="outline" size="sm" onClick={() => void handleClearSearch()}>
              重置筛选条件
            </Button>
          ) : null}
        </Empty>
      )
    }

    return (
      <>
        <div className="overflow-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-28">ID / UID</TableHead>
                <TableHead>账户信息</TableHead>
                <TableHead>联系方式</TableHead>
                <TableHead>绑定角色</TableHead>
                <TableHead>状态与身份</TableHead>
                <TableHead>最后登录 / 创建时间</TableHead>
                <TableHead className="text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {users.map((user) => {
                const isSelf = isSameUser(currentUser, user)
                const canResetPassword = !user.is_superuser && !isSelf
                const avatarUrl = resolveAvatarUrl(user.avatar)

                return (
                  <TableRow key={user.id}>
                    <TableCell className="whitespace-nowrap">
                      <div className="flex flex-col gap-0.5">
                        <span className="font-mono text-xs font-medium text-foreground">
                          #{user.id}
                        </span>
                        {user.uuid ? (
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button
                                type="button"
                                onClick={() => void handleCopyText(user.uuid, '用户 UID')}
                                className="group inline-flex w-fit items-center gap-1 font-mono text-[11px] text-muted-foreground hover:text-primary"
                              >
                                <span>{formatShortUuid(user.uuid)}</span>
                                <CopyIcon className="size-2.5 opacity-0 transition-opacity group-hover:opacity-80" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent>点击复制用户 UID：{user.uuid}</TooltipContent>
                          </Tooltip>
                        ) : null}
                      </div>
                    </TableCell>

                    <TableCell className="whitespace-normal">
                      <div className="flex items-center gap-3">
                        <Avatar className="size-9 border">
                          <AvatarImage
                            src={avatarUrl}
                            alt={user.nickname || user.username || '用户头像'}
                          />
                          <AvatarFallback className="text-xs font-medium">
                            {getUserInitials(user)}
                          </AvatarFallback>
                        </Avatar>
                        <div className="flex min-w-0 flex-col gap-0.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium text-foreground">
                              {user.username || '-'}
                            </span>
                            {isSelf ? (
                              <Badge variant="outline" className="h-4 px-1.5 text-[10px]">
                                当前登录
                              </Badge>
                            ) : null}
                          </div>
                          <span className="truncate text-xs text-muted-foreground">
                            {user.nickname ? `昵称：${user.nickname}` : '未设置昵称'}
                          </span>
                        </div>
                      </div>
                    </TableCell>

                    <TableCell className="whitespace-normal">
                      <div className="flex flex-col gap-0.5 text-xs">
                        {user.email ? (
                          <button
                            type="button"
                            onClick={() => void handleCopyText(user.email, '邮箱地址')}
                            className="group inline-flex w-fit items-center gap-1 text-left text-foreground hover:text-primary"
                          >
                            <span>{user.email}</span>
                            <CopyIcon className="size-3 opacity-0 transition-opacity group-hover:opacity-70" />
                          </button>
                        ) : (
                          <span className="text-muted-foreground">未绑定邮箱</span>
                        )}
                        {user.phone ? (
                          <span className="font-mono text-muted-foreground">{user.phone}</span>
                        ) : (
                          <span className="text-muted-foreground/70">未绑定手机</span>
                        )}
                      </div>
                    </TableCell>

                    <TableCell className="whitespace-normal">
                      <div className="flex flex-wrap gap-1">
                        {user.roles?.length > 0 ? (
                          user.roles.map((role) => {
                            const isFilteredRole = String(searchValues.role_id) === String(role.id)
                            return (
                              <button
                                key={role.id}
                                type="button"
                                onClick={() =>
                                  void applyFilterValues({
                                    ...searchValues,
                                    role_id: isFilteredRole ? 'all' : String(role.id),
                                  })
                                }
                                className="inline-flex"
                                title="点击按该角色筛选"
                              >
                                <Badge
                                  variant={isFilteredRole ? 'default' : 'secondary'}
                                  className="cursor-pointer gap-1 transition-opacity hover:opacity-85"
                                >
                                  <span className="font-mono text-[10px] opacity-75">
                                    #{role.id}
                                  </span>
                                  <span>{role.name}</span>
                                </Badge>
                              </button>
                            )
                          })
                        ) : (
                          <span className="text-xs text-muted-foreground">未分配角色</span>
                        )}
                      </div>
                    </TableCell>

                    <TableCell className="whitespace-normal">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge
                          variant="outline"
                          className={
                            user.is_active
                              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                              : 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300'
                          }
                        >
                          {user.is_active ? '正常' : '已禁用'}
                        </Badge>
                        {user.is_superuser ? (
                          <Badge className="gap-1">
                            <ShieldCheckIcon className="size-3" />
                            超级管理员
                          </Badge>
                        ) : null}
                      </div>
                    </TableCell>

                    <TableCell className="whitespace-normal">
                      <div className="flex flex-col gap-0.5 text-xs">
                        <span className="text-foreground">
                          {user.last_login
                            ? `登录：${formatDateTime(user.last_login)}`
                            : '尚未登录记录'}
                        </span>
                        <span className="text-muted-foreground">
                          创建：{formatDateTime(user.created_at)}
                        </span>
                      </div>
                    </TableCell>

                    <TableCell>
                      <div className="flex justify-end gap-1.5">
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button
                              variant="outline"
                              size="icon-sm"
                              onClick={() => openModal(user)}
                            >
                              <Edit3Icon />
                              <span className="sr-only">编辑</span>
                            </Button>
                          </TooltipTrigger>
                          <TooltipContent>编辑用户 #{user.id}</TooltipContent>
                        </Tooltip>

                        <Tooltip>
                          <TooltipTrigger asChild>
                            <span>
                              <Button
                                variant="outline"
                                size="icon-sm"
                                disabled={!canResetPassword}
                                onClick={() => openResetPassword(user)}
                              >
                                <KeyRoundIcon />
                                <span className="sr-only">重置密码</span>
                              </Button>
                            </span>
                          </TooltipTrigger>
                          <TooltipContent>
                            {isSelf
                              ? '当前登录账户请前往个人中心验证原密码后修改'
                              : canResetPassword
                                ? '重置登录密码'
                                : '不可重置超级管理员密码'}
                          </TooltipContent>
                        </Tooltip>

                        <Tooltip>
                          <TooltipTrigger asChild>
                            <span>
                              <Button
                                variant="destructive"
                                size="icon-sm"
                                disabled={isSelf}
                                onClick={() => setDeleteTarget(user)}
                              >
                                <Trash2Icon />
                                <span className="sr-only">删除</span>
                              </Button>
                            </span>
                          </TooltipTrigger>
                          <TooltipContent>
                            {isSelf ? '不能删除当前登录账户' : `删除用户 #${user.id}`}
                          </TooltipContent>
                        </Tooltip>
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>

        <div className="flex flex-col gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-muted-foreground">
            第 {currentPage} / {totalPages} 页，共 {total} 条匹配账户
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-muted-foreground">每页</span>
            <Select
              value={String(pageSize)}
              onValueChange={(value) => void handlePageChange(1, Number(value))}
            >
              <SelectTrigger className="w-28">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  {PAGE_SIZE_OPTIONS.map((size) => (
                    <SelectItem key={size} value={size}>
                      {size} 条
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
            <Button
              variant="outline"
              disabled={currentPage <= 1 || loading}
              onClick={() => void handlePageChange(currentPage - 1)}
            >
              上一页
            </Button>
            <Button
              variant="outline"
              disabled={currentPage >= totalPages || loading}
              onClick={() => void handlePageChange(currentPage + 1)}
            >
              下一页
            </Button>
          </div>
        </div>
      </>
    )
  }

  return (
    <TooltipProvider delayDuration={150}>
      <div className="flex flex-col gap-5">
        <section className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-end md:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">用户管理</h1>
            <p className="text-sm text-muted-foreground">
              管理系统账户、角色归属、登录状态与密码安全策略
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              disabled={loading}
              onClick={() => void fetchUsers(currentPage, pageSize, searchParams)}
            >
              <RefreshCcwIcon
                data-icon="inline-start"
                className={loading ? 'animate-spin' : undefined}
              />
              刷新
            </Button>
            <Button onClick={() => openModal()}>
              <PlusIcon data-icon="inline-start" />
              新增用户
            </Button>
          </div>
        </section>

        {/* Summary KPI Strip */}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Card
            size="sm"
            className="cursor-pointer transition-colors hover:border-primary/40"
            onClick={() => void handleClearSearch()}
          >
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">系统账户总数</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">{summary.total_users}</span>
                  <span className="text-xs text-muted-foreground">个账号</span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <UsersIcon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card
            size="sm"
            className={cn(
              'cursor-pointer transition-colors hover:border-emerald-500/40',
              searchValues.status === 'active' && 'border-emerald-500/50 bg-emerald-500/5',
            )}
            onClick={() =>
              void applyFilterValues({
                ...searchValues,
                status: searchValues.status === 'active' ? 'all' : 'active',
              })
            }
          >
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">正常启用（点击筛选）</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">
                    {summary.active_count}
                  </span>
                  <span className="text-xs text-muted-foreground">可正常登录</span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <CheckCircle2Icon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card
            size="sm"
            className={cn(
              'cursor-pointer transition-colors hover:border-amber-500/40',
              searchValues.status === 'inactive' && 'border-amber-500/50 bg-amber-500/5',
            )}
            onClick={() =>
              void applyFilterValues({
                ...searchValues,
                status: searchValues.status === 'inactive' ? 'all' : 'inactive',
              })
            }
          >
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">已禁用账户（点击筛选）</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">
                    {summary.inactive_count}
                  </span>
                  <span className="text-xs text-muted-foreground">禁止访问</span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
                <ShieldAlertIcon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card
            size="sm"
            className={cn(
              'cursor-pointer transition-colors hover:border-sky-500/40',
              searchValues.identity === 'superuser' && 'border-sky-500/50 bg-sky-500/5',
            )}
            onClick={() =>
              void applyFilterValues({
                ...searchValues,
                identity: searchValues.identity === 'superuser' ? 'all' : 'superuser',
              })
            }
          >
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">超级管理员（点击筛选）</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">
                    {summary.superuser_count}
                  </span>
                  <span className="text-xs text-muted-foreground">全量权限账号</span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-sky-500/10 text-sky-600 dark:text-sky-400">
                <ShieldCheckIcon className="size-4" />
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Filter Bar */}
        <Card>
          <CardContent>
            <form onSubmit={handleSearch}>
              <FieldGroup className="grid gap-3 md:grid-cols-2 xl:grid-cols-[1.4fr_10rem_11rem_10rem_auto] xl:items-end">
                <Field>
                  <FieldLabel htmlFor="user-search-keyword">综合检索</FieldLabel>
                  <Input
                    id="user-search-keyword"
                    placeholder="输入 #ID、UID、用户名、昵称、邮箱或手机号"
                    value={searchValues.keyword}
                    onChange={(event) =>
                      setSearchValues((current) => ({ ...current, keyword: event.target.value }))
                    }
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="user-search-status">账户状态</FieldLabel>
                  <Select
                    value={searchValues.status}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({ ...current, status: value }))
                    }
                  >
                    <SelectTrigger id="user-search-status" className="w-full">
                      <SelectValue placeholder="全部状态" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">全部状态</SelectItem>
                        <SelectItem value="active">正常启用</SelectItem>
                        <SelectItem value="inactive">已禁用</SelectItem>
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="user-search-role">绑定角色</FieldLabel>
                  <Select
                    value={searchValues.role_id}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({ ...current, role_id: value }))
                    }
                  >
                    <SelectTrigger id="user-search-role" className="w-full">
                      <SelectValue placeholder="全部角色" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">全部角色</SelectItem>
                        {roles.map((role) => (
                          <SelectItem key={role.id} value={String(role.id)}>
                            #{role.id} {role.name}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="user-search-identity">账户身份</FieldLabel>
                  <Select
                    value={searchValues.identity}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({ ...current, identity: value }))
                    }
                  >
                    <SelectTrigger id="user-search-identity" className="w-full">
                      <SelectValue placeholder="全部身份" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">全部身份</SelectItem>
                        <SelectItem value="superuser">超级管理员</SelectItem>
                        <SelectItem value="normal">普通账户</SelectItem>
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <div className="flex gap-2">
                  <Button type="submit" disabled={loading}>
                    <SearchIcon data-icon="inline-start" />
                    搜索
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={
                      !hasActiveFilters &&
                      !searchValues.keyword &&
                      searchValues.status === 'all' &&
                      searchValues.role_id === 'all' &&
                      searchValues.identity === 'all'
                    }
                    onClick={() => void handleClearSearch()}
                  >
                    <XIcon data-icon="inline-start" />
                    重置
                  </Button>
                </div>
              </FieldGroup>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex flex-col gap-4">{renderTableContent()}</CardContent>
        </Card>

        {/* Create / Edit User Dialog */}
        <Dialog open={modalVisible} onOpenChange={closeModal}>
          <DialogContent className="sm:max-w-3xl">
            <DialogHeader>
              <div className="flex flex-wrap items-center gap-2">
                <DialogTitle>{editingUser ? '编辑用户' : '新增用户'}</DialogTitle>
                {editingUser?.id ? (
                  <Badge variant="outline" className="font-mono text-xs">
                    #{editingUser.id}
                  </Badge>
                ) : null}
                {editingUser?.uuid ? (
                  <button
                    type="button"
                    onClick={() => void handleCopyText(editingUser.uuid, '用户 UID')}
                    className="inline-flex items-center gap-1 rounded-full border bg-muted/40 px-2 py-0.5 font-mono text-[11px] text-muted-foreground hover:text-foreground"
                    title="点击复制用户 UID"
                  >
                    <span>UID {editingUser.uuid}</span>
                    <CopyIcon className="size-3" />
                  </button>
                ) : null}
              </div>
              <DialogDescription>维护用户账户信息、启用状态及角色授权绑定</DialogDescription>
            </DialogHeader>

            <form className="flex flex-col gap-4" onSubmit={handleSaveUser}>
              <FieldGroup className="grid gap-4 md:grid-cols-2">
                <Field data-invalid={Boolean(modalErrors.username)}>
                  <FieldLabel htmlFor="modal-username" required>
                    用户名
                  </FieldLabel>
                  <Input
                    id="modal-username"
                    name="username"
                    autoComplete="username"
                    value={modalValues.username}
                    required
                    disabled={Boolean(editingUser)}
                    placeholder="3-20 位字母、数字、点或短横线"
                    onChange={(event) => updateModalField('username', event.target.value)}
                    aria-invalid={Boolean(modalErrors.username)}
                  />
                  <FieldError>{modalErrors.username}</FieldError>
                </Field>
                <Field data-invalid={Boolean(modalErrors.nickname)}>
                  <FieldLabel htmlFor="modal-nickname">昵称</FieldLabel>
                  <Input
                    id="modal-nickname"
                    value={modalValues.nickname}
                    placeholder="可选，用于界面友好展示"
                    onChange={(event) => updateModalField('nickname', event.target.value)}
                    aria-invalid={Boolean(modalErrors.nickname)}
                  />
                  <FieldError>{modalErrors.nickname}</FieldError>
                </Field>
              </FieldGroup>

              <FieldGroup className="grid gap-4 md:grid-cols-2">
                <Field data-invalid={Boolean(modalErrors.email)}>
                  <FieldLabel htmlFor="modal-email">邮箱地址</FieldLabel>
                  <Input
                    id="modal-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    placeholder="可选，例如 user@example.com"
                    value={modalValues.email}
                    onChange={(event) => updateModalField('email', event.target.value)}
                    aria-invalid={Boolean(modalErrors.email)}
                  />
                  <FieldError>{modalErrors.email}</FieldError>
                </Field>
                <Field data-invalid={Boolean(modalErrors.phone)}>
                  <FieldLabel htmlFor="modal-phone">手机号码</FieldLabel>
                  <Input
                    id="modal-phone"
                    name="tel"
                    autoComplete="tel"
                    maxLength={11}
                    placeholder="可选，11 位大陆手机号"
                    value={modalValues.phone}
                    onChange={(event) =>
                      updateModalField('phone', event.target.value.replace(/[^\d]/g, ''))
                    }
                    aria-invalid={Boolean(modalErrors.phone)}
                  />
                  <FieldError>{modalErrors.phone}</FieldError>
                </Field>
              </FieldGroup>

              {!editingUser ? (
                <>
                  <FieldGroup className="grid gap-4 md:grid-cols-2">
                    <Field data-invalid={Boolean(modalErrors.password)}>
                      <FieldLabel htmlFor="modal-password" required>
                        初始密码
                      </FieldLabel>
                      <div className="relative">
                        <Input
                          id="modal-password"
                          name="new-password"
                          type={showCreatePassword ? 'text' : 'password'}
                          required
                          autoComplete="new-password"
                          className="pr-9"
                          value={modalValues.password}
                          onChange={(event) => updateModalField('password', event.target.value)}
                          aria-invalid={Boolean(modalErrors.password)}
                        />
                        <button
                          type="button"
                          onClick={() => setShowCreatePassword((prev) => !prev)}
                          className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                          aria-label={showCreatePassword ? '隐藏密码' : '显示密码'}
                        >
                          {showCreatePassword ? (
                            <EyeOffIcon className="size-4" />
                          ) : (
                            <EyeIcon className="size-4" />
                          )}
                        </button>
                      </div>
                      <FieldError>{modalErrors.password}</FieldError>
                    </Field>

                    <Field data-invalid={Boolean(modalErrors.confirmPassword)}>
                      <FieldLabel htmlFor="modal-confirm-password" required>
                        确认初始密码
                      </FieldLabel>
                      <Input
                        id="modal-confirm-password"
                        name="confirm-new-password"
                        type={showCreatePassword ? 'text' : 'password'}
                        required
                        autoComplete="new-password"
                        value={modalValues.confirmPassword}
                        onChange={(event) =>
                          updateModalField('confirmPassword', event.target.value)
                        }
                        aria-invalid={Boolean(modalErrors.confirmPassword)}
                      />
                      <FieldError>{modalErrors.confirmPassword}</FieldError>
                    </Field>
                  </FieldGroup>

                  <PasswordStrengthIndicator
                    password={modalValues.password}
                    policy={passwordPolicy}
                    onStrengthChange={setPasswordStrength}
                    showSuggestions
                  />
                </>
              ) : null}

              <FieldGroup className="grid gap-4 md:grid-cols-2">
                <Field>
                  <FieldLabel htmlFor="user-active-status">账户状态</FieldLabel>
                  <Select
                    value={modalValues.is_active ? 'true' : 'false'}
                    onValueChange={(value) => updateModalField('is_active', value === 'true')}
                  >
                    <SelectTrigger id="user-active-status" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="true">正常启用</SelectItem>
                        <SelectItem value="false" disabled={isEditingCurrentUser}>
                          禁用账户{isEditingCurrentUser ? '（不可禁用自己）' : ''}
                        </SelectItem>
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>
                <Field>
                  <FieldLabel htmlFor="user-superuser-status">超级管理员权限</FieldLabel>
                  <Select
                    disabled={!currentUser?.is_superuser}
                    value={modalValues.is_superuser ? 'true' : 'false'}
                    onValueChange={(value) => updateModalField('is_superuser', value === 'true')}
                  >
                    <SelectTrigger id="user-superuser-status" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="false">否（按角色授权）</SelectItem>
                        <SelectItem value="true">是（拥有系统全量权限）</SelectItem>
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>
              </FieldGroup>

              <Field>
                <FieldLabel>绑定角色</FieldLabel>
                {roles.length > 0 ? (
                  <RoleMultiPicker
                    roles={roles}
                    selectedIds={modalValues.role_ids}
                    onChange={(nextRoleIds) => updateModalField('role_ids', nextRoleIds)}
                  />
                ) : (
                  <div className="rounded-lg border p-3 text-xs text-muted-foreground">
                    暂无可选角色，请先在角色管理中创建角色
                  </div>
                )}
              </Field>

              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => closeModal(false)}>
                  取消
                </Button>
                <Button
                  type="submit"
                  disabled={modalLoading || (!editingUser && passwordStrength?.score === 0)}
                >
                  {modalLoading ? '保存中...' : editingUser ? '保存修改' : '创建用户'}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>

        {/* Reset Password Dialog */}
        <Dialog open={resetPasswordVisible} onOpenChange={closeResetPassword}>
          <DialogContent>
            <DialogHeader>
              <div className="flex flex-wrap items-center gap-2">
                <DialogTitle>
                  {resetPasswordTarget?.username
                    ? `重置 ${resetPasswordTarget.username} 的密码`
                    : '重置密码'}
                </DialogTitle>
                {resetPasswordTarget?.id ? (
                  <Badge variant="outline" className="font-mono text-xs">
                    #{resetPasswordTarget.id}
                  </Badge>
                ) : null}
              </div>
              <DialogDescription>
                新密码需满足当前系统安全策略；重置后该用户的所有已登录会话将立即失效。
              </DialogDescription>
            </DialogHeader>

            <form className="flex flex-col gap-4" onSubmit={handleResetPassword}>
              <Input
                tabIndex={-1}
                aria-hidden="true"
                className="sr-only"
                name="username"
                autoComplete="username"
                value={resetPasswordTarget?.username || ''}
                readOnly
              />
              <FieldGroup>
                <Field data-invalid={Boolean(resetPasswordErrors.newPassword)}>
                  <FieldLabel htmlFor="reset-password" required>
                    新密码
                  </FieldLabel>
                  <div className="relative">
                    <Input
                      id="reset-password"
                      name="new-password"
                      type={showResetPassword ? 'text' : 'password'}
                      required
                      autoComplete="new-password"
                      className="pr-9"
                      value={resetPasswordValues.newPassword}
                      onChange={(event) =>
                        updateResetPasswordField('newPassword', event.target.value)
                      }
                      aria-invalid={Boolean(resetPasswordErrors.newPassword)}
                    />
                    <button
                      type="button"
                      onClick={() => setShowResetPassword((prev) => !prev)}
                      className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      aria-label={showResetPassword ? '隐藏密码' : '显示密码'}
                    >
                      {showResetPassword ? (
                        <EyeOffIcon className="size-4" />
                      ) : (
                        <EyeIcon className="size-4" />
                      )}
                    </button>
                  </div>
                  <FieldError>{resetPasswordErrors.newPassword}</FieldError>
                </Field>

                <PasswordStrengthIndicator
                  password={resetPasswordValues.newPassword}
                  policy={passwordPolicy}
                  onStrengthChange={setPasswordStrength}
                  showSuggestions
                />

                <Field data-invalid={Boolean(resetPasswordErrors.confirmNewPassword)}>
                  <FieldLabel htmlFor="reset-confirm-password" required>
                    确认新密码
                  </FieldLabel>
                  <Input
                    id="reset-confirm-password"
                    name="confirm-new-password"
                    type={showResetPassword ? 'text' : 'password'}
                    required
                    autoComplete="new-password"
                    value={resetPasswordValues.confirmNewPassword}
                    onChange={(event) =>
                      updateResetPasswordField('confirmNewPassword', event.target.value)
                    }
                    aria-invalid={Boolean(resetPasswordErrors.confirmNewPassword)}
                  />
                  <FieldError>{resetPasswordErrors.confirmNewPassword}</FieldError>
                </Field>
              </FieldGroup>

              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => closeResetPassword(false)}>
                  取消
                </Button>
                <Button type="submit" disabled={resetPasswordLoading}>
                  {resetPasswordLoading ? '更新中...' : '确认重置密码'}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          onOpenChange={(open) => {
            if (!open) setDeleteTarget(null)
          }}
          title="确认删除用户？"
          description={
            deleteTarget
              ? `即将永久删除用户 #${deleteTarget.id}（${deleteTarget.username}）${
                  deleteTarget.is_superuser ? '，该账户具有超级管理员权限' : ''
                }。删除后操作无法撤销，请谨慎确认。`
              : ''
          }
          confirmText="确认删除"
          destructive
          onConfirm={() => void handleDeleteUser()}
        />
      </div>
    </TooltipProvider>
  )
}

export default UserManagement
