import {
  AlertTriangleIcon,
  CheckCircle2Icon,
  ChevronDownIcon,
  CopyIcon,
  Edit3Icon,
  FolderInputIcon,
  FolderKanbanIcon,
  InfoIcon,
  LayersIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  PencilIcon,
  RefreshCcwIcon,
  RotateCcwIcon,
  SearchIcon,
  ShieldCheckIcon,
  Trash2Icon,
  WaypointsIcon,
  XIcon,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import api from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog'
import { ModuleCombobox, ModuleMultiSelect } from '@/components/ModuleSelect'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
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
import { cn } from '@/lib/utils'
import { getApiSyncStatusMeta, getMethodBadgeClass, HTTP_METHODS } from '@/utils/httpMeta'

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZE_OPTIONS = ['20', '50', '100']

const SYNC_STATUS_OPTIONS = [
  { value: 'all', label: '全部状态' },
  { value: 'synced', label: '已同步' },
  { value: 'customized', label: '已自定义' },
  { value: 'stale', label: '代码已移除' },
]

const DEFAULT_SUMMARY = {
  total_apis: 0,
  catalog_total: 0,
  synced_count: 0,
  stale_count: 0,
  customized_count: 0,
  untracked_count: 0,
  tag_count: 0,
  method_counts: {},
}

const createInitialSearchValues = () => ({
  path: '',
  summary: '',
  method: 'all',
  status: 'all',
  tags: [],
})

const buildQueryFromValues = (values) => {
  const nextParams = {}
  if (values.path?.trim()) nextParams.path = values.path.trim()
  if (values.summary?.trim()) nextParams.summary = values.summary.trim()
  if (values.method && values.method !== 'all') nextParams.method = values.method
  if (values.status && values.status !== 'all') nextParams.status = values.status
  if (Array.isArray(values.tags) && values.tags.length > 0) {
    nextParams.tags = values.tags.join(',')
  }
  return nextParams
}

const validateApiForm = (values) => {
  const errors = {}

  if (!values.summary.trim()) {
    errors.summary = '请输入 API 描述'
  } else if (values.summary.trim().length > 500) {
    errors.summary = 'API 描述不能超过 500 个字符'
  }

  if (!values.tags.trim()) {
    errors.tags = '请选择或输入所属模块标签'
  } else if (values.tags.trim().length > 100) {
    errors.tags = '所属模块标签不能超过 100 个字符'
  }

  return errors
}

const normalizeTagOption = (tag) => {
  if (!tag || typeof tag !== 'object') {
    return null
  }

  return {
    key: String(tag.value),
    label: String(tag.label),
    value: String(tag.value),
    count: typeof tag.count === 'number' ? tag.count : 0,
  }
}

const formatDateTime = (value) => (value ? new Date(value).toLocaleString('zh-CN') : '-')

const ApiTableSkeleton = () => (
  <div className="flex flex-col gap-3">
    {Array.from({ length: 8 }).map((_, index) => (
      <div
        key={`api-skeleton-${index}`}
        className="grid grid-cols-[1.6fr_0.6fr_1.4fr_0.8fr_0.8fr_0.8fr] items-center gap-3 rounded-lg border border-border/60 p-3"
      >
        <Skeleton className="h-5 w-4/5" />
        <Skeleton className="h-5 w-14 rounded-full" />
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-5 w-20 rounded-full" />
        <Skeleton className="h-5 w-16 rounded-full" />
        <Skeleton className="ml-auto h-7 w-16" />
      </div>
    ))}
  </div>
)

const ApiManagement = () => {
  const [loading, setLoading] = useState(true)
  const [apis, setApis] = useState([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState(DEFAULT_SUMMARY)
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [searchValues, setSearchValues] = useState(createInitialSearchValues)
  const [searchParams, setSearchParams] = useState({})
  const [availableTags, setAvailableTags] = useState([])
  const [refreshLoading, setRefreshLoading] = useState(false)

  // Scalable module directory sidebar & batch selection states.
  const [sidebarVisible, setSidebarVisible] = useState(true)
  const [moduleFilterKeyword, setModuleFilterKeyword] = useState('')
  const [selectedApiIds, setSelectedApiIds] = useState([])

  // Single edit modal.
  const [modalVisible, setModalVisible] = useState(false)
  const [modalValues, setModalValues] = useState({ path: '', method: 'GET', summary: '', tags: '' })
  const [modalErrors, setModalErrors] = useState({})
  const [modalLoading, setModalLoading] = useState(false)
  const [editingApi, setEditingApi] = useState(null)

  // Batch move module modal.
  const [batchMoveVisible, setBatchMoveVisible] = useState(false)
  const [batchTargetTag, setBatchTargetTag] = useState('')
  const [batchMoveError, setBatchMoveError] = useState('')
  const [batchMoveLoading, setBatchMoveLoading] = useState(false)

  // Rename module dialog.
  const [renameTagTarget, setRenameTagTarget] = useState(null)
  const [renameTagNewValue, setRenameTagNewValue] = useState('')
  const [renameTagError, setRenameTagError] = useState('')
  const [renameTagLoading, setRenameTagLoading] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)

  const { handleError, handleBusinessError, handleSilentError, showSuccess, showWarning } =
    useErrorHandler()

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const hasActiveFilters = Object.keys(searchParams).length > 0
  const hasCatalogDrift = summary.untracked_count > 0 || summary.stale_count > 0
  const selectedIdSet = useMemo(() => new Set(selectedApiIds), [selectedApiIds])
  const allRowsSelected = apis.length > 0 && selectedApiIds.length === apis.length

  const filteredSidebarModules = useMemo(() => {
    const kw = moduleFilterKeyword.trim().toLowerCase()
    if (!kw) return availableTags
    return availableTags.filter((tag) => tag.label.toLowerCase().includes(kw))
  }, [availableTags, moduleFilterKeyword])

  const fetchApis = useCallback(
    async (page = 1, size = DEFAULT_PAGE_SIZE, search = {}) => {
      setLoading(true)
      try {
        const response = await api.apis.getList({
          page,
          page_size: size,
          ...search,
        })
        setApis(response.data || [])
        setTotal(response.total || 0)
        setCurrentPage(response.page || page)
        setPageSize(response.page_size || size)
        if (response.summary) {
          setSummary({ ...DEFAULT_SUMMARY, ...response.summary })
        }
      } catch (error) {
        handleError(error, '获取 API 列表失败')
      } finally {
        setLoading(false)
      }
    },
    [handleError],
  )

  const fetchAllTags = useCallback(async () => {
    try {
      const response = await api.apis.getTags()
      const normalizedTags = Array.isArray(response.data)
        ? response.data.map(normalizeTagOption).filter(Boolean)
        : []

      setAvailableTags(normalizedTags)
    } catch (error) {
      handleError(error, '获取 API 标签失败')
    }
  }, [handleError])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchApis(1, DEFAULT_PAGE_SIZE, {})
      void fetchAllTags()
    })
    return () => {
      active = false
    }
  }, [fetchAllTags, fetchApis])

  const applyFilterValues = useCallback(
    async (nextValues) => {
      setSearchValues(nextValues)
      const nextParams = buildQueryFromValues(nextValues)
      setSearchParams(nextParams)
      setSelectedApiIds([])
      await fetchApis(1, pageSize, nextParams)
    },
    [fetchApis, pageSize],
  )

  const handleSearch = async (event) => {
    event.preventDefault()
    const nextParams = buildQueryFromValues(searchValues)
    setSearchParams(nextParams)
    setSelectedApiIds([])
    await fetchApis(1, pageSize, nextParams)
  }

  const handleClearSearch = async () => {
    const emptyValues = createInitialSearchValues()
    setSearchValues(emptyValues)
    setSearchParams({})
    setSelectedApiIds([])
    await fetchApis(1, pageSize, {})
  }

  const handleSidebarSelectModule = (tagValue, event) => {
    if (!tagValue) {
      void applyFilterValues({ ...searchValues, tags: [] })
      return
    }
    if (event?.metaKey || event?.ctrlKey) {
      const exists = searchValues.tags.includes(tagValue)
      const nextTags = exists
        ? searchValues.tags.filter((item) => item !== tagValue)
        : [...searchValues.tags, tagValue]
      void applyFilterValues({ ...searchValues, tags: nextTags })
      return
    }
    const isSoleActive = searchValues.tags.length === 1 && searchValues.tags[0] === tagValue
    void applyFilterValues({ ...searchValues, tags: isSoleActive ? [] : [tagValue] })
  }

  const handleQuickMethodFilter = (method) => {
    const nextMethod = searchValues.method === method ? 'all' : method
    void applyFilterValues({ ...searchValues, method: nextMethod })
  }

  const handleQuickStatusFilter = (status) => {
    const nextStatus = searchValues.status === status ? 'all' : status
    void applyFilterValues({ ...searchValues, status: nextStatus })
  }

  const handlePageChange = async (page) => {
    setSelectedApiIds([])
    await fetchApis(page, pageSize, searchParams)
  }

  const handlePageSizeChange = async (value) => {
    const size = Number(value)
    setPageSize(size)
    setSelectedApiIds([])
    await fetchApis(1, size, searchParams)
  }

  const handleCopyText = async (text, label = '路径') => {
    if (!text) return
    try {
      await navigator.clipboard.writeText(text)
      showSuccess(`${label}已复制`)
    } catch (error) {
      handleSilentError(error, `${label}复制失败`)
      showWarning(`${label}复制失败`)
    }
  }

  const openModal = (apiItem) => {
    if (!apiItem) return

    setEditingApi(apiItem)
    setModalVisible(true)
    setModalErrors({})
    setModalValues({
      path: apiItem.path || '',
      method: apiItem.method || 'GET',
      summary: apiItem.summary || '',
      tags: apiItem.tags || '',
    })
  }

  const closeModal = (open) => {
    setModalVisible(open)
    if (!open) {
      setEditingApi(null)
      setModalErrors({})
      setModalValues({ path: '', method: 'GET', summary: '', tags: '' })
    }
  }

  const handleRestoreCodeDefaults = () => {
    if (!editingApi) return
    setModalValues((current) => ({
      ...current,
      summary: editingApi.code_summary || current.summary,
      tags: editingApi.code_tags || current.tags,
    }))
    setModalErrors({})
  }

  const handleSaveApi = async (event) => {
    event.preventDefault()

    if (!editingApi) return

    const nextErrors = validateApiForm(modalValues)
    if (Object.keys(nextErrors).length > 0) {
      setModalErrors(nextErrors)
      return
    }

    setModalLoading(true)
    try {
      await api.apis.update({
        id: editingApi.id,
        path: editingApi.path,
        method: editingApi.method,
        summary: modalValues.summary.trim(),
        tags: modalValues.tags.trim(),
      })
      showSuccess('API 信息更新成功')
      closeModal(false)
      await Promise.all([fetchApis(currentPage, pageSize, searchParams), fetchAllTags()])
    } catch (error) {
      handleBusinessError(error, 'API 更新失败')
    } finally {
      setModalLoading(false)
    }
  }

  const handleOpenBatchMove = () => {
    if (!selectedApiIds.length) return
    setBatchTargetTag(searchValues.tags.length === 1 ? searchValues.tags[0] : '')
    setBatchMoveError('')
    setBatchMoveVisible(true)
  }

  const handleSubmitBatchMove = async (event) => {
    event.preventDefault()
    const target = batchTargetTag.trim()
    if (!target) {
      setBatchMoveError('请选择已有模块或输入新模块名称')
      return
    }
    if (target.length > 100) {
      setBatchMoveError('模块名称不能超过 100 个字符')
      return
    }

    setBatchMoveLoading(true)
    try {
      const response = await api.apis.batchUpdateTags({
        api_ids: selectedApiIds,
        tags: target,
      })
      showSuccess(response?.msg || '已批量更新接口模块')
      setBatchMoveVisible(false)
      setSelectedApiIds([])
      await Promise.all([fetchApis(currentPage, pageSize, searchParams), fetchAllTags()])
    } catch (error) {
      handleBusinessError(error, '批量移动模块失败')
    } finally {
      setBatchMoveLoading(false)
    }
  }

  const handleOpenRenameTag = (tagOption, event) => {
    event?.stopPropagation()
    setRenameTagTarget(tagOption)
    setRenameTagNewValue(tagOption.value)
    setRenameTagError('')
  }

  const handleSubmitRenameTag = async (event) => {
    event.preventDefault()
    if (!renameTagTarget) return
    const nextTag = renameTagNewValue.trim()
    if (!nextTag) {
      setRenameTagError('请输入新的模块名称')
      return
    }
    if (nextTag.length > 100) {
      setRenameTagError('模块名称不能超过 100 个字符')
      return
    }
    if (nextTag === renameTagTarget.value) {
      setRenameTagTarget(null)
      return
    }

    setRenameTagLoading(true)
    try {
      const response = await api.apis.renameTag({
        old_tag: renameTagTarget.value,
        new_tag: nextTag,
      })
      showSuccess(response?.msg || '模块重命名成功')
      const nextSelectedTags = searchValues.tags.map((item) =>
        item === renameTagTarget.value ? nextTag : item,
      )
      setRenameTagTarget(null)
      setSearchValues((current) => ({ ...current, tags: nextSelectedTags }))
      const nextParams = buildQueryFromValues({ ...searchValues, tags: nextSelectedTags })
      setSearchParams(nextParams)
      await Promise.all([fetchApis(1, pageSize, nextParams), fetchAllTags()])
    } catch (error) {
      handleBusinessError(error, '模块重命名失败')
    } finally {
      setRenameTagLoading(false)
    }
  }

  const handleDeleteApi = async () => {
    if (!deleteTarget) return

    try {
      await api.apis.delete({ api_id: deleteTarget.id })
      showSuccess('API 删除成功')
      setSelectedApiIds((current) => current.filter((id) => id !== deleteTarget.id))
      setDeleteTarget(null)
      const nextPage = apis.length === 1 && currentPage > 1 ? currentPage - 1 : currentPage
      await Promise.all([fetchApis(nextPage, pageSize, searchParams), fetchAllTags()])
    } catch (error) {
      handleBusinessError(error, 'API 删除失败')
    }
  }

  const handleRefreshApis = async (overwriteCustom = false) => {
    setRefreshLoading(true)
    try {
      const response = await api.apis.refresh({ overwrite_custom: overwriteCustom })
      showSuccess(response?.msg || 'API 列表刷新成功')
      setSelectedApiIds([])
      await Promise.all([fetchApis(1, pageSize, searchParams), fetchAllTags()])
    } catch (error) {
      handleBusinessError(error, 'API 刷新失败')
    } finally {
      setRefreshLoading(false)
    }
  }

  const toggleSelectRow = (id, checked) => {
    setSelectedApiIds((current) =>
      checked
        ? current.includes(id)
          ? current
          : [...current, id]
        : current.filter((k) => k !== id),
    )
  }

  const toggleSelectAll = (checked) => {
    setSelectedApiIds(checked ? apis.map((item) => item.id) : [])
  }

  const canRestoreCodeDefault = Boolean(
    editingApi?.in_catalog &&
    ((editingApi.code_summary && modalValues.summary.trim() !== editingApi.code_summary) ||
      (editingApi.code_tags && modalValues.tags.trim() !== editingApi.code_tags)),
  )

  return (
    <TooltipProvider delayDuration={150}>
      <div className="flex flex-col gap-5">
        <section className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-end md:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-semibold tracking-tight">API 管理</h1>
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    className="inline-flex text-muted-foreground transition-colors hover:text-foreground"
                    aria-label="API 管理说明"
                  >
                    <InfoIcon className="size-4" />
                  </button>
                </TooltipTrigger>
                <TooltipContent side="right" className="max-w-xs leading-relaxed">
                  自动扫描受控后端路由，支持在百级业务模块规模下快速检索、自定义模块归属、批量迁移及角色授权联动。
                </TooltipContent>
              </Tooltip>
            </div>
            <p className="text-sm text-muted-foreground">
              管理受控 API 目录与业务模块分层，默认扫描自动保留人工自定义的模块与描述
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              className="hidden lg:inline-flex"
              onClick={() => setSidebarVisible((prev) => !prev)}
            >
              {sidebarVisible ? (
                <PanelLeftCloseIcon data-icon="inline-start" />
              ) : (
                <PanelLeftOpenIcon data-icon="inline-start" />
              )}
              {sidebarVisible ? '收起模块树' : '展开模块树'}
            </Button>

            <Button
              variant="outline"
              disabled={loading || refreshLoading}
              onClick={() => void fetchApis(currentPage, pageSize, searchParams)}
            >
              <RefreshCcwIcon
                data-icon="inline-start"
                className={loading ? 'animate-spin' : undefined}
              />
              刷新
            </Button>

            <div className="inline-flex items-center">
              <Button
                className="rounded-r-none"
                onClick={() => void handleRefreshApis(false)}
                disabled={refreshLoading}
              >
                <RefreshCcwIcon
                  data-icon="inline-start"
                  className={refreshLoading ? 'animate-spin' : undefined}
                />
                {refreshLoading ? '扫描同步中...' : '扫描系统 API'}
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    className="rounded-l-none border-l border-primary-foreground/20 px-2"
                    disabled={refreshLoading}
                    aria-label="更多扫描选项"
                  >
                    <ChevronDownIcon className="size-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-68">
                  <DropdownMenuLabel>路由扫描同步策略</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={() => void handleRefreshApis(false)}>
                    <div className="flex flex-col gap-0.5">
                      <span className="font-medium">智能同步（推荐 · 保留自定义）</span>
                      <span className="text-xs text-muted-foreground">
                        同步新增与移除路由、更新未改过的接口，保留人工修改的模块和描述
                      </span>
                    </div>
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => void handleRefreshApis(true)}>
                    <div className="flex flex-col gap-0.5">
                      <span className="font-medium text-amber-700 dark:text-amber-300">
                        强制重置（恢复代码默认定义）
                      </span>
                      <span className="text-xs text-muted-foreground">
                        将所有已自定义过的接口描述与模块标签重置为后端代码原始声明
                      </span>
                    </div>
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>
        </section>

        {hasCatalogDrift ? (
          <Alert className="border-amber-500/30 bg-amber-500/8 text-amber-900 dark:text-amber-200">
            <AlertTriangleIcon className="text-amber-600 dark:text-amber-400" />
            <AlertTitle>检测到接口目录与当前代码路由存在差异</AlertTitle>
            <AlertDescription className="flex flex-col gap-2 text-amber-800/90 sm:flex-row sm:items-center sm:justify-between dark:text-amber-200/85">
              <span>
                {summary.untracked_count > 0
                  ? `代码中有 ${summary.untracked_count} 个新增受控路由尚未入库`
                  : ''}
                {summary.untracked_count > 0 && summary.stale_count > 0 ? '，且 ' : ''}
                {summary.stale_count > 0
                  ? `数据库中有 ${summary.stale_count} 个历史接口已从代码移除`
                  : ''}
                。执行智能同步将自动对齐并保留自定义模块分类。
              </span>
              <Button
                size="sm"
                variant="outline"
                className="w-fit shrink-0 border-amber-500/40 bg-background/80 text-foreground"
                disabled={refreshLoading}
                onClick={() => void handleRefreshApis(false)}
              >
                立即智能同步
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Card size="sm">
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">已纳管接口 / 代码路由</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">{summary.total_apis}</span>
                  <span className="text-xs text-muted-foreground">
                    / {summary.catalog_total} 个
                  </span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <WaypointsIcon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">业务模块总数</span>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-semibold tabular-nums">{summary.tag_count}</span>
                  <span className="text-xs text-muted-foreground">个模块目录</span>
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-sky-500/10 text-sky-600 dark:text-sky-400">
                <FolderKanbanIcon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">目录同步健康度（点击筛选）</span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleQuickStatusFilter('synced')}
                    className={cn(
                      'rounded-full border px-2 py-0.5 text-xs font-medium transition-opacity hover:opacity-85',
                      'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
                      searchValues.status === 'synced' && 'ring-2 ring-emerald-500/40',
                    )}
                  >
                    已同步 {summary.synced_count}
                  </button>
                  {summary.customized_count > 0 ? (
                    <button
                      type="button"
                      onClick={() => handleQuickStatusFilter('customized')}
                      className={cn(
                        'rounded-full border px-2 py-0.5 text-xs font-medium transition-opacity hover:opacity-85',
                        'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:text-sky-300',
                        searchValues.status === 'customized' && 'ring-2 ring-sky-500/40',
                      )}
                    >
                      已自定义 {summary.customized_count}
                    </button>
                  ) : null}
                  {summary.stale_count > 0 ? (
                    <button
                      type="button"
                      onClick={() => handleQuickStatusFilter('stale')}
                      className={cn(
                        'rounded-full border px-2 py-0.5 text-xs font-medium transition-opacity hover:opacity-85',
                        'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300',
                        searchValues.status === 'stale' && 'ring-2 ring-amber-500/40',
                      )}
                    >
                      已移除 {summary.stale_count}
                    </button>
                  ) : null}
                </div>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <CheckCircle2Icon className="size-4" />
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardContent className="flex items-center justify-between gap-3 py-3.5">
              <div className="flex min-w-0 flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">请求方法分布（点击筛选）</span>
                <div className="flex flex-wrap items-center gap-1">
                  {HTTP_METHODS.filter((m) => (summary.method_counts?.[m] || 0) > 0).map(
                    (method) => (
                      <button
                        key={method}
                        type="button"
                        onClick={() => handleQuickMethodFilter(method)}
                        className={cn(
                          'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[11px] font-medium transition-all',
                          getMethodBadgeClass(method),
                          searchValues.method === method && 'ring-2 ring-ring/50',
                        )}
                      >
                        <span>{method}</span>
                        <span className="opacity-75">{summary.method_counts[method]}</span>
                      </button>
                    ),
                  )}
                  {Object.keys(summary.method_counts || {}).length === 0 ? (
                    <span className="text-xs text-muted-foreground">暂无统计</span>
                  ) : null}
                </div>
              </div>
              <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-violet-500/10 text-violet-600 dark:text-violet-400">
                <LayersIcon className="size-4" />
              </div>
            </CardContent>
          </Card>
        </div>

        <div
          className={cn(
            'grid items-start gap-4',
            sidebarVisible && 'lg:grid-cols-[15.5rem_minmax(0,1fr)]',
          )}
        >
          {sidebarVisible ? (
            <Card className="hidden lg:flex lg:flex-col">
              <CardContent className="flex flex-col gap-3 p-3">
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                    模块目录 ({availableTags.length})
                  </span>
                  {searchValues.tags.length > 0 ? (
                    <button
                      type="button"
                      onClick={() => handleSidebarSelectModule(null)}
                      className="text-xs text-primary hover:underline"
                    >
                      重置
                    </button>
                  ) : null}
                </div>

                <div className="relative">
                  <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={moduleFilterKeyword}
                    onChange={(event) => setModuleFilterKeyword(event.target.value)}
                    placeholder="检索模块名称..."
                    className="h-8 pr-7 pl-8 text-xs"
                  />
                  {moduleFilterKeyword ? (
                    <button
                      type="button"
                      onClick={() => setModuleFilterKeyword('')}
                      className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      aria-label="清空模块过滤"
                    >
                      <XIcon className="size-3.5" />
                    </button>
                  ) : null}
                </div>

                <div className="max-h-[62vh] overflow-y-auto pr-0.5">
                  <div className="flex flex-col gap-0.5">
                    <button
                      type="button"
                      onClick={() => handleSidebarSelectModule(null)}
                      className={cn(
                        'flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-colors',
                        searchValues.tags.length === 0
                          ? 'bg-primary/10 font-semibold text-primary'
                          : 'text-foreground hover:bg-muted',
                      )}
                    >
                      <span>全部接口</span>
                      <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                        {summary.total_apis}
                      </span>
                    </button>

                    {filteredSidebarModules.map((tag) => {
                      const active = searchValues.tags.includes(tag.value)
                      return (
                        <div
                          key={tag.key}
                          className={cn(
                            'group flex items-center justify-between rounded-lg px-2.5 py-1.5 text-xs transition-colors',
                            active
                              ? 'bg-primary/10 font-medium text-primary'
                              : 'text-foreground hover:bg-muted',
                          )}
                        >
                          <button
                            type="button"
                            onClick={(event) => handleSidebarSelectModule(tag.value, event)}
                            title={`${tag.label}（按住 Ctrl/Cmd 可多选）`}
                            className="flex min-w-0 flex-1 items-center gap-2 truncate py-0.5 text-left"
                          >
                            <span className="truncate">{tag.label}</span>
                          </button>

                          <div className="flex shrink-0 items-center gap-1">
                            <Tooltip>
                              <TooltipTrigger asChild>
                                <button
                                  type="button"
                                  onClick={(event) => handleOpenRenameTag(tag, event)}
                                  className="hidden rounded p-0.5 text-muted-foreground hover:bg-background hover:text-foreground group-hover:inline-flex"
                                  aria-label={`重命名模块 ${tag.label}`}
                                >
                                  <PencilIcon className="size-3" />
                                </button>
                              </TooltipTrigger>
                              <TooltipContent>重命名该模块</TooltipContent>
                            </Tooltip>
                            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                              {tag.count}
                            </span>
                          </div>
                        </div>
                      )
                    })}

                    {filteredSidebarModules.length === 0 ? (
                      <div className="py-6 text-center text-xs text-muted-foreground">
                        未找到匹配模块
                      </div>
                    ) : null}
                  </div>
                </div>
              </CardContent>
            </Card>
          ) : null}

          <div className="flex min-w-0 flex-col gap-4">
            <Card>
              <CardContent>
                <form onSubmit={handleSearch} className="@container">
                  <FieldGroup className="grid gap-3 @md:grid-cols-2 @md:items-end @2xl:grid-cols-3 @[68rem]:grid-cols-[minmax(12rem,1.25fr)_minmax(11rem,1.1fr)_8.5rem_9.5rem_11.5rem_auto]">
                    <Field className="min-w-0">
                      <FieldLabel htmlFor="api-search-path">API 路径</FieldLabel>
                      <Input
                        id="api-search-path"
                        placeholder="例如 /api/v1/user"
                        value={searchValues.path}
                        onChange={(event) =>
                          setSearchValues((current) => ({ ...current, path: event.target.value }))
                        }
                      />
                    </Field>

                    <Field className="min-w-0">
                      <FieldLabel htmlFor="api-search-summary">API 描述</FieldLabel>
                      <Input
                        id="api-search-summary"
                        placeholder="例如 查看用户列表"
                        value={searchValues.summary}
                        onChange={(event) =>
                          setSearchValues((current) => ({
                            ...current,
                            summary: event.target.value,
                          }))
                        }
                      />
                    </Field>

                    <Field>
                      <FieldLabel htmlFor="api-search-method">请求方法</FieldLabel>
                      <Select
                        value={searchValues.method}
                        onValueChange={(value) =>
                          setSearchValues((current) => ({ ...current, method: value }))
                        }
                      >
                        <SelectTrigger id="api-search-method" className="w-full">
                          <SelectValue placeholder="全部方法" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectGroup>
                            <SelectItem value="all">全部方法</SelectItem>
                            {HTTP_METHODS.map((method) => (
                              <SelectItem key={method} value={method}>
                                {method}
                              </SelectItem>
                            ))}
                          </SelectGroup>
                        </SelectContent>
                      </Select>
                    </Field>

                    <Field>
                      <FieldLabel htmlFor="api-search-status">同步状态</FieldLabel>
                      <Select
                        value={searchValues.status}
                        onValueChange={(value) =>
                          setSearchValues((current) => ({ ...current, status: value }))
                        }
                      >
                        <SelectTrigger id="api-search-status" className="w-full">
                          <SelectValue placeholder="全部状态" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectGroup>
                            {SYNC_STATUS_OPTIONS.map((option) => (
                              <SelectItem key={option.value} value={option.value}>
                                {option.label}
                              </SelectItem>
                            ))}
                          </SelectGroup>
                        </SelectContent>
                      </Select>
                    </Field>

                    <Field>
                      <FieldLabel htmlFor="api-search-modules">模块筛选</FieldLabel>
                      <ModuleMultiSelect
                        id="api-search-modules"
                        options={availableTags}
                        values={searchValues.tags}
                        onChange={(nextTags) =>
                          setSearchValues((current) => ({ ...current, tags: nextTags }))
                        }
                        placeholder="全部模块"
                      />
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
                          !searchValues.path &&
                          !searchValues.summary &&
                          searchValues.method === 'all' &&
                          searchValues.status === 'all' &&
                          searchValues.tags.length === 0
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
              <CardContent className="flex flex-col gap-4">
                {selectedApiIds.length > 0 ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/25 bg-primary/5 px-3.5 py-2">
                    <span className="text-sm font-medium">
                      本页已选择{' '}
                      <span className="tabular-nums text-primary">{selectedApiIds.length}</span>{' '}
                      个接口
                    </span>
                    <div className="flex items-center gap-2">
                      <Button variant="ghost" size="sm" onClick={() => setSelectedApiIds([])}>
                        取消选择
                      </Button>
                      <Button size="sm" onClick={handleOpenBatchMove}>
                        <FolderInputIcon data-icon="inline-start" />
                        批量归属模块
                      </Button>
                    </div>
                  </div>
                ) : null}

                {loading && apis.length === 0 ? (
                  <ApiTableSkeleton />
                ) : apis.length > 0 ? (
                  <>
                    <div className="overflow-auto rounded-lg border">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead className="w-10">
                              <Checkbox
                                checked={allRowsSelected}
                                onCheckedChange={(checked) => toggleSelectAll(Boolean(checked))}
                              />
                            </TableHead>
                            <TableHead className="w-16">ID</TableHead>
                            <TableHead>请求方式</TableHead>
                            <TableHead>API 路径</TableHead>
                            <TableHead>API 描述</TableHead>
                            <TableHead>所属模块</TableHead>
                            <TableHead>角色授权</TableHead>
                            <TableHead>同步状态</TableHead>
                            <TableHead>更新时间</TableHead>
                            <TableHead className="text-right">操作</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {apis.map((apiItem) => {
                            const statusMeta = getApiSyncStatusMeta(apiItem)
                            const isSelected = selectedIdSet.has(apiItem.id)
                            return (
                              <TableRow
                                key={apiItem.id}
                                data-state={isSelected ? 'selected' : undefined}
                              >
                                <TableCell>
                                  <Checkbox
                                    checked={isSelected}
                                    onCheckedChange={(checked) =>
                                      toggleSelectRow(apiItem.id, Boolean(checked))
                                    }
                                  />
                                </TableCell>

                                <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                                  #{apiItem.id}
                                </TableCell>

                                <TableCell>
                                  <Badge
                                    variant="outline"
                                    className={cn('font-mono', getMethodBadgeClass(apiItem.method))}
                                  >
                                    {apiItem.method}
                                  </Badge>
                                </TableCell>

                                <TableCell className="whitespace-normal">
                                  <div className="group flex items-center gap-1.5">
                                    <code className="rounded bg-muted px-2 py-1 font-mono text-xs">
                                      {apiItem.path || '-'}
                                    </code>
                                    <Tooltip>
                                      <TooltipTrigger asChild>
                                        <Button
                                          type="button"
                                          variant="ghost"
                                          size="icon-sm"
                                          className="size-6 opacity-60 transition-opacity hover:opacity-100"
                                          onClick={() =>
                                            void handleCopyText(apiItem.path, 'API 路径')
                                          }
                                        >
                                          <CopyIcon className="size-3.5" />
                                          <span className="sr-only">复制路径</span>
                                        </Button>
                                      </TooltipTrigger>
                                      <TooltipContent>
                                        复制路径（权限码：{apiItem.permission_code || '-'}）
                                      </TooltipContent>
                                    </Tooltip>
                                  </div>
                                </TableCell>

                                <TableCell className="whitespace-normal">
                                  <div className="flex flex-col gap-0.5">
                                    <span className="font-medium text-foreground">
                                      {apiItem.summary || '-'}
                                    </span>
                                    {apiItem.is_customized &&
                                    apiItem.code_summary &&
                                    apiItem.code_summary !== apiItem.summary ? (
                                      <span className="text-xs text-muted-foreground">
                                        代码默认：{apiItem.code_summary}
                                      </span>
                                    ) : null}
                                  </div>
                                </TableCell>

                                <TableCell>
                                  <button
                                    type="button"
                                    onClick={(event) =>
                                      handleSidebarSelectModule(apiItem.tags, event)
                                    }
                                    className="inline-flex"
                                  >
                                    <Badge
                                      variant="outline"
                                      className="cursor-pointer transition-colors hover:bg-muted"
                                    >
                                      {apiItem.tags || '未分类'}
                                    </Badge>
                                  </button>
                                </TableCell>

                                <TableCell>
                                  {apiItem.role_count > 0 ? (
                                    <Badge variant="secondary" className="gap-1">
                                      <ShieldCheckIcon className="size-3" />
                                      {apiItem.role_count} 个角色
                                    </Badge>
                                  ) : (
                                    <span className="text-xs text-muted-foreground">
                                      未授权角色
                                    </span>
                                  )}
                                </TableCell>

                                <TableCell>
                                  <Badge variant="outline" className={statusMeta.className}>
                                    {statusMeta.label}
                                  </Badge>
                                </TableCell>

                                <TableCell className="text-xs text-muted-foreground">
                                  {formatDateTime(apiItem.updated_at || apiItem.created_at)}
                                </TableCell>

                                <TableCell>
                                  <div className="flex justify-end gap-1.5">
                                    <Tooltip>
                                      <TooltipTrigger asChild>
                                        <Button
                                          variant="outline"
                                          size="icon-sm"
                                          onClick={() => openModal(apiItem)}
                                        >
                                          <Edit3Icon />
                                          <span className="sr-only">编辑</span>
                                        </Button>
                                      </TooltipTrigger>
                                      <TooltipContent>编辑描述与所属模块</TooltipContent>
                                    </Tooltip>

                                    <Tooltip>
                                      <TooltipTrigger asChild>
                                        <Button
                                          variant="destructive"
                                          size="icon-sm"
                                          onClick={() => setDeleteTarget(apiItem)}
                                        >
                                          <Trash2Icon />
                                          <span className="sr-only">删除</span>
                                        </Button>
                                      </TooltipTrigger>
                                      <TooltipContent>删除接口记录</TooltipContent>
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
                        第 {currentPage} / {totalPages} 页，共 {total} 条匹配记录
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm text-muted-foreground">每页</span>
                        <Select
                          value={String(pageSize)}
                          onValueChange={(value) => void handlePageSizeChange(value)}
                        >
                          <SelectTrigger className="w-28">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectGroup>
                              {PAGE_SIZE_OPTIONS.map((value) => (
                                <SelectItem key={value} value={value}>
                                  {value} 条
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
                        <WaypointsIcon />
                      </EmptyMedia>
                      <EmptyTitle>
                        {hasActiveFilters ? '没有匹配的 API 接口' : '暂无 API 数据'}
                      </EmptyTitle>
                      <EmptyDescription>
                        {hasActiveFilters
                          ? '当前筛选条件下未找到接口，可重置筛选条件或切换左侧模块目录。'
                          : '点击右上角「扫描系统 API」从后端路由自动生成接口目录。'}
                      </EmptyDescription>
                    </EmptyHeader>
                    {hasActiveFilters ? (
                      <Button variant="outline" size="sm" onClick={() => void handleClearSearch()}>
                        重置筛选条件
                      </Button>
                    ) : null}
                  </Empty>
                )}
              </CardContent>
            </Card>
          </div>
        </div>

        {/* Single API Edit Dialog — Uses searchable scrollable ModuleCombobox */}
        <Dialog open={modalVisible} onOpenChange={closeModal}>
          <DialogContent>
            <DialogHeader>
              <div className="flex items-center gap-2">
                <DialogTitle>编辑 API 信息</DialogTitle>
                {editingApi ? (
                  <Badge variant="outline" className="font-mono text-xs">
                    #{editingApi.id}
                  </Badge>
                ) : null}
              </div>
              <DialogDescription>
                请求路径与方法由后端路由自动维护，支持自定义业务描述和所属模块（日常扫描会自动保留自定义设置）。
              </DialogDescription>
            </DialogHeader>

            <form className="flex flex-col gap-4" onSubmit={handleSaveApi}>
              <div className="flex flex-col gap-2 rounded-xl border bg-muted/30 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge
                    variant="outline"
                    className={cn('font-mono', getMethodBadgeClass(modalValues.method))}
                  >
                    {modalValues.method}
                  </Badge>
                  <code className="break-all font-mono text-xs text-foreground">
                    {modalValues.path}
                  </code>
                </div>
                {editingApi?.permission_code ? (
                  <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                    <span>权限标识：{editingApi.permission_code}</span>
                    <button
                      type="button"
                      className="text-primary hover:underline"
                      onClick={() => void handleCopyText(editingApi.permission_code, '权限标识')}
                    >
                      复制权限码
                    </button>
                  </div>
                ) : null}
              </div>

              <FieldGroup>
                <Field data-invalid={Boolean(modalErrors.summary)}>
                  <FieldLabel htmlFor="api-summary" required>
                    API 描述
                  </FieldLabel>
                  <Input
                    id="api-summary"
                    required
                    value={modalValues.summary}
                    onChange={(event) => {
                      setModalValues((current) => ({ ...current, summary: event.target.value }))
                      setModalErrors((current) => ({ ...current, summary: undefined }))
                    }}
                    aria-invalid={Boolean(modalErrors.summary)}
                  />
                  <FieldError>{modalErrors.summary}</FieldError>
                </Field>

                <Field data-invalid={Boolean(modalErrors.tags)}>
                  <FieldLabel htmlFor="api-tags-combobox" required>
                    所属模块标签
                  </FieldLabel>
                  <ModuleCombobox
                    id="api-tags-combobox"
                    insideDialog
                    allowCreate
                    options={availableTags}
                    value={modalValues.tags}
                    ariaInvalid={Boolean(modalErrors.tags)}
                    onChange={(nextTag) => {
                      setModalValues((current) => ({ ...current, tags: nextTag }))
                      setModalErrors((current) => ({ ...current, tags: undefined }))
                    }}
                  />
                  {editingApi?.code_tags && editingApi.code_tags !== modalValues.tags ? (
                    <span className="text-xs text-muted-foreground">
                      代码原始模块：{editingApi.code_tags}
                    </span>
                  ) : null}
                  <FieldError>{modalErrors.tags}</FieldError>
                </Field>
              </FieldGroup>

              <DialogFooter className="flex-col gap-2 sm:flex-row sm:justify-between">
                <div>
                  {canRestoreCodeDefault ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={handleRestoreCodeDefaults}
                    >
                      <RotateCcwIcon data-icon="inline-start" />
                      恢复代码默认
                    </Button>
                  ) : null}
                </div>
                <div className="flex justify-end gap-2">
                  <Button type="button" variant="outline" onClick={() => closeModal(false)}>
                    取消
                  </Button>
                  <Button type="submit" disabled={modalLoading}>
                    {modalLoading ? '保存中...' : '保存修改'}
                  </Button>
                </div>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>

        {/* Batch Reassign Module Dialog */}
        <Dialog open={batchMoveVisible} onOpenChange={setBatchMoveVisible}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>批量调整所属模块</DialogTitle>
              <DialogDescription>
                将已勾选的 {selectedApiIds.length} 个 API
                接口统一归属到目标模块（支持检索现有模块或直接新建模块）。
              </DialogDescription>
            </DialogHeader>
            <form className="flex flex-col gap-4" onSubmit={handleSubmitBatchMove}>
              <Field data-invalid={Boolean(batchMoveError)}>
                <FieldLabel htmlFor="batch-target-module" required>
                  目标模块
                </FieldLabel>
                <ModuleCombobox
                  id="batch-target-module"
                  insideDialog
                  allowCreate
                  options={availableTags}
                  value={batchTargetTag}
                  ariaInvalid={Boolean(batchMoveError)}
                  onChange={(val) => {
                    setBatchTargetTag(val)
                    setBatchMoveError('')
                  }}
                />
                <FieldError>{batchMoveError}</FieldError>
              </Field>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setBatchMoveVisible(false)}>
                  取消
                </Button>
                <Button type="submit" disabled={batchMoveLoading}>
                  {batchMoveLoading ? '迁移中...' : '确认归属'}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>

        {/* Rename Module Dialog */}
        <Dialog
          open={Boolean(renameTagTarget)}
          onOpenChange={(open) => {
            if (!open) setRenameTagTarget(null)
          }}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>重命名业务模块</DialogTitle>
              <DialogDescription>
                {renameTagTarget
                  ? `将模块「${renameTagTarget.label}」下的全部 ${renameTagTarget.count} 个接口统一重命名（也可输入已有模块名进行合并）。`
                  : ''}
              </DialogDescription>
            </DialogHeader>
            <form className="flex flex-col gap-4" onSubmit={handleSubmitRenameTag}>
              <Field data-invalid={Boolean(renameTagError)}>
                <FieldLabel htmlFor="rename-module-input" required>
                  新模块名称
                </FieldLabel>
                <Input
                  id="rename-module-input"
                  value={renameTagNewValue}
                  onChange={(event) => {
                    setRenameTagNewValue(event.target.value)
                    setRenameTagError('')
                  }}
                  placeholder="请输入新模块名称"
                  aria-invalid={Boolean(renameTagError)}
                />
                <FieldError>{renameTagError}</FieldError>
              </Field>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setRenameTagTarget(null)}>
                  取消
                </Button>
                <Button type="submit" disabled={renameTagLoading}>
                  {renameTagLoading ? '保存中...' : '确认重命名'}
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
          title="确认删除 API？"
          description={
            deleteTarget
              ? `即将删除接口 ${deleteTarget.method} ${deleteTarget.path}。${
                  deleteTarget.role_count > 0
                    ? `该接口当前已关联 ${deleteTarget.role_count} 个角色，删除后会自动清理对应角色中的残留授权引用。`
                    : '如该路由仍存在于后端代码中，下次扫描系统 API 时会重新同步入库。'
                }`
              : ''
          }
          confirmText="确认删除"
          destructive
          onConfirm={() => void handleDeleteApi()}
        />
      </div>
    </TooltipProvider>
  )
}

export default ApiManagement
