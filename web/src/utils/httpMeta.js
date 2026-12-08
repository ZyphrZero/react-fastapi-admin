export const HTTP_METHODS = ['GET', 'POST', 'PUT', 'DELETE', 'PATCH']

const METHOD_CLASS_MAP = {
  GET: 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/25 dark:bg-emerald-500/15 dark:text-emerald-300',
  POST: 'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:border-sky-400/25 dark:bg-sky-500/15 dark:text-sky-300',
  PUT: 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:border-amber-400/25 dark:bg-amber-500/15 dark:text-amber-300',
  PATCH:
    'border-violet-500/25 bg-violet-500/10 text-violet-700 dark:border-violet-400/25 dark:bg-violet-500/15 dark:text-violet-300',
  DELETE:
    'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:border-rose-400/25 dark:bg-rose-500/15 dark:text-rose-300',
}

export const getMethodBadgeClass = (method) => {
  const key = String(method || '').toUpperCase()
  return METHOD_CLASS_MAP[key] || 'border-border bg-muted/60 text-muted-foreground'
}

export const getHttpStatusBadgeClass = (status) => {
  const code = Number(status)
  if (code >= 500) {
    return 'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:border-rose-400/25 dark:bg-rose-500/15 dark:text-rose-300'
  }
  if (code >= 400) {
    return 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:border-amber-400/25 dark:bg-amber-500/15 dark:text-amber-300'
  }
  if (code >= 300) {
    return 'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:border-sky-400/25 dark:bg-sky-500/15 dark:text-sky-300'
  }
  if (code >= 200) {
    return 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/25 dark:bg-emerald-500/15 dark:text-emerald-300'
  }
  return 'border-border bg-muted/60 text-muted-foreground'
}

export const getLogLevelMeta = (level) => {
  const normalized = String(level || '').toLowerCase()
  if (normalized === 'error') {
    return {
      label: 'ERROR',
      className:
        'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:border-rose-400/25 dark:bg-rose-500/15 dark:text-rose-300',
    }
  }
  if (normalized === 'warning') {
    return {
      label: 'WARN',
      className:
        'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:border-amber-400/25 dark:bg-amber-500/15 dark:text-amber-300',
    }
  }
  return {
    label: 'INFO',
    className:
      'border-slate-500/20 bg-slate-500/10 text-slate-700 dark:border-slate-400/20 dark:bg-slate-500/15 dark:text-slate-300',
  }
}

export const getLatencyClass = (ms) => {
  const duration = Number(ms || 0)
  if (duration >= 1000) {
    return 'font-semibold text-rose-600 dark:text-rose-400'
  }
  if (duration >= 500) {
    return 'font-medium text-amber-600 dark:text-amber-400'
  }
  return 'font-medium text-foreground'
}

export const getApiSyncStatusMeta = (apiItem) => {
  if (apiItem?.in_catalog === false || apiItem?.status === 'stale') {
    return {
      label: '代码已移除',
      className:
        'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:border-amber-400/25 dark:bg-amber-500/15 dark:text-amber-300',
    }
  }
  if (apiItem?.is_customized || apiItem?.status === 'customized') {
    return {
      label: '已自定义',
      className:
        'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:border-sky-400/25 dark:bg-sky-500/15 dark:text-sky-300',
    }
  }
  return {
    label: '已同步',
    className:
      'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/25 dark:bg-emerald-500/15 dark:text-emerald-300',
  }
}
