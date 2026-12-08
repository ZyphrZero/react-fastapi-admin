import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRightIcon,
  CheckIcon,
  EyeIcon,
  EyeOffIcon,
  KeyRoundIcon,
  LoaderCircleIcon,
  MoonStarIcon,
  ShieldCheckIcon,
  SunIcon,
  UserPlusIcon,
  UserRoundIcon,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import api from '@/api'
import BrandLogo from '@/components/BrandLogo'
import { LoginPageImageStage } from '@/components/LoginPageImageStage'
import { useTheme } from '@/components/theme-provider'
import { Button } from '@/components/ui/button'
import { Field, FieldError, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { useAppMeta } from '@/hooks/useAppMeta'
import { useErrorHandler } from '@/hooks/useErrorHandler'
import { cn } from '@/lib/utils'
import {
  checkPasswordStrength,
  normalizePasswordPolicy,
  validatePasswordAgainstPolicy,
} from '@/utils/passwordStrength'
import { findFirstAccessiblePath } from '@/utils/permission'
import {
  clearSession,
  markRefreshSession,
  setAccessToken,
  setStoredApiPermissions,
  setStoredMenus,
  setStoredUserInfo,
} from '@/utils/session'

const REGISTER_USERNAME_PATTERN = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,19}$/

const loginBackgroundClass =
  'bg-[#fff9fb] bg-[radial-gradient(rgba(20,86,240,0.12)_1px,transparent_1px),linear-gradient(145deg,#fff8fa_0%,#ffffff_48%,#f4f8ff_100%)] [background-position:0_0,center] [background-size:12px_12px,cover] dark:bg-[#090d16] dark:bg-[radial-gradient(rgba(96,165,250,0.16)_1px,transparent_1px),linear-gradient(145deg,#080b13_0%,#101827_52%,#070b12_100%)]'

const authInputClassName =
  'h-12 rounded-[16px] border-[#dce5ef] bg-white/90 pl-10 text-[#222222] placeholder:text-[#8e8e93] shadow-[0_6px_18px_rgba(24,40,72,0.05)] focus-visible:border-[#3b82f6] focus-visible:ring-[#3b82f6]/20 dark:border-white/12 dark:bg-white/8 dark:text-white dark:placeholder:text-white/38 dark:shadow-[0_12px_26px_rgba(2,6,23,0.24)] dark:focus-visible:border-sky-400/70 dark:focus-visible:ring-sky-400/20'

const validateAuthForm = (values, isRegisterMode, passwordPolicy) => {
  const nextErrors = {}
  const username = values.username.trim()
  const nickname = values.nickname.trim()

  if (!username) {
    nextErrors.username = '请输入用户名'
  } else if (isRegisterMode) {
    if (!REGISTER_USERNAME_PATTERN.test(username)) {
      nextErrors.username = '用户名需为 3-20 位字母、数字、点、下划线或短横线，并以字母或数字开头'
    }
  } else if (username.length < 3) {
    nextErrors.username = '用户名至少 3 个字符'
  }

  if (isRegisterMode && nickname.length > 30) {
    nextErrors.nickname = '昵称长度不能超过 30 个字符'
  }

  if (isRegisterMode) {
    const passwordError = validatePasswordAgainstPolicy(values.password, passwordPolicy)
    if (passwordError) {
      nextErrors.password = passwordError
    }
  } else if (!values.password) {
    nextErrors.password = '请输入密码'
  }

  return nextErrors
}

const buildPasswordRulePills = (policy) => {
  const pills = [
    {
      key: 'length',
      label: `${policy.password_min_length}位+`,
      title: `密码长度至少 ${policy.password_min_length} 位`,
    },
  ]
  if (policy.password_require_uppercase) {
    pills.push({ key: 'uppercase', label: '大写', title: '需包含至少一个大写字母 (A-Z)' })
  }
  if (policy.password_require_lowercase) {
    pills.push({ key: 'lowercase', label: '小写', title: '需包含至少一个小写字母 (a-z)' })
  }
  if (policy.password_require_digits) {
    pills.push({ key: 'digits', label: '数字', title: '需包含至少一个数字 (0-9)' })
  }
  if (policy.password_require_special) {
    pills.push({ key: 'special', label: '符号', title: '需包含至少一个特殊字符 (!@#$%^&* 等)' })
  }
  return pills
}

const Login = ({ initialMode = 'login' }) => {
  const [loading, setLoading] = useState(false)
  const [mode, setMode] = useState(initialMode === 'register' ? 'register' : 'login')
  const [showPassword, setShowPassword] = useState(false)
  const [formValues, setFormValues] = useState({ username: '', nickname: '', password: '' })
  const [fieldErrors, setFieldErrors] = useState({})
  const themeToggleRef = useRef(null)
  const navigate = useNavigate()
  const { resolvedTheme, setTheme } = useTheme()
  const appMeta = useAppMeta()
  const { handleBusinessError, showSuccess } = useErrorHandler()

  const registrationEnabled = Boolean(appMeta.registration_enabled)
  const isRegisterMode = registrationEnabled && mode === 'register'
  const appTitle = appMeta.app_title || 'React FastAPI Admin'
  const appSubtitle =
    appMeta.project_name && appMeta.project_name !== appMeta.app_title
      ? appMeta.project_name
      : 'Control Center'

  const passwordPolicy = useMemo(
    () => normalizePasswordPolicy(appMeta.password_policy),
    [appMeta.password_policy],
  )
  const passwordStrength = useMemo(
    () => checkPasswordStrength(formValues.password, passwordPolicy),
    [formValues.password, passwordPolicy],
  )
  const passwordRulePills = useMemo(() => buildPasswordRulePills(passwordPolicy), [passwordPolicy])

  useEffect(() => {
    document.title = `${isRegisterMode ? '注册' : '登录'} - ${appTitle}`
  }, [appTitle, isRegisterMode])

  const updateField = (name, value) => {
    setFormValues((current) => ({ ...current, [name]: value }))
    setFieldErrors((current) => ({ ...current, [name]: undefined }))
  }

  const handleToggleMode = () => {
    if (!registrationEnabled || loading) {
      return
    }
    setMode((current) => (current === 'register' ? 'login' : 'register'))
    setFieldErrors({})
  }

  const handleThemeToggle = () => {
    const nextTheme = resolvedTheme === 'dark' ? 'light' : 'dark'
    const rect = themeToggleRef.current?.getBoundingClientRect()
    setTheme(
      nextTheme,
      rect
        ? {
            origin: {
              x: rect.left + rect.width / 2,
              y: rect.top + rect.height / 2,
            },
          }
        : undefined,
    )
  }

  const handleSubmit = async (event) => {
    event.preventDefault()

    const nextErrors = validateAuthForm(formValues, isRegisterMode, passwordPolicy)
    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors)
      return
    }

    setLoading(true)
    try {
      const normalizedUsername = formValues.username.trim()
      const normalizedNickname = formValues.nickname.trim()

      const response = isRegisterMode
        ? await api.auth.register({
            username: normalizedUsername,
            password: formValues.password,
            nickname: normalizedNickname || undefined,
          })
        : await api.auth.login({
            username: normalizedUsername,
            password: formValues.password,
          })

      setAccessToken(response.data.access_token)
      markRefreshSession(true)

      const [userInfo, userMenu, userApi] = await Promise.all([
        api.auth.getUserInfo(),
        api.auth.getUserMenu(),
        api.auth.getUserApi(),
      ])

      setStoredUserInfo(userInfo.data)
      setStoredMenus(userMenu.data || [])
      setStoredApiPermissions(userApi.data || [])

      showSuccess(isRegisterMode ? '注册成功' : '登录成功')
      navigate(findFirstAccessiblePath(userMenu.data || []), { replace: true })
    } catch (error) {
      clearSession()
      handleBusinessError(
        error,
        isRegisterMode ? '注册失败，请检查输入信息' : '登录失败，请检查用户名和密码',
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      className={cn(
        loginBackgroundClass,
        'relative flex min-h-svh w-full items-center justify-center overflow-x-hidden overflow-y-auto px-4 py-8 sm:px-6 lg:px-8',
      )}
    >
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_16%_14%,rgba(255,255,255,0.46),transparent_26%),radial-gradient(circle_at_82%_18%,rgba(20,86,240,0.06),transparent_26%),radial-gradient(circle_at_22%_84%,rgba(234,94,193,0.06),transparent_26%),radial-gradient(circle_at_84%_78%,rgba(61,174,255,0.08),transparent_24%)] dark:bg-[radial-gradient(circle_at_16%_14%,rgba(56,189,248,0.07),transparent_26%),radial-gradient(circle_at_82%_18%,rgba(99,102,241,0.08),transparent_26%),radial-gradient(circle_at_22%_84%,rgba(244,114,182,0.05),transparent_24%),radial-gradient(circle_at_84%_78%,rgba(14,165,233,0.06),transparent_22%)]" />

      <div className="fixed top-4 right-4 z-30 flex items-center gap-2 sm:top-6 sm:right-6">
        <Button
          ref={themeToggleRef}
          type="button"
          variant="outline"
          size="icon"
          className="relative size-9 rounded-full border-[#dfe7f1]/90 bg-white/80 text-[#222222] shadow-sm backdrop-blur hover:bg-white dark:border-white/12 dark:bg-[#111827]/80 dark:text-white dark:hover:bg-[#1f2937]/90"
          onClick={handleThemeToggle}
          aria-label={resolvedTheme === 'dark' ? '切换到浅色模式' : '切换到深色模式'}
          title={resolvedTheme === 'dark' ? '浅色模式' : '深色模式'}
        >
          <SunIcon className="scale-100 rotate-0 transition-all duration-200 dark:scale-0 dark:-rotate-90" />
          <MoonStarIcon className="absolute scale-0 rotate-90 transition-all duration-200 dark:scale-100 dark:rotate-0" />
          <span className="sr-only">切换界面主题</span>
        </Button>
      </div>

      <div className="relative z-10 w-full max-w-[58rem]">
        <div className="relative grid w-full overflow-hidden rounded-[32px] border border-white/80 bg-white/95 shadow-[0_28px_80px_rgba(15,23,42,0.12),0_10px_28px_rgba(44,30,116,0.08)] backdrop-blur transition-[min-height] duration-350 ease-[cubic-bezier(0.22,1,0.36,1)] dark:border-white/10 dark:bg-[#111827]/92 dark:shadow-[0_30px_90px_rgba(2,6,23,0.58),0_12px_32px_rgba(2,6,23,0.32)] lg:min-h-[39rem] lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)]">
          <section className="flex min-h-[500px] flex-col justify-center px-6 py-8 sm:px-10 lg:px-12">
            <div
              className={cn(
                'flex flex-col transition-[gap] duration-350 ease-[cubic-bezier(0.22,1,0.36,1)]',
                isRegisterMode ? 'gap-6' : 'gap-8',
              )}
            >
              <BrandLogo
                className="items-center"
                markClassName="size-11 rounded-[16px] shadow-[0_12px_16px_-4px_rgba(36,36,36,0.12)]"
                titleClassName="text-[#222222] dark:text-white"
                subtitleClassName="text-[#8e8e93] dark:text-white/50"
                title={appTitle}
                subtitle={appSubtitle}
              />

              <div className="flex flex-col gap-3.5">
                <div className="inline-flex w-fit items-center gap-2 rounded-full border border-[#dfe7f1] bg-white/80 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-[#45515e] shadow-[0_4px_12px_rgba(24,40,72,0.05)] dark:border-white/10 dark:bg-white/8 dark:text-white/70 dark:shadow-[0_10px_26px_rgba(2,6,23,0.22)]">
                  <ShieldCheckIcon className="size-3.5 text-[#1456f0] dark:text-sky-300" />
                  Secure Access
                </div>

                <div
                  key={isRegisterMode ? 'register-copy' : 'login-copy'}
                  className="auth-copy-enter flex flex-col gap-1.5"
                >
                  <h1 className="text-[2.1rem] leading-[1.12] font-semibold tracking-[-0.04em] text-[#222222] dark:text-white sm:text-[2.5rem]">
                    {isRegisterMode ? 'CreateAccount' : 'WelcomeBack'}
                  </h1>
                  <p className="max-w-[340px] text-sm leading-6 text-[#45515e] dark:text-white/62">
                    {isRegisterMode
                      ? `创建账号后进入 ${appTitle} 管理台。`
                      : `使用账号和密码进入 ${appTitle} 管理台。`}
                  </p>
                </div>
              </div>

              <form onSubmit={handleSubmit} className="flex flex-col" noValidate>
                <Field data-invalid={Boolean(fieldErrors.username)} className="gap-2">
                  <FieldLabel
                    htmlFor="login-username"
                    required
                    className="text-sm font-semibold text-[#222222] dark:text-white/88"
                  >
                    用户名
                  </FieldLabel>
                  <div className="relative">
                    <UserRoundIcon className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-[#8e8e93] dark:text-white/42" />
                    <Input
                      id="login-username"
                      name="username"
                      type="text"
                      autoComplete="username"
                      required
                      className={authInputClassName}
                      placeholder={isRegisterMode ? '3-20 位字母、数字或 _.-' : '请输入用户名'}
                      value={formValues.username}
                      onChange={(event) => updateField('username', event.target.value)}
                      aria-invalid={Boolean(fieldErrors.username)}
                    />
                  </div>
                  <FieldError>{fieldErrors.username}</FieldError>
                </Field>

                {/* Inner padding preserves input ring/shadow when expanded while outer 0fr collapses cleanly to 0px. */}
                <div
                  className={cn(
                    '-mx-4 grid transition-[grid-template-rows,margin-top,margin-bottom,opacity,translate] duration-350 ease-[cubic-bezier(0.22,1,0.36,1)]',
                    isRegisterMode
                      ? 'mt-2 -mb-4 translate-y-0 grid-rows-[1fr] opacity-100'
                      : 'pointer-events-none mt-0 mb-0 -translate-y-2 grid-rows-[0fr] opacity-0',
                  )}
                  aria-hidden={!isRegisterMode}
                >
                  <div className="min-h-0 overflow-hidden">
                    <div className="px-4 pt-3 pb-4">
                      <Field data-invalid={Boolean(fieldErrors.nickname)} className="gap-2">
                        <FieldLabel
                          htmlFor="login-nickname"
                          className="text-sm font-semibold text-[#222222] dark:text-white/88"
                        >
                          昵称
                        </FieldLabel>
                        <div className="relative">
                          <UserPlusIcon className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-[#8e8e93] dark:text-white/42" />
                          <Input
                            id="login-nickname"
                            name="nickname"
                            type="text"
                            autoComplete="nickname"
                            tabIndex={isRegisterMode ? undefined : -1}
                            className={authInputClassName}
                            placeholder="可选，默认使用用户名"
                            value={formValues.nickname}
                            onChange={(event) => updateField('nickname', event.target.value)}
                            aria-invalid={Boolean(fieldErrors.nickname)}
                          />
                        </div>
                        <FieldError>{fieldErrors.nickname}</FieldError>
                      </Field>
                    </div>
                  </div>
                </div>

                <Field data-invalid={Boolean(fieldErrors.password)} className="mt-5 gap-2">
                  <FieldLabel
                    htmlFor="login-password"
                    required
                    className="text-sm font-semibold text-[#222222] dark:text-white/88"
                  >
                    密码
                  </FieldLabel>
                  <div className="relative">
                    <KeyRoundIcon className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-[#8e8e93] dark:text-white/42" />
                    <Input
                      id="login-password"
                      name="password"
                      type={showPassword ? 'text' : 'password'}
                      required
                      autoComplete={isRegisterMode ? 'new-password' : 'current-password'}
                      className={cn(authInputClassName, 'pr-10')}
                      placeholder={
                        isRegisterMode
                          ? `至少 ${passwordPolicy.password_min_length} 位`
                          : '请输入密码'
                      }
                      value={formValues.password}
                      onChange={(event) => updateField('password', event.target.value)}
                      aria-invalid={Boolean(fieldErrors.password)}
                    />
                    <button
                      type="button"
                      tabIndex={-1}
                      onClick={() => setShowPassword((current) => !current)}
                      aria-label={showPassword ? '隐藏密码' : '显示密码'}
                      className="absolute top-1/2 right-3 inline-flex size-7 -translate-y-1/2 items-center justify-center rounded-lg text-[#8e8e93] transition-colors hover:bg-black/5 hover:text-[#222222] dark:text-white/45 dark:hover:bg-white/10 dark:hover:text-white"
                    >
                      {showPassword ? (
                        <EyeOffIcon className="size-4" />
                      ) : (
                        <EyeIcon className="size-4" />
                      )}
                    </button>
                  </div>
                  <FieldError>{fieldErrors.password}</FieldError>
                </Field>

                <div
                  className={cn(
                    'grid transition-[grid-template-rows,margin-top,opacity,translate] duration-350 ease-[cubic-bezier(0.22,1,0.36,1)]',
                    isRegisterMode
                      ? 'mt-2.5 translate-y-0 grid-rows-[1fr] opacity-100'
                      : 'pointer-events-none mt-0 -translate-y-1.5 grid-rows-[0fr] opacity-0',
                  )}
                  aria-hidden={!isRegisterMode}
                >
                  <div className="min-h-0 overflow-hidden">
                    <div className="flex flex-nowrap items-center gap-1.5 py-0.5">
                      {passwordRulePills.map((rule) => {
                        const passed =
                          Boolean(formValues.password) && passwordStrength.passed.includes(rule.key)
                        return (
                          <span
                            key={rule.key}
                            title={rule.title}
                            className={cn(
                              'inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] leading-4 font-medium whitespace-nowrap transition-colors duration-200',
                              passed
                                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/30 dark:bg-emerald-400/12 dark:text-emerald-300'
                                : 'border-[#dfe7f1] bg-[#f6f8fc] text-[#45515e] dark:border-white/10 dark:bg-white/6 dark:text-white/58',
                            )}
                          >
                            <span className="flex size-3 shrink-0 items-center justify-center">
                              {passed ? (
                                <CheckIcon className="size-3" />
                              ) : (
                                <span className="size-1.5 rounded-full bg-current opacity-40" />
                              )}
                            </span>
                            <span>{rule.label}</span>
                          </span>
                        )
                      })}
                    </div>
                  </div>
                </div>

                <div className="mt-6 flex flex-col gap-2.5">
                  <Button
                    type="submit"
                    variant="outline"
                    disabled={loading}
                    className="relative mx-auto h-12 w-[88%] overflow-hidden rounded-[1.45rem] border-slate-300/85 bg-white/72 text-[#18181b] shadow-[0_12px_28px_rgba(148,163,184,0.18)] backdrop-blur-md transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-300 hover:bg-white/90 hover:text-[#18181b] hover:shadow-[0_16px_34px_rgba(148,163,184,0.22)] focus-visible:ring-slate-300/55 disabled:border-slate-200/80 disabled:bg-white/58 disabled:text-slate-500 disabled:opacity-100 disabled:shadow-none disabled:hover:translate-y-0 dark:border-white/15 dark:bg-white/12 dark:text-white dark:shadow-[0_14px_30px_rgba(2,6,23,0.32)] dark:hover:border-white/22 dark:hover:bg-white/16 dark:hover:text-white dark:hover:shadow-[0_18px_36px_rgba(2,6,23,0.38)] dark:disabled:border-white/10 dark:disabled:bg-white/8 dark:disabled:text-white/45"
                  >
                    <span className="pointer-events-none absolute inset-x-4 top-1 h-3 rounded-full bg-white/75 blur-sm dark:bg-white/14" />
                    <span className="pointer-events-none absolute inset-[1px] rounded-[1.35rem] border border-white/55 dark:border-white/10" />
                    <span
                      key={isRegisterMode ? 'submit-register' : 'submit-login'}
                      className="auth-copy-enter relative z-10 flex items-center gap-2 font-semibold tracking-[-0.01em]"
                    >
                      {loading ? (
                        <LoaderCircleIcon className="size-4 animate-spin" />
                      ) : (
                        <ArrowRightIcon className="size-4" />
                      )}
                      {loading
                        ? isRegisterMode
                          ? '注册中...'
                          : '登录中...'
                        : isRegisterMode
                          ? '注册并进入'
                          : '登录后台'}
                    </span>
                  </Button>

                  <div
                    className={cn(
                      'grid overflow-hidden transition-[grid-template-rows,opacity] duration-350 ease-[cubic-bezier(0.22,1,0.36,1)]',
                      registrationEnabled
                        ? 'grid-rows-[1fr] opacity-100'
                        : 'pointer-events-none grid-rows-[0fr] opacity-0',
                    )}
                    aria-hidden={!registrationEnabled}
                  >
                    <div className="min-h-0">
                      <Button
                        type="button"
                        variant="ghost"
                        tabIndex={registrationEnabled ? undefined : -1}
                        className="mx-auto flex h-10 w-[88%] rounded-[1.2rem] text-[#45515e] hover:bg-black/5 hover:text-[#18181b] dark:text-white/62 dark:hover:bg-white/8 dark:hover:text-white"
                        onClick={handleToggleMode}
                        disabled={loading}
                      >
                        <span
                          key={isRegisterMode ? 'switch-to-login' : 'switch-to-register'}
                          className="auth-copy-enter"
                        >
                          {isRegisterMode ? '已有账号，返回登录' : '没有账号，注册一个'}
                        </span>
                      </Button>
                    </div>
                  </div>
                </div>
              </form>
            </div>
          </section>

          <section className="relative hidden overflow-hidden border-l border-[#e5e7eb] bg-[#f8fafc] dark:border-white/10 dark:bg-[#0c1320] lg:flex">
            <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(180deg,rgba(255,255,255,0.48),transparent_38%)] dark:bg-[linear-gradient(180deg,rgba(255,255,255,0.04),transparent_38%)]" />
            <div className="relative flex flex-1 items-stretch justify-stretch">
              <LoginPageImageStage
                src={appMeta.login_page_image_url}
                mode={appMeta.login_page_image_mode || 'contain'}
                zoom={appMeta.login_page_image_zoom ?? 1}
                positionX={appMeta.login_page_image_position_x ?? 50}
                positionY={appMeta.login_page_image_position_y ?? 50}
                fillParent
                frameClassName="rounded-none"
                imageClassName="rounded-none"
              />
            </div>
          </section>
        </div>

        <p
          key={isRegisterMode ? 'footer-register' : 'footer-login'}
          className="auth-copy-enter mt-5 text-center text-xs leading-6 text-[#64748b] dark:text-white/48"
        >
          {isRegisterMode
            ? '注册成功后将自动登录并绑定默认角色，同步跳转到你当前可访问的页面。'
            : '登录后会自动同步用户信息、菜单与 API 权限，并跳转到你当前可访问的页面。'}
        </p>
      </div>
    </div>
  )
}

export default Login
