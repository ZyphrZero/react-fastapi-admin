import {
  CheckIcon,
  ChevronsUpDownIcon,
  FolderIcon,
  PlusCircleIcon,
  SearchIcon,
  XIcon,
} from 'lucide-react'
import { useMemo, useRef, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

/**
 * Single-select searchable module combobox with optional inline creation.
 * Scales cleanly to 100+ modules without rendering unbounded chip lists.
 */
export const ModuleCombobox = ({
  value = '',
  onChange,
  options = [],
  placeholder = '选择或输入所属模块',
  allowCreate = true,
  insideDialog = false,
  disabled = false,
  id,
  ariaInvalid = false,
}) => {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const inputRef = useRef(null)

  const normalizedValue = String(value || '').trim()
  const trimmedQuery = query.trim()

  const matchedCurrent = useMemo(
    () => options.find((opt) => opt.value === normalizedValue) || null,
    [normalizedValue, options],
  )

  const filteredOptions = useMemo(() => {
    if (!trimmedQuery) {
      return options
    }
    const lower = trimmedQuery.toLowerCase()
    return options.filter((opt) =>
      String(opt.label || opt.value)
        .toLowerCase()
        .includes(lower),
    )
  }, [options, trimmedQuery])

  const exactMatchExists = useMemo(() => {
    if (!trimmedQuery) return true
    const lower = trimmedQuery.toLowerCase()
    return options.some((opt) => String(opt.value).toLowerCase() === lower)
  }, [options, trimmedQuery])

  const canCreateNew = allowCreate && Boolean(trimmedQuery) && !exactMatchExists

  const handleSelect = (nextVal) => {
    onChange?.(nextVal)
    setQuery('')
    setOpen(false)
  }

  const handleOpenChange = (nextOpen) => {
    setOpen(nextOpen)
    if (!nextOpen) {
      setQuery('')
    } else {
      window.setTimeout(() => {
        inputRef.current?.focus()
      }, 20)
    }
  }

  const handleKeyDown = (event) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      if (canCreateNew) {
        handleSelect(trimmedQuery)
      } else if (filteredOptions.length > 0) {
        handleSelect(filteredOptions[0].value)
      }
    }
  }

  return (
    <Popover open={open} onOpenChange={handleOpenChange} modal={insideDialog}>
      <PopoverTrigger asChild>
        <Button
          id={id}
          type="button"
          variant="outline"
          disabled={disabled}
          aria-invalid={ariaInvalid}
          className={cn(
            'w-full justify-between font-normal',
            !normalizedValue && 'text-muted-foreground',
            ariaInvalid && 'border-destructive ring-destructive/20',
          )}
        >
          <span className="flex min-w-0 items-center gap-2 truncate">
            <FolderIcon className="size-3.5 shrink-0 text-muted-foreground" />
            <span className="truncate">{normalizedValue || placeholder}</span>
          </span>
          <span className="flex shrink-0 items-center gap-1.5">
            {normalizedValue ? (
              matchedCurrent ? (
                typeof matchedCurrent.count === 'number' ? (
                  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                    {matchedCurrent.count}
                  </span>
                ) : null
              ) : allowCreate ? (
                <Badge variant="secondary" className="h-4 px-1.5 text-[10px]">
                  新模块
                </Badge>
              ) : null
            ) : null}
            <ChevronsUpDownIcon className="size-4 text-muted-foreground" />
          </span>
        </Button>
      </PopoverTrigger>

      <PopoverContent
        align="start"
        className="w-[var(--radix-popover-trigger-width)] min-w-64 p-2"
        onWheel={(event) => event.stopPropagation()}
      >
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={allowCreate ? '搜索已有模块，或输入新模块回车新建...' : '搜索模块名称...'}
            className="h-8 pr-7 pl-8 text-xs"
          />
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery('')
                inputRef.current?.focus()
              }}
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="清空搜索"
            >
              <XIcon className="size-3.5" />
            </button>
          ) : null}
        </div>

        <div className="max-h-56 overflow-y-auto overscroll-contain pr-0.5">
          <div className="flex flex-col gap-0.5">
            {canCreateNew ? (
              <button
                type="button"
                onClick={() => handleSelect(trimmedQuery)}
                className="flex w-full items-center gap-2 rounded-md border border-dashed border-primary/40 bg-primary/5 px-2.5 py-1.5 text-left text-xs font-medium text-primary transition-colors hover:bg-primary/10"
              >
                <PlusCircleIcon className="size-3.5 shrink-0" />
                <span className="truncate">新建并归属到模块「{trimmedQuery}」</span>
              </button>
            ) : null}

            {filteredOptions.length > 0 ? (
              filteredOptions.map((option) => {
                const selected = option.value === normalizedValue
                return (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => handleSelect(option.value)}
                    className={cn(
                      'flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-xs transition-colors',
                      selected
                        ? 'bg-primary/10 font-medium text-primary'
                        : 'text-foreground hover:bg-muted',
                    )}
                  >
                    <span className="flex min-w-0 items-center gap-2 truncate">
                      <CheckIcon
                        className={cn('size-3.5 shrink-0', selected ? 'opacity-100' : 'opacity-0')}
                      />
                      <span className="truncate">{option.label}</span>
                    </span>
                    {typeof option.count === 'number' ? (
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        {option.count}
                      </span>
                    ) : null}
                  </button>
                )
              })
            ) : !canCreateNew ? (
              <div className="py-6 text-center text-xs text-muted-foreground">无匹配模块</div>
            ) : null}
          </div>
        </div>

        <div className="flex items-center justify-between border-t pt-1.5 text-[11px] text-muted-foreground">
          <span>共 {options.length} 个已有模块</span>
          {allowCreate ? <span>支持输入新名称创建</span> : null}
        </div>
      </PopoverContent>
    </Popover>
  )
}

/**
 * Multi-select searchable module filter popover.
 * Designed for filter toolbars when the system scales to dozens or hundreds of modules.
 */
export const ModuleMultiSelect = ({
  values = [],
  onChange,
  options = [],
  placeholder = '全部模块',
  disabled = false,
  id,
}) => {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const inputRef = useRef(null)

  const selectedSet = useMemo(() => new Set(values), [values])
  const trimmedQuery = query.trim()

  const filteredOptions = useMemo(() => {
    const list = trimmedQuery
      ? options.filter((opt) =>
          String(opt.label || opt.value)
            .toLowerCase()
            .includes(trimmedQuery.toLowerCase()),
        )
      : options
    return [...list].sort((a, b) => {
      const aSelected = selectedSet.has(a.value) ? 0 : 1
      const bSelected = selectedSet.has(b.value) ? 0 : 1
      if (aSelected !== bSelected) return aSelected - bSelected
      return 0
    })
  }, [options, selectedSet, trimmedQuery])

  const triggerLabel = useMemo(() => {
    if (!values.length) return placeholder
    if (values.length === 1) {
      const found = options.find((opt) => opt.value === values[0])
      return found ? found.label : values[0]
    }
    return `已选 ${values.length} 个模块`
  }, [options, placeholder, values])

  const toggleValue = (targetValue, checked) => {
    const next = checked
      ? values.includes(targetValue)
        ? values
        : [...values, targetValue]
      : values.filter((item) => item !== targetValue)
    onChange?.(next)
  }

  const handleSelectAllFiltered = () => {
    const merged = [...new Set([...values, ...filteredOptions.map((opt) => opt.value)])]
    onChange?.(merged)
  }

  const handleClear = () => {
    onChange?.([])
  }

  return (
    <Popover
      open={open}
      onOpenChange={(nextOpen) => {
        setOpen(nextOpen)
        if (!nextOpen) setQuery('')
        else window.setTimeout(() => inputRef.current?.focus(), 20)
      }}
    >
      <PopoverTrigger asChild>
        <Button
          id={id}
          type="button"
          variant="outline"
          disabled={disabled}
          className="w-full justify-between font-normal"
        >
          <span className="truncate text-left">{triggerLabel}</span>
          <span className="flex shrink-0 items-center gap-1">
            {values.length > 0 ? (
              <Badge variant="secondary" className="h-4 px-1.5 font-mono text-[10px]">
                {values.length}
              </Badge>
            ) : null}
            <ChevronsUpDownIcon className="size-4 text-muted-foreground" />
          </span>
        </Button>
      </PopoverTrigger>

      <PopoverContent
        align="start"
        className="w-72 p-2"
        onWheel={(event) => event.stopPropagation()}
      >
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={`搜索模块 (共 ${options.length} 个)...`}
            className="h-8 pr-7 pl-8 text-xs"
          />
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery('')
                inputRef.current?.focus()
              }}
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="清空模块搜索"
            >
              <XIcon className="size-3.5" />
            </button>
          ) : null}
        </div>

        <div className="relative max-h-60 overflow-y-auto overscroll-contain pr-0.5">
          {filteredOptions.length > 0 ? (
            <div className="flex flex-col gap-0.5">
              {filteredOptions.map((option) => {
                const checked = selectedSet.has(option.value)
                return (
                  <label
                    key={option.value}
                    className={cn(
                      'relative flex cursor-pointer items-center justify-between gap-2 rounded-md px-2 py-1.5 text-xs transition-colors hover:bg-muted',
                      checked && 'bg-primary/5 font-medium',
                    )}
                  >
                    <span className="relative flex min-w-0 items-center gap-2 truncate">
                      <Checkbox
                        checked={checked}
                        onCheckedChange={(nextChecked) =>
                          toggleValue(option.value, Boolean(nextChecked))
                        }
                      />
                      <span className="truncate">{option.label}</span>
                    </span>
                    {typeof option.count === 'number' ? (
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        {option.count}
                      </span>
                    ) : null}
                  </label>
                )
              })}
            </div>
          ) : (
            <div className="py-6 text-center text-xs text-muted-foreground">未找到匹配的模块</div>
          )}
        </div>

        <div className="flex items-center justify-between border-t pt-1.5">
          <button
            type="button"
            disabled={filteredOptions.length === 0}
            onClick={handleSelectAllFiltered}
            className="text-xs text-primary hover:underline disabled:opacity-40"
          >
            全选匹配 ({filteredOptions.length})
          </button>
          <button
            type="button"
            disabled={values.length === 0}
            onClick={handleClear}
            className="text-xs text-muted-foreground hover:text-foreground disabled:opacity-40"
          >
            清空已选
          </button>
        </div>
      </PopoverContent>
    </Popover>
  )
}
