import hashlib
from urllib.parse import urlparse

from fastapi import APIRouter, Cookie, File, Request, Response, UploadFile
from pydantic import ValidationError as PydanticValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.core.ctx import CTX_USER_ID, CTX_USER_NAME
from app.core.dependency import AuthControl, CurrentUser
from app.core.exceptions import AuthenticationError, AuthorizationError, InvalidParameterError, ValidationError
from app.schemas.base import Success
from app.schemas.login import CredentialsSchema, RegisterSchema
from app.schemas.users import ProfileUpdate, UpdatePassword
from app.settings import settings
from app.services import auth_service
from app.services.upload_service import upload_service
from app.utils.jwt_utils import decode_token
from app.utils.password import get_password_policy

router = APIRouter()


def set_refresh_token_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.REFRESH_TOKEN_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=settings.refresh_token_cookie_secure,
        samesite=settings.REFRESH_TOKEN_COOKIE_SAMESITE,
        path="/api",
    )


def clear_refresh_token_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_TOKEN_COOKIE_NAME,
        path="/api",
        httponly=True,
        secure=settings.refresh_token_cookie_secure,
        samesite=settings.REFRESH_TOKEN_COOKIE_SAMESITE,
    )


def _extract_origin_from_headers(request: Request) -> str:
    origin = (request.headers.get("origin") or "").strip()
    if origin:
        return origin.rstrip("/")
    referer = (request.headers.get("referer") or "").strip()
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    return ""


def verify_refresh_request_origin(request: Request) -> None:
    """Reject cross-origin or headerless cookie-only refresh requests (CSRF defense)."""
    if (request.headers.get("x-requested-with") or "").strip().lower() != "xmlhttprequest":
        raise AuthorizationError("刷新令牌请求缺少安全校验头")

    if (request.headers.get("sec-fetch-site") or "").strip().lower() == "cross-site":
        raise AuthorizationError("跨站刷新令牌请求被拒绝")

    request_origin = _extract_origin_from_headers(request)
    if not request_origin:
        raise AuthorizationError("跨站刷新令牌请求被拒绝")

    parsed_origin = urlparse(request_origin)
    origin_scheme = (parsed_origin.scheme or "").strip().lower()
    origin_host = (parsed_origin.netloc or "").strip().lower()
    if origin_scheme not in {"http", "https"} or not origin_host:
        raise AuthorizationError("跨站刷新令牌请求被拒绝")

    allowed_origins = {origin.rstrip("/").lower() for origin in settings.CORS_ORIGINS if origin and origin != "*"}
    if request_origin.lower() in allowed_origins:
        return

    direct_ip = request.client.host if request.client else ""
    trusted_proxy = AuthControl.is_trusted_proxy_ip(direct_ip)

    effective_scheme = (request.url.scheme or "http").strip().lower()
    if trusted_proxy:
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        if forwarded_proto == "https":
            effective_scheme = "https"
    if effective_scheme == "https" and origin_scheme != "https":
        raise AuthorizationError("跨站刷新令牌请求被拒绝")

    host_header = (request.headers.get("host") or "").strip().lower()
    if host_header and origin_host == host_header:
        return

    if trusted_proxy:
        forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip().lower()
        if forwarded_host and origin_host == forwarded_host:
            return

    raise AuthorizationError("跨站刷新令牌请求被拒绝")


def build_public_token_payload(payload: dict) -> dict:
    return {key: value for key, value in payload.items() if key != "refresh_token"}


def attach_audit_user_from_token_payload(request: Request, payload: dict) -> None:
    access_token = payload.get("access_token")
    username = str(payload.get("username") or "").strip()
    user_id = 0
    if isinstance(access_token, str) and access_token:
        try:
            decoded = decode_token(access_token, expected_type="access")
            user_id = int(decoded.get("user_id") or 0)
            if not username:
                username = str(decoded.get("username") or "").strip()
        except Exception:
            pass

    if user_id:
        request.state.audit_user_id = user_id
        CTX_USER_ID.set(user_id)
    if username:
        request.state.audit_username = username
        CTX_USER_NAME.set(username)


@router.post("/access_token", summary="获取token")
async def login_access_token(credentials: CredentialsSchema, request: Request):
    client_ip = AuthControl.get_client_ip(request)
    normalized_username = credentials.username.strip().lower()
    account_hash = hashlib.sha256(normalized_username.encode("utf-8")).hexdigest()[:32]
    await AuthControl.enforce_auth_rate_limit(
        f"login_ip:{client_ip}",
        max_requests=settings.AUTH_RATE_LIMIT_MAX_REQUESTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    await AuthControl.enforce_auth_rate_limit(
        f"login:{client_ip}:{account_hash}",
        max_requests=settings.AUTH_RATE_LIMIT_MAX_REQUESTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    await AuthControl.enforce_auth_rate_limit(
        f"login_acct:{account_hash}",
        max_requests=settings.AUTH_RATE_LIMIT_MAX_REQUESTS * 3,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    payload = await auth_service.login(credentials)
    attach_audit_user_from_token_payload(request, payload)
    resp = Success(data=build_public_token_payload(payload))
    set_refresh_token_cookie(resp, payload["refresh_token"])
    return resp


@router.post("/register", summary="用户注册", openapi_extra={"skip_api_catalog": True})
async def register_user(req_in: RegisterSchema, request: Request):
    client_ip = AuthControl.get_client_ip(request)
    await AuthControl.enforce_auth_rate_limit(
        f"register:{client_ip}",
        max_requests=settings.AUTH_RATE_LIMIT_MAX_REQUESTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    payload = await auth_service.register(req_in)
    attach_audit_user_from_token_payload(request, payload)
    resp = Success(data=build_public_token_payload(payload), msg="注册成功")
    set_refresh_token_cookie(resp, payload["refresh_token"])
    return resp


@router.post("/refresh_token", summary="刷新访问令牌")
async def refresh_token(
    raw_request: Request,
    refresh_token_cookie: str | None = Cookie(default=None, alias=settings.REFRESH_TOKEN_COOKIE_NAME),
):
    verify_refresh_request_origin(raw_request)
    client_ip = AuthControl.get_client_ip(raw_request)
    await AuthControl.enforce_auth_rate_limit(
        f"refresh:{client_ip}",
        max_requests=settings.AUTH_RATE_LIMIT_MAX_REQUESTS * 2,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    if not refresh_token_cookie:
        raise AuthenticationError("缺少刷新令牌")

    payload = await auth_service.refresh_access_token(refresh_token_cookie)
    attach_audit_user_from_token_payload(raw_request, payload)
    resp = Success(data=build_public_token_payload(payload))
    set_refresh_token_cookie(resp, payload["refresh_token"])
    return resp


@router.get("/app_meta", summary="查看应用元信息", openapi_extra={"skip_api_catalog": True})
async def get_app_meta():
    return Success(
        data={
            "app_title": settings.APP_TITLE,
            "project_name": settings.PROJECT_NAME,
            "app_description": settings.APP_DESCRIPTION,
            "login_page_image_url": settings.LOGIN_PAGE_IMAGE_URL,
            "login_page_image_mode": settings.LOGIN_PAGE_IMAGE_MODE,
            "login_page_image_zoom": settings.LOGIN_PAGE_IMAGE_ZOOM,
            "login_page_image_position_x": settings.LOGIN_PAGE_IMAGE_POSITION_X,
            "login_page_image_position_y": settings.LOGIN_PAGE_IMAGE_POSITION_Y,
            "notification_position": settings.NOTIFICATION_POSITION,
            "notification_duration": settings.NOTIFICATION_DURATION,
            "notification_visible_toasts": settings.NOTIFICATION_VISIBLE_TOASTS,
            "registration_enabled": settings.REGISTRATION_ENABLED,
            "password_policy": get_password_policy(),
        }
    )


@router.get("/userinfo", summary="查看用户信息")
async def get_userinfo(current_user: CurrentUser):
    return Success(data=await auth_service.get_current_user_info(current_user))


@router.get("/profile_overview", summary="查看个人中心概览", openapi_extra={"skip_api_catalog": True})
async def get_profile_overview(current_user: CurrentUser):
    return Success(data=await auth_service.get_profile_overview(current_user))


@router.get("/usermenu", summary="查看用户菜单")
async def get_user_menu(current_user: CurrentUser):
    return Success(data=await auth_service.get_current_user_menu(current_user))


@router.get("/userapi", summary="查看用户API")
async def get_user_api(current_user: CurrentUser):
    return Success(data=await auth_service.get_current_user_api_permissions(current_user))


@router.get("/overview", summary="查看管理台概览")
async def get_overview(current_user: CurrentUser):
    return Success(data=await auth_service.get_platform_overview(current_user))


@router.get("/password_policy", summary="查看密码策略")
async def get_runtime_password_policy(_current_user: CurrentUser):
    return Success(data=get_password_policy())


@router.post("/update_password", summary="修改密码")
async def update_user_password(req_in: UpdatePassword, current_user: CurrentUser):
    await auth_service.update_current_user_password(current_user, req_in)
    resp = Success(msg="修改成功")
    clear_refresh_token_cookie(resp)
    return resp


def _form_str_or_none(form, key: str) -> str | None:
    """Read a text field from multipart form data, treating blanks as None."""
    value = form.get(key)
    if not isinstance(value, str):
        return None
    trimmed = value.strip()
    return trimmed or None


def _build_profile_update(data: dict) -> ProfileUpdate:
    try:
        return ProfileUpdate.model_validate(data)
    except PydanticValidationError as exc:
        errors = exc.errors()
        message = errors[0].get("msg") if errors else "数据验证失败"
        raise ValidationError(str(message)) from exc


@router.post("/update_profile", summary="更新个人信息")
async def update_user_profile(request: Request, current_user: CurrentUser):
    """Update the current user's profile.

    Accepts either JSON (avatar handled via the `avatar` URL) or multipart form-data
    (avatar handled via `avatar_mode` + `avatar_file`, matching the deferred-upload flow).
    """
    content_type = (request.headers.get("content-type") or "").lower()
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        profile_data: dict = {
            "nickname": _form_str_or_none(form, "nickname"),
            "email": _form_str_or_none(form, "email"),
            "phone": _form_str_or_none(form, "phone"),
        }
        avatar_mode = (str(form.get("avatar_mode") or "keep")).strip().lower()
        avatar_file = None
        if avatar_mode == "replace":
            avatar_file = form.get("avatar_file")
            if not isinstance(avatar_file, StarletteUploadFile):
                raise ValidationError("请选择要上传的头像文件")
        elif avatar_mode == "remove":
            profile_data["avatar"] = ""

        # Validate profile fields BEFORE uploading binary files so validation errors never leak orphan files.
        payload = _build_profile_update(profile_data)
        if avatar_mode == "replace" and avatar_file is not None:
            upload_result = await upload_service.upload_avatar(avatar_file)
            payload = _build_profile_update({**profile_data, "avatar": upload_result["url"]})
    else:
        try:
            body_data = await request.json()
        except Exception as exc:
            raise InvalidParameterError("请求体必须为合法 JSON") from exc
        if not isinstance(body_data, dict):
            raise InvalidParameterError("请求体必须为 JSON 对象")
        payload = _build_profile_update(body_data)

    await auth_service.update_current_user_profile(current_user, payload)
    return Success(msg="个人信息更新成功")


@router.post("/upload_avatar", summary="上传头像")
async def upload_avatar(_current_user: CurrentUser, file: UploadFile = File(...)):
    return Success(data=await upload_service.upload_avatar(file))


@router.post("/logout", summary="用户注销")
async def logout(current_user: CurrentUser):
    await auth_service.logout(current_user)
    resp = Success(msg="注销成功")
    clear_refresh_token_cookie(resp)
    return resp
