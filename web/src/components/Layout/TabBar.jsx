import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowLeftToLineIcon,
  ArrowRightToLineIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  LayersIcon,
  RefreshCcwIcon,
  XCircleIcon,
  XIcon,
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'

import { NavIcon } from './navUtils'

const TabBar = ({
  tabs,
  activeTab,
  iconMap,
  onSelectTab,
  onRemoveTab,
  onCloseOtherTabs,
  onCloseLeftTabs,
  onCloseRightTabs,
  onCloseAllTabs,
  onRefresh,
}) => {
  const scrollContainerRef = useRef(null)
  const tabElementRefs = useRef(new Map())
  const contextMenuRef = useRef(null)

  const [scrollState, setScrollState] = useState({
    canScrollLeft: false,
    canScrollRight: false,
  })
  const [contextMenu, setContextMenu] = useState(null)

  const updateScrollButtons = useCallback(() => {
    const container = scrollContainerRef.current
    if (!container) {
      return
    }

    const { scrollLeft, scrollWidth, clientWidth } = container
    const nextCanLeft = scrollLeft > 4
    const nextCanRight = scrollLeft + clientWidth < scrollWidth - 4

    setScrollState((current) =>
      current.canScrollLeft === nextCanLeft && current.canScrollRight === nextCanRight
        ? current
        : { canScrollLeft: nextCanLeft, canScrollRight: nextCanRight },
    )
  }, [])

  useEffect(() => {
    const container = scrollContainerRef.current
    if (!container) {
      return undefined
    }

    updateScrollButtons()

    const handleScroll = () => updateScrollButtons()
    container.addEventListener('scroll', handleScroll, { passive: true })

    let resizeObserver
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(updateScrollButtons)
      resizeObserver.observe(container)
    }

    window.addEventListener('resize', updateScrollButtons)

    return () => {
      container.removeEventListener('scroll', handleScroll)
      window.removeEventListener('resize', updateScrollButtons)
      resizeObserver?.disconnect()
    }
  }, [tabs.length, updateScrollButtons])

  useEffect(() => {
    const activeNode = tabElementRefs.current.get(activeTab)
    if (activeNode && typeof activeNode.scrollIntoView === 'function') {
      activeNode.scrollIntoView({
        behavior: 'smooth',
        inline: 'nearest',
        block: 'nearest',
      })
    }
  }, [activeTab, tabs.length])

  useEffect(() => {
    if (!contextMenu) {
      return undefined
    }

    const handleClose = () => setContextMenu(null)
    const handlePointerDown = (event) => {
      if (contextMenuRef.current && !contextMenuRef.current.contains(event.target)) {
        setContextMenu(null)
      }
    }
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setContextMenu(null)
      }
    }

    window.addEventListener('mousedown', handlePointerDown)
    window.addEventListener('scroll', handleClose, true)
    window.addEventListener('resize', handleClose)
    window.addEventListener('keydown', handleKeyDown)

    return () => {
      window.removeEventListener('mousedown', handlePointerDown)
      window.removeEventListener('scroll', handleClose, true)
      window.removeEventListener('resize', handleClose)
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [contextMenu])

  const scrollTabsBy = (delta) => {
    scrollContainerRef.current?.scrollBy({
      left: delta,
      behavior: 'smooth',
    })
  }

  const getTabCapabilities = (targetKey) => {
    const targetIndex = tabs.findIndex((tab) => tab.key === targetKey)
    const targetTab = targetIndex >= 0 ? tabs[targetIndex] : null

    const hasClosableAny = tabs.some((tab) => tab.closable)
    const hasClosableOthers = tabs.some((tab) => tab.closable && tab.key !== targetKey)
    const hasClosableLeft =
      targetIndex > 0 && tabs.slice(0, targetIndex).some((tab) => tab.closable)
    const hasClosableRight =
      targetIndex >= 0 && tabs.slice(targetIndex + 1).some((tab) => tab.closable)

    return {
      canCloseSelf: Boolean(targetTab?.closable),
      hasClosableAny,
      hasClosableOthers,
      hasClosableLeft,
      hasClosableRight,
    }
  }

  const activeCapabilities = getTabCapabilities(activeTab)
  const contextCapabilities = contextMenu ? getTabCapabilities(contextMenu.tabKey) : null

  const handleOpenContextMenu = (event, tabKey) => {
    event.preventDefault()
    const menuWidth = 176
    const menuHeight = 232
    const x = Math.min(event.clientX, window.innerWidth - menuWidth - 8)
    const y = Math.min(event.clientY, window.innerHeight - menuHeight - 8)
    setContextMenu({ tabKey, x: Math.max(8, x), y: Math.max(8, y) })
  }

  return (
    <div className="sticky top-13 z-10 flex h-9.5 shrink-0 items-center border-b border-border/70 bg-muted/25 backdrop-blur-md supports-[backdrop-filter]:bg-muted/20">
      <div className="relative flex min-w-0 flex-1 items-center">
        {scrollState.canScrollLeft ? (
          <div className="flex shrink-0 items-center border-r border-border/60 bg-background/70 px-1">
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              onClick={() => scrollTabsBy(-180)}
              aria-label="向左滚动标签页"
              className="size-6 rounded-md text-muted-foreground hover:text-foreground"
            >
              <ChevronLeftIcon className="size-3.5" />
            </Button>
          </div>
        ) : null}

        <div
          ref={scrollContainerRef}
          role="tablist"
          aria-label="已打开页面"
          className="no-scrollbar flex flex-1 items-center gap-1 overflow-x-auto px-3 py-1 lg:px-5"
        >
          {tabs.map((tab) => {
            const isActive = activeTab === tab.key

            return (
              <div
                key={tab.key}
                ref={(node) => {
                  if (node) {
                    tabElementRefs.current.set(tab.key, node)
                  } else {
                    tabElementRefs.current.delete(tab.key)
                  }
                }}
                role="tab"
                aria-selected={isActive}
                onContextMenu={(event) => handleOpenContextMenu(event, tab.key)}
                onAuxClick={(event) => {
                  if (event.button === 1 && tab.closable) {
                    event.preventDefault()
                    onRemoveTab(tab.key)
                  }
                }}
                className={cn(
                  'group/tab relative flex h-7 max-w-44 shrink-0 items-center rounded-md transition-all select-none',
                  isActive
                    ? 'bg-background text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)] ring-1 ring-border/75 dark:bg-card dark:ring-white/10'
                    : 'text-muted-foreground hover:bg-background/60 hover:text-foreground',
                )}
              >
                <button
                  type="button"
                  onClick={() => onSelectTab(tab.key)}
                  className={cn(
                    'flex h-full min-w-0 items-center gap-1.5 py-1 text-xs leading-none',
                    tab.closable ? 'pr-1 pl-2.5' : 'px-2.5',
                    isActive ? 'font-medium' : 'font-normal',
                  )}
                >
                  <NavIcon
                    iconName={iconMap[tab.key]}
                    fallbackPath={tab.key}
                    className={cn(
                      'size-3.5 shrink-0 transition-colors',
                      isActive
                        ? 'text-foreground'
                        : 'text-muted-foreground/75 group-hover/tab:text-foreground',
                    )}
                  />
                  <span className="truncate">{tab.label}</span>
                </button>

                {tab.closable ? (
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation()
                      onRemoveTab(tab.key)
                    }}
                    className={cn(
                      'mr-1 flex size-4.5 shrink-0 items-center justify-center rounded-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground',
                      isActive
                        ? 'opacity-80 hover:opacity-100'
                        : 'opacity-45 group-hover/tab:opacity-100',
                    )}
                    aria-label={`关闭 ${tab.label}`}
                  >
                    <XIcon className="size-3" />
                  </button>
                ) : null}

                {isActive ? (
                  <span
                    aria-hidden="true"
                    className="pointer-events-none absolute right-2.5 bottom-0 left-2.5 h-[1.5px] rounded-full bg-foreground/70"
                  />
                ) : null}
              </div>
            )
          })}
        </div>

        {scrollState.canScrollRight ? (
          <div className="flex shrink-0 items-center border-l border-border/60 bg-background/70 px-1">
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              onClick={() => scrollTabsBy(180)}
              aria-label="向右滚动标签页"
              className="size-6 rounded-md text-muted-foreground hover:text-foreground"
            >
              <ChevronRightIcon className="size-3.5" />
            </Button>
          </div>
        ) : null}
      </div>

      <div className="flex shrink-0 items-center border-l border-border/60 px-2 lg:px-3">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="标签页批量操作"
              className="size-7 rounded-md text-muted-foreground hover:text-foreground"
            >
              <ChevronDownIcon className="size-3.5" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" sideOffset={6} className="w-44 rounded-xl p-1">
            <DropdownMenuItem className="rounded-lg" onSelect={onRefresh}>
              <RefreshCcwIcon />
              刷新当前页
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="rounded-lg"
              disabled={!activeCapabilities.canCloseSelf}
              onSelect={() => onRemoveTab(activeTab)}
            >
              <XIcon />
              关闭当前标签
            </DropdownMenuItem>
            <DropdownMenuItem
              className="rounded-lg"
              disabled={!activeCapabilities.hasClosableOthers}
              onSelect={() => onCloseOtherTabs(activeTab)}
            >
              <LayersIcon />
              关闭其他标签
            </DropdownMenuItem>
            <DropdownMenuItem
              className="rounded-lg"
              disabled={!activeCapabilities.hasClosableLeft}
              onSelect={() => onCloseLeftTabs(activeTab)}
            >
              <ArrowLeftToLineIcon />
              关闭左侧标签
            </DropdownMenuItem>
            <DropdownMenuItem
              className="rounded-lg"
              disabled={!activeCapabilities.hasClosableRight}
              onSelect={() => onCloseRightTabs(activeTab)}
            >
              <ArrowRightToLineIcon />
              关闭右侧标签
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              className="rounded-lg"
              disabled={!activeCapabilities.hasClosableAny}
              onSelect={onCloseAllTabs}
            >
              <XCircleIcon />
              关闭全部标签
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      {contextMenu && contextCapabilities ? (
        <div
          ref={contextMenuRef}
          role="menu"
          style={{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }}
          className="fixed z-50 w-44 rounded-xl bg-popover p-1 text-popover-foreground shadow-lg ring-1 ring-foreground/10 animate-in fade-in-0 zoom-in-95 duration-100"
        >
          {contextMenu.tabKey === activeTab ? (
            <>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setContextMenu(null)
                  onRefresh()
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground"
              >
                <RefreshCcwIcon className="size-4 text-muted-foreground" />
                刷新当前页
              </button>
              <div className="-mx-1 my-1 h-px bg-border" />
            </>
          ) : null}

          <button
            type="button"
            role="menuitem"
            disabled={!contextCapabilities.canCloseSelf}
            onClick={() => {
              const targetKey = contextMenu.tabKey
              setContextMenu(null)
              onRemoveTab(targetKey)
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-45"
          >
            <XIcon className="size-4 text-muted-foreground" />
            关闭此标签
          </button>

          <button
            type="button"
            role="menuitem"
            disabled={!contextCapabilities.hasClosableOthers}
            onClick={() => {
              const targetKey = contextMenu.tabKey
              setContextMenu(null)
              onCloseOtherTabs(targetKey)
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-45"
          >
            <LayersIcon className="size-4 text-muted-foreground" />
            关闭其他标签
          </button>

          <button
            type="button"
            role="menuitem"
            disabled={!contextCapabilities.hasClosableLeft}
            onClick={() => {
              const targetKey = contextMenu.tabKey
              setContextMenu(null)
              onCloseLeftTabs(targetKey)
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-45"
          >
            <ArrowLeftToLineIcon className="size-4 text-muted-foreground" />
            关闭左侧标签
          </button>

          <button
            type="button"
            role="menuitem"
            disabled={!contextCapabilities.hasClosableRight}
            onClick={() => {
              const targetKey = contextMenu.tabKey
              setContextMenu(null)
              onCloseRightTabs(targetKey)
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-45"
          >
            <ArrowRightToLineIcon className="size-4 text-muted-foreground" />
            关闭右侧标签
          </button>

          <div className="-mx-1 my-1 h-px bg-border" />

          <button
            type="button"
            role="menuitem"
            disabled={!contextCapabilities.hasClosableAny}
            onClick={() => {
              setContextMenu(null)
              onCloseAllTabs()
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm text-destructive transition-colors hover:bg-destructive/10 disabled:pointer-events-none disabled:opacity-45"
          >
            <XCircleIcon className="size-4" />
            关闭全部标签
          </button>
        </div>
      ) : null}
    </div>
  )
}

export default TabBar
