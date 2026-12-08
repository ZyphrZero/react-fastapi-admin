import {
  ChevronRightIcon,
  CopyIcon,
  Edit3Icon,
  Maximize2Icon,
  MenuIcon,
  Minimize2Icon,
  PlusIcon,
  RefreshCcwIcon,
  SearchIcon,
  ShieldCheckIcon,
  ShieldIcon,
  Trash2Icon,
  WaypointsIcon,
  XIcon,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import api from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
import { Label } from '@/components/ui/label'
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
import { Textarea } from '@/components/ui/textarea'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { cn } from '@/lib/utils'
import { getMethodBadgeClass, HTTP_METHODS } from '@/utils/httpMeta'

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZE_OPTIONS = ['10', '20', '50', '100']

const DEFAULT_SUMMARY = {
  total_roles: 0,
  builtin_count: 0,
  custom_count: 0,
  assigned_users_total: 0,
}

const formatDateTime = (value) => (value ? new Date(value).toLocaleString('zh-CN') : '-')

const validateRoleForm = (values) => {
  const errors = {}

  if (!values.name.trim()) {
    errors.name = '请输入角色名称'
  } else if (values.name.trim().length < 2 || values.name.trim().length > 20) {
    errors.name = '角色名称长度为 2-20 个字符'
  }

  if (values.desc.trim().length > 500) {
    errors.desc = '角色描述不能超过 500 个字符'
  }

  return errors
}

const getMenuNodeMeta = (menu) => {
  const path = menu.path ?? ''
  const title = menu.name ?? (path || '未命名菜单')

  return {
    path,
    title,
    children: Array.isArray(menu.children) ? menu.children : [],
  }
}

const collectLeafMenuPaths = (menu) => {
  const { path, children } = getMenuNodeMeta(menu)

  if (!children.length) {
    return path ? [path] : []
  }

  return children.flatMap((child) => collectLeafMenuPaths(child))
}

const collectAllMenuLeafPaths = (nodes) => {
  if (!Array.isArray(nodes)) {
    return []
  }

  return [...new Set(nodes.flatMap((node) => collectLeafMenuPaths(node)))]
}

const filterMenuTreeNodes = (nodes, keyword) => {
  if (!Array.isArray(nodes)) {
    return []
  }

  const normalized = keyword.trim().toLowerCase()
  if (!normalized) {
    return nodes
  }

  return nodes.reduce((acc, node) => {
    const { path, title, children } = getMenuNodeMeta(node)
    const selfMatched =
      title.toLowerCase().includes(normalized) || path.toLowerCase().includes(normalized)

    if (selfMatched) {
      acc.push(node)
      return acc
    }

    const matchedChildren = filterMenuTreeNodes(children, normalized)
    if (matchedChildren.length > 0) {
      acc.push({
        ...node,
        children: matchedChildren,
      })
    }

    return acc
  }, [])
}

const resolveMenuCheckedState = (menu, checkedMenuPaths) => {
  const { path, children } = getMenuNodeMeta(menu)

  if (!children.length) {
    return checkedMenuPaths.includes(path)
  }

  const leafPaths = collectLeafMenuPaths(menu)
  const checkedLeafCount = leafPaths.filter((leafPath) =>
    checkedMenuPaths.includes(leafPath),
  ).length

  if (checkedLeafCount === 0) {
    return false
  }

  if (checkedLeafCount === leafPaths.length) {
    return true
  }

  return 'indeterminate'
}

const renderMenuTree = (nodes, checkedMenuPaths, toggleMenuSelection, depth = 0) =>
  nodes.map((menu) => {
    const { path, title, children } = getMenuNodeMeta(menu)
    const checkedState = resolveMenuCheckedState(menu, checkedMenuPaths)

    return (
      <div key={path || title} className="flex flex-col gap-1.5">
        <Label
          className={cn(
            'relative flex cursor-pointer items-center justify-between gap-2 rounded-md px-2 py-1.5 transition-colors hover:bg-muted/60',
            checkedState === true && !children.length && 'bg-primary/5',
          )}
        >
          <div className="relative flex min-w-0 items-center gap-2">
            <Checkbox
              checked={checkedState}
              onCheckedChange={(checked) => toggleMenuSelection(menu, Boolean(checked))}
            />
            <span className={cn('truncate', depth > 0 ? 'text-sm' : 'text-sm font-medium')}>
              {title}
            </span>
          </div>
          {path ? (
            <span className="shrink-0 font-mono text-[11px] text-muted-foreground">{path}</span>
          ) : null}
        </Label>
        {children.length ? (
          <div className="ml-5 flex flex-col gap-1 border-l border-border pl-3">
            {renderMenuTree(children, checkedMenuPaths, toggleMenuSelection, depth + 1)}
          </div>
        ) : null}
      </div>
    )
  })

const collectAllApiIds = (apiGroups) => {
  if (!Array.isArray(apiGroups)) {
    return []
  }

  return [...new Set(apiGroups.flatMap((group) => (group.items || []).map((item) => item.id)))]
}

const collectGroupApiIds = (items) => [...new Set((items || []).map((item) => item.id))]

const countCheckedApiIds = (apiIds, checkedApiIds) =>
  apiIds.filter((apiId) => checkedApiIds.includes(apiId)).length

const buildInitialExpandedTags = (apiGroups, selectedApiIds = []) => {
  if (!Array.isArray(apiGroups) || apiGroups.length === 0) {
    return []
  }

  if (apiGroups.length <= 6) {
    return apiGroups.map((group) => group.tag)
  }

  const selectedSet = new Set(selectedApiIds)
  const matchedTags = apiGroups
    .filter((group) => (group.items || []).some((item) => selectedSet.has(item.id)))
    .map((group) => group.tag)

  if (matchedTags.length > 0) {
    return matchedTags
  }

  return apiGroups.slice(0, 3).map((group) => group.tag)
}

const RoleTableSkeleton = () => (
  <div className="flex flex-col gap-3 py-2">
    {Array.from({ length: 5 }).map((_, index) => (
      <div
        key={index}
        className="flex items-center justify-between gap-4 rounded-lg border px-4 py-3"
      >
        <div className="flex items-center gap-3">
          <Skeleton className="h-4 w-10" />
          <div className="flex flex-col gap-1.5">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-3 w-48" />
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Skeleton className="h-5 w-16" />
          <Skeleton className="h-5 w-16" />
          <Skeleton className="h-5 w-14" />
          <Skeleton className="h-8 w-24" />
        </div>
      </div>
    ))}
  </div>
)

const RoleManagement = () => {
  const [loading, setLoading] = useState(false)
  const [roles, setRoles] = useState([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState(DEFAULT_SUMMARY)
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [searchValue, setSearchValue] = useState('')
  const [searchParams, setSearchParams] = useState({})

  const [permissionOptionsLoading, setPermissionOptionsLoading] = useState(false)
  const [permissionOptions, setPermissionOptions] = useState({ menu_tree: [], api_groups: [] })

  const [modalVisible, setModalVisible] = useState(false)
  const [modalExpanded, setModalExpanded] = useState(false)
  const [modalValues, setModalValues] = useState({ name: '', desc: '' })
  const [modalErrors, setModalErrors] = useState({})
  const [editingRole, setEditingRole] = useState(null)
  const [cloneSourceRole, setCloneSourceRole] = useState(null)
  const [modalLoading, setModalLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [checkedMenuPaths, setCheckedMenuPaths] = useState([])
  const [checkedApiIds, setCheckedApiIds] = useState([])
  const [deleteTarget, setDeleteTarget] = useState(null)

  const [menuSearch, setMenuSearch] = useState('')
  const [apiSearch, setApiSearch] = useState('')
  const [apiMethodFilter, setApiMethodFilter] = useState('ALL')
  const [onlyCheckedApis, setOnlyCheckedApis] = useState(false)
  const [expandedTags, setExpandedTags] = useState([])

  const { handleError, handleBusinessError, showSuccess } = useErrorHandler()

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const menuTree = permissionOptions.menu_tree
  const apiGroups = permissionOptions.api_groups

  const allMenuLeafPaths = useMemo(() => collectAllMenuLeafPaths(menuTree), [menuTree])
  const allApiIds = useMemo(() => collectAllApiIds(apiGroups), [apiGroups])
  const checkedApiIdSet = useMemo(() => new Set(checkedApiIds), [checkedApiIds])

  const filteredMenuTree = useMemo(
    () => filterMenuTreeNodes(menuTree, menuSearch),
    [menuTree, menuSearch],
  )

  const hasApiFilter =
    Boolean(apiSearch.trim()) || apiMethodFilter !== 'ALL' || Boolean(onlyCheckedApis)

  const filteredApiGroups = useMemo(() => {
    if (!Array.isArray(apiGroups)) {
      return []
    }

    const kw = apiSearch.trim().toLowerCase()
    const idQuery = kw.startsWith('#') ? kw.slice(1).trim() : kw

    return apiGroups.reduce((acc, group) => {
      const tagName = String(group.tag || '未分类')
      const tagMatched = kw ? tagName.toLowerCase().includes(kw) : false
      const rawItems = Array.isArray(group.items) ? group.items : []

      const visibleItems = rawItems.filter((item) => {
        if (
          apiMethodFilter !== 'ALL' &&
          String(item.method || '').toUpperCase() !== apiMethodFilter
        ) {
          return false
        }

        if (onlyCheckedApis && !checkedApiIdSet.has(item.id)) {
          return false
        }

        if (!kw || tagMatched) {
          return true
        }

        const itemIdStr = String(item.id || '')
        const pathStr = String(item.path || '').toLowerCase()
        const summaryStr = String(item.summary || '').toLowerCase()
        const methodStr = String(item.method || '').toLowerCase()

        return (
          (idQuery && itemIdStr === idQuery) ||
          `#${itemIdStr}`.includes(kw) ||
          pathStr.includes(kw) ||
          summaryStr.includes(kw) ||
          methodStr.includes(kw)
        )
      })

      if (visibleItems.length > 0) {
        acc.push({
          tag: tagName,
          allItems: rawItems,
          visibleItems,
        })
      }

      return acc
    }, [])
  }, [apiGroups, apiMethodFilter, apiSearch, checkedApiIdSet, onlyCheckedApis])

  const fetchRoles = useCallback(
    async (page = 1, size = DEFAULT_PAGE_SIZE, search = {}) => {
      setLoading(true)
      try {
        const response = await api.roles.getList({
          page,
          page_size: size,
          ...search,
        })
        setRoles(response.data || [])
        setTotal(response.total || 0)
        if (response.summary) {
          setSummary({
            ...DEFAULT_SUMMARY,
            ...response.summary,
          })
        }
        setCurrentPage(response.page || page)
        setPageSize(response.page_size || size)
      } catch (error) {
        handleError(error, '获取角色列表失败')
      } finally {
        setLoading(false)
      }
    },
    [handleError],
  )

  const fetchPermissionOptions = useCallback(async () => {
    setPermissionOptionsLoading(true)
    try {
      const response = await api.roles.getPermissionOptions()
      setPermissionOptions(response.data || { menu_tree: [], api_groups: [] })
    } catch (error) {
      handleError(error, '获取权限资源失败')
    } finally {
      setPermissionOptionsLoading(false)
    }
  }, [handleError])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchRoles(1, DEFAULT_PAGE_SIZE, {})
      void fetchPermissionOptions()
    })
    return () => {
      active = false
    }
  }, [fetchPermissionOptions, fetchRoles])

  const handleRefresh = async () => {
    await Promise.all([fetchRoles(currentPage, pageSize, searchParams), fetchPermissionOptions()])
  }

  const handleSearch = async (event) => {
    event.preventDefault()

    const nextParams = {}
    if (searchValue.trim()) {
      nextParams.role_name = searchValue.trim()
    }
    setSearchParams(nextParams)
    await fetchRoles(1, pageSize, nextParams)
  }

  const handleClearSearch = async () => {
    setSearchValue('')
    setSearchParams({})
    await fetchRoles(1, pageSize, {})
  }

  const handlePageChange = async (page, size = pageSize) => {
    await fetchRoles(page, size, searchParams)
  }

  const resetConfiguratorFilters = () => {
    setMenuSearch('')
    setApiSearch('')
    setApiMethodFilter('ALL')
    setOnlyCheckedApis(false)
  }

  const closeModal = (open) => {
    setModalVisible(open)
    if (!open) {
      setEditingRole(null)
      setCloneSourceRole(null)
      setModalValues({ name: '', desc: '' })
      setModalErrors({})
      setCheckedMenuPaths([])
      setCheckedApiIds([])
      setDetailLoading(false)
      setModalExpanded(false)
      resetConfiguratorFilters()
    }
  }

  const openModal = async (role = null) => {
    setEditingRole(role)
    setCloneSourceRole(null)
    setModalVisible(true)
    setModalErrors({})
    setCheckedMenuPaths([])
    setCheckedApiIds([])
    resetConfiguratorFilters()

    if (!role) {
      setModalValues({ name: '', desc: '' })
      setExpandedTags(buildInitialExpandedTags(apiGroups, []))
      return
    }

    setDetailLoading(true)
    try {
      const response = await api.roles.getById(role.id)
      const detail = response.data || {}
      const nextApiIds = detail.api_ids || []

      setModalValues({
        name: detail.name || '',
        desc: detail.desc || '',
      })
      setCheckedMenuPaths(detail.menu_paths || [])
      setCheckedApiIds(nextApiIds)
      setExpandedTags(buildInitialExpandedTags(apiGroups, nextApiIds))
    } catch (error) {
      handleBusinessError(error, '获取角色详情失败')
      closeModal(false)
    } finally {
      setDetailLoading(false)
    }
  }

  const openCloneModal = async (sourceRole) => {
    setEditingRole(null)
    setCloneSourceRole(sourceRole)
    setModalVisible(true)
    setModalErrors({})
    setCheckedMenuPaths([])
    setCheckedApiIds([])
    resetConfiguratorFilters()

    setDetailLoading(true)
    try {
      const response = await api.roles.getById(sourceRole.id)
      const detail = response.data || {}
      const nextApiIds = detail.api_ids || []
      const baseName = (detail.name || sourceRole.name || '角色').slice(0, 17)

      setModalValues({
        name: `${baseName}_副本`,
        desc: detail.desc || '',
      })
      setCheckedMenuPaths(detail.menu_paths || [])
      setCheckedApiIds(nextApiIds)
      setExpandedTags(buildInitialExpandedTags(apiGroups, nextApiIds))
    } catch (error) {
      handleBusinessError(error, '读取源角色权限失败')
      closeModal(false)
    } finally {
      setDetailLoading(false)
    }
  }

  const toggleMenuSelection = (menu, checked) => {
    const leafPaths = collectLeafMenuPaths(menu)

    setCheckedMenuPaths((current) => {
      if (checked) {
        return [...new Set([...current, ...leafPaths])]
      }

      return current.filter((item) => !leafPaths.includes(item))
    })
  }

  const handleSelectAllMenus = () => {
    setCheckedMenuPaths(allMenuLeafPaths)
  }

  const handleClearAllMenus = () => {
    setCheckedMenuPaths([])
  }

  const toggleApiId = (apiId, checked) => {
    setCheckedApiIds((current) =>
      checked ? [...new Set([...current, apiId])] : current.filter((item) => item !== apiId),
    )
  }

  const handleSelectAllApis = () => {
    setCheckedApiIds(allApiIds)
  }

  const handleClearAllApis = () => {
    setCheckedApiIds([])
  }

  const handleToggleApiGroup = (groupApiIds, checked) => {
    if (checked) {
      setCheckedApiIds((current) => [...new Set([...current, ...groupApiIds])])
    } else {
      setCheckedApiIds((current) => current.filter((item) => !groupApiIds.includes(item)))
    }
  }

  const toggleModuleExpand = (tag) => {
    setExpandedTags((current) =>
      current.includes(tag) ? current.filter((item) => item !== tag) : [...current, tag],
    )
  }

  const handleExpandAllModules = () => {
    setExpandedTags(filteredApiGroups.map((group) => group.tag))
  }

  const handleCollapseAllModules = () => {
    setExpandedTags([])
  }

  const handleSaveRole = async (event) => {
    event.preventDefault()

    const nextErrors = validateRoleForm(modalValues)
    if (Object.keys(nextErrors).length > 0) {
      setModalErrors(nextErrors)
      return
    }

    setModalLoading(true)
    try {
      const payload = {
        name: modalValues.name.trim(),
        desc: modalValues.desc.trim(),
        menu_paths: checkedMenuPaths,
        api_ids: checkedApiIds,
      }

      if (editingRole) {
        await api.roles.update({ ...payload, id: editingRole.id })
        showSuccess('角色权限更新成功')
      } else {
        await api.roles.create(payload)
        showSuccess('角色创建成功')
      }

      closeModal(false)
      await fetchRoles(currentPage, pageSize, searchParams)
    } catch (error) {
      handleBusinessError(error, editingRole ? '角色更新失败' : '角色创建失败')
    } finally {
      setModalLoading(false)
    }
  }

  const handleDeleteRole = async () => {
    if (!deleteTarget) {
      return
    }

    try {
      await api.roles.delete({ role_id: deleteTarget.id })
      showSuccess('角色删除成功')
      setDeleteTarget(null)
      const nextPage = roles.length <= 1 && currentPage > 1 ? currentPage - 1 : currentPage
      await fetchRoles(nextPage, pageSize, searchParams)
    } catch (error) {
      handleBusinessError(error, '角色删除失败')
    }
  }

  const hasActiveSearch = Boolean(searchParams.role_name)

  return (
    <TooltipProvider>
      <div className="flex flex-col gap-5">
        <section className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-end md:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">角色管理</h1>
            <p className="text-sm text-muted-foreground">
              配置系统角色、菜单导航访问范围与模块化 API 接口授权矩阵
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              disabled={loading || permissionOptionsLoading}
              onClick={() => void handleRefresh()}
            >
              <RefreshCcwIcon
                data-icon="inline-start"
                className={cn((loading || permissionOptionsLoading) && 'animate-spin')}
              />
              刷新
            </Button>
            <Button onClick={() => void openModal()}>
              <PlusIcon data-icon="inline-start" />
              新增角色
            </Button>
          </div>
        </section>

        <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">角色总数</span>
                <span className="text-2xl font-semibold tabular-nums">
                  {summary.total_roles || total}
                </span>
                <span className="text-xs text-muted-foreground">当前列表命中 {total} 个角色</span>
              </div>
              <div className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <ShieldIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">内置 / 自定义角色</span>
                <span className="text-2xl font-semibold tabular-nums">
                  {summary.builtin_count}
                  <span className="mx-1 text-base font-normal text-muted-foreground">/</span>
                  {summary.custom_count}
                </span>
                <span className="text-xs text-muted-foreground">
                  系统内置基线角色与业务扩展角色
                </span>
              </div>
              <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <ShieldCheckIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">可分配页面菜单</span>
                <span className="text-2xl font-semibold tabular-nums">
                  {allMenuLeafPaths.length}
                </span>
                <span className="text-xs text-muted-foreground">
                  树状导航路由与前端视图访问控制
                </span>
              </div>
              <div className="flex size-10 items-center justify-center rounded-xl bg-sky-500/10 text-sky-600 dark:text-sky-400">
                <MenuIcon className="size-5" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between pt-1">
              <div className="flex flex-col gap-1">
                <span className="text-xs font-medium text-muted-foreground">受控 API 接口池</span>
                <span className="text-2xl font-semibold tabular-nums">{allApiIds.length}</span>
                <span className="text-xs text-muted-foreground">
                  覆盖 {apiGroups?.length || 0} 个模块 · 已绑定 {summary.assigned_users_total} 人次
                </span>
              </div>
              <div className="flex size-10 items-center justify-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-400">
                <WaypointsIcon className="size-5" />
              </div>
            </CardContent>
          </Card>
        </section>

        <Card>
          <CardContent>
            <form
              className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between"
              onSubmit={handleSearch}
            >
              <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:items-center">
                <div className="relative w-full sm:max-w-sm">
                  <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={searchValue}
                    className="pl-9"
                    placeholder="搜索角色 #ID、角色名称或描述..."
                    onChange={(event) => setSearchValue(event.target.value)}
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" variant="outline" disabled={loading}>
                    <SearchIcon data-icon="inline-start" />
                    查询
                  </Button>
                  {(searchValue || hasActiveSearch) && (
                    <Button type="button" variant="ghost" onClick={() => void handleClearSearch()}>
                      <XIcon data-icon="inline-start" />
                      重置
                    </Button>
                  )}
                </div>
              </div>
              {hasActiveSearch ? (
                <div className="text-xs text-muted-foreground">
                  筛选关键词：
                  <span className="font-medium text-foreground">{searchParams.role_name}</span>
                </div>
              ) : null}
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex flex-col gap-4">
            {loading && roles.length === 0 ? (
              <RoleTableSkeleton />
            ) : roles.length > 0 ? (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-20">ID</TableHead>
                      <TableHead>角色名称</TableHead>
                      <TableHead>角色描述</TableHead>
                      <TableHead>菜单权限</TableHead>
                      <TableHead>API 权限</TableHead>
                      <TableHead>关联用户</TableHead>
                      <TableHead>创建时间</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {roles.map((role) => (
                      <TableRow key={role.id}>
                        <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                          #{role.id}
                        </TableCell>
                        <TableCell className="font-medium">
                          <div className="flex items-center gap-2">
                            <ShieldIcon className="size-4 shrink-0 text-muted-foreground" />
                            <span>{role.name || '-'}</span>
                            {role.is_builtin ? (
                              <Badge variant="secondary" className="text-[11px]">
                                系统内置
                              </Badge>
                            ) : null}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-xs whitespace-normal text-muted-foreground">
                          {role.desc || '-'}
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline" className="font-mono text-xs">
                            {role.menu_count || 0}
                            {allMenuLeafPaths.length ? ` / ${allMenuLeafPaths.length}` : ''} 项
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline" className="font-mono text-xs">
                            {role.api_count || 0}
                            {allApiIds.length ? ` / ${allApiIds.length}` : ''} 项
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <Badge variant={role.user_count > 0 ? 'secondary' : 'outline'}>
                            {role.user_count || 0} 人
                          </Badge>
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                          {formatDateTime(role.created_at)}
                        </TableCell>
                        <TableCell>
                          <div className="flex justify-end gap-1.5">
                            <Tooltip>
                              <TooltipTrigger asChild>
                                <Button
                                  variant="outline"
                                  size="icon-sm"
                                  onClick={() => void openModal(role)}
                                >
                                  <Edit3Icon />
                                  <span className="sr-only">编辑角色权限</span>
                                </Button>
                              </TooltipTrigger>
                              <TooltipContent>编辑权限</TooltipContent>
                            </Tooltip>

                            <Tooltip>
                              <TooltipTrigger asChild>
                                <Button
                                  variant="outline"
                                  size="icon-sm"
                                  onClick={() => void openCloneModal(role)}
                                >
                                  <CopyIcon />
                                  <span className="sr-only">复制权限新建</span>
                                </Button>
                              </TooltipTrigger>
                              <TooltipContent>以此角色为模板新建</TooltipContent>
                            </Tooltip>

                            <Tooltip>
                              <TooltipTrigger asChild>
                                <Button
                                  variant="destructive"
                                  size="icon-sm"
                                  onClick={() => setDeleteTarget(role)}
                                >
                                  <Trash2Icon />
                                  <span className="sr-only">删除</span>
                                </Button>
                              </TooltipTrigger>
                              <TooltipContent>删除角色</TooltipContent>
                            </Tooltip>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>

                <div className="flex flex-col gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="text-sm text-muted-foreground">
                    第 {currentPage} / {totalPages} 页，共 {total} 条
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
            ) : (
              <Empty className="border bg-muted/20 py-10">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <ShieldIcon />
                  </EmptyMedia>
                  <EmptyTitle>暂无角色数据</EmptyTitle>
                  <EmptyDescription>
                    {hasActiveSearch
                      ? '没有匹配当前筛选条件的角色，可尝试清空搜索词后重试。'
                      : '当前尚未创建任何角色，点击右上角「新增角色」开始配置。'}
                  </EmptyDescription>
                </EmptyHeader>
              </Empty>
            )}
          </CardContent>
        </Card>

        <Dialog open={modalVisible} onOpenChange={closeModal}>
          <DialogContent
            className={cn(
              'flex max-h-[90vh] flex-col gap-0 overflow-hidden p-0 transition-[max-width] duration-200',
              modalExpanded ? 'sm:max-w-[min(94vw,86rem)]' : 'sm:max-w-5xl',
            )}
          >
            <DialogHeader className="shrink-0 border-b px-6 py-4 pr-12">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <DialogTitle>{editingRole ? '编辑角色权限' : '新增角色'}</DialogTitle>
                  {editingRole ? (
                    <Badge variant="outline" className="font-mono text-xs">
                      #{editingRole.id}
                    </Badge>
                  ) : null}
                  {cloneSourceRole ? (
                    <Badge variant="secondary" className="text-xs">
                      复制自 #{cloneSourceRole.id} {cloneSourceRole.name}
                    </Badge>
                  ) : null}
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-xs text-muted-foreground"
                  onClick={() => setModalExpanded((prev) => !prev)}
                >
                  {modalExpanded ? (
                    <>
                      <Minimize2Icon data-icon="inline-start" className="size-3.5" />
                      标准宽度
                    </>
                  ) : (
                    <>
                      <Maximize2Icon data-icon="inline-start" className="size-3.5" />
                      宽屏展开
                    </>
                  )}
                </Button>
              </div>
              <DialogDescription>
                维护角色基础信息，并按页面路由树与业务模块分配菜单及 API 访问权限
              </DialogDescription>
            </DialogHeader>

            {detailLoading ? (
              <div className="flex flex-col gap-4 px-6 py-8">
                <div className="grid gap-4 md:grid-cols-2">
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                </div>
                <div className="grid gap-4 xl:grid-cols-2">
                  <Skeleton className="h-72 w-full" />
                  <Skeleton className="h-72 w-full" />
                </div>
              </div>
            ) : (
              <form
                className="flex min-h-0 flex-1 flex-col overflow-hidden"
                onSubmit={handleSaveRole}
              >
                <div className="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-6 py-4">
                  <FieldGroup className="grid gap-4 md:grid-cols-2">
                    <Field data-invalid={Boolean(modalErrors.name)}>
                      <FieldLabel htmlFor="role-name" required>
                        角色名称
                      </FieldLabel>
                      <Input
                        id="role-name"
                        required
                        placeholder="例如：运营审核员（2-20 个字符）"
                        value={modalValues.name}
                        onChange={(event) => {
                          setModalValues((current) => ({ ...current, name: event.target.value }))
                          setModalErrors((current) => ({ ...current, name: undefined }))
                        }}
                        aria-invalid={Boolean(modalErrors.name)}
                      />
                      <FieldError>{modalErrors.name}</FieldError>
                    </Field>
                    <Field data-invalid={Boolean(modalErrors.desc)}>
                      <FieldLabel htmlFor="role-desc">角色描述</FieldLabel>
                      <Textarea
                        id="role-desc"
                        rows={1}
                        placeholder="简要说明该角色的职责边界与授权用途（选填）"
                        value={modalValues.desc}
                        className="min-h-9 resize-y"
                        onChange={(event) => {
                          setModalValues((current) => ({ ...current, desc: event.target.value }))
                          setModalErrors((current) => ({ ...current, desc: undefined }))
                        }}
                        aria-invalid={Boolean(modalErrors.desc)}
                      />
                      <FieldError>{modalErrors.desc}</FieldError>
                    </Field>
                  </FieldGroup>

                  <div className="grid gap-4 xl:grid-cols-12">
                    <Card size="sm" className="xl:col-span-5">
                      <CardHeader className="pb-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <CardTitle className="flex items-center gap-2 text-sm">
                              <MenuIcon className="size-4" />
                              菜单权限
                            </CardTitle>
                            <CardDescription className="text-xs">
                              控制前端导航与页面路由可见性
                            </CardDescription>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Badge variant="outline" className="font-mono text-xs">
                              {checkedMenuPaths.length} / {allMenuLeafPaths.length}
                            </Badge>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={
                                permissionOptionsLoading ||
                                allMenuLeafPaths.length === 0 ||
                                checkedMenuPaths.length === allMenuLeafPaths.length
                              }
                              onClick={handleSelectAllMenus}
                            >
                              全选
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={permissionOptionsLoading || checkedMenuPaths.length === 0}
                              onClick={handleClearAllMenus}
                            >
                              清空
                            </Button>
                          </div>
                        </div>
                        <div className="relative mt-2">
                          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                          <Input
                            value={menuSearch}
                            placeholder="搜索菜单名称或路由路径..."
                            className="h-8 pl-8 text-xs"
                            onChange={(event) => setMenuSearch(event.target.value)}
                          />
                          {menuSearch ? (
                            <button
                              type="button"
                              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                              onClick={() => setMenuSearch('')}
                            >
                              <XIcon className="size-3.5" />
                            </button>
                          ) : null}
                        </div>
                      </CardHeader>
                      <CardContent className="relative max-h-[min(24rem,45vh)] overflow-y-auto pt-0">
                        {permissionOptionsLoading ? (
                          <div className="py-6 text-center text-sm text-muted-foreground">
                            加载菜单资源中...
                          </div>
                        ) : filteredMenuTree.length ? (
                          <div className="flex flex-col gap-1">
                            {renderMenuTree(
                              filteredMenuTree,
                              checkedMenuPaths,
                              toggleMenuSelection,
                            )}
                          </div>
                        ) : (
                          <Empty className="border bg-muted/20 py-8">
                            <EmptyHeader>
                              <EmptyMedia variant="icon">
                                <MenuIcon />
                              </EmptyMedia>
                              <EmptyTitle className="text-sm">
                                {menuSearch ? '未找到匹配的菜单项' : '暂无可授权菜单'}
                              </EmptyTitle>
                            </EmptyHeader>
                          </Empty>
                        )}
                      </CardContent>
                    </Card>

                    <Card size="sm" className="xl:col-span-7">
                      <CardHeader className="pb-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <CardTitle className="flex items-center gap-2 text-sm">
                              <WaypointsIcon className="size-4" />
                              API 接口权限
                            </CardTitle>
                            <CardDescription className="text-xs">
                              支持多模块折叠检索、按请求方法筛选与单模块一键授权
                            </CardDescription>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Badge variant="outline" className="font-mono text-xs">
                              已选 {checkedApiIds.length} / {allApiIds.length}
                            </Badge>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={
                                permissionOptionsLoading ||
                                allApiIds.length === 0 ||
                                checkedApiIds.length === allApiIds.length
                              }
                              onClick={handleSelectAllApis}
                            >
                              全选全部
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={permissionOptionsLoading || checkedApiIds.length === 0}
                              onClick={handleClearAllApis}
                            >
                              清空
                            </Button>
                          </div>
                        </div>

                        <div className="mt-2 flex flex-col gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <div className="relative min-w-48 flex-1">
                              <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                              <Input
                                value={apiSearch}
                                placeholder="搜索模块名、#ID、API 路径或描述..."
                                className="h-8 pl-8 text-xs"
                                onChange={(event) => setApiSearch(event.target.value)}
                              />
                              {apiSearch ? (
                                <button
                                  type="button"
                                  className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                                  onClick={() => setApiSearch('')}
                                >
                                  <XIcon className="size-3.5" />
                                </button>
                              ) : null}
                            </div>
                            <div className="flex items-center gap-1">
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-8 px-2 text-xs"
                                disabled={filteredApiGroups.length === 0}
                                onClick={handleExpandAllModules}
                              >
                                展开全部
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-8 px-2 text-xs"
                                disabled={filteredApiGroups.length === 0}
                                onClick={handleCollapseAllModules}
                              >
                                折叠全部
                              </Button>
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setApiMethodFilter('ALL')}
                                className={cn(
                                  'rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors',
                                  apiMethodFilter === 'ALL'
                                    ? 'border-primary bg-primary text-primary-foreground'
                                    : 'border-border bg-background text-muted-foreground hover:bg-muted',
                                )}
                              >
                                全部方法
                              </button>
                              {HTTP_METHODS.map((method) => (
                                <button
                                  key={method}
                                  type="button"
                                  onClick={() =>
                                    setApiMethodFilter((prev) => (prev === method ? 'ALL' : method))
                                  }
                                  className={cn(
                                    'rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium transition-colors',
                                    apiMethodFilter === method
                                      ? getMethodBadgeClass(method)
                                      : 'border-border bg-background text-muted-foreground hover:bg-muted',
                                  )}
                                >
                                  {method}
                                </button>
                              ))}
                            </div>

                            <button
                              type="button"
                              onClick={() => setOnlyCheckedApis((prev) => !prev)}
                              className={cn(
                                'rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors',
                                onlyCheckedApis
                                  ? 'border-primary bg-primary/10 text-primary'
                                  : 'border-border bg-background text-muted-foreground hover:bg-muted',
                              )}
                            >
                              仅看已选 ({checkedApiIds.length})
                            </button>
                          </div>
                        </div>
                      </CardHeader>

                      <CardContent className="relative max-h-[min(24rem,45vh)] overflow-y-auto pt-0">
                        {permissionOptionsLoading ? (
                          <div className="py-6 text-center text-sm text-muted-foreground">
                            加载 API 资源中...
                          </div>
                        ) : filteredApiGroups.length ? (
                          <div className="flex flex-col gap-2.5">
                            {filteredApiGroups.map((group) => {
                              const groupAllIds = collectGroupApiIds(group.allItems)
                              const checkedAllCount = countCheckedApiIds(groupAllIds, checkedApiIds)
                              const groupCheckState =
                                checkedAllCount === 0
                                  ? false
                                  : checkedAllCount === groupAllIds.length
                                    ? true
                                    : 'indeterminate'
                              const isExpanded = hasApiFilter || expandedTags.includes(group.tag)

                              return (
                                <div
                                  key={group.tag}
                                  className="overflow-hidden rounded-lg border bg-card"
                                >
                                  <div className="flex items-center justify-between gap-2 bg-muted/30 px-3 py-2">
                                    <div className="relative flex min-w-0 items-center gap-2">
                                      <Checkbox
                                        checked={groupCheckState}
                                        onCheckedChange={(checked) =>
                                          handleToggleApiGroup(groupAllIds, Boolean(checked))
                                        }
                                      />
                                      <button
                                        type="button"
                                        onClick={() => toggleModuleExpand(group.tag)}
                                        className="flex min-w-0 items-center gap-1.5 text-left text-sm font-medium hover:text-primary"
                                      >
                                        <ChevronRightIcon
                                          className={cn(
                                            'size-4 shrink-0 text-muted-foreground transition-transform duration-150',
                                            isExpanded && 'rotate-90',
                                          )}
                                        />
                                        <span className="truncate">{group.tag}</span>
                                        {hasApiFilter &&
                                        group.visibleItems.length !== group.allItems.length ? (
                                          <span className="text-xs font-normal text-muted-foreground">
                                            (匹配 {group.visibleItems.length} 项)
                                          </span>
                                        ) : null}
                                      </button>
                                    </div>

                                    <Badge
                                      variant={checkedAllCount > 0 ? 'secondary' : 'outline'}
                                      className="shrink-0 font-mono text-[11px]"
                                    >
                                      {checkedAllCount} / {groupAllIds.length}
                                    </Badge>
                                  </div>

                                  {isExpanded ? (
                                    <div className="flex flex-col divide-y border-t">
                                      {group.visibleItems.map((item) => {
                                        const isChecked = checkedApiIdSet.has(item.id)
                                        return (
                                          <Label
                                            key={item.id}
                                            className={cn(
                                              'relative flex cursor-pointer items-start gap-2.5 px-3 py-2 transition-colors hover:bg-muted/50',
                                              isChecked && 'bg-primary/[0.03]',
                                            )}
                                          >
                                            <Checkbox
                                              className="mt-0.5"
                                              checked={isChecked}
                                              onCheckedChange={(checked) =>
                                                toggleApiId(item.id, Boolean(checked))
                                              }
                                            />
                                            <div className="flex min-w-0 flex-1 flex-col gap-1">
                                              <div className="flex flex-wrap items-center gap-1.5">
                                                <Badge
                                                  variant="outline"
                                                  className={cn(
                                                    'w-14 justify-center px-1.5 py-0 font-mono text-[10px]',
                                                    getMethodBadgeClass(item.method),
                                                  )}
                                                >
                                                  {item.method}
                                                </Badge>
                                                <span className="break-all font-mono text-xs text-foreground">
                                                  {item.path}
                                                </span>
                                                <span className="ml-auto shrink-0 font-mono text-[11px] text-muted-foreground">
                                                  #{item.id}
                                                </span>
                                              </div>
                                              <span className="text-xs text-muted-foreground">
                                                {item.summary || '未命名接口'}
                                              </span>
                                            </div>
                                          </Label>
                                        )
                                      })}
                                    </div>
                                  ) : null}
                                </div>
                              )
                            })}
                          </div>
                        ) : (
                          <Empty className="border bg-muted/20 py-8">
                            <EmptyHeader>
                              <EmptyMedia variant="icon">
                                <WaypointsIcon />
                              </EmptyMedia>
                              <EmptyTitle className="text-sm">
                                {hasApiFilter ? '没有符合筛选条件的 API 接口' : '暂无可授权 API'}
                              </EmptyTitle>
                              {hasApiFilter ? (
                                <EmptyDescription className="text-xs">
                                  可尝试切换请求方法、关闭「仅看已选」或清空搜索词
                                </EmptyDescription>
                              ) : null}
                            </EmptyHeader>
                          </Empty>
                        )}
                      </CardContent>
                    </Card>
                  </div>
                </div>

                <DialogFooter className="m-0 shrink-0 flex-col gap-2 rounded-b-xl border-t bg-muted/40 px-6 py-3.5 sm:flex-row sm:items-center sm:justify-between">
                  <div className="text-xs text-muted-foreground">
                    当前已勾选{' '}
                    <span className="font-medium text-foreground">{checkedMenuPaths.length}</span>{' '}
                    项菜单、
                    <span className="font-medium text-foreground"> {checkedApiIds.length}</span> 项
                    API 接口
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" onClick={() => closeModal(false)}>
                      取消
                    </Button>
                    <Button type="submit" disabled={modalLoading}>
                      {modalLoading ? '提交中...' : editingRole ? '保存修改' : '创建角色'}
                    </Button>
                  </div>
                </DialogFooter>
              </form>
            )}
          </DialogContent>
        </Dialog>

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          onOpenChange={(open) => {
            if (!open) setDeleteTarget(null)
          }}
          title="确认删除角色？"
          description={
            deleteTarget
              ? `即将删除角色「${deleteTarget.name}」(#${deleteTarget.id})，删除后无法恢复。${
                  deleteTarget.user_count > 0
                    ? `注意：该角色当前已关联 ${deleteTarget.user_count} 名用户，删除后这些用户将失去此角色授予的权限。`
                    : ''
                }`
              : ''
          }
          confirmText="确认删除"
          destructive
          onConfirm={() => void handleDeleteRole()}
        />
      </div>
    </TooltipProvider>
  )
}

export default RoleManagement
