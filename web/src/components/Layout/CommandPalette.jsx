import { createElement, useEffect, useMemo, useRef, useState } from 'react'
import {
  CheckIcon,
  CornerDownLeftIcon,
  LaptopMinimalIcon,
  LayersIcon,
  LogOutIcon,
  MoonStarIcon,
  PanelLeftIcon,
  RefreshCcwIcon,
  SearchIcon,
  SunIcon,
  XCircleIcon,
  XIcon,
} from 'lucide-react'

import { useTheme } from '@/components/theme-provider'
import { Badge } from '@/components/ui/badge'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

import {
  ROUTE_SEARCH_KEYWORDS,
  flattenLeafMenuItems,
  getMenuIconComponent,
  isMacPlatform,
} from './navUtils'

const matchesQuery = (item, normalizedQuery) => {
  if (!normalizedQuery) {
    return true
  }

  const haystacks = [item.label, item.description, item.groupTitle, ...(item.keywords || [])]
    .filter(Boolean)
    .map((text) => String(text).toLowerCase())

  return normalizedQuery
    .split(/\s+/)
    .filter(Boolean)
    .every((token) => haystacks.some((text) => text.includes(token)))
}

const CommandPalette = ({
  open,
  onOpenChange,
  menuItems,
  userInfo,
  currentPath,
  sidebarOpen,
  tabsCount,
  hasClosableTabs,
  onNavigate,
  onToggleSidebar,
  onRefresh,
  onCloseOtherTabs,
  onCloseAllTabs,
  onLogout,
}) => {
  const { theme, setTheme } = useTheme()
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef(null)
  const itemRefs = useRef(new Map())
  const isMac = isMacPlatform()

  const handleOpenChange = (nextOpen) => {
    if (!nextOpen) {
      setQuery('')
      setActiveIndex(0)
    }
    onOpenChange(nextOpen)
  }

  useEffect(() => {
    if (!open) {
      return undefined
    }

    const frameId = window.requestAnimationFrame(() => {
      inputRef.current?.focus()
    })

    return () => window.cancelAnimationFrame(frameId)
  }, [open])

  const groupedCommands = useMemo(() => {
    const leafMenus = flattenLeafMenuItems(menuItems)
    const seenPaths = new Set()
    const pageCommands = []

    const pushPage = (entry) => {
      if (seenPaths.has(entry.path)) {
        return
      }
      seenPaths.add(entry.path)
      const IconComponent = getMenuIconComponent(entry.icon, entry.path)
      pageCommands.push({
        id: `nav:${entry.path}`,
        groupTitle: '页面导航',
        label: entry.label,
        description: entry.groupPath ? `${entry.groupPath} · ${entry.path}` : entry.path,
        icon: IconComponent,
        isCurrent: currentPath === entry.path,
        keywords: [entry.path, entry.groupPath, ...(entry.keywords || [])],
        onSelect: () => onNavigate(entry.path, entry.label),
      })
    }

    leafMenus.forEach(pushPage)

    pushPage({
      path: '/profile',
      label: '个人中心',
      icon: 'profile',
      groupPath: '账户',
      keywords: ROUTE_SEARCH_KEYWORDS['/profile'],
    })

    if (userInfo?.is_superuser) {
      pushPage({
        path: '/system/settings',
        label: '系统设置',
        icon: 'settings',
        groupPath: '偏好配置',
        keywords: ROUTE_SEARCH_KEYWORDS['/system/settings'],
      })
    }

    const themeCommands = [
      {
        id: 'theme:light',
        groupTitle: '外观主题',
        label: '切换为浅色模式',
        description: '明亮清透的工作台外观',
        icon: SunIcon,
        isSelected: theme === 'light',
        keywords: ['theme', 'light', 'bright', '浅色', '日间', '亮色', '主题'],
        onSelect: () => setTheme('light'),
      },
      {
        id: 'theme:dark',
        groupTitle: '外观主题',
        label: '切换为深色模式',
        description: '低眩光夜间护眼外观',
        icon: MoonStarIcon,
        isSelected: theme === 'dark',
        keywords: ['theme', 'dark', 'night', '深色', '暗色', '夜间', '主题'],
        onSelect: () => setTheme('dark'),
      },
      {
        id: 'theme:system',
        groupTitle: '外观主题',
        label: '主题跟随系统',
        description: '自动同步操作系统外观偏好',
        icon: LaptopMinimalIcon,
        isSelected: theme === 'system',
        keywords: ['theme', 'system', 'auto', '跟随系统', '自动', '主题'],
        onSelect: () => setTheme('system'),
      },
    ]

    const actionCommands = [
      {
        id: 'action:toggle-sidebar',
        groupTitle: '快捷操作',
        label: sidebarOpen ? '收起侧边栏为图标模式' : '展开左侧导航栏',
        description: '快速切换导航栏展示密度',
        shortcut: isMac ? '⌘B' : 'Ctrl+B',
        icon: PanelLeftIcon,
        keywords: ['sidebar', 'collapse', 'expand', 'menu', '侧边栏', '折叠', '展开'],
        onSelect: () => onToggleSidebar(),
      },
      {
        id: 'action:refresh',
        groupTitle: '快捷操作',
        label: '刷新当前页面',
        description: '重新加载当前视图数据',
        icon: RefreshCcwIcon,
        keywords: ['refresh', 'reload', '刷新', '重载'],
        onSelect: () => onRefresh(),
      },
    ]

    if (tabsCount > 2 || (hasClosableTabs && tabsCount > 1 && currentPath !== '/dashboard')) {
      actionCommands.push({
        id: 'action:close-other-tabs',
        groupTitle: '快捷操作',
        label: '关闭其他标签页',
        description: '仅保留工作台和当前页面',
        icon: LayersIcon,
        keywords: ['tab', 'close', 'other', '关闭其他', '标签页'],
        onSelect: () => onCloseOtherTabs(),
      })
    }

    if (hasClosableTabs) {
      actionCommands.push({
        id: 'action:close-all-tabs',
        groupTitle: '快捷操作',
        label: '关闭全部标签页',
        description: '关闭所有可关闭标签并返回工作台',
        icon: XCircleIcon,
        keywords: ['tab', 'close', 'all', '关闭全部', '清空标签'],
        onSelect: () => onCloseAllTabs(),
      })
    }

    actionCommands.push({
      id: 'action:logout',
      groupTitle: '快捷操作',
      label: '退出登录',
      description: '安全注销当前账户会话',
      icon: LogOutIcon,
      destructive: true,
      keywords: ['logout', 'signout', 'exit', '退出', '注销', '登出'],
      onSelect: () => void onLogout(),
    })

    const normalizedQuery = query.trim().toLowerCase()

    return [
      {
        title: '页面导航',
        items: pageCommands.filter((item) => matchesQuery(item, normalizedQuery)),
      },
      {
        title: '外观主题',
        items: themeCommands.filter((item) => matchesQuery(item, normalizedQuery)),
      },
      {
        title: '快捷操作',
        items: actionCommands.filter((item) => matchesQuery(item, normalizedQuery)),
      },
    ].filter((group) => group.items.length > 0)
  }, [
    currentPath,
    hasClosableTabs,
    isMac,
    menuItems,
    onCloseAllTabs,
    onCloseOtherTabs,
    onLogout,
    onNavigate,
    onRefresh,
    onToggleSidebar,
    query,
    setTheme,
    sidebarOpen,
    tabsCount,
    theme,
    userInfo?.is_superuser,
  ])

  const flatCommands = useMemo(
    () => groupedCommands.flatMap((group) => group.items),
    [groupedCommands],
  )

  const clampedActiveIndex =
    flatCommands.length === 0 ? 0 : Math.min(activeIndex, flatCommands.length - 1)

  useEffect(() => {
    const activeCommand = flatCommands[clampedActiveIndex]
    if (!activeCommand) {
      return
    }

    const node = itemRefs.current.get(activeCommand.id)
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ block: 'nearest' })
    }
  }, [clampedActiveIndex, flatCommands])

  const executeCommand = (command) => {
    if (!command) {
      return
    }
    handleOpenChange(false)
    command.onSelect()
  }

  const handleKeyDown = (event) => {
    if (flatCommands.length === 0) {
      return
    }

    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((current) => (current + 1) % flatCommands.length)
      return
    }

    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((current) => (current - 1 + flatCommands.length) % flatCommands.length)
      return
    }

    if (event.key === 'Enter') {
      event.preventDefault()
      executeCommand(flatCommands[clampedActiveIndex])
    }
  }

  let runningIndex = -1

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent
        showCloseButton={false}
        onKeyDown={handleKeyDown}
        className="top-[16%] translate-y-0 gap-0 overflow-hidden rounded-2xl p-0 shadow-2xl ring-1 ring-border sm:max-w-[540px]"
      >
        <DialogTitle className="sr-only">快捷命令面板</DialogTitle>
        <DialogDescription className="sr-only">
          输入关键词搜索可访问的页面、切换界面主题或执行导航快捷操作。
        </DialogDescription>

        <div className="flex items-center gap-2.5 border-b border-border/80 px-4 py-3">
          <SearchIcon className="size-4 shrink-0 text-muted-foreground" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setActiveIndex(0)
            }}
            placeholder="输入页面名称、路由或命令..."
            aria-label="搜索命令或页面"
            className="h-6 flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
          />
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery('')
                setActiveIndex(0)
                inputRef.current?.focus()
              }}
              aria-label="清空搜索词"
              className="flex size-5 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <XIcon className="size-3.5" />
            </button>
          ) : null}
          <kbd className="hidden rounded-md border border-border/80 bg-muted/60 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block">
            ESC
          </kbd>
        </div>

        <div
          role="listbox"
          aria-label="命令建议列表"
          className="max-h-[min(380px,56vh)] overflow-y-auto p-2"
        >
          {groupedCommands.length > 0 ? (
            <div className="flex flex-col gap-2">
              {groupedCommands.map((group) => (
                <div key={group.title} className="flex flex-col gap-0.5">
                  <div className="px-2.5 py-1 text-[11px] font-medium tracking-wider text-muted-foreground/80">
                    {group.title}
                  </div>
                  {group.items.map((item) => {
                    runningIndex += 1
                    const currentItemIndex = runningIndex
                    const isHighlighted = currentItemIndex === clampedActiveIndex

                    return (
                      <button
                        key={item.id}
                        ref={(node) => {
                          if (node) {
                            itemRefs.current.set(item.id, node)
                          } else {
                            itemRefs.current.delete(item.id)
                          }
                        }}
                        type="button"
                        role="option"
                        aria-selected={isHighlighted}
                        onMouseEnter={() => setActiveIndex(currentItemIndex)}
                        onClick={() => executeCommand(item)}
                        className={cn(
                          'flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors',
                          isHighlighted
                            ? item.destructive
                              ? 'bg-destructive/12 text-destructive'
                              : 'bg-accent text-accent-foreground'
                            : item.destructive
                              ? 'text-destructive/90 hover:bg-destructive/10'
                              : 'text-foreground hover:bg-accent/60',
                        )}
                      >
                        <div
                          className={cn(
                            'flex size-8 shrink-0 items-center justify-center rounded-lg border transition-colors',
                            isHighlighted
                              ? item.destructive
                                ? 'border-destructive/25 bg-destructive/10 text-destructive'
                                : 'border-border/80 bg-background text-foreground shadow-2xs'
                              : 'border-border/60 bg-muted/40 text-muted-foreground',
                          )}
                        >
                          {createElement(item.icon, { className: 'size-4' })}
                        </div>

                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-sm font-medium">{item.label}</span>
                            {item.isCurrent ? (
                              <Badge variant="secondary" className="h-4.5 px-1.5 text-[10px]">
                                当前页
                              </Badge>
                            ) : null}
                          </div>
                          {item.description ? (
                            <p className="truncate text-xs text-muted-foreground">
                              {item.description}
                            </p>
                          ) : null}
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {item.isSelected ? (
                            <CheckIcon className="size-4 text-foreground" />
                          ) : null}
                          {item.shortcut ? (
                            <kbd className="rounded-md border border-border/80 bg-background/80 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                              {item.shortcut}
                            </kbd>
                          ) : isHighlighted ? (
                            <CornerDownLeftIcon className="size-3.5 text-muted-foreground" />
                          ) : null}
                        </div>
                      </button>
                    )
                  })}
                </div>
              ))}
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-center">
              <div className="flex size-10 items-center justify-center rounded-xl bg-muted text-muted-foreground">
                <SearchIcon className="size-4" />
              </div>
              <p className="text-sm font-medium text-foreground">未找到匹配的页面或命令</p>
              <p className="text-xs text-muted-foreground">
                试试输入「用户」「角色」「日志」「深色」或路由路径
              </p>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-border/75 bg-muted/30 px-4 py-2 text-[11px] text-muted-foreground">
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1">
              <kbd className="rounded border border-border/80 bg-background px-1 font-mono text-[10px]">
                ↑↓
              </kbd>
              选择
            </span>
            <span className="inline-flex items-center gap-1">
              <kbd className="rounded border border-border/80 bg-background px-1 font-mono text-[10px]">
                ↵
              </kbd>
              执行
            </span>
            <span className="hidden items-center gap-1 sm:inline-flex">
              <kbd className="rounded border border-border/80 bg-background px-1 font-mono text-[10px]">
                ESC
              </kbd>
              关闭
            </span>
          </div>
          <span className="tabular-nums">{flatCommands.length} 项结果</span>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export default CommandPalette
