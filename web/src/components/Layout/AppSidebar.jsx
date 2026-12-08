import { useEffect, useRef } from 'react'
import {
  ChevronRightIcon,
  ChevronsUpDownIcon,
  FolderTreeIcon,
  LogOutIcon,
  Settings2Icon,
  UserCircle2Icon,
} from 'lucide-react'
import { Link } from 'react-router-dom'

import BrandLogo from '@/components/BrandLogo'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSkeleton,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  useSidebar,
} from '@/components/ui/sidebar'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { resolveAvatarUrl } from '@/utils/avatar'

import {
  NavIcon,
  SIDEBAR_COLLAPSED_WIDTH,
  SIDEBAR_COLLAPSE_THRESHOLD,
  SIDEBAR_DEFAULT_WIDTH,
  SIDEBAR_EXPAND_THRESHOLD,
  SIDEBAR_MAX_WIDTH,
  SIDEBAR_MIN_WIDTH,
  clampSidebarWidth,
  getUserInitials,
  hasActiveChild,
  resolveMenuTarget,
} from './navUtils'

const ACTIVE_LEAF_CLASS =
  'data-[active=true]:bg-background data-[active=true]:text-foreground data-[active=true]:font-medium data-[active=true]:shadow-[0_1px_2px_rgba(0,0,0,0.06)] data-[active=true]:ring-1 data-[active=true]:ring-border/75 dark:data-[active=true]:bg-sidebar-accent dark:data-[active=true]:text-sidebar-accent-foreground dark:data-[active=true]:ring-white/10'

const COLLAPSED_ICON_BUTTON_CLASS =
  'group-data-[collapsible=icon]:mx-auto group-data-[collapsible=icon]:size-9! group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:p-0!'

const UserMenu = ({ userInfo, onNavigate, onLogout }) => {
  const { isMobile, state, setOpenMobile } = useSidebar()
  const isCollapsedRail = state === 'collapsed' && !isMobile
  const displayName = userInfo?.nickname || userInfo?.username || '当前用户'
  const secondaryText = userInfo?.email || (userInfo?.is_superuser ? '超级管理员' : '普通用户')

  const handleSelectRoute = (path, label) => {
    onNavigate(path, label)
    if (isMobile) {
      setOpenMobile(false)
    }
  }

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <Tooltip>
            <DropdownMenuTrigger asChild>
              <TooltipTrigger asChild>
                <SidebarMenuButton
                  size="lg"
                  className={cn(
                    'h-12 rounded-xl px-2 transition-colors hover:bg-sidebar-accent/80 data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground',
                    COLLAPSED_ICON_BUTTON_CLASS,
                  )}
                >
                  <Avatar className="size-8 shrink-0 rounded-lg ring-1 ring-border/70">
                    <AvatarImage
                      src={resolveAvatarUrl(userInfo?.avatar)}
                      alt={displayName}
                      className="rounded-lg object-cover"
                    />
                    <AvatarFallback className="rounded-lg bg-primary/10 text-xs font-semibold text-foreground">
                      {getUserInitials(userInfo)}
                    </AvatarFallback>
                  </Avatar>
                  <div className="grid min-w-0 flex-1 text-left text-sm leading-tight group-data-[collapsible=icon]:hidden">
                    <span className="truncate font-medium text-sidebar-foreground">
                      {displayName}
                    </span>
                    <span className="truncate text-[11px] text-sidebar-foreground/65">
                      {secondaryText}
                    </span>
                  </div>
                  <ChevronsUpDownIcon className="ml-auto size-4 text-sidebar-foreground/50 group-data-[collapsible=icon]:hidden" />
                </SidebarMenuButton>
              </TooltipTrigger>
            </DropdownMenuTrigger>
            <TooltipContent side="right" align="center" hidden={!isCollapsedRail}>
              {displayName}
            </TooltipContent>
          </Tooltip>

          <DropdownMenuContent
            className="min-w-56 rounded-xl p-1.5"
            side={isMobile ? 'top' : 'right'}
            align="end"
            sideOffset={10}
          >
            <DropdownMenuLabel className="p-1.5 font-normal">
              <div className="flex items-center gap-2.5 text-left text-sm">
                <Avatar className="size-8 rounded-lg ring-1 ring-border/70">
                  <AvatarImage
                    src={resolveAvatarUrl(userInfo?.avatar)}
                    alt={displayName}
                    className="rounded-lg object-cover"
                  />
                  <AvatarFallback className="rounded-lg bg-primary/10 text-xs font-semibold">
                    {getUserInitials(userInfo)}
                  </AvatarFallback>
                </Avatar>
                <div className="grid min-w-0 flex-1 leading-tight">
                  <span className="truncate font-medium text-foreground">{displayName}</span>
                  <span className="truncate text-xs text-muted-foreground">{secondaryText}</span>
                </div>
              </div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuItem
                className="rounded-lg py-2"
                onSelect={() => handleSelectRoute('/profile', '个人中心')}
              >
                <UserCircle2Icon />
                个人中心
              </DropdownMenuItem>
              {userInfo?.is_superuser ? (
                <DropdownMenuItem
                  className="rounded-lg py-2"
                  onSelect={() => handleSelectRoute('/system/settings', '系统设置')}
                >
                  <Settings2Icon />
                  系统设置
                </DropdownMenuItem>
              ) : null}
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              className="rounded-lg py-2"
              onSelect={() => void onLogout()}
            >
              <LogOutIcon />
              退出登录
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  )
}

const CollapsedGroupMenuItem = ({ item, currentPath, resolveTabLabel, onNavigate }) => {
  const isGroupActive = hasActiveChild(item, currentPath)

  return (
    <SidebarMenuItem>
      <DropdownMenu>
        <Tooltip>
          <DropdownMenuTrigger asChild>
            <TooltipTrigger asChild>
              <SidebarMenuButton
                isActive={isGroupActive}
                className={cn(
                  'relative h-9 rounded-lg text-sidebar-foreground/80 transition-all hover:text-sidebar-foreground',
                  ACTIVE_LEAF_CLASS,
                  COLLAPSED_ICON_BUTTON_CLASS,
                )}
              >
                <NavIcon iconName={item.icon} fallbackPath={item.key} className="size-4" />
                {isGroupActive ? (
                  <span
                    aria-hidden="true"
                    className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-foreground/80"
                  />
                ) : null}
                <span className="sr-only">{item.label}</span>
              </SidebarMenuButton>
            </TooltipTrigger>
          </DropdownMenuTrigger>
          <TooltipContent side="right" align="center">
            {item.label}
          </TooltipContent>
        </Tooltip>

        <DropdownMenuContent
          side="right"
          align="start"
          sideOffset={10}
          className="w-52 rounded-xl p-1.5 shadow-lg"
        >
          <DropdownMenuLabel className="px-2 py-1.5 text-xs font-medium text-muted-foreground">
            {item.label}
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuGroup className="flex flex-col gap-0.5">
            {item.children.map((child) => {
              const childTargetPath = resolveMenuTarget(child)
              const childActive =
                currentPath === childTargetPath || hasActiveChild(child, currentPath)

              return (
                <DropdownMenuItem
                  key={child.key}
                  onSelect={() => onNavigate(childTargetPath, resolveTabLabel(childTargetPath))}
                  className={cn(
                    'gap-2.5 rounded-lg px-2 py-2 text-sm',
                    childActive && 'bg-accent font-medium text-accent-foreground',
                  )}
                >
                  <NavIcon
                    iconName={child.icon}
                    fallbackPath={childTargetPath}
                    className="size-4 text-muted-foreground"
                  />
                  <span className="flex-1 truncate">{child.label}</span>
                  {childActive ? (
                    <span
                      aria-hidden="true"
                      className="size-1.5 shrink-0 rounded-full bg-foreground"
                    />
                  ) : null}
                </DropdownMenuItem>
              )
            })}
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </SidebarMenuItem>
  )
}

const SidebarResizeRail = ({
  sidebarWidth,
  isResizing,
  onResizeStart,
  onResizeWidth,
  onResizeEnd,
  onResetWidth,
}) => {
  const { open, setOpen, isMobile } = useSidebar()
  const dragSessionRef = useRef(null)

  useEffect(() => {
    return () => {
      if (dragSessionRef.current) {
        dragSessionRef.current.cleanup()
        dragSessionRef.current = null
      }
    }
  }, [])

  if (isMobile) {
    return null
  }

  const handlePointerDown = (event) => {
    if (event.button !== 0) {
      return
    }

    event.preventDefault()

    const startX = event.clientX
    const startOpen = open
    const startWidth = open ? sidebarWidth : SIDEBAR_COLLAPSED_WIDTH
    let currentOpen = startOpen
    let latestExpandedWidth = sidebarWidth
    let didDrag = false

    const previousCursor = document.body.style.cursor
    const previousUserSelect = document.body.style.userSelect

    const handlePointerMove = (moveEvent) => {
      const deltaX = moveEvent.clientX - startX
      if (!didDrag && Math.abs(deltaX) < 3) {
        return
      }

      if (!didDrag) {
        didDrag = true
        onResizeStart()
        document.body.style.cursor = 'col-resize'
        document.body.style.userSelect = 'none'
      }

      const rawWidth = startWidth + deltaX

      if (currentOpen) {
        if (rawWidth < SIDEBAR_COLLAPSE_THRESHOLD) {
          currentOpen = false
          setOpen(false)
          return
        }

        const clamped = clampSidebarWidth(rawWidth)
        latestExpandedWidth = clamped
        onResizeWidth(clamped)
        return
      }

      if (rawWidth >= SIDEBAR_EXPAND_THRESHOLD) {
        currentOpen = true
        setOpen(true)
        const clamped = clampSidebarWidth(Math.max(rawWidth, SIDEBAR_MIN_WIDTH))
        latestExpandedWidth = clamped
        onResizeWidth(clamped)
      }
    }

    const cleanup = () => {
      window.removeEventListener('pointermove', handlePointerMove)
      window.removeEventListener('pointerup', handlePointerEnd)
      window.removeEventListener('pointercancel', handlePointerEnd)
      document.body.style.cursor = previousCursor
      document.body.style.userSelect = previousUserSelect
    }

    const handlePointerEnd = () => {
      cleanup()
      dragSessionRef.current = null
      if (didDrag) {
        onResizeEnd(latestExpandedWidth)
      }
    }

    dragSessionRef.current = { cleanup }
    window.addEventListener('pointermove', handlePointerMove)
    window.addEventListener('pointerup', handlePointerEnd)
    window.addEventListener('pointercancel', handlePointerEnd)
  }

  const handleDoubleClick = () => {
    if (!open) {
      setOpen(true)
    }
    onResetWidth()
  }

  const handleKeyDown = (event) => {
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      if (!open) {
        setOpen(true)
        onResizeEnd(sidebarWidth)
        return
      }
      const nextWidth = clampSidebarWidth(sidebarWidth + 12)
      onResizeWidth(nextWidth)
      onResizeEnd(nextWidth)
      return
    }

    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      if (!open) {
        return
      }
      if (sidebarWidth <= SIDEBAR_MIN_WIDTH) {
        setOpen(false)
        return
      }
      const nextWidth = clampSidebarWidth(sidebarWidth - 12)
      onResizeWidth(nextWidth)
      onResizeEnd(nextWidth)
      return
    }

    if (event.key === 'Home') {
      event.preventDefault()
      if (!open) {
        setOpen(true)
      }
      onResetWidth()
    }
  }

  const railLabel = open ? '拖动调整侧边栏宽度，双击恢复默认' : '向右拖动展开侧边栏，双击恢复默认'

  return (
    <div
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={railLabel}
      aria-valuemin={SIDEBAR_MIN_WIDTH}
      aria-valuemax={SIDEBAR_MAX_WIDTH}
      aria-valuenow={open ? sidebarWidth : SIDEBAR_COLLAPSED_WIDTH}
      title={railLabel}
      onPointerDown={handlePointerDown}
      onDoubleClick={handleDoubleClick}
      onKeyDown={handleKeyDown}
      className={cn(
        'group/rail absolute inset-y-2 -right-2 z-30 hidden w-4 touch-none items-center justify-center outline-none select-none md:flex',
        open ? 'cursor-col-resize' : 'cursor-e-resize',
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          'h-full w-[2px] rounded-full transition-colors duration-150',
          isResizing
            ? 'bg-foreground/35'
            : 'bg-transparent group-hover/rail:bg-sidebar-border group-focus-visible/rail:bg-ring',
        )}
      />
      <span
        aria-hidden="true"
        className={cn(
          'pointer-events-none absolute top-1/2 left-1/2 h-9 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full transition-all duration-150',
          isResizing
            ? 'h-12 bg-foreground/55 opacity-100'
            : 'bg-muted-foreground/45 opacity-0 group-hover/rail:opacity-100 group-focus-visible/rail:opacity-100',
        )}
      />
    </div>
  )
}

const AppSidebar = ({
  appMeta,
  userInfo,
  menuItems,
  menuLoading,
  currentPath,
  openKeys,
  sidebarWidth = SIDEBAR_DEFAULT_WIDTH,
  isResizing = false,
  onResizeStart,
  onResizeWidth,
  onResizeEnd,
  onResetWidth,
  onToggleOpenKey,
  resolveTabLabel,
  onNavigate,
  onLogout,
}) => {
  const { state, isMobile, setOpenMobile } = useSidebar()
  const isCollapsedRail = state === 'collapsed' && !isMobile

  const appTitle = appMeta.app_title || 'React FastAPI Admin'
  const appSubtitle =
    appMeta.project_name && appMeta.project_name !== appMeta.app_title
      ? appMeta.project_name
      : 'CONTROL CENTER'

  const handleNavigate = (path, label) => {
    onNavigate(path, label)
    if (isMobile) {
      setOpenMobile(false)
    }
  }

  return (
    <Sidebar variant="inset" collapsible="icon" className="z-30">
      <SidebarHeader className="px-2.5 pt-2.5 pb-2 group-data-[collapsible=icon]:px-0">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              size="lg"
              tooltip={appTitle}
              asChild
              className={cn(
                'h-12 rounded-xl px-2 transition-colors hover:bg-sidebar-accent/70',
                COLLAPSED_ICON_BUTTON_CLASS,
              )}
            >
              <Link
                to={
                  userInfo?.is_superuser
                    ? '/dashboard'
                    : menuItems?.[0]?.children?.[0]?.key || menuItems?.[0]?.key || '/profile'
                }
                onClick={() => {
                  if (isMobile) {
                    setOpenMobile(false)
                  }
                }}
              >
                <BrandLogo
                  compact={isCollapsedRail}
                  className={cn('min-w-0 gap-3', isCollapsedRail && 'justify-center gap-0')}
                  markClassName="!size-8"
                  titleClassName="text-[14px] font-semibold"
                  subtitleClassName="mt-1 text-[9.5px] tracking-[0.22em]"
                  title={appTitle}
                  subtitle={appSubtitle}
                />
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <div className="mx-3 h-px bg-sidebar-border/70 group-data-[collapsible=icon]:mx-2" />

      <SidebarContent className="px-1 py-1.5 group-data-[collapsible=icon]:px-0">
        <SidebarGroup className="px-2 py-1 group-data-[collapsible=icon]:px-0">
          <SidebarGroupLabel className="h-7 px-2 text-[11px] font-medium tracking-wider text-sidebar-foreground/55 uppercase">
            导航菜单
          </SidebarGroupLabel>
          <SidebarGroupContent>
            {menuLoading ? (
              <SidebarMenu className="gap-1">
                {Array.from({ length: 5 }).map((_, index) => (
                  <SidebarMenuItem key={`menu-skeleton-${index}`}>
                    <SidebarMenuSkeleton showIcon className="h-9 rounded-lg" />
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            ) : menuItems.length > 0 ? (
              <SidebarMenu className="gap-1">
                {menuItems.map((item) => {
                  const targetPath = resolveMenuTarget(item)
                  const isCurrentRoute = currentPath === targetPath
                  const isGroup = item.children?.length > 0
                  const isGroupActive = hasActiveChild(item, currentPath)
                  const isOpen = openKeys.includes(item.key)

                  if (isGroup && isCollapsedRail) {
                    return (
                      <CollapsedGroupMenuItem
                        key={item.key}
                        item={item}
                        currentPath={currentPath}
                        resolveTabLabel={resolveTabLabel}
                        onNavigate={handleNavigate}
                      />
                    )
                  }

                  if (isGroup) {
                    return (
                      <SidebarMenuItem key={item.key}>
                        <SidebarMenuButton
                          isActive={isGroupActive && !isOpen}
                          aria-expanded={isOpen}
                          onClick={() => onToggleOpenKey(item.key)}
                          className={cn(
                            'h-9 gap-2.5 rounded-lg px-2.5 text-sidebar-foreground/80 transition-all hover:bg-sidebar-accent/70 hover:text-sidebar-foreground',
                            isGroupActive && isOpen && 'font-medium text-sidebar-foreground',
                            ACTIVE_LEAF_CLASS,
                          )}
                        >
                          <NavIcon
                            iconName={item.icon}
                            fallbackPath={targetPath}
                            className={cn(
                              'size-4 transition-colors',
                              isGroupActive
                                ? 'text-sidebar-foreground'
                                : 'text-sidebar-foreground/65',
                            )}
                          />
                          <span className="flex-1 truncate">{item.label}</span>
                          <ChevronRightIcon
                            className={cn(
                              'ml-auto size-3.5 text-sidebar-foreground/45 transition-transform duration-200',
                              isOpen && 'rotate-90 text-sidebar-foreground/75',
                            )}
                          />
                        </SidebarMenuButton>

                        <div
                          className={cn(
                            'grid transition-[grid-template-rows,opacity] duration-200 ease-out group-data-[collapsible=icon]:hidden',
                            isOpen ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0',
                          )}
                        >
                          <div className="overflow-hidden">
                            <SidebarMenuSub className="mt-1 mr-0 ml-4 gap-0.5 border-l border-sidebar-border/80 py-0.5 pr-0 pl-2.5">
                              {item.children.map((child) => {
                                const childTargetPath = resolveMenuTarget(child)
                                const childActive =
                                  currentPath === childTargetPath ||
                                  hasActiveChild(child, currentPath)

                                return (
                                  <SidebarMenuSubItem key={child.key}>
                                    {childActive ? (
                                      <span
                                        aria-hidden="true"
                                        className="pointer-events-none absolute top-1/2 -left-[11px] z-10 h-4 w-0.5 -translate-y-1/2 rounded-full bg-foreground"
                                      />
                                    ) : null}
                                    <SidebarMenuSubButton
                                      asChild
                                      isActive={childActive}
                                      className={cn(
                                        'relative h-8 gap-2 rounded-lg px-2.5 text-[13px] text-sidebar-foreground/75 transition-all hover:bg-sidebar-accent/70 hover:text-sidebar-foreground',
                                        ACTIVE_LEAF_CLASS,
                                      )}
                                    >
                                      <button
                                        type="button"
                                        onClick={() =>
                                          handleNavigate(
                                            childTargetPath,
                                            resolveTabLabel(childTargetPath),
                                          )
                                        }
                                      >
                                        <NavIcon
                                          iconName={child.icon}
                                          fallbackPath={childTargetPath}
                                          className={cn(
                                            'size-3.5 shrink-0',
                                            childActive
                                              ? 'text-foreground'
                                              : 'text-sidebar-foreground/55',
                                          )}
                                        />
                                        <span className="truncate">{child.label}</span>
                                      </button>
                                    </SidebarMenuSubButton>
                                  </SidebarMenuSubItem>
                                )
                              })}
                            </SidebarMenuSub>
                          </div>
                        </div>
                      </SidebarMenuItem>
                    )
                  }

                  return (
                    <SidebarMenuItem key={item.key}>
                      <SidebarMenuButton
                        tooltip={item.label}
                        isActive={isCurrentRoute}
                        onClick={() => handleNavigate(targetPath, resolveTabLabel(targetPath))}
                        className={cn(
                          'relative h-9 gap-2.5 rounded-lg px-2.5 text-sidebar-foreground/80 transition-all hover:bg-sidebar-accent/70 hover:text-sidebar-foreground',
                          ACTIVE_LEAF_CLASS,
                          COLLAPSED_ICON_BUTTON_CLASS,
                        )}
                      >
                        <NavIcon
                          iconName={item.icon}
                          fallbackPath={targetPath}
                          className={cn(
                            'size-4',
                            isCurrentRoute ? 'text-foreground' : 'text-sidebar-foreground/65',
                          )}
                        />
                        <span className="truncate group-data-[collapsible=icon]:hidden">
                          {item.label}
                        </span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  )
                })}
              </SidebarMenu>
            ) : (
              <Empty className="border bg-sidebar-accent/30 py-8 group-data-[collapsible=icon]:hidden">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <FolderTreeIcon />
                  </EmptyMedia>
                  <EmptyTitle>暂无可用菜单</EmptyTitle>
                  <EmptyDescription>
                    当前账户没有可展示的导航项，或者菜单仍在同步中。
                  </EmptyDescription>
                </EmptyHeader>
              </Empty>
            )}
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup className="mt-auto px-2 py-1 group-data-[collapsible=icon]:px-0">
          <div className="mx-3 mb-2 hidden h-px bg-sidebar-border/70 group-data-[collapsible=icon]:block" />
          <SidebarGroupLabel className="h-7 px-2 text-[11px] font-medium tracking-wider text-sidebar-foreground/55 uppercase">
            偏好与账户
          </SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu className="gap-1">
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="个人中心"
                  isActive={currentPath === '/profile'}
                  onClick={() => handleNavigate('/profile', '个人中心')}
                  className={cn(
                    'relative h-9 gap-2.5 rounded-lg px-2.5 text-sidebar-foreground/75 transition-all hover:bg-sidebar-accent/70 hover:text-sidebar-foreground',
                    ACTIVE_LEAF_CLASS,
                    COLLAPSED_ICON_BUTTON_CLASS,
                  )}
                >
                  <UserCircle2Icon
                    className={cn(
                      'size-4',
                      currentPath === '/profile' ? 'text-foreground' : 'text-sidebar-foreground/60',
                    )}
                  />
                  <span className="truncate group-data-[collapsible=icon]:hidden">个人中心</span>
                </SidebarMenuButton>
              </SidebarMenuItem>

              {userInfo?.is_superuser ? (
                <SidebarMenuItem>
                  <SidebarMenuButton
                    tooltip="系统设置"
                    isActive={currentPath === '/system/settings'}
                    onClick={() => handleNavigate('/system/settings', '系统设置')}
                    className={cn(
                      'relative h-9 gap-2.5 rounded-lg px-2.5 text-sidebar-foreground/75 transition-all hover:bg-sidebar-accent/70 hover:text-sidebar-foreground',
                      ACTIVE_LEAF_CLASS,
                      COLLAPSED_ICON_BUTTON_CLASS,
                    )}
                  >
                    <Settings2Icon
                      className={cn(
                        'size-4',
                        currentPath === '/system/settings'
                          ? 'text-foreground'
                          : 'text-sidebar-foreground/60',
                      )}
                    />
                    <span className="truncate group-data-[collapsible=icon]:hidden">系统设置</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ) : null}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="border-t border-sidebar-border/60 p-2 group-data-[collapsible=icon]:px-0">
        <UserMenu userInfo={userInfo} onNavigate={onNavigate} onLogout={onLogout} />
      </SidebarFooter>
      <SidebarResizeRail
        sidebarWidth={sidebarWidth}
        isResizing={isResizing}
        onResizeStart={onResizeStart}
        onResizeWidth={onResizeWidth}
        onResizeEnd={onResizeEnd}
        onResetWidth={onResetWidth}
      />
    </Sidebar>
  )
}

export default AppSidebar
