import { AlertTriangleIcon, LogsIcon, ServerCogIcon } from 'lucide-react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

import { logFileSizePresets, logRotationPresets } from '../constants'

const EnvKeyTag = ({ name }) => (
  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-normal text-muted-foreground">
    {name}
  </span>
)

const PresetChips = ({ presets, currentValue, onSelect }) => (
  <div className="mt-1.5 flex flex-wrap gap-1.5">
    {presets.map((preset) => {
      const active =
        String(currentValue || '')
          .trim()
          .toLowerCase() === preset.toLowerCase()
      return (
        <button
          key={preset}
          type="button"
          onClick={() => onSelect(preset)}
          className={cn(
            'rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors',
            active
              ? 'border-primary bg-primary/10 text-primary'
              : 'border-border/70 bg-muted/30 text-muted-foreground hover:border-border hover:text-foreground',
          )}
        >
          {preset}
        </button>
      )
    })}
  </div>
)

const LoggingSection = ({ values, errors, onFieldChange }) => (
  <div className="grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]">
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <LogsIcon className="size-4 text-muted-foreground" />
          日志文件策略
        </CardTitle>
        <CardDescription>控制落盘路径、自动清理与切分策略，保存后立即对新日志生效</CardDescription>
      </CardHeader>
      <CardContent>
        <FieldGroup className="grid gap-4 sm:grid-cols-2">
          <Field data-invalid={Boolean(errors.logs_root)}>
            <FieldLabel htmlFor="logs-root" required>
              <span>日志目录</span>
              <EnvKeyTag name="LOGS_ROOT" />
            </FieldLabel>
            <Input
              id="logs-root"
              value={values.logs_root}
              placeholder="例如 app/logs"
              onChange={(event) => onFieldChange('logs_root', event.target.value)}
              aria-invalid={Boolean(errors.logs_root)}
            />
            <FieldError>{errors.logs_root}</FieldError>
          </Field>

          <Field data-invalid={Boolean(errors.log_retention_days)}>
            <FieldLabel htmlFor="log-retention-days" required>
              <span>保留天数</span>
              <EnvKeyTag name="LOG_RETENTION_DAYS" />
            </FieldLabel>
            <Input
              id="log-retention-days"
              type="number"
              min="1"
              max="3650"
              value={values.log_retention_days}
              onChange={(event) => onFieldChange('log_retention_days', event.target.value)}
              aria-invalid={Boolean(errors.log_retention_days)}
            />
            <FieldError>{errors.log_retention_days}</FieldError>
          </Field>

          <Field data-invalid={Boolean(errors.log_rotation)}>
            <FieldLabel htmlFor="log-rotation" required>
              <span>轮转周期</span>
              <EnvKeyTag name="LOG_ROTATION" />
            </FieldLabel>
            <Input
              id="log-rotation"
              value={values.log_rotation}
              placeholder="例如 1 day 或 00:00"
              onChange={(event) => onFieldChange('log_rotation', event.target.value)}
              aria-invalid={Boolean(errors.log_rotation)}
            />
            <PresetChips
              presets={logRotationPresets}
              currentValue={values.log_rotation}
              onSelect={(preset) => onFieldChange('log_rotation', preset)}
            />
            <FieldError>{errors.log_rotation}</FieldError>
          </Field>

          <Field data-invalid={Boolean(errors.log_max_file_size)}>
            <FieldLabel htmlFor="log-max-file-size" required>
              <span>单文件上限</span>
              <EnvKeyTag name="LOG_MAX_FILE_SIZE" />
            </FieldLabel>
            <Input
              id="log-max-file-size"
              value={values.log_max_file_size}
              placeholder="例如 10 MB"
              onChange={(event) => onFieldChange('log_max_file_size', event.target.value)}
              aria-invalid={Boolean(errors.log_max_file_size)}
            />
            <PresetChips
              presets={logFileSizePresets}
              currentValue={values.log_max_file_size}
              onSelect={(preset) => onFieldChange('log_max_file_size', preset)}
            />
            <FieldError>{errors.log_max_file_size}</FieldError>
          </Field>
        </FieldGroup>
      </CardContent>
    </Card>

    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <ServerCogIcon className="size-4 text-muted-foreground" />
          HTTP 访问日志
        </CardTitle>
        <CardDescription>记录每个接口请求的状态码、耗时与来源 IP</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex items-center justify-between gap-3 rounded-xl border bg-muted/20 p-3.5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
              <span className="whitespace-nowrap">启用访问日志</span>
              <EnvKeyTag name="LOG_ENABLE_ACCESS_LOG" />
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {values.access_log_requires_restart
                ? '开关会立即持久化至数据库，服务重启后完全生效'
                : '开关保存后即时生效'}
            </p>
          </div>
          <Switch
            checked={values.log_enable_access_log}
            onCheckedChange={(checked) => onFieldChange('log_enable_access_log', checked)}
            aria-label="启用访问日志开关"
          />
        </div>

        {values.access_log_requires_restart ? (
          <Alert className="border-amber-500/30 bg-amber-500/8 text-amber-900 dark:text-amber-200">
            <AlertTriangleIcon className="text-amber-600 dark:text-amber-400" />
            <AlertTitle>变更此开关需要重启后端</AlertTitle>
            <AlertDescription className="text-amber-800/85 dark:text-amber-200/80">
              访问日志中间件在应用启动时装配。修改并保存后，请重启后端服务使新状态完全生效。
            </AlertDescription>
          </Alert>
        ) : null}
      </CardContent>
    </Card>
  </div>
)

export default LoggingSection
