import { useState } from 'react'
import {
  AppWindowIcon,
  BellRingIcon,
  BugIcon,
  ImageUpIcon,
  LinkIcon,
  RotateCcwIcon,
  SparklesIcon,
  UploadCloudIcon,
} from 'lucide-react'
import { toast } from 'sonner'

import LoginPageImageEditor from '@/components/LoginPageImageEditor'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

import {
  formatFileSize,
  loginPageImageModeOptions,
  notificationPositionOptions,
} from '../constants'

const EnvKeyTag = ({ name }) => (
  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-normal text-muted-foreground">
    {name}
  </span>
)

const ApplicationSection = ({
  values,
  errors,
  loginImageInputRef,
  loginPageImagePreview,
  pendingLoginImageFile,
  uploadingLoginImage,
  onFieldChange,
  onImageUrlChange,
  onImageFileSelected,
  onRestoreDefaultImage,
  onImageTransformChange,
}) => {
  const [isDraggingFile, setIsDraggingFile] = useState(false)
  const isProd = String(values.environment || '').toLowerCase() === 'prod'
  const canRestoreDefaultImage = Boolean(values.login_page_image_url || pendingLoginImageFile)

  const handleDrop = (event) => {
    event.preventDefault()
    setIsDraggingFile(false)
    const droppedFile = event.dataTransfer?.files?.[0]
    if (droppedFile) {
      onImageFileSelected(droppedFile)
    }
  }

  const handleTestNotification = () => {
    const duration = Number(values.notification_duration) || 4000
    const positionLabel =
      notificationPositionOptions.find((item) => item.value === values.notification_position)
        ?.label || values.notification_position

    toast.info(`通知预览 · ${positionLabel}`, {
      description: `将在 ${(duration / 1000).toFixed(1)} 秒后自动关闭（保存后全局生效）`,
      position: values.notification_position,
      duration,
    })
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <AppWindowIcon className="size-4 text-muted-foreground" />
              应用标识
            </CardTitle>
            <CardDescription>
              控制控制台页签标题、登录页品牌区以及 OpenAPI 文档展示信息
            </CardDescription>
          </CardHeader>
          <CardContent>
            <FieldGroup className="grid gap-4">
              <Field data-invalid={Boolean(errors.app_title)}>
                <FieldLabel htmlFor="system-app-title" required>
                  <span>应用标题</span>
                  <EnvKeyTag name="APP_TITLE" />
                </FieldLabel>
                <Input
                  id="system-app-title"
                  value={values.app_title}
                  placeholder="例如 React FastAPI Admin"
                  onChange={(event) => onFieldChange('app_title', event.target.value)}
                  aria-invalid={Boolean(errors.app_title)}
                />
                <FieldError>{errors.app_title}</FieldError>
              </Field>

              <Field data-invalid={Boolean(errors.project_name)}>
                <FieldLabel htmlFor="system-project-name" required>
                  <span>项目名称</span>
                  <EnvKeyTag name="PROJECT_NAME" />
                </FieldLabel>
                <Input
                  id="system-project-name"
                  value={values.project_name}
                  placeholder="例如 React FastAPI Admin"
                  onChange={(event) => onFieldChange('project_name', event.target.value)}
                  aria-invalid={Boolean(errors.project_name)}
                />
                <FieldError>{errors.project_name}</FieldError>
              </Field>

              <Field data-invalid={Boolean(errors.app_description)}>
                <FieldLabel htmlFor="system-app-description" required>
                  <span>应用描述</span>
                  <EnvKeyTag name="APP_DESCRIPTION" />
                </FieldLabel>
                <Textarea
                  id="system-app-description"
                  rows={3}
                  value={values.app_description}
                  placeholder="简要描述系统用途与服务定位"
                  onChange={(event) => onFieldChange('app_description', event.target.value)}
                  aria-invalid={Boolean(errors.app_description)}
                />
                <FieldError>{errors.app_description}</FieldError>
              </Field>
            </FieldGroup>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-1">
                <CardTitle className="flex items-center gap-2 text-base">
                  <BellRingIcon className="size-4 text-muted-foreground" />
                  运行与通知
                </CardTitle>
                <CardDescription>
                  调整调试输出与全局提示位置，点击预览即可直观确认弹窗落点
                </CardDescription>
              </div>
              <Badge variant={isProd ? 'destructive' : 'secondary'}>
                环境 {values.environment}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex items-center justify-between gap-3 rounded-xl border bg-muted/20 p-3.5">
              <div className="flex items-start gap-2.5">
                <BugIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                <div>
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <span>调试模式</span>
                    <EnvKeyTag name="DEBUG" />
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {isProd
                      ? '生产环境出于安全保护已锁定关闭，无法开启调试输出'
                      : '开启后提升日志详细度与诊断信息输出'}
                  </p>
                </div>
              </div>
              <Switch
                checked={values.debug}
                disabled={isProd}
                onCheckedChange={(checked) => onFieldChange('debug', checked)}
                aria-label="调试模式开关"
              />
            </div>

            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium">通知弹窗位置</span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  onClick={handleTestNotification}
                >
                  <SparklesIcon className="size-3.5" />
                  测试通知效果
                </Button>
              </div>
              <div
                className="grid grid-cols-3 gap-2 rounded-xl border bg-muted/15 p-2"
                role="radiogroup"
                aria-label="通知显示位置"
              >
                {notificationPositionOptions.map((item) => {
                  const selected = values.notification_position === item.value
                  return (
                    <button
                      key={item.value}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      onClick={() => onFieldChange('notification_position', item.value)}
                      className={cn(
                        'flex flex-col items-center justify-center gap-1 rounded-lg border px-2 py-2 text-xs font-medium transition-all',
                        selected
                          ? 'border-primary bg-primary/10 text-primary shadow-xs'
                          : 'border-transparent bg-background/70 text-muted-foreground hover:border-border hover:text-foreground',
                      )}
                    >
                      <span>{item.label}</span>
                    </button>
                  )
                })}
              </div>
            </div>

            <FieldGroup className="grid gap-4 sm:grid-cols-2">
              <Field data-invalid={Boolean(errors.notification_duration)}>
                <FieldLabel htmlFor="notification-duration" required>
                  停留时长（毫秒）
                </FieldLabel>
                <Input
                  id="notification-duration"
                  type="number"
                  min="1000"
                  max="60000"
                  step="500"
                  value={values.notification_duration}
                  onChange={(event) => onFieldChange('notification_duration', event.target.value)}
                  aria-invalid={Boolean(errors.notification_duration)}
                />
                <FieldError>{errors.notification_duration}</FieldError>
              </Field>

              <Field data-invalid={Boolean(errors.notification_visible_toasts)}>
                <FieldLabel htmlFor="notification-visible-toasts" required>
                  最大同屏条数
                </FieldLabel>
                <Input
                  id="notification-visible-toasts"
                  type="number"
                  min="1"
                  max="10"
                  value={values.notification_visible_toasts}
                  onChange={(event) =>
                    onFieldChange('notification_visible_toasts', event.target.value)
                  }
                  aria-invalid={Boolean(errors.notification_visible_toasts)}
                />
                <FieldError>{errors.notification_visible_toasts}</FieldError>
              </Field>
            </FieldGroup>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <CardTitle className="flex items-center gap-2 text-base">
                <ImageUpIcon className="size-4 text-muted-foreground" />
                登录页视觉配置
              </CardTitle>
              <CardDescription>
                自定义登录页右侧展示图；支持拖拽上传或外链 URL，并可直接在右侧画布拖拽缩放
              </CardDescription>
            </div>
            {pendingLoginImageFile ? (
              <Badge
                variant="outline"
                className="border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300"
              >
                待上传：{pendingLoginImageFile.name}（{formatFileSize(pendingLoginImageFile.size)}）
              </Badge>
            ) : (
              <Badge variant="secondary">
                {values.login_page_image_url ? '已使用自定义图片' : '默认插画'}
              </Badge>
            )}
          </div>
        </CardHeader>
        <CardContent className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(19rem,0.9fr)]">
          <div className="flex flex-col gap-5">
            <div
              onDragOver={(event) => {
                event.preventDefault()
                setIsDraggingFile(true)
              }}
              onDragLeave={() => setIsDraggingFile(false)}
              onDrop={handleDrop}
              className={cn(
                'flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed p-5 text-center transition-colors',
                isDraggingFile
                  ? 'border-primary bg-primary/5'
                  : 'border-border/80 bg-muted/15 hover:bg-muted/25',
              )}
            >
              <div className="flex size-10 items-center justify-center rounded-full bg-background shadow-xs">
                <UploadCloudIcon className="size-5 text-muted-foreground" />
              </div>
              <div className="space-y-1">
                <div className="text-sm font-medium">拖拽图片到此处，或点击下方按钮选择文件</div>
                <p className="text-xs text-muted-foreground">
                  支持 PNG / JPG / WebP / GIF，最大 10MB；点击保存设置时上传至当前存储
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => loginImageInputRef.current?.click()}
                  disabled={uploadingLoginImage}
                >
                  <ImageUpIcon data-icon="inline-start" />
                  {uploadingLoginImage ? '上传保存中...' : '选择图片'}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={onRestoreDefaultImage}
                  disabled={!canRestoreDefaultImage}
                >
                  <RotateCcwIcon data-icon="inline-start" />
                  恢复默认插画
                </Button>
              </div>
              <input
                ref={loginImageInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  event.target.value = ''
                  if (file) {
                    onImageFileSelected(file)
                  }
                }}
              />
            </div>

            <Field>
              <FieldLabel htmlFor="login-page-image-url">
                <LinkIcon className="size-3.5 text-muted-foreground" />
                <span>或填写外部图片地址</span>
              </FieldLabel>
              <Input
                id="login-page-image-url"
                value={values.login_page_image_url}
                placeholder="支持 https://... 或 /static/... 地址"
                onChange={(event) => onImageUrlChange(event.target.value)}
              />
            </Field>

            <div className="flex flex-col gap-2">
              <span className="text-sm font-medium">图片填充模式</span>
              <div
                className="grid grid-cols-2 gap-2 sm:grid-cols-4"
                role="radiogroup"
                aria-label="图片填充模式"
              >
                {loginPageImageModeOptions.map((item) => {
                  const selected = values.login_page_image_mode === item.value
                  return (
                    <button
                      key={item.value}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      onClick={() => onFieldChange('login_page_image_mode', item.value)}
                      className={cn(
                        'flex flex-col items-start rounded-xl border px-3 py-2.5 text-left transition-all',
                        selected
                          ? 'border-primary bg-primary/8 text-foreground shadow-xs'
                          : 'border-border/70 bg-background hover:bg-muted/30',
                      )}
                    >
                      <span className="text-sm font-medium">{item.label}</span>
                      <span className="text-[11px] text-muted-foreground">{item.hint}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-2.5">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">实时预览</span>
              <span className="text-xs text-muted-foreground">与登录页右侧比例 1:1 同步</span>
            </div>
            <LoginPageImageEditor
              src={loginPageImagePreview}
              mode={values.login_page_image_mode}
              zoom={values.login_page_image_zoom}
              positionX={values.login_page_image_position_x}
              positionY={values.login_page_image_position_y}
              onChange={onImageTransformChange}
            />
          </div>
        </CardContent>
      </Card>
    </div>
  )
}

export default ApplicationSection
