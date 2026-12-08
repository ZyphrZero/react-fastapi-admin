import * as React from 'react'
import * as echarts from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

import { cn } from '@/lib/utils'

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  CanvasRenderer,
])

let colorProbeContext = null

function getColorProbeContext() {
  if (typeof document === 'undefined') {
    return null
  }
  if (!colorProbeContext) {
    const canvas = document.createElement('canvas')
    canvas.width = 1
    canvas.height = 1
    colorProbeContext = canvas.getContext('2d', { willReadFrequently: true })
  }
  return colorProbeContext
}

function resolveCssVarExpression(value) {
  if (typeof value !== 'string' || typeof window === 'undefined') {
    return value
  }
  const trimmed = value.trim()
  const match = trimmed.match(/^var\((--[^,\s)]+)(?:,\s*([^)]+))?\)$/)
  if (!match) {
    return trimmed
  }
  const [, varName, fallback] = match
  const computed = window
    .getComputedStyle(document.documentElement)
    .getPropertyValue(varName)
    .trim()
  if (computed) {
    return computed.startsWith('var(') ? resolveCssVarExpression(computed) : computed
  }
  return fallback ? resolveCssVarExpression(fallback) : trimmed
}

export function resolveCssColor(colorValue, alphaOverride) {
  const resolved = resolveCssVarExpression(colorValue)
  if (!resolved) {
    return 'rgba(100, 116, 139, 1)'
  }

  const ctx = getColorProbeContext()
  if (!ctx) {
    return resolved
  }

  try {
    ctx.clearRect(0, 0, 1, 1)
    ctx.fillStyle = '#000000'
    ctx.fillStyle = resolved
    ctx.fillRect(0, 0, 1, 1)
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data
    const alpha =
      typeof alphaOverride === 'number'
        ? Math.max(0, Math.min(1, alphaOverride))
        : Number((a / 255).toFixed(3))
    return `rgba(${r}, ${g}, ${b}, ${alpha})`
  } catch {
    return resolved
  }
}

export function createLinearGradient(colorTop, colorBottom) {
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: colorTop },
    { offset: 1, color: colorBottom },
  ])
}

export function escapeChartHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function subscribeThemeClass(onStoreChange) {
  if (typeof MutationObserver === 'undefined' || typeof document === 'undefined') {
    return () => {}
  }
  const observer = new MutationObserver(onStoreChange)
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['class'],
  })
  return () => observer.disconnect()
}

function getThemeSnapshot() {
  if (typeof document === 'undefined') {
    return 'light'
  }
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light'
}

export function useChartThemeMode() {
  return React.useSyncExternalStore(subscribeThemeClass, getThemeSnapshot, () => 'light')
}

export function EChart({ option, className, ...props }) {
  const containerRef = React.useRef(null)
  const instanceRef = React.useRef(null)

  React.useEffect(() => {
    const element = containerRef.current
    if (!element) {
      return undefined
    }

    const chart = echarts.init(element, undefined, { renderer: 'canvas' })
    instanceRef.current = chart

    const resizeObserver =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            chart.resize()
          })
        : null
    resizeObserver?.observe(element)

    return () => {
      resizeObserver?.disconnect()
      chart.dispose()
      instanceRef.current = null
    }
  }, [])

  React.useEffect(() => {
    if (instanceRef.current && option) {
      instanceRef.current.setOption(option, { notMerge: true, lazyUpdate: true })
    }
  }, [option])

  return (
    <div
      ref={containerRef}
      data-slot="chart"
      className={cn('relative min-h-48 min-w-0', className)}
      {...props}
    />
  )
}
