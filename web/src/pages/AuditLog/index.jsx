import {
  ActivityIcon,
  AlertTriangleIcon,
  CheckCircle2Icon,
  ClockIcon,
  CopyIcon,
  DownloadIcon,
  EyeIcon,
  FileSearchIcon,
  RefreshCcwIcon,
  SearchIcon,
  SlidersHorizontalIcon,
  Trash2Icon,
  XIcon,
} from 'lucide-react'
import { memo, useCallback, useEffect, useMemo, useState } from 'react'

import api from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog'
import DateTimePicker from '@/components/DateTimePicker'
import { ModuleMultiSelect } from '@/components/ModuleSelect'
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
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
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
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { cn } from '@/lib/utils'
import {
  getHttpStatusBadgeClass,
  getLatencyClass,
  getLogLevelMeta,
  getMethodBadgeClass,
  HTTP_METHODS,
} from '@/utils/httpMeta'
import { getAccessToken, getStoredUserInfo } from '@/utils/session'

import AuditLogDetailDialog from './components/AuditLogDetailDialog'

const DEFAULT_PAGE_SIZE = 50
const PAGE_SIZE_OPTIONS = ['20', '50', '100', '200']
const LOG_LEVEL_OPTIONS = [
  { value: 'info', label: 'INFO（正常）' },
  { value: 'warning', label: 'WARN（警告）' },
  { value: 'error', label: 'ERROR（错误）' },
]
const STATUS_OPTIONS = ['200', '201', '400', '401', '403', '404', '422', '429', '500']
const STATUS_GROUP_OPTIONS = [
  { value: 'all', label: '全部状态' },
  { value: '2xx', label: '2xx 成功' },
  { value: 'abnormal', label: '全部异常 (4xx/5xx)' },
  { value: '4xx', label: '4xx 客户端异常' },
  { value: '5xx', label: '5xx 服务端错误' },
]
const OPERATION_TYPE_OPTIONS = [
  '查询',
  '创建',
  '更新',
  '删除',
  '登录',
  '注销',
  '注册',
  '认证',
  '上传',
  '同步',
  '导出',
]
const CLEAR_DAY_PRESETS = [
  { label: '7 天前', value: '7' },
  { label: '30 天前', value: '30' },
  { label: '90 天前', value: '90' },
  { label: '180 天前', value: '180' },
  { label: '清空全部', value: '' },
]

const DEFAULT_SUMMARY = {
  total: 0,
  success_count: 0,
  client_error_count: 0,
  server_error_count: 0,
  abnormal_count: 0,
  slow_count: 0,
  avg_response_time: 0,
}

const createInitialSearchValues = () => ({
  path: '',
  username: '',
  user_uuid: '',
  modules: [],
  request_id: '',
  summary: '',
  method: 'all',
  status_group: 'all',
  status: 'all',
  ip_address: '',
  operation_type: 'all',
  log_level: 'all',
  min_response_time: '',
  start_time: '',
  end_time: '',
})

const formatDateTime = (value) => (value ? new Date(value).toLocaleString('zh-CN') : '-')

const formatLocalPickerString = (date) => {
  const pad = (num) => String(num).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const normalizeDateTimeLocal = (value) => {
  if (!value) return ''
  return value.length === 16 ? `${value}:00` : value
}

const buildSearchParams = (values = {}) => {
  const nextParams = {}

  if (values.path?.trim()) nextParams.path = values.path.trim()
  if (values.username?.trim()) nextParams.username = values.username.trim()
  if (values.user_uuid?.trim()) nextParams.user_uuid = values.user_uuid.trim()
  if (Array.isArray(values.modules) && values.modules.length > 0) {
    nextParams.modules = values.modules.join(',')
  }
  if (values.request_id?.trim()) nextParams.request_id = values.request_id.trim()
  if (values.summary?.trim()) nextParams.summary = values.summary.trim()
  if (values.method && values.method !== 'all') nextParams.method = values.method
  if (values.status && values.status !== 'all') {
    nextParams.status = Number(values.status)
  } else if (values.status_group && values.status_group !== 'all') {
    nextParams.status_group = values.status_group
  }
  if (values.ip_address?.trim()) nextParams.ip_address = values.ip_address.trim()
  if (values.operation_type && values.operation_type !== 'all') {
    nextParams.operation_type = values.operation_type.trim()
  }
  if (values.log_level && values.log_level !== 'all') nextParams.log_level = values.log_level
  if (values.min_response_time !== '' && Number(values.min_response_time) > 0) {
    nextParams.min_response_time = Number(values.min_response_time)
  }
  if (values.start_time) nextParams.start_time = normalizeDateTimeLocal(values.start_time)
  if (values.end_time) nextParams.end_time = normalizeDateTimeLocal(values.end_time)

  return nextParams
}

const countAdvancedFilters = (values) => {
  let count = 0
  if (values.request_id?.trim()) count += 1
  if (values.summary?.trim()) count += 1
  if (values.operation_type && values.operation_type !== 'all') count += 1
  if (values.log_level && values.log_level !== 'all') count += 1
  if (values.status && values.status !== 'all') count += 1
  if (values.ip_address?.trim()) count += 1
  if (values.min_response_time !== '' && Number(values.min_response_time) > 0) count += 1
  if (values.start_time) count += 1
  if (values.end_time) count += 1
  return count
}

const parseExportFileName = (message = '') => {
  const match = String(message).match(/([A-Za-z0-9._-]+\.csv)/)
  return match?.[1] || ''
}

const wait = (timeout = 800) =>
  new Promise((resolve) => {
    window.setTimeout(resolve, timeout)
  })

const downloadBlobFile = (blob, filename) => {
  const downloadUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')

  link.href = downloadUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(downloadUrl)
}

const AuditTableSkeleton = () => (
  <div className="flex flex-col gap-3">
    {Array.from({ length: 8 }).map((_, index) => (
      <div
        key={`audit-skeleton-${index}`}
        className="grid grid-cols-[0.5fr_1fr_0.8fr_1.1fr_1.5fr_0.7fr_0.8fr_0.5fr] items-center gap-3 rounded-lg border border-border/60 p-3"
      >
        <Skeleton className="h-4 w-10" />
        <Skeleton className="h-4 w-28" />
        <Skeleton className="h-4 w-20" />
        <Skeleton className="h-5 w-24" />
        <Skeleton className="h-5 w-4/5" />
        <Skeleton className="h-5 w-14 rounded-full" />
        <Skeleton className="h-4 w-20" />
        <Skeleton className="ml-auto h-7 w-14" />
      </div>
    ))}
  </div>
)

const AuditLogTableRow = memo(function AuditLogTableRow({
  isSelected,
  isSuperuser,
  log,
  onCopyPath,
  onDelete,
  onOpenDetail,
  onQuickFilterModule,
  onQuickFilterUser,
  onQuickFilterUserUuid,
  onToggleSelectedRow,
}) {
  const levelMeta = getLogLevelMeta(log.log_level)
  const moduleName = log.module || '基础模块'

  return (
    <TableRow
      data-state={isSelected ? 'selected' : undefined}
      className="cursor-pointer"
      onDoubleClick={() => void onOpenDetail(log)}
    >
      {isSuperuser ? (
        <TableCell onClick={(event) => event.stopPropagation()}>
          <Checkbox
            checked={isSelected}
            onCheckedChange={(checked) => onToggleSelectedRow(log.id, Boolean(checked))}
          />
        </TableCell>
      ) : null}

      <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
        <div className="flex flex-col gap-0.5">
          <span>#{log.id || '-'}</span>
          {log.request_id ? (
            <span className="text-[10px] opacity-75" title={`Request ID: ${log.request_id}`}>
              {log.request_id.slice(0, 8)}
            </span>
          ) : null}
        </div>
      </TableCell>

      <TableCell className="whitespace-nowrap text-xs">
        <div className="font-medium text-foreground">{formatDateTime(log.created_at)}</div>
      </TableCell>

      <TableCell className="whitespace-normal">
        <div className="flex flex-col gap-0.5">
          <button
            type="button"
            onClick={() => onQuickFilterUser(log.username)}
            className="w-fit text-left font-medium text-foreground hover:text-primary hover:underline"
            disabled={!log.username}
          >
            {log.username || 'system'}
          </button>
          {log.user_uuid ? (
            <button
              type="button"
              onClick={() => onQuickFilterUserUuid(log.user_uuid)}
              title="点击按此 UID 筛选"
              className="w-fit text-left font-mono text-xs text-muted-foreground hover:text-primary hover:underline"
            >
              UID: {log.user_uuid}
            </button>
          ) : (
            <div
              className="font-mono text-xs text-muted-foreground"
              title={log.user_id ? '未匹配到公开 UID（可能为用户已删除）' : undefined}
            >
              {log.user_id ? `ID: #${log.user_id}` : 'UID: -'}
            </div>
          )}
        </div>
      </TableCell>

      <TableCell className="whitespace-normal">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => onQuickFilterModule(moduleName)}
              className="inline-flex"
            >
              <Badge variant="outline" className="cursor-pointer hover:bg-muted">
                {moduleName}
              </Badge>
            </button>
            <span className="text-xs text-muted-foreground">{log.operation_type || '其他'}</span>
          </div>
          <div className="text-sm font-medium">{log.summary || '-'}</div>
          {log.error_msg ? (
            <div
              className="line-clamp-1 text-xs text-rose-600 dark:text-rose-400"
              title={log.error_msg}
            >
              {log.error_msg}
            </div>
          ) : null}
        </div>
      </TableCell>

      <TableCell className="whitespace-normal">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-1.5">
            <Badge variant="outline" className={cn('font-mono', getMethodBadgeClass(log.method))}>
              {log.method || '-'}
            </Badge>
            <Badge variant="outline" className={cn('font-mono text-[11px]', levelMeta.className)}>
              {levelMeta.label}
            </Badge>
          </div>
          <div className="group flex items-center gap-1">
            <code className="break-all rounded bg-muted px-2 py-0.5 font-mono text-xs">
              {log.path || '-'}
            </code>
            {log.path ? (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className="size-6 shrink-0 opacity-0 transition-opacity group-hover:opacity-100"
                onClick={() => onCopyPath(log.path)}
              >
                <CopyIcon className="size-3" />
                <span className="sr-only">复制路径</span>
              </Button>
            ) : null}
          </div>
        </div>
      </TableCell>

      <TableCell className="whitespace-nowrap">
        <div className="flex flex-col gap-1">
          <Badge variant="outline" className={cn('font-mono', getHttpStatusBadgeClass(log.status))}>
            {log.status ?? '-'}
          </Badge>
          {log.response_code && Number(log.response_code) !== Number(log.status) ? (
            <span className="font-mono text-[11px] text-muted-foreground">
              biz:{log.response_code}
            </span>
          ) : null}
        </div>
      </TableCell>

      <TableCell className="whitespace-normal">
        <div className="flex flex-col gap-0.5">
          <div className={cn('font-mono text-xs tabular-nums', getLatencyClass(log.response_time))}>
            {log.response_time ?? 0} ms
          </div>
          <div className="font-mono text-xs text-muted-foreground">{log.ip_address || '-'}</div>
        </div>
      </TableCell>

      <TableCell>
        <div className="flex justify-end gap-1.5">
          <Button variant="outline" size="icon-sm" onClick={() => void onOpenDetail(log)}>
            <EyeIcon />
            <span className="sr-only">查看详情</span>
          </Button>
          {isSuperuser ? (
            <Button variant="destructive" size="icon-sm" onClick={() => onDelete(log)}>
              <Trash2Icon />
              <span className="sr-only">删除日志</span>
            </Button>
          ) : null}
        </div>
      </TableCell>
    </TableRow>
  )
})

const AuditLog = () => {
  const currentUser = getStoredUserInfo()
  const isSuperuser = Boolean(currentUser?.is_superuser)

  const [loading, setLoading] = useState(true)
  const [exportLoading, setExportLoading] = useState(false)
  const [downloadLoading, setDownloadLoading] = useState(false)
  const [clearLoading, setClearLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState(false)

  const [auditLogs, setAuditLogs] = useState([])
  const [availableModules, setAvailableModules] = useState([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState(DEFAULT_SUMMARY)
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [hasMore, setHasMore] = useState(false)
  const [nextCursor, setNextCursor] = useState(null)
  const [cursorHistory, setCursorHistory] = useState([null])
  const [selectedRowKeys, setSelectedRowKeys] = useState([])
  const [latestExportFile, setLatestExportFile] = useState('')
  const [searchValues, setSearchValues] = useState(createInitialSearchValues)
  const [searchParams, setSearchParams] = useState({})

  const [detailOpen, setDetailOpen] = useState(false)
  const [activeLog, setActiveLog] = useState(null)
  const [clearModalVisible, setClearModalVisible] = useState(false)
  const [clearDays, setClearDays] = useState('30')
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [batchDeleteVisible, setBatchDeleteVisible] = useState(false)

  const {
    handleError,
    handleBusinessError,
    handleSilentError,
    showInfo,
    showSuccess,
    showWarning,
  } = useErrorHandler()

  const selectedRowKeySet = useMemo(() => new Set(selectedRowKeys), [selectedRowKeys])
  const allRowsSelected = auditLogs.length > 0 && selectedRowKeys.length === auditLogs.length
  const advancedFilterCount = useMemo(() => countAdvancedFilters(searchValues), [searchValues])
  const hasActiveFilters = Object.keys(searchParams).length > 0

  const activeLogIndex = useMemo(() => {
    if (!activeLog) return -1
    return auditLogs.findIndex((item) => item.id === activeLog.id)
  }, [activeLog, auditLogs])

  const successRateLabel = useMemo(() => {
    if (!summary.total) return '--'
    return `${Math.round((summary.success_count / summary.total) * 100)}%`
  }, [summary.success_count, summary.total])

  const fetchAuditLogs = useCallback(
    async (cursor = null, size = DEFAULT_PAGE_SIZE, nextSearchParams = {}, page = 1) => {
      setLoading(true)
      try {
        const response = await api.auditLogs.getList({
          page_size: size,
          ...(cursor ? { cursor } : {}),
          ...nextSearchParams,
        })

        setAuditLogs(response.data || [])
        setTotal(response.total || 0)
        setHasMore(Boolean(response.has_more))
        setNextCursor(response.next_cursor || null)
        setCurrentPage(page)
        setPageSize(response.page_size || size)
        if (response.summary) {
          setSummary({ ...DEFAULT_SUMMARY, ...response.summary })
        } else {
          setSummary((current) => ({ ...current, total: response.total || 0 }))
        }
        if (Array.isArray(response.available_modules)) {
          setAvailableModules(response.available_modules)
        }
        return response
      } catch (error) {
        handleError(error, '获取审计日志失败')
        return null
      } finally {
        setLoading(false)
      }
    },
    [handleError],
  )

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void fetchAuditLogs(null, DEFAULT_PAGE_SIZE, {}, 1)
    })
    return () => {
      active = false
    }
  }, [fetchAuditLogs])

  const resetPaginationAndFetch = useCallback(
    async (nextValues) => {
      const nextParams = buildSearchParams(nextValues)
      setSearchValues(nextValues)
      setSearchParams(nextParams)
      setSelectedRowKeys([])
      setCursorHistory([null])
      setNextCursor(null)
      setHasMore(false)
      await fetchAuditLogs(null, pageSize, nextParams, 1)
    },
    [fetchAuditLogs, pageSize],
  )

  const refreshCurrentPage = useCallback(async () => {
    const currentCursor = cursorHistory[currentPage - 1] || null
    const response = await fetchAuditLogs(currentCursor, pageSize, searchParams, currentPage)
    const currentData = response?.data || []

    if (currentData.length === 0 && currentPage > 1) {
      const previousPage = currentPage - 1
      const previousCursor = cursorHistory[previousPage - 1] || null
      setCursorHistory((previous) => previous.slice(0, previousPage))
      await fetchAuditLogs(previousCursor, pageSize, searchParams, previousPage)
    }
  }, [cursorHistory, currentPage, fetchAuditLogs, pageSize, searchParams])

  const handleSearch = async (event) => {
    event.preventDefault()
    await resetPaginationAndFetch(searchValues)
  }

  const handleClearSearch = async () => {
    await resetPaginationAndFetch(createInitialSearchValues())
  }

  const handleApplyPreset = (presetKey) => {
    const base = createInitialSearchValues()
    if (presetKey === 'all') {
      void resetPaginationAndFetch(base)
      return
    }
    if (presetKey === 'abnormal') {
      void resetPaginationAndFetch({
        ...searchValues,
        status: 'all',
        status_group: searchValues.status_group === 'abnormal' ? 'all' : 'abnormal',
      })
      return
    }
    if (presetKey === '4xx') {
      void resetPaginationAndFetch({
        ...searchValues,
        status: 'all',
        status_group: searchValues.status_group === '4xx' ? 'all' : '4xx',
      })
      return
    }
    if (presetKey === '5xx') {
      void resetPaginationAndFetch({
        ...searchValues,
        status: 'all',
        status_group: searchValues.status_group === '5xx' ? 'all' : '5xx',
      })
      return
    }
    if (presetKey === 'slow') {
      const nextMin = String(searchValues.min_response_time) === '500' ? '' : '500'
      if (nextMin) setAdvancedOpen(true)
      void resetPaginationAndFetch({
        ...searchValues,
        min_response_time: nextMin,
      })
      return
    }
    if (presetKey === 'auth') {
      const hasBase = searchValues.modules.length === 1 && searchValues.modules[0] === '基础模块'
      void resetPaginationAndFetch({
        ...searchValues,
        modules: hasBase ? [] : ['基础模块'],
      })
      return
    }
    if (presetKey === 'today') {
      const now = new Date()
      const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0)
      setAdvancedOpen(true)
      void resetPaginationAndFetch({
        ...searchValues,
        start_time: formatLocalPickerString(startOfToday),
        end_time: '',
      })
    }
  }

  const handleQuickFilterUser = useCallback(
    (username) => {
      if (!username) return
      const nextUsername = searchValues.username === username ? '' : username
      void resetPaginationAndFetch({ ...searchValues, username: nextUsername })
    },
    [resetPaginationAndFetch, searchValues],
  )

  const handleQuickFilterUserUuid = useCallback(
    (userUuid) => {
      if (!userUuid) return
      const nextUserUuid = searchValues.user_uuid === userUuid ? '' : userUuid
      void resetPaginationAndFetch({ ...searchValues, user_uuid: nextUserUuid })
    },
    [resetPaginationAndFetch, searchValues],
  )

  const handleQuickFilterModule = useCallback(
    (moduleName) => {
      if (!moduleName) return
      const isSole = searchValues.modules.length === 1 && searchValues.modules[0] === moduleName
      void resetPaginationAndFetch({
        ...searchValues,
        modules: isSole ? [] : [moduleName],
      })
    },
    [resetPaginationAndFetch, searchValues],
  )

  const handleApplyDrawerPivotFilter = useCallback(
    (partial) => {
      setDetailOpen(false)
      if (partial.ip_address || partial.request_id) {
        setAdvancedOpen(true)
      }
      void resetPaginationAndFetch({
        ...createInitialSearchValues(),
        ...partial,
      })
    },
    [resetPaginationAndFetch],
  )

  const handlePreviousPage = async () => {
    if (currentPage <= 1) return

    const targetPage = currentPage - 1
    const previousCursor = cursorHistory[targetPage - 1] || null
    setSelectedRowKeys([])
    await fetchAuditLogs(previousCursor, pageSize, searchParams, targetPage)
  }

  const handleNextPage = async () => {
    if (!nextCursor) return

    const targetPage = currentPage + 1
    setSelectedRowKeys([])
    setCursorHistory((previous) => {
      const nextHistory = previous.slice(0, currentPage)
      nextHistory.push(nextCursor)
      return nextHistory
    })
    await fetchAuditLogs(nextCursor, pageSize, searchParams, targetPage)
  }

  const handlePageSizeChange = async (value) => {
    const size = Number(value)
    setSelectedRowKeys([])
    setPageSize(size)
    setCursorHistory([null])
    setNextCursor(null)
    setHasMore(false)
    await fetchAuditLogs(null, size, searchParams, 1)
  }

  const openDetail = useCallback(
    async (record) => {
      if (!record) return
      setActiveLog(record)
      setDetailOpen(true)
      setDetailLoading(true)

      try {
        const response = await api.auditLogs.getDetail(record.id)
        setActiveLog((current) =>
          current && current.id === record.id ? response.data || record : current,
        )
      } catch (error) {
        handleBusinessError(error, '获取审计日志详情失败')
      } finally {
        setDetailLoading(false)
      }
    },
    [handleBusinessError],
  )

  const handleNavigateDetail = useCallback(
    (offset) => {
      if (activeLogIndex < 0) return
      const nextRecord = auditLogs[activeLogIndex + offset]
      if (nextRecord) {
        void openDetail(nextRecord)
      }
    },
    [activeLogIndex, auditLogs, openDetail],
  )

  const handleDelete = async () => {
    if (!deleteTarget) return

    try {
      await api.auditLogs.delete(deleteTarget.id)
      showSuccess('日志删除成功')
      if (activeLog?.id === deleteTarget.id) {
        setDetailOpen(false)
        setActiveLog(null)
      }
      setDeleteTarget(null)
      setSelectedRowKeys((previous) => previous.filter((key) => key !== deleteTarget.id))
      await refreshCurrentPage()
    } catch (error) {
      handleBusinessError(error, '日志删除失败')
    }
  }

  const handleBatchDelete = async () => {
    if (!selectedRowKeys.length) return

    try {
      const response = await api.auditLogs.batchDelete(selectedRowKeys)
      showSuccess(response?.msg || `已删除 ${selectedRowKeys.length} 条日志`)
      setBatchDeleteVisible(false)
      setSelectedRowKeys([])
      await refreshCurrentPage()
    } catch (error) {
      handleBusinessError(error, '批量删除失败')
    }
  }

  const downloadExport = useCallback(
    async (filename, options = {}) => {
      const { silent = false } = options

      if (!filename) {
        if (!silent) showWarning('没有可下载的导出文件')
        return false
      }

      setDownloadLoading(true)
      try {
        const response = await api.auditLogs.download(filename)
        downloadBlobFile(response.data, filename)
        showSuccess('导出文件下载成功')
        return true
      } catch (error) {
        if (silent) {
          handleSilentError(error, '下载导出文件失败')
        } else {
          handleBusinessError(error, '下载导出文件失败')
        }
        return false
      } finally {
        setDownloadLoading(false)
      }
    },
    [handleBusinessError, handleSilentError, showSuccess, showWarning],
  )

  const handleExport = async () => {
    setExportLoading(true)
    try {
      const response = await api.auditLogs.export(searchParams)
      const exportFile = response?.data?.filename || parseExportFileName(response?.msg)

      if (!exportFile) {
        showSuccess(response?.msg || '导出任务已提交')
        return
      }

      setLatestExportFile(exportFile)

      if (response?.data?.ready) {
        await downloadExport(exportFile, { silent: false })
        return
      }

      showInfo('导出文件生成中，系统会自动尝试下载')
      for (let attempt = 0; attempt < 5; attempt += 1) {
        await wait(800)
        const isDownloaded = await downloadExport(exportFile, { silent: true })
        if (isDownloaded) return
      }

      showWarning(`导出文件仍在生成，可稍后点击「重新下载」重试：${exportFile}`)
    } catch (error) {
      handleBusinessError(error, '导出日志失败')
    } finally {
      setExportLoading(false)
    }
  }

  const handleSubmitClear = async () => {
    if (clearDays !== '' && Number(clearDays) < 1) {
      showWarning('清理天数必须大于或等于 1 天')
      return
    }

    setClearLoading(true)
    try {
      const params = {}
      if (clearDays !== '') {
        params.days = Number(clearDays)
      }

      const response = await api.auditLogs.clear(params)
      showSuccess(
        response?.msg ||
          (clearDays !== '' ? `已清理 ${clearDays} 天前的日志` : '已清空全部审计日志'),
      )
      setClearModalVisible(false)
      setSelectedRowKeys([])
      setCursorHistory([null])
      setNextCursor(null)
      setHasMore(false)
      await fetchAuditLogs(null, pageSize, searchParams, 1)
    } catch (error) {
      handleBusinessError(error, '清理审计日志失败')
    } finally {
      setClearLoading(false)
    }
  }

  const handleCopyText = useCallback(
    async (value, label) => {
      try {
        const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
        await navigator.clipboard.writeText(text)
        showSuccess(`${label}已复制`)
      } catch (error) {
        handleSilentError(error, `${label}复制失败`)
        showWarning(`${label}复制失败`)
      }
    },
    [handleSilentError, showSuccess, showWarning],
  )

  const toggleSelectedRow = useCallback((id, checked) => {
    setSelectedRowKeys((current) =>
      checked
        ? current.includes(id)
          ? current
          : [...current, id]
        : current.filter((key) => key !== id),
    )
  }, [])

  const toggleSelectAllRows = useCallback(
    (checked) => {
      setSelectedRowKeys(checked ? auditLogs.map((log) => log.id) : [])
    },
    [auditLogs],
  )

  const openDeleteDialog = useCallback((log) => {
    setDeleteTarget(log)
  }, [])

  const handleCopyPath = useCallback(
    (path) => {
      void handleCopyText(path, '请求路径')
    },
    [handleCopyText],
  )

  const renderAuditTable = () => {
    if (loading && auditLogs.length === 0) {
      return <AuditTableSkeleton />
    }

    if (!auditLogs.length) {
      return (
        <Empty className="border bg-muted/20 py-10">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <FileSearchIcon />
            </EmptyMedia>
            <EmptyTitle>{hasActiveFilters ? '没有匹配的审计日志' : '暂无审计日志'}</EmptyTitle>
            <EmptyDescription>
              {hasActiveFilters
                ? '当前筛选条件下未找到操作记录，可重置筛选条件后重试。'
                : '系统将自动记录受监控的接口调用、操作人及响应耗时。'}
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
        {isSuperuser && selectedRowKeys.length > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/25 bg-primary/5 px-3.5 py-2">
            <span className="text-sm font-medium text-foreground">
              本页已选择 <span className="tabular-nums text-primary">{selectedRowKeys.length}</span>{' '}
              条日志记录
            </span>
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="sm" onClick={() => setSelectedRowKeys([])}>
                取消选择
              </Button>
              <Button variant="destructive" size="sm" onClick={() => setBatchDeleteVisible(true)}>
                <Trash2Icon data-icon="inline-start" />
                批量删除
              </Button>
            </div>
          </div>
        ) : null}

        <div className="max-h-[62vh] overflow-auto rounded-lg border">
          <Table containerClassName="overflow-visible">
            <TableHeader>
              <TableRow>
                {isSuperuser ? (
                  <TableHead className="sticky top-0 z-10 w-12 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                    <Checkbox
                      checked={allRowsSelected}
                      onCheckedChange={(checked) => toggleSelectAllRows(Boolean(checked))}
                    />
                  </TableHead>
                ) : null}
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  ID / 追踪
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  时间
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  操作人
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  模块 / 摘要
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  请求路径
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  状态码
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background shadow-[0_1px_0_hsl(var(--border))]">
                  耗时 / 来源 IP
                </TableHead>
                <TableHead className="sticky top-0 z-10 bg-background text-right shadow-[0_1px_0_hsl(var(--border))]">
                  操作
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {auditLogs.map((log) => (
                <AuditLogTableRow
                  key={log.id}
                  isSelected={selectedRowKeySet.has(log.id)}
                  isSuperuser={isSuperuser}
                  log={log}
                  onCopyPath={handleCopyPath}
                  onDelete={openDeleteDialog}
                  onOpenDetail={openDetail}
                  onQuickFilterModule={handleQuickFilterModule}
                  onQuickFilterUser={handleQuickFilterUser}
                  onQuickFilterUserUuid={handleQuickFilterUserUuid}
                  onToggleSelectedRow={toggleSelectedRow}
                />
              ))}
            </TableBody>
          </Table>
        </div>

        <div className="flex flex-col gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-muted-foreground">
            第 {currentPage} 页（游标分页），本页 {auditLogs.length} 条，共 {total} 条匹配记录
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
              disabled={loading || currentPage <= 1}
              onClick={() => void handlePreviousPage()}
            >
              上一页
            </Button>
            <Button
              variant="outline"
              disabled={loading || !hasMore}
              onClick={() => void handleNextPage()}
            >
              下一页
            </Button>
          </div>
        </div>
      </>
    )
  }

  return (
    <div className="flex min-h-0 flex-col gap-5">
      <section className="flex flex-col gap-3 border-b pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">审计日志</h1>
          <p className="text-sm text-muted-foreground">
            追踪全模块接口调用轨迹、Request ID 链路、分离式入参响应快照与异常诊断
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" disabled={loading} onClick={() => void refreshCurrentPage()}>
            <RefreshCcwIcon
              data-icon="inline-start"
              className={loading ? 'animate-spin' : undefined}
            />
            刷新
          </Button>
          <Button variant="outline" onClick={() => void handleExport()} disabled={exportLoading}>
            <DownloadIcon data-icon="inline-start" />
            {exportLoading ? '导出中...' : '导出 CSV'}
          </Button>
          {latestExportFile ? (
            <Button
              variant="outline"
              disabled={downloadLoading}
              onClick={() => void downloadExport(latestExportFile)}
            >
              <DownloadIcon data-icon="inline-start" />
              重新下载
            </Button>
          ) : null}
          {isSuperuser ? (
            <Button variant="destructive" onClick={() => setClearModalVisible(true)}>
              <Trash2Icon data-icon="inline-start" />
              清理日志
            </Button>
          ) : null}
        </div>
      </section>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Card size="sm">
          <CardContent className="flex items-center justify-between gap-3 py-3.5">
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted-foreground">
                {hasActiveFilters ? '当前筛选匹配日志' : '审计日志总数'}
              </span>
              <div className="flex items-baseline gap-1.5">
                <span className="text-2xl font-semibold tabular-nums">{summary.total}</span>
                <span className="text-xs text-muted-foreground">条记录</span>
              </div>
            </div>
            <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <ActivityIcon className="size-4" />
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardContent className="flex items-center justify-between gap-3 py-3.5">
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted-foreground">请求成功率</span>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-semibold tabular-nums">{successRateLabel}</span>
                <span className="text-xs text-muted-foreground">
                  成功 {summary.success_count} 条
                </span>
              </div>
            </div>
            <div className="flex size-9 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
              <CheckCircle2Icon className="size-4" />
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardContent className="flex items-center justify-between gap-3 py-3.5">
            <div className="flex flex-col gap-1.5">
              <span className="text-xs text-muted-foreground">异常请求分布（点击筛选）</span>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => handleApplyPreset('4xx')}
                  className={cn(
                    'rounded-full border px-2 py-0.5 font-mono text-xs font-medium transition-opacity hover:opacity-85',
                    'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300',
                    searchValues.status_group === '4xx' && 'ring-2 ring-amber-500/40',
                  )}
                >
                  4xx {summary.client_error_count}
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyPreset('5xx')}
                  className={cn(
                    'rounded-full border px-2 py-0.5 font-mono text-xs font-medium transition-opacity hover:opacity-85',
                    'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:text-rose-300',
                    searchValues.status_group === '5xx' && 'ring-2 ring-rose-500/40',
                  )}
                >
                  5xx {summary.server_error_count}
                </button>
              </div>
            </div>
            <div className="flex size-9 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
              <AlertTriangleIcon className="size-4" />
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardContent className="flex items-center justify-between gap-3 py-3.5">
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted-foreground">平均耗时 / 慢请求</span>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-2xl font-semibold tabular-nums">
                  {summary.avg_response_time}
                  <span className="ml-0.5 text-sm font-normal text-muted-foreground">ms</span>
                </span>
                <button
                  type="button"
                  onClick={() => handleApplyPreset('slow')}
                  className={cn(
                    'rounded-full border px-2 py-0.5 text-xs font-medium transition-colors',
                    String(searchValues.min_response_time) === '500'
                      ? 'border-primary bg-primary/10 text-primary'
                      : 'border-border bg-muted/40 text-muted-foreground hover:text-foreground',
                  )}
                >
                  ≥500ms: {summary.slow_count}
                </button>
              </div>
            </div>
            <div className="flex size-9 items-center justify-center rounded-lg bg-sky-500/10 text-sky-600 dark:text-sky-400">
              <ClockIcon className="size-4" />
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="flex flex-col gap-4">
          <form onSubmit={handleSearch} className="@container flex flex-col gap-3">
            <FieldGroup className="grid gap-3 @md:grid-cols-2 @md:items-end @2xl:grid-cols-3 @[76rem]:grid-cols-[minmax(10rem,1.1fr)_minmax(7.5rem,0.75fr)_minmax(8rem,0.85fr)_10.5rem_8rem_10rem_auto]">
              <Field className="min-w-0">
                <FieldLabel htmlFor="audit-path">请求路径</FieldLabel>
                <Input
                  id="audit-path"
                  placeholder="例如 /api/v1/user"
                  value={searchValues.path}
                  onChange={(event) =>
                    setSearchValues((current) => ({ ...current, path: event.target.value }))
                  }
                />
              </Field>

              <Field className="min-w-0">
                <FieldLabel htmlFor="audit-username">操作人</FieldLabel>
                <Input
                  id="audit-username"
                  placeholder="例如 admin"
                  value={searchValues.username}
                  onChange={(event) =>
                    setSearchValues((current) => ({ ...current, username: event.target.value }))
                  }
                />
              </Field>

              <Field className="min-w-0">
                <FieldLabel htmlFor="audit-user-uuid">用户 UID</FieldLabel>
                <Input
                  id="audit-user-uuid"
                  placeholder="例如 qrw9yr6nwh"
                  value={searchValues.user_uuid}
                  onChange={(event) =>
                    setSearchValues((current) => ({ ...current, user_uuid: event.target.value }))
                  }
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="audit-modules">所属模块</FieldLabel>
                <ModuleMultiSelect
                  id="audit-modules"
                  options={availableModules}
                  values={searchValues.modules}
                  onChange={(nextModules) =>
                    setSearchValues((current) => ({ ...current, modules: nextModules }))
                  }
                  placeholder="全部模块"
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="audit-method">请求方法</FieldLabel>
                <Select
                  value={searchValues.method}
                  onValueChange={(value) =>
                    setSearchValues((current) => ({ ...current, method: value }))
                  }
                >
                  <SelectTrigger id="audit-method" className="w-full">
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
                <FieldLabel htmlFor="audit-status-group">响应状态</FieldLabel>
                <Select
                  value={searchValues.status_group}
                  onValueChange={(value) =>
                    setSearchValues((current) => ({
                      ...current,
                      status_group: value,
                      status: value !== 'all' ? 'all' : current.status,
                    }))
                  }
                >
                  <SelectTrigger id="audit-status-group" className="w-full">
                    <SelectValue placeholder="全部状态" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {STATUS_GROUP_OPTIONS.map((option) => (
                        <SelectItem key={option.value} value={option.value}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>

              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={loading}>
                  <SearchIcon data-icon="inline-start" />
                  搜索
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void handleClearSearch()}
                  disabled={
                    !hasActiveFilters &&
                    advancedFilterCount === 0 &&
                    !searchValues.path &&
                    !searchValues.username &&
                    !searchValues.user_uuid &&
                    searchValues.modules.length === 0 &&
                    searchValues.method === 'all' &&
                    searchValues.status_group === 'all'
                  }
                >
                  <XIcon data-icon="inline-start" />
                  重置
                </Button>
                <Button
                  type="button"
                  variant={advancedOpen || advancedFilterCount > 0 ? 'secondary' : 'outline'}
                  onClick={() => setAdvancedOpen((prev) => !prev)}
                >
                  <SlidersHorizontalIcon data-icon="inline-start" />
                  高级
                  {advancedFilterCount > 0 ? ` (${advancedFilterCount})` : ''}
                </Button>
              </div>
            </FieldGroup>

            {advancedOpen ? (
              <FieldGroup className="grid gap-3 rounded-xl border bg-muted/20 p-3.5 md:grid-cols-2 xl:grid-cols-3">
                <Field>
                  <FieldLabel htmlFor="audit-request-id">请求追踪 ID (X-Request-Id)</FieldLabel>
                  <Input
                    id="audit-request-id"
                    placeholder="例如 a1b2c3d4"
                    value={searchValues.request_id}
                    onChange={(event) =>
                      setSearchValues((current) => ({
                        ...current,
                        request_id: event.target.value,
                      }))
                    }
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-summary">接口摘要</FieldLabel>
                  <Input
                    id="audit-summary"
                    placeholder="例如 更新用户"
                    value={searchValues.summary}
                    onChange={(event) =>
                      setSearchValues((current) => ({ ...current, summary: event.target.value }))
                    }
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-operation-type">操作类型</FieldLabel>
                  <Select
                    value={searchValues.operation_type}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({ ...current, operation_type: value }))
                    }
                  >
                    <SelectTrigger id="audit-operation-type" className="w-full">
                      <SelectValue placeholder="全部类型" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">全部类型</SelectItem>
                        {OPERATION_TYPE_OPTIONS.map((type) => (
                          <SelectItem key={type} value={type}>
                            {type}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-log-level">日志级别</FieldLabel>
                  <Select
                    value={searchValues.log_level}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({ ...current, log_level: value }))
                    }
                  >
                    <SelectTrigger id="audit-log-level" className="w-full">
                      <SelectValue placeholder="全部级别" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">全部级别</SelectItem>
                        {LOG_LEVEL_OPTIONS.map((level) => (
                          <SelectItem key={level.value} value={level.value}>
                            {level.label}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-status">精确状态码</FieldLabel>
                  <Select
                    value={searchValues.status}
                    onValueChange={(value) =>
                      setSearchValues((current) => ({
                        ...current,
                        status: value,
                        status_group: value !== 'all' ? 'all' : current.status_group,
                      }))
                    }
                  >
                    <SelectTrigger id="audit-status" className="w-full">
                      <SelectValue placeholder="全部状态码" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="all">不限精确状态码</SelectItem>
                        {STATUS_OPTIONS.map((status) => (
                          <SelectItem key={status} value={status}>
                            {status}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-ip-address">来源 IP 地址</FieldLabel>
                  <Input
                    id="audit-ip-address"
                    placeholder="例如 127.0.0.1"
                    value={searchValues.ip_address}
                    onChange={(event) =>
                      setSearchValues((current) => ({ ...current, ip_address: event.target.value }))
                    }
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-min-rt">最小耗时 (ms)</FieldLabel>
                  <Input
                    id="audit-min-rt"
                    type="number"
                    min="0"
                    placeholder="例如 500"
                    value={searchValues.min_response_time}
                    onChange={(event) =>
                      setSearchValues((current) => ({
                        ...current,
                        min_response_time: event.target.value,
                      }))
                    }
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-start-time">开始时间</FieldLabel>
                  <DateTimePicker
                    value={searchValues.start_time}
                    onChange={(nextValue) =>
                      setSearchValues((current) => ({ ...current, start_time: nextValue }))
                    }
                    placeholder="选择开始时间"
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="audit-end-time">结束时间</FieldLabel>
                  <DateTimePicker
                    value={searchValues.end_time}
                    onChange={(nextValue) =>
                      setSearchValues((current) => ({ ...current, end_time: nextValue }))
                    }
                    placeholder="选择结束时间"
                  />
                </Field>
              </FieldGroup>
            ) : null}
          </form>

          <div className="flex flex-wrap items-center gap-1.5 border-t pt-3">
            <span className="mr-1 text-xs text-muted-foreground">快捷视图：</span>
            <button
              type="button"
              onClick={() => handleApplyPreset('all')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                !hasActiveFilters
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              全部日志
            </button>
            <button
              type="button"
              onClick={() => handleApplyPreset('abnormal')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                searchValues.status_group === 'abnormal'
                  ? 'border-amber-500 bg-amber-500/15 text-amber-700 dark:text-amber-300'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              异常请求 (4xx/5xx)
            </button>
            <button
              type="button"
              onClick={() => handleApplyPreset('5xx')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                searchValues.status_group === '5xx'
                  ? 'border-rose-500 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              服务端错误 (5xx)
            </button>
            <button
              type="button"
              onClick={() => handleApplyPreset('slow')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                String(searchValues.min_response_time) === '500'
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              慢请求 (≥500ms)
            </button>
            <button
              type="button"
              onClick={() => handleApplyPreset('auth')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                searchValues.modules.length === 1 && searchValues.modules[0] === '基础模块'
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              登录与账户操作
            </button>
            <button
              type="button"
              onClick={() => handleApplyPreset('today')}
              className={cn(
                'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium transition-colors',
                searchValues.start_time && !searchValues.end_time
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
              )}
            >
              今日记录
            </button>
          </div>
        </CardContent>
      </Card>

      <Card className="flex min-h-0 flex-1 flex-col">
        <CardContent className="flex min-h-0 flex-col gap-4">{renderAuditTable()}</CardContent>
      </Card>

      <AuditLogDetailDialog
        open={detailOpen}
        onOpenChange={setDetailOpen}
        activeLog={activeLog}
        detailLoading={detailLoading}
        avgResponseTime={summary.avg_response_time}
        canNavigatePrev={activeLogIndex > 0}
        canNavigateNext={activeLogIndex >= 0 && activeLogIndex < auditLogs.length - 1}
        onNavigate={handleNavigateDetail}
        onSelectRelatedLog={openDetail}
        onApplyQuickFilter={handleApplyDrawerPivotFilter}
        onCopyText={(val, label) => void handleCopyText(val, label)}
        accessToken={getAccessToken()}
      />

      <Dialog open={clearModalVisible} onOpenChange={setClearModalVisible}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>清理历史审计日志</DialogTitle>
            <DialogDescription>
              支持按保留周期清理过期审计记录；留空将清空全部审计日志，请谨慎操作。
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-4">
            <Field>
              <FieldLabel htmlFor="clear-days">保留最近多少天内的日志</FieldLabel>
              <Input
                id="clear-days"
                type="number"
                min="1"
                max="3650"
                placeholder="留空则清空全部日志"
                value={clearDays}
                onChange={(event) => setClearDays(event.target.value)}
              />
              <div className="mt-2 flex flex-wrap gap-1.5">
                {CLEAR_DAY_PRESETS.map((preset) => {
                  const active = clearDays === preset.value
                  return (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => setClearDays(preset.value)}
                      className={cn(
                        'rounded-md border px-2.5 py-1 text-xs transition-colors',
                        active
                          ? preset.value === ''
                            ? 'border-rose-500 bg-rose-500/10 text-rose-700 dark:text-rose-300'
                            : 'border-primary bg-primary/10 text-primary'
                          : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
                      )}
                    >
                      {preset.label}
                    </button>
                  )
                })}
              </div>
            </Field>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setClearModalVisible(false)}>
              取消
            </Button>
            <Button
              variant="destructive"
              disabled={clearLoading}
              onClick={() => void handleSubmitClear()}
            >
              {clearLoading
                ? '清理中...'
                : clearDays !== ''
                  ? `清理 ${clearDays} 天前日志`
                  : '清空全部日志'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
        title="确认删除该日志？"
        description={
          deleteTarget
            ? `即将删除日志 #${deleteTarget.id}（${deleteTarget.method} ${deleteTarget.path}），删除后无法恢复。`
            : '删除后不可恢复，请谨慎操作。'
        }
        confirmText="确认删除"
        destructive
        onConfirm={() => void handleDelete()}
      />

      <ConfirmDialog
        open={batchDeleteVisible}
        onOpenChange={setBatchDeleteVisible}
        title="确认批量删除选中日志？"
        description={`即将批量删除选中的 ${selectedRowKeys.length} 条审计日志，操作不可恢复。`}
        confirmText="确认删除"
        destructive
        onConfirm={() => void handleBatchDelete()}
      />
    </div>
  )
}

export default AuditLog
