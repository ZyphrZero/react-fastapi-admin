import {
  AlertCircleIcon,
  AlertTriangleIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ClockIcon,
  CopyIcon,
  DownloadIcon,
  FilterIcon,
  GlobeIcon,
  HistoryIcon,
  InfoIcon,
  LaptopIcon,
  Maximize2Icon,
  Minimize2Icon,
  SearchIcon,
  ShieldAlertIcon,
  TerminalIcon,
  UserIcon,
  WaypointsIcon,
  WrapTextIcon,
  XIcon,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Empty, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'
import {
  getHttpStatusBadgeClass,
  getLatencyClass,
  getLogLevelMeta,
  getMethodBadgeClass,
} from '@/utils/httpMeta'

const formatDateTime = (value) => (value ? new Date(value).toLocaleString('zh-CN') : '-')

const formatBytes = (bytes) => {
  const num = Number(bytes || 0)
  if (num <= 0) return '0 B'
  if (num < 1024) return `${num} B`
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`
  return `${(num / (1024 * 1024)).toFixed(2)} MB`
}

const isRedactedString = (val) => typeof val === 'string' && val.includes('***REDACTED***')

const resolveCurlBaseUrl = () => {
  if (typeof window === 'undefined') {
    return 'http://127.0.0.1:9999'
  }
  const { protocol, hostname, port, origin } = window.location
  if (port === '5173') {
    return `${protocol}//${hostname}:9999`
  }
  return origin
}

const escapeSingleQuotes = (value) => String(value).replaceAll("'", "'\"'\"'")

const stripControlChars = (value) =>
  Array.from(String(value ?? ''))
    .filter((ch) => {
      const code = ch.charCodeAt(0)
      return code >= 0x20 && code !== 0x7f
    })
    .join('')

const sanitizeCurlUrlPath = (rawPath) =>
  stripControlChars(rawPath)
    .replaceAll("'", '%27')
    .replace(/\s/g, (ch) => encodeURIComponent(ch))

const appendQueryParams = (path, queryParams) => {
  const safePath = sanitizeCurlUrlPath(path)
  if (!queryParams || typeof queryParams !== 'object' || Array.isArray(queryParams)) {
    return safePath
  }
  const searchParams = new URLSearchParams()
  for (const [key, value] of Object.entries(queryParams)) {
    if (value === null || typeof value === 'undefined') continue
    if (Array.isArray(value)) {
      value.forEach((item) => searchParams.append(key, stripControlChars(item)))
    } else if (typeof value === 'object') {
      searchParams.append(key, stripControlChars(JSON.stringify(value)))
    } else {
      searchParams.append(key, stripControlChars(value))
    }
  }
  const qs = searchParams.toString().replaceAll("'", '%27')
  return qs ? `${safePath}?${qs}` : safePath
}

export const buildCurlFromDetail = (log, includeAuthPlaceholder = false) => {
  if (!log?.method || !log?.path) return ''
  const rawMethod = String(log.method).trim().toUpperCase()
  const method = /^[A-Z]+$/.test(rawMethod) ? rawMethod : 'GET'
  const fullPath = appendQueryParams(log.path, log.query_params)
  const safeUrl = escapeSingleQuotes(`${resolveCurlBaseUrl()}${fullPath}`)
  const lines = [`curl --globoff --request ${method} '${safeUrl}'`]

  const headersObj =
    log.request_headers && typeof log.request_headers === 'object' ? log.request_headers : null
  const hasRecordedAuthHeader = Boolean(
    headersObj && Object.keys(headersObj).some((key) => key.toLowerCase() === 'authorization'),
  )
  if (includeAuthPlaceholder || hasRecordedAuthHeader) {
    lines.push("  --header 'Authorization: Bearer <YOUR_ACCESS_TOKEN>'")
  }

  const body = log.request_body
  const hasBody =
    body !== null &&
    typeof body !== 'undefined' &&
    body !== '' &&
    !(typeof body === 'object' && !Array.isArray(body) && Object.keys(body).length === 0)

  if (hasBody && method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
    const serialized = typeof body === 'string' ? body : JSON.stringify(body)
    const contentType = stripControlChars(
      log.request_headers?.['content-type'] || 'application/json',
    )
    lines.push(`  --header 'Content-Type: ${escapeSingleQuotes(contentType)}'`)
    lines.push(`  --data-raw '${escapeSingleQuotes(serialized)}'`)
  }

  return lines.join(' \\\n')
}

const getLatencyTier = (ms) => {
  const duration = Number(ms || 0)
  if (duration >= 1000) {
    return {
      label: '慢请求',
      barClass: 'bg-rose-500',
      badgeClass: 'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:text-rose-300',
    }
  }
  if (duration >= 500) {
    return {
      label: '耗时偏高',
      barClass: 'bg-amber-500',
      badgeClass: 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300',
    }
  }
  if (duration >= 150) {
    return {
      label: '正常',
      barClass: 'bg-sky-500',
      badgeClass: 'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:text-sky-300',
    }
  }
  return {
    label: '极快',
    barClass: 'bg-emerald-500',
    badgeClass: 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  }
}

const tokenizeJsonLine = (line) => {
  const kvMatch = line.match(/^(\s*)("(?:\\.|[^"\\])*")(\s*:\s*)(.*)$/)
  if (!kvMatch) {
    return { indent: '', keyToken: null, sep: '', rest: line }
  }
  return {
    indent: kvMatch[1],
    keyToken: kvMatch[2],
    sep: kvMatch[3],
    rest: kvMatch[4],
  }
}

const classifyJsonValueStyle = (rawVal) => {
  const trimmed = rawVal.replace(/,\s*$/, '').trim()
  if (trimmed.includes('***REDACTED***')) {
    return 'redacted'
  }
  if (trimmed.startsWith('"')) {
    return 'text-emerald-300'
  }
  if (/^-?\d+(\.\d+)?([eE][+-]?\d+)?$/.test(trimmed)) {
    return 'text-amber-300'
  }
  if (trimmed === 'true' || trimmed === 'false' || trimmed === 'null') {
    return 'text-violet-300'
  }
  return 'text-slate-200'
}

const JsonPayloadInspector = ({
  value,
  emptyText = '无载荷数据',
  onCopy,
  copyLabel = '载荷',
  expanded = false,
}) => {
  const [searchKeyword, setSearchKeyword] = useState('')
  const [compact, setCompact] = useState(false)

  const isEmpty =
    value === null ||
    typeof value === 'undefined' ||
    value === '' ||
    (typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length === 0)

  const formattedText = useMemo(() => {
    if (isEmpty) return ''
    if (typeof value === 'string') return value
    try {
      return compact ? JSON.stringify(value) : JSON.stringify(value, null, 2)
    } catch {
      return String(value)
    }
  }, [compact, isEmpty, value])

  const lines = useMemo(() => (formattedText ? formattedText.split('\n') : []), [formattedText])
  const trimmedSearch = searchKeyword.trim().toLowerCase()

  const matchedLineCount = useMemo(() => {
    if (!trimmedSearch) return 0
    return lines.filter((line) => line.toLowerCase().includes(trimmedSearch)).length
  }, [lines, trimmedSearch])

  if (isEmpty) {
    return (
      <div className="rounded-lg border border-dashed bg-muted/20 px-4 py-6 text-center text-xs text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative min-w-48 flex-1 sm:max-w-xs">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchKeyword}
            onChange={(event) => setSearchKeyword(event.target.value)}
            placeholder="在 JSON 中检索字段或值..."
            className="h-7 pr-16 pl-8 text-xs"
          />
          {trimmedSearch ? (
            <span className="absolute top-1/2 right-7 -translate-y-1/2 font-mono text-[10px] text-muted-foreground">
              {matchedLineCount} 行
            </span>
          ) : null}
          {searchKeyword ? (
            <button
              type="button"
              onClick={() => setSearchKeyword('')}
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="清空 JSON 搜索"
            >
              <XIcon className="size-3" />
            </button>
          ) : null}
        </div>

        <div className="flex items-center gap-1.5">
          {typeof value === 'object' ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => setCompact((prev) => !prev)}
            >
              {compact ? (
                <>
                  <WrapTextIcon data-icon="inline-start" className="size-3" />
                  格式化
                </>
              ) : (
                <>
                  <Minimize2Icon data-icon="inline-start" className="size-3" />
                  单行压缩
                </>
              )}
            </Button>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            onClick={() => onCopy?.(formattedText, copyLabel)}
          >
            <CopyIcon data-icon="inline-start" className="size-3" />
            复制
          </Button>
        </div>
      </div>

      <div
        className={cn(
          'overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-xs leading-6 text-slate-100',
          expanded ? 'max-h-[48vh]' : 'max-h-[36vh]',
        )}
      >
        {lines.map((line, index) => {
          const isHit = trimmedSearch && line.toLowerCase().includes(trimmedSearch)
          const { indent, keyToken, sep, rest } = tokenizeJsonLine(line)
          const valueStyle = classifyJsonValueStyle(rest)

          return (
            <div
              key={`json-line-${index}`}
              className={cn(
                'flex items-start gap-3 rounded px-1.5',
                isHit && 'bg-amber-400/20 ring-1 ring-amber-400/40',
              )}
            >
              <span className="w-7 shrink-0 text-right text-[11px] text-slate-500 select-none">
                {index + 1}
              </span>
              <span className="min-w-0 flex-1 whitespace-pre-wrap break-all">
                {keyToken ? (
                  <>
                    <span>{indent}</span>
                    <span className="text-sky-300">{keyToken}</span>
                    <span className="text-slate-400">{sep}</span>
                    {valueStyle === 'redacted' ? (
                      <span className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-1.5 py-0.2 text-[11px] font-medium text-rose-300">
                        <ShieldAlertIcon className="size-3" />
                        已脱敏 (REDACTED)
                      </span>
                    ) : (
                      <span className={valueStyle}>{rest}</span>
                    )}
                  </>
                ) : valueStyle === 'redacted' ? (
                  <span className="text-rose-300">{line}</span>
                ) : (
                  <span className={classifyJsonValueStyle(line)}>{line}</span>
                )}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

const KeyValueTable = ({ entries = [], emptyText = '暂无记录', onCopy }) => {
  if (!entries.length) {
    return (
      <div className="rounded-lg border border-dashed bg-muted/20 px-4 py-5 text-center text-xs text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="divide-y">
        {entries.map(([key, rawVal]) => {
          const formattedVal =
            typeof rawVal === 'object' && rawVal !== null
              ? JSON.stringify(rawVal)
              : String(rawVal ?? '')
          const redacted = isRedactedString(formattedVal)

          return (
            <div
              key={key}
              className="group grid grid-cols-[8.5rem_minmax(0,1fr)_auto] items-center gap-2 px-3 py-2 text-xs hover:bg-muted/30"
            >
              <span className="truncate font-mono font-medium text-muted-foreground" title={key}>
                {key}
              </span>
              <div className="min-w-0 break-all font-mono text-foreground">
                {redacted ? (
                  <span className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
                    <ShieldAlertIcon className="size-3" />
                    {formattedVal}
                  </span>
                ) : (
                  formattedVal || '-'
                )}
              </div>
              {!redacted && formattedVal ? (
                <button
                  type="button"
                  onClick={() => onCopy?.(formattedVal, key)}
                  className="text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 hover:text-foreground"
                  aria-label={`复制 ${key}`}
                >
                  <CopyIcon className="size-3.5" />
                </button>
              ) : (
                <span />
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

const MetaRow = ({ label, children }) => (
  <div className="flex items-baseline justify-between gap-2 text-xs">
    <span className="shrink-0 text-muted-foreground">{label}</span>
    <div className="min-w-0 truncate text-right font-medium text-foreground">{children}</div>
  </div>
)

const AuditLogDetailDialog = ({
  open,
  onOpenChange,
  activeLog,
  detailLoading,
  avgResponseTime = 0,
  canNavigatePrev = false,
  canNavigateNext = false,
  onNavigate,
  onSelectRelatedLog,
  onApplyQuickFilter,
  onCopyText,
  accessToken,
}) => {
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    if (!open) return undefined
    const handleKeyDown = (event) => {
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      if (event.key === 'ArrowLeft' && canNavigatePrev) {
        event.preventDefault()
        onNavigate?.(-1)
      } else if (event.key === 'ArrowRight' && canNavigateNext) {
        event.preventDefault()
        onNavigate?.(1)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [canNavigateNext, canNavigatePrev, onNavigate, open])

  const levelMeta = activeLog ? getLogLevelMeta(activeLog.log_level) : null
  const latencyTier = activeLog ? getLatencyTier(activeLog.response_time) : null

  const queryParams = activeLog?.query_params
  const requestHeaders = activeLog?.request_headers
  const responseHeaders = activeLog?.response_headers
  const responseTime = activeLog?.response_time

  const queryEntries = useMemo(() => {
    if (!queryParams || typeof queryParams !== 'object') return []
    return Object.entries(queryParams)
  }, [queryParams])

  const requestHeaderEntries = useMemo(() => {
    if (!requestHeaders || typeof requestHeaders !== 'object') return []
    return Object.entries(requestHeaders)
  }, [requestHeaders])

  const responseHeaderEntries = useMemo(() => {
    if (!responseHeaders || typeof responseHeaders !== 'object') return []
    return Object.entries(responseHeaders)
  }, [responseHeaders])

  const isAbnormal = Boolean(
    activeLog &&
    (Number(activeLog.status) >= 400 ||
      (activeLog.response_code && Number(activeLog.response_code) >= 400) ||
      activeLog.error_msg),
  )

  const diagnosis = activeLog?.diagnosis || null
  const clientInfo = activeLog?.client_info || null
  const payloadMeta = activeLog?.payload_meta || null
  const timelineLogs = Array.isArray(activeLog?.recent_actor_logs)
    ? activeLog.recent_actor_logs
    : []

  const latencyPercent = useMemo(() => {
    const ms = Number(responseTime || 0)
    if (ms <= 0) return 4
    return Math.min(100, Math.max(6, Math.round((ms / 1000) * 100)))
  }, [responseTime])

  const handleCopyCurl = () => {
    const cmd = buildCurlFromDetail(activeLog, accessToken)
    if (!cmd) return
    onCopyText?.(cmd, 'cURL 重放命令')
  }

  const handleDownloadJsonSnapshot = () => {
    if (!activeLog) return
    const blob = new Blob([JSON.stringify(activeLog, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `audit_log_${activeLog.id}${activeLog.request_id ? `_${activeLog.request_id}` : ''}.json`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className={cn(
          'flex flex-col gap-0 overflow-hidden p-0 transition-[max-width,height] duration-150',
          expanded
            ? 'h-[92vh] max-h-[92vh] sm:max-w-[min(94vw,86rem)]'
            : 'max-h-[86vh] sm:max-w-5xl',
        )}
      >
        <DialogHeader className="shrink-0 border-b bg-background/95 px-6 py-4 backdrop-blur">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <DialogTitle className="text-base font-semibold">审计详情工作台</DialogTitle>
                {activeLog?.id ? (
                  <Badge variant="outline" className="font-mono text-xs">
                    #{activeLog.id}
                  </Badge>
                ) : null}
                {activeLog?.request_id ? (
                  <button
                    type="button"
                    onClick={() => onCopyText?.(activeLog.request_id, 'Request ID')}
                    className="inline-flex items-center gap-1 rounded-full border bg-muted/50 px-2.5 py-0.5 font-mono text-[11px] text-muted-foreground transition-colors hover:text-foreground"
                    title="点击复制 Request ID"
                  >
                    <span>ReqID: {activeLog.request_id}</span>
                    <CopyIcon className="size-2.5" />
                  </button>
                ) : null}
              </div>
              <DialogDescription className="text-xs">
                全链路请求参数、响应载荷、脱敏 HTTP 头、客户端指纹与同操作人轨迹诊断
              </DialogDescription>
            </div>

            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!canNavigatePrev}
                onClick={() => onNavigate?.(-1)}
                title="上一条（快捷键 ←）"
              >
                <ChevronLeftIcon data-icon="inline-start" />
                上一条
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!canNavigateNext}
                onClick={() => onNavigate?.(1)}
                title="下一条（快捷键 →）"
              >
                下一条
                <ChevronRightIcon data-icon="inline-end" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className="hidden sm:inline-flex"
                onClick={() => setExpanded((prev) => !prev)}
                title={expanded ? '恢复标准窗口' : '放大工作台'}
              >
                {expanded ? <Minimize2Icon /> : <Maximize2Icon />}
                <span className="sr-only">{expanded ? '恢复标准窗口' : '放大工作台'}</span>
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => onOpenChange?.(false)}
                title="关闭（Esc）"
              >
                <XIcon />
                <span className="sr-only">关闭</span>
              </Button>
            </div>
          </div>
        </DialogHeader>

        {activeLog ? (
          <>
            <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
              <div className="flex flex-col gap-4">
                {/* Endpoint Hero & Replay Toolbar */}
                <Card size="sm">
                  <CardContent className="flex flex-col gap-3 py-3.5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex flex-col gap-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge
                            variant="outline"
                            className={cn('font-mono', getMethodBadgeClass(activeLog.method))}
                          >
                            {activeLog.method || '-'}
                          </Badge>
                          <Badge
                            variant="outline"
                            className={cn('font-mono', getHttpStatusBadgeClass(activeLog.status))}
                          >
                            HTTP {activeLog.status ?? '-'}
                          </Badge>
                          {activeLog.response_code &&
                          Number(activeLog.response_code) !== Number(activeLog.status) ? (
                            <Badge
                              variant="outline"
                              className={cn(
                                'font-mono',
                                getHttpStatusBadgeClass(activeLog.response_code),
                              )}
                            >
                              业务码 {activeLog.response_code}
                            </Badge>
                          ) : null}
                          {levelMeta ? (
                            <Badge
                              variant="outline"
                              className={cn('font-mono', levelMeta.className)}
                            >
                              {levelMeta.label}
                            </Badge>
                          ) : null}
                          {latencyTier ? (
                            <Badge variant="outline" className={latencyTier.badgeClass}>
                              {activeLog.response_time ?? 0} ms · {latencyTier.label}
                            </Badge>
                          ) : null}
                        </div>

                        <div className="text-base font-semibold">
                          {activeLog.summary || activeLog.operation_type || '未命名接口调用'}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={detailLoading}
                          onClick={handleCopyCurl}
                        >
                          <TerminalIcon data-icon="inline-start" />
                          复制 cURL
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={detailLoading}
                          onClick={handleDownloadJsonSnapshot}
                        >
                          <DownloadIcon data-icon="inline-start" />
                          导出快照
                        </Button>
                      </div>
                    </div>

                    <div className="flex flex-col gap-1 rounded-lg border bg-muted/40 px-3 py-2">
                      <div className="flex items-center justify-between gap-2">
                        <code className="break-all font-mono text-xs font-medium text-foreground">
                          {appendQueryParams(activeLog.path || '-', activeLog.query_params)}
                        </code>
                        {activeLog.path ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-sm"
                            className="size-6 shrink-0"
                            onClick={() => onCopyText?.(activeLog.path, '请求路径')}
                          >
                            <CopyIcon className="size-3.5" />
                            <span className="sr-only">复制路径</span>
                          </Button>
                        ) : null}
                      </div>
                      {activeLog.route_path && activeLog.route_path !== activeLog.path ? (
                        <div className="text-[11px] text-muted-foreground">
                          匹配路由模板：<span className="font-mono">{activeLog.route_path}</span>
                        </div>
                      ) : null}
                    </div>

                    {/* Quick Pivot Filter Chips */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          <FilterIcon className="size-3" />
                          联动追查：
                        </span>
                        {activeLog.username ? (
                          <button
                            type="button"
                            onClick={() => onApplyQuickFilter?.({ username: activeLog.username })}
                            className="rounded-md border bg-muted/30 px-2 py-0.5 text-xs text-muted-foreground transition-colors hover:border-border hover:text-foreground"
                          >
                            操作人: {activeLog.username}
                          </button>
                        ) : null}
                        {activeLog.user_uuid ? (
                          <button
                            type="button"
                            onClick={() => onApplyQuickFilter?.({ user_uuid: activeLog.user_uuid })}
                            className="rounded-md border bg-muted/30 px-2 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:border-border hover:text-foreground"
                          >
                            UID: {activeLog.user_uuid}
                          </button>
                        ) : null}
                        {activeLog.path ? (
                          <button
                            type="button"
                            onClick={() => onApplyQuickFilter?.({ path: activeLog.path })}
                            className="rounded-md border bg-muted/30 px-2 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:border-border hover:text-foreground"
                          >
                            同路径请求
                          </button>
                        ) : null}
                        {activeLog.ip_address ? (
                          <button
                            type="button"
                            onClick={() =>
                              onApplyQuickFilter?.({ ip_address: activeLog.ip_address })
                            }
                            className="rounded-md border bg-muted/30 px-2 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:border-border hover:text-foreground"
                          >
                            同来源 IP
                          </button>
                        ) : null}
                      </div>

                      {payloadMeta ? (
                        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted-foreground">
                          <span>Query {payloadMeta.query_param_count} 项</span>
                          <span>·</span>
                          <span>入参 {formatBytes(payloadMeta.request_body_bytes)}</span>
                          <span>·</span>
                          <span>响应 {formatBytes(payloadMeta.response_body_bytes)}</span>
                        </div>
                      ) : null}
                    </div>
                  </CardContent>
                </Card>

                {/* Automatic Error / Anomaly Diagnosis Banner */}
                {isAbnormal ? (
                  <Alert
                    className={cn(
                      Number(activeLog.status) >= 500
                        ? 'border-rose-500/35 bg-rose-500/10 text-rose-950 dark:text-rose-200'
                        : 'border-amber-500/35 bg-amber-500/10 text-amber-950 dark:text-amber-200',
                    )}
                  >
                    {Number(activeLog.status) >= 500 ? (
                      <AlertCircleIcon className="text-rose-600 dark:text-rose-400" />
                    ) : (
                      <AlertTriangleIcon className="text-amber-600 dark:text-amber-400" />
                    )}
                    <AlertTitle className="flex flex-wrap items-center gap-2">
                      <span>{diagnosis?.category || '异常响应诊断'}</span>
                      {activeLog.error_msg || diagnosis?.message ? (
                        <code className="rounded bg-background/70 px-2 py-0.5 font-mono text-xs font-semibold">
                          {activeLog.error_msg || diagnosis?.message}
                        </code>
                      ) : null}
                    </AlertTitle>
                    {diagnosis?.hint ? (
                      <AlertDescription className="opacity-85">{diagnosis.hint}</AlertDescription>
                    ) : null}
                  </Alert>
                ) : null}

                {/* Balanced 3-Column Horizontal Metadata Grid */}
                <div className="grid gap-3 lg:grid-cols-3">
                  <Card size="sm">
                    <CardContent className="flex flex-col gap-2 py-3">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
                        <UserIcon className="size-3.5" />
                        操作主体与网络来源
                      </div>
                      <MetaRow label="操作账号">
                        <span>{activeLog.username || 'system'}</span>
                      </MetaRow>
                      <MetaRow label="用户 UID">
                        {activeLog.user_uuid ? (
                          <button
                            type="button"
                            onClick={() => onCopyText?.(activeLog.user_uuid, '用户 UID')}
                            title={
                              activeLog.user_id
                                ? `内部 ID: #${activeLog.user_id}，点击复制用户 UID`
                                : '点击复制用户 UID'
                            }
                            className="inline-flex items-center gap-1 font-mono hover:text-primary"
                          >
                            <span>{activeLog.user_uuid}</span>
                            <CopyIcon className="size-3 opacity-60" />
                          </button>
                        ) : (
                          <span className="font-mono">
                            {activeLog.user_id ? `#${activeLog.user_id}` : '-'}
                          </span>
                        )}
                      </MetaRow>
                      <MetaRow label="客户端 IP">
                        <button
                          type="button"
                          onClick={() =>
                            activeLog.ip_address && onCopyText?.(activeLog.ip_address, '客户端 IP')
                          }
                          className="inline-flex items-center gap-1 font-mono hover:text-primary"
                        >
                          <span>{activeLog.ip_address || '-'}</span>
                          {activeLog.ip_address ? <CopyIcon className="size-3 opacity-60" /> : null}
                        </button>
                      </MetaRow>
                    </CardContent>
                  </Card>

                  <Card size="sm">
                    <CardContent className="flex flex-col gap-2 py-3">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
                        <WaypointsIcon className="size-3.5" />
                        业务归属与时间戳
                      </div>
                      <MetaRow label="所属模块">
                        <span>{activeLog.module || '基础模块'}</span>
                      </MetaRow>
                      <MetaRow label="操作类型">
                        <span>{activeLog.operation_type || '其他'}</span>
                      </MetaRow>
                      <MetaRow label="发生时间">
                        <span className="font-mono">{formatDateTime(activeLog.created_at)}</span>
                      </MetaRow>
                    </CardContent>
                  </Card>

                  <Card size="sm">
                    <CardContent className="flex flex-col gap-2 py-3">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
                        <LaptopIcon className="size-3.5" />
                        客户端环境与耗时水位
                      </div>
                      <MetaRow label="终端 / 系统">
                        <span>
                          {detailLoading && !clientInfo
                            ? '解析中...'
                            : `${clientInfo?.browser || '未知'} · ${clientInfo?.os || '未知系统'}`}
                        </span>
                      </MetaRow>
                      <div className="flex flex-col gap-1.5 pt-0.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-muted-foreground">响应耗时</span>
                          <span
                            className={cn(
                              'font-mono tabular-nums',
                              getLatencyClass(activeLog.response_time),
                            )}
                          >
                            {activeLog.response_time ?? 0} ms
                            {avgResponseTime > 0 ? (
                              <span className="ml-1 font-normal text-muted-foreground">
                                (均值 {avgResponseTime} ms)
                              </span>
                            ) : null}
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                          <div
                            className={cn(
                              'h-full rounded-full transition-all',
                              latencyTier?.barClass,
                            )}
                            style={{ width: `${latencyPercent}%` }}
                          />
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                </div>

                {/* 4 Inspector Tabs */}
                <Tabs defaultValue="request" className="flex flex-col gap-3.5">
                  <TabsList variant="line" className="w-full justify-start overflow-x-auto">
                    <TabsTrigger value="request" className="gap-1.5">
                      <span>请求载荷</span>
                      {queryEntries.length > 0 || activeLog.request_body ? (
                        <Badge variant="secondary" className="h-4 px-1.5 font-mono text-[10px]">
                          {queryEntries.length > 0 && activeLog.request_body
                            ? 'Query+Body'
                            : queryEntries.length > 0
                              ? `Query(${queryEntries.length})`
                              : 'Body'}
                        </Badge>
                      ) : null}
                    </TabsTrigger>

                    <TabsTrigger value="response" className="gap-1.5">
                      <span>响应结果</span>
                      {payloadMeta?.response_body_bytes ? (
                        <Badge variant="secondary" className="h-4 px-1.5 font-mono text-[10px]">
                          {formatBytes(payloadMeta.response_body_bytes)}
                        </Badge>
                      ) : null}
                    </TabsTrigger>

                    <TabsTrigger value="headers" className="gap-1.5">
                      <span>HTTP 头与 UA</span>
                      {requestHeaderEntries.length + responseHeaderEntries.length > 0 ? (
                        <Badge variant="secondary" className="h-4 px-1.5 font-mono text-[10px]">
                          {requestHeaderEntries.length + responseHeaderEntries.length}
                        </Badge>
                      ) : null}
                    </TabsTrigger>

                    <TabsTrigger value="timeline" className="gap-1.5">
                      <span>操作人轨迹</span>
                      {timelineLogs.length > 0 ? (
                        <Badge variant="secondary" className="h-4 px-1.5 font-mono text-[10px]">
                          {timelineLogs.length}
                        </Badge>
                      ) : null}
                    </TabsTrigger>
                  </TabsList>

                  {/* Tab 1: Separated Query Params + Request Body */}
                  <TabsContent value="request" className="mt-0">
                    {detailLoading &&
                    typeof activeLog.query_params === 'undefined' &&
                    typeof activeLog.request_body === 'undefined' ? (
                      <Skeleton className="h-48 w-full rounded-xl" />
                    ) : (
                      <div
                        className={cn(
                          'grid gap-4',
                          queryEntries.length > 0 &&
                            activeLog.request_body &&
                            'xl:grid-cols-[0.85fr_1.15fr]',
                        )}
                      >
                        <div className="flex flex-col gap-2">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-semibold text-muted-foreground">
                              URL Query 查询参数 ({queryEntries.length})
                            </span>
                            {queryEntries.length > 0 ? (
                              <button
                                type="button"
                                onClick={() =>
                                  onCopyText?.(
                                    JSON.stringify(activeLog.query_params, null, 2),
                                    'Query 参数',
                                  )
                                }
                                className="text-xs text-primary hover:underline"
                              >
                                复制 JSON
                              </button>
                            ) : null}
                          </div>
                          <KeyValueTable
                            entries={queryEntries}
                            emptyText="本次请求未携带 URL Query 查询参数"
                            onCopy={onCopyText}
                          />
                        </div>

                        <div className="flex flex-col gap-2">
                          <span className="text-xs font-semibold text-muted-foreground">
                            Request Body 请求体载荷（敏感凭证自动脱敏）
                          </span>
                          <JsonPayloadInspector
                            value={activeLog.request_body}
                            emptyText="本次请求未携带请求体（例如 GET / 无载荷请求）"
                            onCopy={onCopyText}
                            copyLabel="请求体"
                            expanded={expanded}
                          />
                        </div>
                      </div>
                    )}
                  </TabsContent>

                  {/* Tab 2: Response Body */}
                  <TabsContent value="response" className="mt-0">
                    {detailLoading && typeof activeLog.response_body === 'undefined' ? (
                      <Skeleton className="h-48 w-full rounded-xl" />
                    ) : (
                      <div className="flex flex-col gap-3">
                        {activeLog.response_body &&
                        typeof activeLog.response_body === 'object' &&
                        ('code' in activeLog.response_body || 'msg' in activeLog.response_body) ? (
                          <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/30 px-3 py-2 text-xs">
                            <span className="text-muted-foreground">业务响应摘要：</span>
                            {'code' in activeLog.response_body ? (
                              <Badge
                                variant="outline"
                                className={cn(
                                  'font-mono',
                                  getHttpStatusBadgeClass(activeLog.response_body.code),
                                )}
                              >
                                code: {String(activeLog.response_body.code)}
                              </Badge>
                            ) : null}
                            {activeLog.response_body.msg ? (
                              <span className="font-medium text-foreground">
                                {String(activeLog.response_body.msg)}
                              </span>
                            ) : null}
                          </div>
                        ) : null}

                        <JsonPayloadInspector
                          value={activeLog.response_body}
                          emptyText="无响应体快照"
                          onCopy={onCopyText}
                          copyLabel="响应体"
                          expanded={expanded}
                        />
                      </div>
                    )}
                  </TabsContent>

                  {/* Tab 3: Side-by-Side Request / Response Headers & Raw UA */}
                  <TabsContent value="headers" className="mt-0">
                    {detailLoading && typeof activeLog.request_headers === 'undefined' ? (
                      <Skeleton className="h-48 w-full rounded-xl" />
                    ) : (
                      <div className="flex flex-col gap-4">
                        <div className="grid gap-4 lg:grid-cols-2">
                          <div className="flex flex-col gap-2">
                            <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
                              <GlobeIcon className="size-3.5" />
                              请求头快照 ({requestHeaderEntries.length}，认证令牌存在性脱敏)
                            </div>
                            <KeyValueTable
                              entries={requestHeaderEntries}
                              emptyText="未采集到诊断请求头"
                              onCopy={onCopyText}
                            />
                          </div>

                          <div className="flex flex-col gap-2">
                            <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
                              <WaypointsIcon className="size-3.5" />
                              响应头快照 ({responseHeaderEntries.length})
                            </div>
                            <KeyValueTable
                              entries={responseHeaderEntries}
                              emptyText="未采集到诊断响应头"
                              onCopy={onCopyText}
                            />
                          </div>
                        </div>

                        <div className="flex flex-col gap-2">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-semibold text-muted-foreground">
                              原始 User-Agent 字符串
                            </span>
                            {activeLog.user_agent ? (
                              <button
                                type="button"
                                onClick={() => onCopyText?.(activeLog.user_agent, 'User-Agent')}
                                className="text-xs text-primary hover:underline"
                              >
                                复制
                              </button>
                            ) : null}
                          </div>
                          <div className="break-all rounded-lg border bg-muted/30 p-3 font-mono text-xs text-foreground">
                            {activeLog.user_agent || '暂无 User-Agent 信息'}
                          </div>
                        </div>
                      </div>
                    )}
                  </TabsContent>

                  {/* Tab 4: Operator Recent Timeline */}
                  <TabsContent value="timeline" className="mt-0">
                    {detailLoading && !activeLog.recent_actor_logs ? (
                      <Skeleton className="h-48 w-full rounded-xl" />
                    ) : timelineLogs.length > 0 ? (
                      <div className="flex flex-col gap-2">
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                          <HistoryIcon className="size-3.5" />
                          同一操作主体（{activeLog.username || activeLog.ip_address || 'system'}
                          ）近期的关联操作轨迹，点击可无缝切换查看详情：
                        </div>
                        <div className="grid gap-2 lg:grid-cols-2">
                          {timelineLogs.map((item) => {
                            const isCurrent = item.id === activeLog.id || item.is_current
                            return (
                              <button
                                key={item.id}
                                type="button"
                                disabled={isCurrent}
                                onClick={() => onSelectRelatedLog?.(item)}
                                className={cn(
                                  'flex flex-col gap-1.5 rounded-xl border p-3 text-left transition-colors',
                                  isCurrent
                                    ? 'border-primary bg-primary/5 ring-1 ring-primary/30'
                                    : 'hover:bg-muted/40',
                                )}
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="font-mono text-xs text-muted-foreground">
                                      #{item.id}
                                    </span>
                                    <Badge
                                      variant="outline"
                                      className={cn('font-mono', getMethodBadgeClass(item.method))}
                                    >
                                      {item.method}
                                    </Badge>
                                    <Badge
                                      variant="outline"
                                      className={cn(
                                        'font-mono',
                                        getHttpStatusBadgeClass(item.status),
                                      )}
                                    >
                                      {item.status}
                                    </Badge>
                                    <span className="text-xs font-medium text-foreground">
                                      {item.summary || item.operation_type || '-'}
                                    </span>
                                    {isCurrent ? (
                                      <Badge variant="default" className="h-4 px-1.5 text-[10px]">
                                        当前查看
                                      </Badge>
                                    ) : null}
                                  </div>
                                  <div className="flex items-center gap-2 font-mono text-xs text-muted-foreground">
                                    <span className={getLatencyClass(item.response_time)}>
                                      {item.response_time ?? 0} ms
                                    </span>
                                    <span>·</span>
                                    <span>
                                      <ClockIcon className="mr-1 inline size-3" />
                                      {formatDateTime(item.created_at)}
                                    </span>
                                  </div>
                                </div>
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <code className="font-mono text-xs text-muted-foreground">
                                    {item.path}
                                  </code>
                                  {item.error_msg ? (
                                    <span className="truncate text-xs text-rose-600 dark:text-rose-400">
                                      {item.error_msg}
                                    </span>
                                  ) : null}
                                </div>
                              </button>
                            )
                          })}
                        </div>
                      </div>
                    ) : (
                      <div className="rounded-lg border border-dashed bg-muted/20 py-8 text-center text-xs text-muted-foreground">
                        暂无该操作主体的其他关联记录
                      </div>
                    )}
                  </TabsContent>
                </Tabs>
              </div>
            </div>

            <div className="flex shrink-0 items-center justify-between border-t bg-muted/30 px-6 py-2.5 text-xs text-muted-foreground">
              <span>提示：使用键盘 ← / → 可快速翻阅本页上下条审计记录</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => onOpenChange?.(false)}
              >
                关闭
              </Button>
            </div>
          </>
        ) : (
          <Empty className="m-6 border bg-muted/20 py-10">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <InfoIcon />
              </EmptyMedia>
              <EmptyTitle>未选择日志记录</EmptyTitle>
            </EmptyHeader>
          </Empty>
        )}
      </DialogContent>
    </Dialog>
  )
}

export default AuditLogDetailDialog
