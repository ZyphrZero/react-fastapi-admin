import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ActivityIcon,
  ArrowRightIcon,
  ArrowUpRightIcon,
  RefreshCcwIcon,
  ShieldCheckIcon,
  UsersIcon,
  WaypointsIcon,
  WebhookIcon,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import api from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  EChart,
  createLinearGradient,
  escapeChartHtml,
  resolveCssColor,
  useChartThemeMode,
} from '@/components/ui/chart'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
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
import { getHttpStatusBadgeClass, getLatencyClass, getMethodBadgeClass } from '@/utils/httpMeta'
import { canAccessPath } from '@/utils/permission'
import { getStoredMenus, getStoredUserInfo } from '@/utils/session'

const statusDistributionStyleMap = {
  '2xx': {
    badgeVariant: 'secondary',
    color: 'var(--color-chart-2)',
  },
  '3xx': {
    badgeVariant: 'outline',
    color: 'var(--color-chart-4)',
  },
  '4xx': {
    badgeVariant: 'outline',
    color: 'var(--color-chart-5)',
  },
  '5xx': {
    badgeVariant: 'destructive',
    color: 'var(--destructive)',
  },
  other: {
    badgeVariant: 'outline',
    color: 'var(--color-chart-3)',
  },
}

const moduleActivityPalette = [
  'var(--color-chart-1)',
  'var(--color-chart-2)',
  'var(--color-chart-3)',
  'var(--color-chart-4)',
  'var(--color-chart-5)',
]

const formatShortDateLabel = (value) => {
  if (!value) {
    return '--'
  }

  const segments = String(value).split('-')
  if (segments.length === 3) {
    return `${segments[1]}/${segments[2]}`
  }

  return value
}

const truncateAxisLabel = (value, maxLength = 10) => {
  if (!value) {
    return '--'
  }

  const text = String(value)
  return text.length > maxLength ? `${text.slice(0, maxLength - 1)}…` : text
}

const DashboardSkeleton = () => (
  <div className="flex flex-col gap-5">
    <div className="flex flex-col gap-4 border-b pb-5 md:flex-row md:items-end md:justify-between">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="h-4 w-full max-w-md" />
      </div>
      <div className="flex flex-wrap gap-2">
        <Skeleton className="h-8 w-20 rounded-lg" />
        <Skeleton className="h-8 w-24 rounded-lg" />
        <Skeleton className="h-8 w-24 rounded-lg" />
        <Skeleton className="h-8 w-28 rounded-lg" />
      </div>
    </div>

    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 4 }).map((_, index) => (
        <Card key={`stat-skeleton-${index}`}>
          <CardHeader className="pb-0">
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-2">
                <Skeleton className="h-4 w-20" />
                <Skeleton className="h-8 w-20" />
              </div>
              <Skeleton className="size-9 rounded-lg" />
            </div>
          </CardHeader>
          <CardContent className="pt-0">
            <Skeleton className="h-4 w-24" />
          </CardContent>
        </Card>
      ))}
    </div>

    <Card>
      <CardHeader>
        <Skeleton className="h-5 w-28" />
        <Skeleton className="h-4 w-36" />
      </CardHeader>
      <CardContent className="flex flex-col gap-4 pt-0">
        <div className="grid gap-2 sm:grid-cols-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={`trend-meta-${index}`} className="h-16 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-80 rounded-xl" />
      </CardContent>
    </Card>

    <div className="grid gap-4 xl:grid-cols-2">
      {Array.from({ length: 2 }).map((_, index) => (
        <Card key={`chart-skeleton-${index}`}>
          <CardHeader>
            <Skeleton className="h-5 w-28" />
            <Skeleton className="h-4 w-40" />
          </CardHeader>
          <CardContent className="flex flex-col gap-4 pt-0">
            {Array.from({ length: 4 }).map((_, rowIndex) => (
              <div key={`chart-row-${index}-${rowIndex}`} className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-3">
                  <Skeleton className="h-4 w-24" />
                  <Skeleton className="h-4 w-12" />
                </div>
                <Skeleton className="h-2 rounded-full" />
              </div>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>

    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <div className="flex flex-col gap-1">
            <Skeleton className="h-5 w-24" />
            <Skeleton className="h-4 w-40" />
          </div>
          <Skeleton className="size-9 rounded-lg" />
        </div>
      </CardHeader>
      <CardContent className="pt-0">
        <div className="flex flex-col gap-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={`table-skeleton-${index}`} className="h-10 w-full rounded-xl" />
          ))}
        </div>
      </CardContent>
    </Card>
  </div>
)

const TrendLineChart = ({ items }) => {
  const themeMode = useChartThemeMode()

  const totalCount = items.reduce((sum, item) => sum + item.count, 0)
  const averageCount = items.length ? Math.round(totalCount / items.length) : 0
  const peakItem = items.reduce((currentPeak, item) => {
    if (!currentPeak || item.count > currentPeak.count) {
      return item
    }
    return currentPeak
  }, null)

  const option = useMemo(() => {
    if (!items.length) {
      return null
    }
    void themeMode

    const primaryColor = resolveCssColor('var(--chart-1)')
    const averageColor = resolveCssColor('var(--chart-4)')
    const mutedFg = resolveCssColor('var(--muted-foreground)')
    const fgColor = resolveCssColor('var(--foreground)')
    const borderColor = resolveCssColor('var(--border)')
    const popoverBg = resolveCssColor('var(--background)')

    return {
      animationDuration: 320,
      grid: { left: 40, right: 16, top: 18, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'none' },
        backgroundColor: popoverBg,
        borderColor,
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: fgColor, fontSize: 12 },
        formatter: (params) => {
          const point = Array.isArray(params) ? params[0] : params
          if (!point) return ''
          const rawItem = items[point.dataIndex]
          const dateLabel = escapeChartHtml(formatShortDateLabel(rawItem?.date))
          const value = escapeChartHtml(`${rawItem?.count ?? 0} 次`)
          return (
            `<div style="min-width:112px;display:grid;gap:4px;">` +
            `<div style="font-weight:500;">${dateLabel}</div>` +
            `<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;">` +
            `<span style="display:inline-flex;align-items:center;gap:6px;color:${mutedFg};">` +
            `<span style="width:4px;height:10px;border-radius:2px;background:${primaryColor};display:inline-block;"></span>操作量` +
            `</span>` +
            `<span style="font-weight:600;font-variant-numeric:tabular-nums;">${value}</span>` +
            `</div></div>`
          )
        },
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: items.map((item) => formatShortDateLabel(item.date)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: mutedFg, fontSize: 12, margin: 10 },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: mutedFg, fontSize: 12 },
        splitLine: { lineStyle: { color: borderColor, opacity: 0.55 } },
      },
      series: [
        {
          name: '操作量',
          type: 'line',
          smooth: 0.35,
          symbol: 'circle',
          symbolSize: 6,
          data: items.map((item) => item.count),
          lineStyle: { width: 2.5, color: primaryColor },
          itemStyle: { color: primaryColor, borderWidth: 0 },
          emphasis: { scale: 1.5 },
          areaStyle: {
            color: createLinearGradient(
              resolveCssColor('var(--chart-1)', 0.28),
              resolveCssColor('var(--chart-1)', 0.04),
            ),
          },
          markLine:
            averageCount > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  label: { show: false },
                  lineStyle: { color: averageColor, type: [4, 4], width: 1.25 },
                  data: [{ yAxis: averageCount }],
                }
              : undefined,
        },
      ],
    }
  }, [averageCount, items, themeMode])

  if (!items.length) {
    return (
      <Empty className="border bg-muted/20 py-10">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <WaypointsIcon />
          </EmptyMedia>
          <EmptyTitle>暂无趋势数据</EmptyTitle>
          <EmptyDescription>最近 7 天还没有可展示的操作趋势。</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return (
    <div className="flex h-full w-full flex-col gap-4">
      <div className="grid gap-2 sm:grid-cols-3">
        <div className="rounded-xl border bg-muted/20 p-3">
          <div className="text-xs text-muted-foreground">7 天累计</div>
          <div className="mt-1 text-2xl font-semibold">{totalCount}</div>
          <div className="text-xs text-muted-foreground">最近一周总操作量</div>
        </div>
        <div className="rounded-xl border bg-muted/20 p-3">
          <div className="text-xs text-muted-foreground">日均操作</div>
          <div className="mt-1 text-2xl font-semibold">{averageCount}</div>
          <div className="text-xs text-muted-foreground">平均每日请求次数</div>
        </div>
        <div className="rounded-xl border bg-muted/20 p-3">
          <div className="text-xs text-muted-foreground">峰值日期</div>
          <div className="mt-1 text-2xl font-semibold">
            {peakItem ? formatShortDateLabel(peakItem.date) : '--'}
          </div>
          <div className="text-xs text-muted-foreground">
            {peakItem ? `${peakItem.count} 次操作` : '暂无数据'}
          </div>
        </div>
      </div>

      <EChart
        option={option}
        className="h-72 w-full flex-1 rounded-xl border bg-muted/10 p-4 xl:min-h-80"
      />
    </div>
  )
}

const DistributionChart = ({
  items,
  emptyIcon: EmptyIcon,
  emptyTitle,
  emptyDescription,
  colorResolver,
  countSuffix = '次',
}) => {
  const themeMode = useChartThemeMode()

  const option = useMemo(() => {
    if (!items.length) {
      return null
    }
    void themeMode

    const mutedFg = resolveCssColor('var(--muted-foreground)')
    const fgColor = resolveCssColor('var(--foreground)')
    const borderColor = resolveCssColor('var(--border)')
    const popoverBg = resolveCssColor('var(--background)')

    const resolvedItems = items.map((item, index) => ({
      ...item,
      resolvedColor: resolveCssColor(
        colorResolver?.(item, index) || moduleActivityPalette[index % moduleActivityPalette.length],
      ),
      shortLabel: truncateAxisLabel(item.label),
    }))

    return {
      animationDuration: 320,
      grid: { left: 102, right: 42, top: 8, bottom: 8 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'none' },
        backgroundColor: popoverBg,
        borderColor,
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: fgColor, fontSize: 12 },
        formatter: (params) => {
          const point = Array.isArray(params) ? params[0] : params
          if (!point) return ''
          const rawItem = resolvedItems[point.dataIndex]
          const fullLabel = escapeChartHtml(rawItem?.label || '--')
          const detail = escapeChartHtml(
            `${rawItem?.count ?? 0} ${countSuffix} · 占比 ${rawItem?.share ?? 0}%`,
          )
          return (
            `<div style="min-width:128px;display:grid;gap:4px;">` +
            `<div style="font-weight:500;">${fullLabel}</div>` +
            `<div style="color:${mutedFg};font-variant-numeric:tabular-nums;">${detail}</div>` +
            `</div>`
          )
        },
      },
      xAxis: {
        type: 'value',
        show: false,
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: resolvedItems.map((item) => item.shortLabel),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: mutedFg, fontSize: 12, width: 92, overflow: 'truncate' },
      },
      series: [
        {
          name: '记录数',
          type: 'bar',
          barWidth: 22,
          data: resolvedItems.map((item) => ({
            value: item.count,
            itemStyle: {
              color: item.resolvedColor,
              borderRadius: 8,
            },
          })),
          label: {
            show: true,
            position: 'right',
            distance: 10,
            color: fgColor,
            fontSize: 12,
            fontWeight: 500,
          },
        },
      ],
    }
  }, [colorResolver, countSuffix, items, themeMode])

  if (!items.length) {
    return (
      <Empty className="border bg-muted/20 py-10">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <EmptyIcon />
          </EmptyMedia>
          <EmptyTitle>{emptyTitle}</EmptyTitle>
          <EmptyDescription>{emptyDescription}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return <EChart option={option} className="h-80 w-full" />
}

const Dashboard = () => {
  const [loading, setLoading] = useState(false)
  const [overview, setOverview] = useState(null)
  const navigate = useNavigate()
  const { handleError } = useErrorHandler()

  const storedUserInfo = getStoredUserInfo()
  const storedMenus = getStoredMenus()
  const canNavigateTo = (targetPath) =>
    Boolean(storedUserInfo?.is_superuser || canAccessPath(targetPath, storedMenus))

  const loadOverview = useCallback(async () => {
    setLoading(true)
    try {
      const response = await api.auth.getOverview()
      setOverview(response.data || null)
    } catch (error) {
      handleError(error, '获取工作台概览数据失败')
    } finally {
      setLoading(false)
    }
  }, [handleError])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (!active) return
      void loadOverview()
    })

    return () => {
      active = false
    }
  }, [loadOverview])

  const summary = overview?.summary || {}
  const system = overview?.system || {}
  const charts = overview?.charts || {}
  const auditTrend = overview?.audit_trend || []
  const recentActivities = overview?.recent_activities || []
  const moduleActivity = (charts.module_activity || []).map((item, index) => ({
    ...item,
    color: moduleActivityPalette[index % moduleActivityPalette.length],
  }))
  const statusDistribution = (charts.status_distribution || []).map((item) => ({
    ...item,
    badgeVariant: statusDistributionStyleMap[item.key]?.badgeVariant || 'outline',
    color: statusDistributionStyleMap[item.key]?.color || 'var(--color-chart-2)',
  }))
  const environment = system.environment || ''
  const environmentVariant =
    String(environment).toLowerCase() === 'prod' ? 'destructive' : 'secondary'
  const chartActivityTotal = moduleActivity.reduce((sum, item) => sum + item.count, 0)

  const statistics = [
    {
      key: 'users',
      title: '用户总数',
      value: summary.user_total || 0,
      extra: `启用 ${summary.active_user_total || 0} 人`,
      icon: UsersIcon,
      href: '/system/users',
    },
    {
      key: 'roles',
      title: '角色数量',
      value: summary.role_total || 0,
      extra: 'RBAC 权限角色池',
      icon: ShieldCheckIcon,
      href: '/system/roles',
    },
    {
      key: 'apis',
      title: 'API 数量',
      value: summary.api_total || 0,
      extra: '受控接口元数据',
      icon: WebhookIcon,
      href: '/system/apis',
    },
    {
      key: 'audits',
      title: '今日操作',
      value: summary.today_audit_total || 0,
      extra: '今日累计审计记录',
      icon: ActivityIcon,
      href: '/system/audit',
    },
  ]

  if (loading && !overview) {
    return <DashboardSkeleton />
  }

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-4 border-b pb-5 md:flex-row md:items-end md:justify-between">
        <div className="flex flex-col gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">
            {system.app_title || 'React FastAPI Admin'}
          </h1>
          <p className="text-sm text-muted-foreground">
            系统概览、运行状态、分布图表和最近操作都集中在这里，便于快速判断当前活跃度。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {environment ? <Badge variant={environmentVariant}>环境 {environment}</Badge> : null}
          <Badge variant="outline">版本 {system.version || '0.0.0'}</Badge>
          {system.database ? <Badge variant="outline">数据库 {system.database}</Badge> : null}
          <Button
            variant="outline"
            size="sm"
            disabled={loading}
            onClick={() => void loadOverview()}
          >
            <RefreshCcwIcon
              data-icon="inline-start"
              className={cn('size-3.5', loading && 'animate-spin')}
            />
            刷新
          </Button>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {statistics.map((item) => {
          const MetricIcon = item.icon
          const clickable = canNavigateTo(item.href)

          return (
            <Card
              key={item.key}
              onClick={clickable ? () => navigate(item.href) : undefined}
              className={cn(
                'transition-colors',
                clickable && 'group cursor-pointer hover:border-primary/40 hover:bg-muted/20',
              )}
            >
              <CardHeader className="pb-0">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex flex-col gap-2">
                    <CardDescription className="flex items-center gap-1">
                      <span>{item.title}</span>
                      {clickable ? (
                        <ArrowUpRightIcon className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
                      ) : null}
                    </CardDescription>
                    <CardTitle className="text-2xl tabular-nums">{item.value}</CardTitle>
                  </div>
                  <div className="flex size-9 items-center justify-center rounded-lg bg-muted text-muted-foreground transition-colors group-hover:bg-primary/10 group-hover:text-primary">
                    <MetricIcon />
                  </div>
                </div>
              </CardHeader>
              <CardContent className="pt-0">
                <p className="text-sm text-muted-foreground">{item.extra}</p>
              </CardContent>
            </Card>
          )
        })}
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <CardTitle>近 7 天操作趋势</CardTitle>
              <CardDescription>使用折线展示最近一周的审计活跃度</CardDescription>
            </div>
            <div className="flex size-9 items-center justify-center rounded-lg bg-muted text-muted-foreground">
              <WaypointsIcon />
            </div>
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <TrendLineChart items={auditTrend} />
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-3">
              <div className="flex flex-col gap-1">
                <CardTitle>模块活跃分布</CardTitle>
                <CardDescription>
                  {chartActivityTotal
                    ? `最近 7 天共 ${chartActivityTotal} 条审计记录`
                    : '最近一周模块热度'}
                </CardDescription>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                <WebhookIcon />
              </div>
            </div>
          </CardHeader>
          <CardContent className="pt-0">
            <DistributionChart
              items={moduleActivity}
              emptyIcon={WebhookIcon}
              emptyTitle="暂无模块分布"
              emptyDescription="最近一周还没有可用于统计的模块活跃数据。"
              colorResolver={(item) => item.color}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-3">
              <div className="flex flex-col gap-1">
                <CardTitle>状态码分布</CardTitle>
                <CardDescription>观察成功、异常和服务错误的占比变化</CardDescription>
              </div>
              <div className="flex size-9 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                <ShieldCheckIcon />
              </div>
            </div>
          </CardHeader>
          <CardContent className="pt-0">
            <DistributionChart
              items={statusDistribution}
              emptyIcon={ShieldCheckIcon}
              emptyTitle="暂无状态分布"
              emptyDescription="最近一周还没有可展示的状态码统计。"
              colorResolver={(item) => item.color}
            />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <CardTitle>最近操作</CardTitle>
              <CardDescription>最新系统审计轨迹与接口响应概况</CardDescription>
            </div>
            <div className="flex items-center gap-2">
              {canNavigateTo('/system/audit') ? (
                <Button variant="outline" size="sm" onClick={() => navigate('/system/audit')}>
                  查看全部审计日志
                  <ArrowRightIcon data-icon="inline-end" className="size-3.5" />
                </Button>
              ) : (
                <div className="flex size-9 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                  <ActivityIcon />
                </div>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          {recentActivities.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-16">ID</TableHead>
                  <TableHead>用户</TableHead>
                  <TableHead>模块</TableHead>
                  <TableHead>操作与接口</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>耗时</TableHead>
                  <TableHead>时间</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {recentActivities.slice(0, 8).map((activity) => (
                  <TableRow key={activity.id}>
                    <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                      #{activity.id}
                    </TableCell>
                    <TableCell className="font-medium">{activity.username || 'system'}</TableCell>
                    <TableCell>
                      <Badge variant="outline">{activity.module || '基础模块'}</Badge>
                    </TableCell>
                    <TableCell className="max-w-[24rem]">
                      <div className="flex flex-col gap-1">
                        <span className="truncate font-medium">{activity.action}</span>
                        {activity.path ? (
                          <div className="flex items-center gap-1.5">
                            {activity.method ? (
                              <Badge
                                variant="outline"
                                className={cn(
                                  'px-1.5 py-0 font-mono text-[10px]',
                                  getMethodBadgeClass(activity.method),
                                )}
                              >
                                {activity.method}
                              </Badge>
                            ) : null}
                            <code className="truncate font-mono text-xs text-muted-foreground">
                              {activity.path}
                            </code>
                          </div>
                        ) : null}
                      </div>
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={cn(
                          'font-mono text-xs',
                          getHttpStatusBadgeClass(activity.status),
                        )}
                      >
                        {activity.status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <span
                        className={cn(
                          'whitespace-nowrap font-mono text-xs tabular-nums',
                          getLatencyClass(activity.response_time),
                        )}
                      >
                        {activity.response_time ?? 0} ms
                      </span>
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                      {activity.created_at || '-'}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <Empty className="border bg-muted/20 py-8">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <ActivityIcon />
                </EmptyMedia>
                <EmptyTitle>暂无操作记录</EmptyTitle>
                <EmptyDescription>
                  最近活动列表为空，说明当前环境还没有新的审计数据。
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export default Dashboard
