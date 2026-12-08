import { useState } from 'react'
import { CheckCircle2Icon, CloudIcon, EyeIcon, EyeOffIcon, HardDriveIcon } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

import { localFieldConfig, ossFieldConfig } from '../constants'

const PROVIDER_CARDS = [
  {
    value: 'local',
    title: '本地磁盘存储',
    description: '文件保存在后端服务器本地目录，开箱即用、零外部依赖，适合单机与轻量部署。',
    badge: '轻量推荐',
    icon: HardDriveIcon,
  },
  {
    value: 'oss',
    title: '对象存储（OSS）',
    description: '文件直传云端对象存储并可绑定自定义 CDN 域名，适合多实例扩展与高并发静态分发。',
    badge: '分布式扩展',
    icon: CloudIcon,
  },
]

const StorageSection = ({ values, errors, onFieldChange }) => {
  const [showSecret, setShowSecret] = useState(false)
  const provider = values.provider || 'local'
  const isSecretVisible = provider === 'oss' && showSecret

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 md:grid-cols-2" role="radiogroup" aria-label="选择文件存储引擎">
        {PROVIDER_CARDS.map((option) => {
          const Icon = option.icon
          const selected = provider === option.value
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => onFieldChange('provider', option.value)}
              className={cn(
                'flex flex-col gap-2.5 rounded-2xl border p-4 text-left transition-all',
                selected
                  ? 'border-primary bg-primary/5 ring-2 ring-primary/15'
                  : 'border-border/80 bg-card hover:border-border hover:bg-muted/20',
              )}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div
                    className={cn(
                      'flex size-9 items-center justify-center rounded-xl border',
                      selected
                        ? 'border-primary/30 bg-primary/10 text-primary'
                        : 'bg-muted/40 text-muted-foreground',
                    )}
                  >
                    <Icon className="size-4" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-foreground">{option.title}</span>
                      <Badge variant={selected ? 'default' : 'secondary'} className="text-[11px]">
                        {selected ? '当前生效' : option.badge}
                      </Badge>
                    </div>
                  </div>
                </div>
                <CheckCircle2Icon
                  className={cn(
                    'size-5 shrink-0 transition-opacity',
                    selected ? 'text-primary opacity-100' : 'opacity-15',
                  )}
                />
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">{option.description}</p>
            </button>
          )
        })}
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <Card className={cn(provider !== 'local' && 'opacity-75')}>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <HardDriveIcon className="size-4 text-muted-foreground" />
                本地存储参数
              </CardTitle>
              <Badge variant={provider === 'local' ? 'default' : 'outline'}>
                {provider === 'local' ? '已启用' : '备用'}
              </Badge>
            </div>
            <CardDescription>配置本地文件落盘子目录与可选的外部访问域名</CardDescription>
          </CardHeader>
          <CardContent>
            <FieldGroup className="grid gap-4">
              {localFieldConfig.map((field) => (
                <Field key={field.key} data-invalid={Boolean(errors[field.key])}>
                  <FieldLabel htmlFor={field.key} required={field.key === 'local_upload_dir'}>
                    {field.label}
                  </FieldLabel>
                  <Input
                    id={field.key}
                    value={values[field.key]}
                    required={field.key === 'local_upload_dir'}
                    placeholder={field.placeholder}
                    onChange={(event) => onFieldChange(field.key, event.target.value)}
                    aria-invalid={Boolean(errors[field.key])}
                  />
                  {field.hint ? (
                    <p className="text-xs text-muted-foreground">{field.hint}</p>
                  ) : null}
                  <FieldError>{errors[field.key]}</FieldError>
                </Field>
              ))}
            </FieldGroup>
          </CardContent>
        </Card>

        <Card className={cn(provider !== 'oss' && 'opacity-75')}>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <CloudIcon className="size-4 text-muted-foreground" />
                对象存储（OSS）参数
              </CardTitle>
              <Badge variant={provider === 'oss' ? 'default' : 'outline'}>
                {provider === 'oss' ? '已启用' : '未启用'}
              </Badge>
            </div>
            <CardDescription>
              {provider === 'oss'
                ? '填写 Bucket、Endpoint 与访问密钥，保存后新上传文件将写入对象存储'
                : '切换至对象存储模式后可编辑以下接入参数'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <FieldGroup className="grid gap-4 sm:grid-cols-2">
              {ossFieldConfig.map((field) => {
                const isSecret = field.type === 'password'
                const secretConfigured = Boolean(values.oss_access_key_secret_configured)
                const isRequired =
                  provider === 'oss' &&
                  (field.key === 'oss_upload_dir' ||
                    field.key === 'oss_access_key_id' ||
                    field.key === 'oss_bucket_name' ||
                    field.key === 'oss_endpoint' ||
                    (field.key === 'oss_access_key_secret' && !secretConfigured))
                const placeholder =
                  isSecret && secretConfigured
                    ? '已安全保存密钥（留空则保持不变）'
                    : field.placeholder

                return (
                  <Field
                    key={field.key}
                    data-invalid={Boolean(errors[field.key])}
                    className={field.spanFull ? 'sm:col-span-2' : undefined}
                  >
                    <FieldLabel htmlFor={field.key} required={isRequired}>
                      {field.label}
                    </FieldLabel>
                    <div className="relative">
                      <Input
                        id={field.key}
                        type={isSecret && !isSecretVisible ? 'password' : 'text'}
                        disabled={provider !== 'oss'}
                        required={isRequired}
                        value={values[field.key]}
                        placeholder={placeholder}
                        className={isSecret ? 'pr-10' : undefined}
                        onChange={(event) => onFieldChange(field.key, event.target.value)}
                        aria-invalid={Boolean(errors[field.key])}
                      />
                      {isSecret ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          disabled={provider !== 'oss'}
                          onClick={() => setShowSecret((current) => !current)}
                          aria-label={isSecretVisible ? '隐藏 Secret' : '显示 Secret'}
                          className="absolute top-1/2 right-1 size-7 -translate-y-1/2 text-muted-foreground"
                        >
                          {isSecretVisible ? (
                            <EyeOffIcon className="size-3.5" />
                          ) : (
                            <EyeIcon className="size-3.5" />
                          )}
                        </Button>
                      ) : null}
                    </div>
                    <FieldError>{errors[field.key]}</FieldError>
                  </Field>
                )
              })}
            </FieldGroup>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

export default StorageSection
