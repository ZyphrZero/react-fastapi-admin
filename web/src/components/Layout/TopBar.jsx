import { Fragment } from 'react'
import {
  PanelLeftCloseIcon,
  PanelLeftIcon,
  PanelLeftOpenIcon,
  RefreshCcwIcon,
  SearchIcon,
} from 'lucide-react'

import { ModeToggle } from '@/components/mode-toggle'
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { useSidebar } from '@/components/ui/sidebar'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

import { isMacPlatform } from './navUtils'

const TopBar = ({ breadcrumbItems, onNavigate, onRefresh, onOpenCommand }) => {
  const { open, isMobile, toggleSidebar } = useSidebar()
  const isMac = isMacPlatform()
  const toggleShortcut = isMac ? '⌘B' : 'Ctrl+B'
  const searchShortcut = isMac ? '⌘K' : 'Ctrl K'

  const ToggleIcon = isMobile ? PanelLeftIcon : open ? PanelLeftCloseIcon : PanelLeftOpenIcon

  const toggleLabel = isMobile ? '打开导航菜单' : open ? '收起侧边栏' : '展开侧边栏'

  return (
    <header className="sticky top-0 z-20 flex h-13 shrink-0 items-center justify-between gap-3 border-b border-border/70 bg-background/85 px-3.5 backdrop-blur-md supports-[backdrop-filter]:bg-background/75 md:rounded-t-2xl lg:px-5">
      <div className="flex min-w-0 items-center gap-2">
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={toggleSidebar}
              aria-label={toggleLabel}
              className="size-8 rounded-lg text-muted-foreground hover:text-foreground"
            >
              <ToggleIcon className="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom" align="start">
            <span>{toggleLabel}</span>
            {!isMobile ? (
              <kbd className="ml-1.5 rounded bg-background/20 px-1 py-0.5 font-mono text-[10px]">
                {toggleShortcut}
              </kbd>
            ) : null}
          </TooltipContent>
        </Tooltip>

        <Separator orientation="vertical" className="mx-0.5 data-[orientation=vertical]:h-4" />

        <Breadcrumb className="min-w-0">
          <BreadcrumbList className="flex-nowrap gap-1.5 text-[13px]">
            {breadcrumbItems.map((item, index) => {
              const isLast = index === breadcrumbItems.length - 1

              return (
                <Fragment key={`${item.path}-${index}`}>
                  <BreadcrumbItem className={!isLast ? 'hidden sm:inline-flex' : 'min-w-0'}>
                    {isLast ? (
                      <BreadcrumbPage className="truncate font-medium text-foreground">
                        {item.label}
                      </BreadcrumbPage>
                    ) : (
                      <BreadcrumbLink asChild>
                        <button
                          type="button"
                          onClick={() => onNavigate(item.path, item.label)}
                          className="truncate text-muted-foreground transition-colors hover:text-foreground"
                        >
                          {item.label}
                        </button>
                      </BreadcrumbLink>
                    )}
                  </BreadcrumbItem>
                  {!isLast ? (
                    <BreadcrumbSeparator className="hidden text-muted-foreground/60 sm:list-item" />
                  ) : null}
                </Fragment>
              )
            })}
          </BreadcrumbList>
        </Breadcrumb>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <Button
          type="button"
          variant="outline"
          onClick={onOpenCommand}
          aria-label="打开快捷命令面板"
          className="hidden h-8 w-44 justify-between rounded-lg border-border/75 bg-muted/40 px-2.5 text-xs font-normal text-muted-foreground shadow-none hover:bg-muted/75 hover:text-foreground sm:inline-flex lg:w-56"
        >
          <span className="flex items-center gap-2 truncate">
            <SearchIcon className="size-3.5 shrink-0" />
            <span className="truncate">搜索页面或操作...</span>
          </span>
          <kbd className="pointer-events-none shrink-0 rounded-md border border-border/80 bg-background/90 px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">
            {searchShortcut}
          </kbd>
        </Button>

        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={onOpenCommand}
              aria-label="快捷跳转"
              className="size-8 rounded-lg text-muted-foreground hover:text-foreground sm:hidden"
            >
              <SearchIcon className="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">快捷跳转 ({searchShortcut})</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={onRefresh}
              aria-label="刷新当前页面"
              className="size-8 rounded-lg text-muted-foreground hover:text-foreground"
            >
              <RefreshCcwIcon className="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">刷新页面</TooltipContent>
        </Tooltip>

        <ModeToggle
          variant="ghost"
          size="icon"
          className="size-8 rounded-lg text-muted-foreground hover:text-foreground"
        />
      </div>
    </header>
  )
}

export default TopBar
