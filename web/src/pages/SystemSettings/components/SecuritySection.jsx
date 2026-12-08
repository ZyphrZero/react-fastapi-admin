import { useMemo } from 'react'
import {
  CheckCircle2Icon,
  GaugeIcon,
  LockKeyholeIcon,
  ShieldIcon,
  Trash2Icon,
  UserPlusIcon,
  XIcon,
} from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

import { normalizeWhitelistItems } from '../constants'

const PolicySwitchTile = ({ label, description, checked, onCheckedChange }) => (
  <div
    className={cn(
      'flex items-center justify-between gap-3 rounded-xl border p-3 transition-colors',
      checked ? 'border-primary/30 bg-primary/5' : 'bg-muted/15',
    )}
  >
    <div className="min-w-0">
      <div className="text-sm font-medium">{label}</div>
      {description ? <div className="text-xs text-muted-foreground">{description}</div> : null}
    </div>
    <Switch checked={checked} onCheckedChange={onCheckedChange} aria-label={label} />
  </div>
)

const SecuritySection = ({ values, errors, onFieldChange }) => {
  const whitelistItems = useMemo(
    () => normalizeWhitelistItems(values.ip_whitelist),
    [values.ip_whitelist],
  )

  const passwordSummary = useMemo(() => {
    const minLen = Number(values.password_min_length) || 8
    const requirements = []
    if (values.password_require_uppercase) requirements.push('大写字母')
    if (values.password_require_lowercase) requirements.push('小写字母')
    if (values.password_require_digits) requirements.push('数字')
    if (values.password_require_special) requirements.push('特殊字符')
    if (!requirements.length) {
      return `至少 ${minLen} 位（未限制字符类型）`
    }
    return `至少 ${minLen} 位，需包含${requirements.join('、')}`
  }, [
    values.password_min_length,
    values.password_require_digits,
    values.password_require_lowercase,
    values.password_require_special,
    values.password_require_uppercase,
  ])

  const rateLimitPreview = useMemo(() => {
    const maxReq = Number(values.rate_limit_max_requests)
    const winSec = Number(values.rate_limit_window_seconds)
    if (!values.rate_limit_enabled) return '当前未启用频率限制'
    if (maxReq > 0 && winSec > 0) {
      const avgPerSec = (maxReq / winSec).toFixed(2).replace(/\.?0+$/, '')
      return `每 ${winSec} 秒最多 ${maxReq} 次请求（均值约 ${avgPerSec} 次/秒）`
    }
    return '请输入有效的正整数限流阈值'
  }, [values.rate_limit_enabled, values.rate_limit_max_requests, values.rate_limit_window_seconds])

  const handleRemoveWhitelistIp = (targetIp) => {
    const nextItems = whitelistItems.filter((item) => item !== targetIp)
    onFieldChange('ip_whitelist', nextItems.join('\n'))
  }

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card className="xl:col-span-2">
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <CardTitle className="flex items-center gap-2 text-base">
                <UserPlusIcon className="size-4 text-muted-foreground" />
                账号注册入口
              </CardTitle>
              <CardDescription>
                控制登录页是否展示自主注册入口；新注册账号默认激活并绑定「普通用户」角色，且遵循下方密码复杂度与限流策略
              </CardDescription>
            </div>
            <Badge variant={values.registration_enabled ? 'default' : 'secondary'}>
              {values.registration_enabled ? '已开放注册' : '已关闭注册'}
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          <PolicySwitchTile
            label="开放账号注册"
            description={
              values.registration_enabled
                ? '登录页将展示“没有账号，注册一个”切换入口，允许访客自助创建普通用户账号'
                : '登录页隐藏注册入口，后端接口也将拒绝所有自助注册请求'
            }
            checked={Boolean(values.registration_enabled)}
            onCheckedChange={(checked) => onFieldChange('registration_enabled', checked)}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <LockKeyholeIcon className="size-4 text-muted-foreground" />
            密码复杂度策略
          </CardTitle>
          <CardDescription>作用于新用户注册、用户创建、密码重置与个人中心修改密码</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Field data-invalid={Boolean(errors.password_min_length)}>
            <FieldLabel htmlFor="password-min-length" required>
              最小密码长度（6–72 位）
            </FieldLabel>
            <Input
              id="password-min-length"
              type="number"
              min="6"
              max="72"
              value={values.password_min_length}
              onChange={(event) => onFieldChange('password_min_length', event.target.value)}
              aria-invalid={Boolean(errors.password_min_length)}
            />
            <FieldError>{errors.password_min_length}</FieldError>
          </Field>

          <div className="grid gap-3 sm:grid-cols-2">
            <PolicySwitchTile
              label="包含大写字母"
              description="A–Z"
              checked={values.password_require_uppercase}
              onCheckedChange={(checked) => onFieldChange('password_require_uppercase', checked)}
            />
            <PolicySwitchTile
              label="包含小写字母"
              description="a–z"
              checked={values.password_require_lowercase}
              onCheckedChange={(checked) => onFieldChange('password_require_lowercase', checked)}
            />
            <PolicySwitchTile
              label="包含数字"
              description="0–9"
              checked={values.password_require_digits}
              onCheckedChange={(checked) => onFieldChange('password_require_digits', checked)}
            />
            <PolicySwitchTile
              label="包含特殊字符"
              description="!@#$%^&* 等"
              checked={values.password_require_special}
              onCheckedChange={(checked) => onFieldChange('password_require_special', checked)}
            />
          </div>

          <div className="flex items-start gap-2 rounded-xl border bg-muted/20 px-3.5 py-2.5 text-xs text-muted-foreground">
            <CheckCircle2Icon className="mt-0.5 size-3.5 shrink-0 text-primary" />
            <span>
              <strong className="font-medium text-foreground">规则预览：</strong>
              {passwordSummary}
            </span>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldIcon className="size-4 text-muted-foreground" />
            限流与来源控制
          </CardTitle>
          <CardDescription>保护接口免受突发滥用，并按需收敛允许访问的来源 IP</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <PolicySwitchTile
            label="启用请求频率限制"
            description={rateLimitPreview}
            checked={values.rate_limit_enabled}
            onCheckedChange={(checked) => onFieldChange('rate_limit_enabled', checked)}
          />

          <FieldGroup
            className={cn(
              'grid gap-4 sm:grid-cols-2 transition-opacity',
              !values.rate_limit_enabled && 'opacity-55',
            )}
          >
            <Field data-invalid={Boolean(errors.rate_limit_max_requests)}>
              <FieldLabel htmlFor="rate-limit-max-requests" required>
                <GaugeIcon className="size-3.5 text-muted-foreground" />
                <span>窗口最大请求数</span>
              </FieldLabel>
              <Input
                id="rate-limit-max-requests"
                type="number"
                min="1"
                disabled={!values.rate_limit_enabled}
                value={values.rate_limit_max_requests}
                onChange={(event) => onFieldChange('rate_limit_max_requests', event.target.value)}
                aria-invalid={Boolean(errors.rate_limit_max_requests)}
              />
              <FieldError>{errors.rate_limit_max_requests}</FieldError>
            </Field>

            <Field data-invalid={Boolean(errors.rate_limit_window_seconds)}>
              <FieldLabel htmlFor="rate-limit-window-seconds" required>
                时间窗口（秒）
              </FieldLabel>
              <Input
                id="rate-limit-window-seconds"
                type="number"
                min="1"
                disabled={!values.rate_limit_enabled}
                value={values.rate_limit_window_seconds}
                onChange={(event) => onFieldChange('rate_limit_window_seconds', event.target.value)}
                aria-invalid={Boolean(errors.rate_limit_window_seconds)}
              />
              <FieldError>{errors.rate_limit_window_seconds}</FieldError>
            </Field>
          </FieldGroup>

          <Field>
            <div className="flex items-center justify-between gap-2">
              <FieldLabel htmlFor="ip-whitelist">IP 白名单</FieldLabel>
              {whitelistItems.length > 0 ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-xs text-muted-foreground"
                  onClick={() => onFieldChange('ip_whitelist', '')}
                >
                  <Trash2Icon className="size-3" />
                  清空 ({whitelistItems.length})
                </Button>
              ) : null}
            </div>
            <Textarea
              id="ip-whitelist"
              rows={3}
              value={values.ip_whitelist}
              placeholder={'每行一个 IP，或使用逗号分隔\n例如：127.0.0.1\n192.168.1.10'}
              onChange={(event) => onFieldChange('ip_whitelist', event.target.value)}
            />
            {whitelistItems.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {whitelistItems.map((ip) => (
                  <Badge key={ip} variant="secondary" className="gap-1 pr-1 font-mono text-[11px]">
                    <span>{ip}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveWhitelistIp(ip)}
                      aria-label={`移除 ${ip}`}
                      className="rounded-full p-0.5 hover:bg-muted-foreground/20"
                    >
                      <XIcon className="size-3" />
                    </button>
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-muted-foreground">
                留空表示不限制来源 IP；配置后仅白名单内的地址可访问受保护接口。
              </p>
            )}
          </Field>
        </CardContent>
      </Card>
    </div>
  )
}

export default SecuritySection
