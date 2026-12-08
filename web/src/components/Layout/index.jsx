import { useCallback, useEffect, useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'

import api from '@/api'
import { SidebarInset, SidebarProvider, useSidebar } from '@/components/ui/sidebar'
import { useAppMeta } from '@/hooks/useAppMeta'
import { cn } from '@/lib/utils'
import { findFirstAccessiblePath } from '@/utils/permission'
import {
  clearSession,
  getStoredMenus,
  getStoredUserInfo,
  setStoredApiPermissions,
  setStoredMenus,
  setStoredUserInfo,
  subscribeSessionChange,
} from '@/utils/session'

import AppSidebar from './AppSidebar'
import CommandPalette from './CommandPalette'
import TabBar from './TabBar'
import TopBar from './TopBar'
import {
  DEFAULT_BREADCRUMB_LABELS,
  DEFAULT_TAB,
  SIDEBAR_DEFAULT_WIDTH,
  buildBreadcrumbItems,
  buildIconMap,
  buildLabelMap,
  findOpenKeys,
  getInitialSidebarOpen,
  getInitialSidebarWidth,
  mapMenuTreeToItems,
  saveSidebarWidth,
} from './navUtils'

const AppLayoutShell = ({
  appMeta,
  userInfo,
  menuItems,
  menuLoading,
  breadcrumbItems,
  iconMap,
  tabs,
  activeTab,
  openKeys,
  sidebarWidth,
  isResizing,
  onResizeStart,
  onResizeWidth,
  onResizeEnd,
  onResetWidth,
  commandOpen,
  onCommandOpenChange,
  onToggleOpenKey,
  resolveTabLabel,
  onNavigateTab,
  onSelectTab,
  onRemoveTab,
  onCloseOtherTabs,
  onCloseLeftTabs,
  onCloseRightTabs,
  onCloseAllTabs,
  onRefresh,
  onLogout,
}) => {
  const { open: sidebarOpen, toggleSidebar } = useSidebar()
  const hasClosableTabs = tabs.some((tab) => tab.closable)

  return (
    <>
      <AppSidebar
        appMeta={appMeta}
        userInfo={userInfo}
        menuItems={menuItems}
        menuLoading={menuLoading}
        currentPath={activeTab}
        openKeys={openKeys}
        sidebarWidth={sidebarWidth}
        isResizing={isResizing}
        onResizeStart={onResizeStart}
        onResizeWidth={onResizeWidth}
        onResizeEnd={onResizeEnd}
        onResetWidth={onResetWidth}
        onToggleOpenKey={onToggleOpenKey}
        resolveTabLabel={resolveTabLabel}
        onNavigate={onNavigateTab}
        onLogout={onLogout}
      />

      <SidebarInset className="min-h-svh md:min-h-[calc(100svh-1rem)]">
        <TopBar
          breadcrumbItems={breadcrumbItems}
          onNavigate={onNavigateTab}
          onRefresh={onRefresh}
          onOpenCommand={() => onCommandOpenChange(true)}
        />

        <TabBar
          tabs={tabs}
          activeTab={activeTab}
          iconMap={iconMap}
          onSelectTab={onSelectTab}
          onRemoveTab={onRemoveTab}
          onCloseOtherTabs={onCloseOtherTabs}
          onCloseLeftTabs={onCloseLeftTabs}
          onCloseRightTabs={onCloseRightTabs}
          onCloseAllTabs={onCloseAllTabs}
          onRefresh={onRefresh}
        />

        <div className="flex flex-1 flex-col px-4 py-5 lg:px-6 lg:py-6">
          <div
            key={activeTab}
            className="flex flex-1 flex-col motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-right-2 motion-safe:duration-300"
          >
            <Outlet />
          </div>
        </div>
      </SidebarInset>

      <CommandPalette
        open={commandOpen}
        onOpenChange={onCommandOpenChange}
        menuItems={menuItems}
        userInfo={userInfo}
        currentPath={activeTab}
        sidebarOpen={sidebarOpen}
        tabsCount={tabs.length}
        hasClosableTabs={hasClosableTabs}
        onNavigate={onNavigateTab}
        onToggleSidebar={toggleSidebar}
        onRefresh={onRefresh}
        onCloseOtherTabs={() => onCloseOtherTabs(activeTab)}
        onCloseAllTabs={onCloseAllTabs}
        onLogout={onLogout}
      />
    </>
  )
}

const AppLayout = () => {
  const [defaultSidebarOpen] = useState(() => getInitialSidebarOpen())
  const [sidebarWidth, setSidebarWidth] = useState(() => getInitialSidebarWidth())
  const [isResizingSidebar, setIsResizingSidebar] = useState(false)
  const [userInfo, setUserInfo] = useState(() => getStoredUserInfo())
  const [rawMenus, setRawMenus] = useState(() => getStoredMenus())
  const menuItems = useMemo(() => mapMenuTreeToItems(rawMenus), [rawMenus])
  const [menuLoading, setMenuLoading] = useState(false)
  const [commandOpen, setCommandOpen] = useState(false)
  const appMeta = useAppMeta()
  const navigate = useNavigate()
  const location = useLocation()
  const activeTab = location.pathname

  const breadcrumbNameMap = useMemo(
    () => ({
      ...DEFAULT_BREADCRUMB_LABELS,
      ...buildLabelMap(menuItems),
    }),
    [menuItems],
  )

  const iconMap = useMemo(() => buildIconMap(menuItems), [menuItems])

  const breadcrumbItems = useMemo(
    () => buildBreadcrumbItems(menuItems, location.pathname),
    [location.pathname, menuItems],
  )

  const homePath = useMemo(() => {
    if (userInfo?.is_superuser) {
      return DEFAULT_TAB.key
    }
    return findFirstAccessiblePath(rawMenus)
  }, [rawMenus, userInfo])

  const homeTab = useMemo(
    () => ({
      key: homePath,
      label: breadcrumbNameMap[homePath] || DEFAULT_TAB.label,
      closable: false,
    }),
    [breadcrumbNameMap, homePath],
  )

  const currentTabLabel = breadcrumbNameMap[activeTab] || activeTab
  const isErrorRoute = activeTab === '/forbidden'
  const tabSyncKey = `${activeTab}::${currentTabLabel}::${homeTab.key}`
  const [tabs, setTabs] = useState(() =>
    activeTab === homeTab.key || isErrorRoute
      ? [homeTab]
      : [homeTab, { key: activeTab, label: currentTabLabel, closable: true }],
  )
  const [syncedTabKey, setSyncedTabKey] = useState(tabSyncKey)
  if (syncedTabKey !== tabSyncKey) {
    setSyncedTabKey(tabSyncKey)
    setTabs((previousTabs) => {
      if (isErrorRoute) {
        return previousTabs.length > 0 ? previousTabs : [homeTab]
      }
      const currentTab = previousTabs.find((tab) => tab.key === activeTab)

      if (!currentTab) {
        return [
          ...previousTabs,
          { key: activeTab, label: currentTabLabel, closable: activeTab !== homeTab.key },
        ]
      }

      if (currentTab.label === currentTabLabel) {
        return previousTabs
      }

      return previousTabs.map((tab) =>
        tab.key === activeTab ? { ...tab, label: currentTabLabel } : tab,
      )
    })
  }

  const routeOpenKeys = useMemo(
    () => findOpenKeys(menuItems, location.pathname),
    [location.pathname, menuItems],
  )
  const routeOpenKeysKey = routeOpenKeys.join('|')
  const [openKeys, setOpenKeys] = useState(routeOpenKeys)
  const [syncedOpenKeysKey, setSyncedOpenKeysKey] = useState(routeOpenKeysKey)
  if (syncedOpenKeysKey !== routeOpenKeysKey) {
    setSyncedOpenKeysKey(routeOpenKeysKey)
    setOpenKeys((currentOpenKeys) => {
      const mergedKeys = new Set([...currentOpenKeys, ...routeOpenKeys])
      return Array.from(mergedKeys)
    })
  }

  const resolveTabLabel = useCallback(
    (path) => breadcrumbNameMap[path] || path,
    [breadcrumbNameMap],
  )

  const addTab = useCallback(
    (path, label) => {
      const nextLabel = label || resolveTabLabel(path)
      setTabs((previousTabs) => {
        if (previousTabs.some((tab) => tab.key === path)) {
          return previousTabs
        }

        return [...previousTabs, { key: path, label: nextLabel, closable: path !== homeTab.key }]
      })

      navigate(path)
    },
    [homeTab.key, navigate, resolveTabLabel],
  )

  const removeTab = useCallback(
    (targetKey) => {
      if (targetKey === homeTab.key) {
        return
      }

      const nextTabs = tabs.filter((tab) => tab.key !== targetKey)
      setTabs(nextTabs)

      if (activeTab === targetKey && nextTabs.length > 0) {
        const closedIndex = tabs.findIndex((tab) => tab.key === targetKey)
        const fallbackTab = nextTabs[Math.min(closedIndex, nextTabs.length - 1)]
        navigate(fallbackTab.key)
      }
    },
    [activeTab, homeTab.key, navigate, tabs],
  )

  const closeOtherTabs = useCallback(
    (anchorKey = activeTab) => {
      const nextTabs = tabs.filter((tab) => !tab.closable || tab.key === anchorKey)
      setTabs(nextTabs)

      if (!nextTabs.some((tab) => tab.key === activeTab)) {
        const target = nextTabs.find((tab) => tab.key === anchorKey) || nextTabs[0] || homeTab
        navigate(target.key)
      }
    },
    [activeTab, homeTab, navigate, tabs],
  )

  const closeLeftTabs = useCallback(
    (anchorKey = activeTab) => {
      const anchorIndex = tabs.findIndex((tab) => tab.key === anchorKey)
      if (anchorIndex <= 0) {
        return
      }

      const nextTabs = tabs.filter((tab, index) => index >= anchorIndex || !tab.closable)
      setTabs(nextTabs)

      if (!nextTabs.some((tab) => tab.key === activeTab)) {
        navigate(anchorKey)
      }
    },
    [activeTab, navigate, tabs],
  )

  const closeRightTabs = useCallback(
    (anchorKey = activeTab) => {
      const anchorIndex = tabs.findIndex((tab) => tab.key === anchorKey)
      if (anchorIndex < 0) {
        return
      }

      const nextTabs = tabs.filter((tab, index) => index <= anchorIndex || !tab.closable)
      setTabs(nextTabs)

      if (!nextTabs.some((tab) => tab.key === activeTab)) {
        navigate(anchorKey)
      }
    },
    [activeTab, navigate, tabs],
  )

  const closeAllTabs = useCallback(() => {
    const pinnedTabs = tabs.filter((tab) => !tab.closable)
    const nextTabs = pinnedTabs.length > 0 ? pinnedTabs : [homeTab]
    setTabs(nextTabs)

    if (!nextTabs.some((tab) => tab.key === activeTab)) {
      navigate(nextTabs[0].key)
    }
  }, [activeTab, homeTab, navigate, tabs])

  const handleTabChange = useCallback(
    (key) => {
      navigate(key)
    },
    [navigate],
  )

  const handleGlobalRefresh = useCallback(() => {
    window.location.reload()
  }, [])

  const handleLogout = useCallback(async () => {
    try {
      await api.auth.logout()
    } catch (error) {
      console.error('Logout failed:', error)
    } finally {
      clearSession()
      setUserInfo(null)
      setTabs([DEFAULT_TAB])
      navigate('/login')
    }
  }, [navigate])

  useEffect(() => {
    const handleKeyDown = (event) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandOpen((current) => !current)
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [])

  useEffect(() => {
    let cancelled = false

    const loadMenus = async () => {
      setMenuLoading(true)

      try {
        const [menuResponse, apiPermissionResponse, userInfoResponse] = await Promise.all([
          api.auth.getUserMenu(),
          api.auth.getUserApi(),
          api.auth.getUserInfo(),
        ])

        if (!cancelled) {
          const nextMenus = menuResponse.data || []
          setRawMenus(nextMenus)
          setStoredMenus(nextMenus)
          setStoredApiPermissions(apiPermissionResponse.data || [])
          if (userInfoResponse?.data) {
            setUserInfo(userInfoResponse.data)
            setStoredUserInfo(userInfoResponse.data)
          }
        }
      } catch (error) {
        console.error('Failed to fetch menu data:', error)
        // Preserve previously cached menus/permissions on transient network failures.
      } finally {
        if (!cancelled) {
          setMenuLoading(false)
        }
      }
    }

    void loadMenus()

    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const handleSessionChange = () => {
      setUserInfo(getStoredUserInfo())
      setRawMenus(getStoredMenus())
    }

    return subscribeSessionChange(handleSessionChange)
  }, [])

  useEffect(() => {
    const currentPageLabel = breadcrumbItems[breadcrumbItems.length - 1]?.label
    const appTitle = appMeta.app_title || 'React FastAPI Admin'

    document.title =
      currentPageLabel && currentPageLabel !== appTitle
        ? `${currentPageLabel} - ${appTitle}`
        : appTitle
  }, [appMeta.app_title, breadcrumbItems])

  const toggleOpenKey = useCallback((key) => {
    setOpenKeys((currentOpenKeys) =>
      currentOpenKeys.includes(key)
        ? currentOpenKeys.filter((openKey) => openKey !== key)
        : [...currentOpenKeys, key],
    )
  }, [])

  const handleResizeStart = useCallback(() => {
    setIsResizingSidebar(true)
  }, [])

  const handleResizeWidth = useCallback((nextWidth) => {
    setSidebarWidth(nextWidth)
  }, [])

  const handleResizeEnd = useCallback((finalWidth) => {
    setIsResizingSidebar(false)
    saveSidebarWidth(finalWidth)
  }, [])

  const handleResetSidebarWidth = useCallback(() => {
    setSidebarWidth(SIDEBAR_DEFAULT_WIDTH)
    saveSidebarWidth(SIDEBAR_DEFAULT_WIDTH)
  }, [])

  return (
    <SidebarProvider
      defaultOpen={defaultSidebarOpen}
      className={cn(
        isResizingSidebar &&
          '[&_[data-slot=sidebar-container]]:transition-none [&_[data-slot=sidebar-gap]]:transition-none',
      )}
      style={{
        '--sidebar-width': `${sidebarWidth}px`,
        '--sidebar-width-icon': '3.5rem',
        '--sidebar-width-mobile': '17.5rem',
      }}
    >
      <AppLayoutShell
        appMeta={appMeta}
        userInfo={userInfo}
        menuItems={menuItems}
        menuLoading={menuLoading}
        breadcrumbItems={breadcrumbItems}
        iconMap={iconMap}
        tabs={tabs}
        activeTab={activeTab}
        openKeys={openKeys}
        sidebarWidth={sidebarWidth}
        isResizing={isResizingSidebar}
        onResizeStart={handleResizeStart}
        onResizeWidth={handleResizeWidth}
        onResizeEnd={handleResizeEnd}
        onResetWidth={handleResetSidebarWidth}
        commandOpen={commandOpen}
        onCommandOpenChange={setCommandOpen}
        onToggleOpenKey={toggleOpenKey}
        resolveTabLabel={resolveTabLabel}
        onNavigateTab={addTab}
        onSelectTab={handleTabChange}
        onRemoveTab={removeTab}
        onCloseOtherTabs={closeOtherTabs}
        onCloseLeftTabs={closeLeftTabs}
        onCloseRightTabs={closeRightTabs}
        onCloseAllTabs={closeAllTabs}
        onRefresh={handleGlobalRefresh}
        onLogout={handleLogout}
      />
    </SidebarProvider>
  )
}

export default AppLayout
