from time import time
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import case, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .database import Database
from .errors import ApiError, error_responses
from .models import AuthSession, LoginWindow, User
from .schemas import LoginInput, LoginResult, RegisterInput, Registration, UserInfo


router = APIRouter(prefix="/api/auth", tags=["auth"])
hasher = PasswordHasher()
password_workers = CapacityLimiter(4)
cookie_auth = APIKeyCookie(name="access_token", auto_error=False)
bearer_auth = HTTPBearer(auto_error=False)
CookieToken = Annotated[str | None, Depends(cookie_auth)]
BearerToken = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_auth)]


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(hasher.hash, password, limiter=password_workers)


def verify_password(encoded: str, password: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


async def reserve_login_attempt(db: AsyncSession, client: str):
    now = int(time())
    expired = LoginWindow.started_at <= now - 60
    statement = (
        update(LoginWindow)
        .where(LoginWindow.client == client, or_(expired, LoginWindow.attempts < 5))
        .values(
            started_at=case((expired, now), else_=LoginWindow.started_at),
            attempts=case((expired, 1), else_=LoginWindow.attempts + 1),
        )
    )
    for retry in (False, True):
        try:
            async with db.begin():
                result = await db.execute(statement)
                if result.rowcount:
                    return
                if await db.get(LoginWindow, client):
                    result = await db.execute(statement)
                    if not result.rowcount:
                        raise ApiError(
                            429,
                            "RATE_LIMITED",
                            "Bạn đã thử nhiều lần. Hãy thử lại sau một phút.",
                        )
                    return
                db.add(LoginWindow(client=client, started_at=now, attempts=1))
            return
        except IntegrityError:
            if retry:
                raise


def create_token(db: AsyncSession, user: User, settings: Settings) -> tuple[str, int]:
    ttl = settings.access_token_expire_minutes * 60
    now = int(time())
    session_id = uuid4()
    db.add(AuthSession(id=session_id, user_id=user.id, expires_at=now + ttl))
    token = jwt.encode(
        {"sub": str(user.id), "jti": str(session_id), "iat": now, "exp": now + ttl},
        settings.secret_key.get_secret_value(),
        algorithm="HS256",
    )
    return token, ttl


def set_session_cookie(
    response: Response, token: str, settings: Settings, max_age: int | None
):
    response.set_cookie(
        "access_token",
        token,
        max_age=max_age,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def session_claims(token: str, settings: Settings) -> tuple[UUID, UUID]:
    try:
        claims = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "jti", "iat", "exp"]},
        )
        return UUID(claims["jti"]), UUID(claims["sub"])
    except jwt.ExpiredSignatureError as error:
        raise ApiError(401, "TOKEN_EXPIRED", "Phiên đăng nhập đã hết hạn.") from error
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError) as error:
        raise ApiError(401, "UNAUTHENTICATED", "Vui lòng đăng nhập.") from error


async def get_current_user(
    request: Request, cookie: CookieToken, bearer: BearerToken
) -> UserInfo:
    token = bearer.credentials if bearer else cookie
    if not token:
        raise ApiError(401, "UNAUTHENTICATED", "Vui lòng đăng nhập.")
    session_id, user_id = session_claims(token, request.app.state.settings)
    async with request.app.state.sessions() as db:
        user = await db.scalar(
            select(User)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.id == session_id,
                AuthSession.expires_at > int(time()),
                User.id == user_id,
                User.status == "active",
            )
        )
        if not user:
            raise ApiError(
                401, "UNAUTHENTICATED", "Phiên đăng nhập không còn hiệu lực."
            )
        return UserInfo.model_validate(user)


CurrentUser = Annotated[UserInfo, Depends(get_current_user)]


async def create_account(db: AsyncSession, body: RegisterInput, settings: Settings):
    if body.role == "artisan" and not body.workshop_name:
        raise ApiError(
            400,
            "VALIDATION_ERROR",
            "Nhập tên xưởng.",
            {"fields": {"workshop_name": "Nhập tên hộ hoặc xưởng."}},
        )
    email = str(body.email).casefold()
    user = User(
        email=email,
        name=body.name or email.split("@", 1)[0][:100],
        password_hash=await hash_password(body.password),
        role=body.role,
        status="active" if body.role == "buyer" else "pending",
        workshop_name=body.workshop_name if body.role == "artisan" else None,
    )
    try:
        async with db.begin():
            db.add(user)
            await db.flush()
            token = (
                create_token(db, user, settings)[0] if user.status == "active" else None
            )
    except IntegrityError as error:
        async with db.begin():
            exists = await db.scalar(select(User.id).where(User.email == email))
        if exists is None:
            raise
        raise ApiError(
            409,
            "EMAIL_EXISTS",
            "Email này đã được sử dụng.",
            {"fields": {"email": "Email này đã được sử dụng."}},
        ) from error
    return user, token


@router.post(
    "/register",
    response_model=Registration,
    status_code=201,
    responses=error_responses(400, 409),
)
async def register(
    body: RegisterInput, request: Request, response: Response, db: Database
):
    settings = request.app.state.settings
    user, token = await create_account(db, body, settings)
    if token:
        set_session_cookie(response, token, settings, None)
    return Registration(id=user.id, role=user.role, status=user.status)


async def authenticate(db: AsyncSession, body: LoginInput, request: Request):
    client = request.client.host if request.client else "unknown"
    await reserve_login_attempt(db, client)
    async with db.begin():
        user = await db.scalar(
            select(User).where(User.email == str(body.email).casefold())
        )
        encoded = user.password_hash if user else request.app.state.dummy_password_hash
        valid = await to_thread.run_sync(
            verify_password, encoded, body.password, limiter=password_workers
        )
        if not valid or not user:
            message = "Email hoặc mật khẩu không đúng."
            raise ApiError(
                401, "UNAUTHENTICATED", message, {"fields": {"password": message}}
            )
        if user.status != "active":
            if user.status == "pending":
                raise ApiError(
                    403,
                    "ACCOUNT_PENDING",
                    "Tài khoản hộ gia đình đang chờ Ban quản lý duyệt.",
                )
            raise ApiError(
                403,
                "ACCOUNT_REJECTED",
                "Tài khoản hộ gia đình chưa được duyệt.",
                {"reject_reason": user.reject_reason},
            )
        token, ttl = create_token(db, user, request.app.state.settings)
    return LoginResult(user=UserInfo.model_validate(user), expires_in=ttl), token


@router.post(
    "/login", response_model=LoginResult, responses=error_responses(400, 401, 403, 429)
)
async def login(body: LoginInput, request: Request, response: Response, db: Database):
    result, token = await authenticate(db, body, request)
    set_session_cookie(
        response,
        token,
        request.app.state.settings,
        result.expires_in if body.remember else None,
    )
    return result


async def revoke_session(db: AsyncSession, token: str, settings: Settings):
    try:
        session_id, user_id = session_claims(token, settings)
    except ApiError:
        return
    async with db.begin():
        await db.execute(
            delete(AuthSession).where(
                AuthSession.id == session_id, AuthSession.user_id == user_id
            )
        )


@router.post("/logout", status_code=204)
async def logout(
    request: Request, db: Database, cookie: CookieToken, bearer: BearerToken
):
    settings = request.app.state.settings
    token = bearer.credentials if bearer else cookie
    if token:
        await revoke_session(db, token, settings)
    response = Response(status_code=204)
    response.delete_cookie(
        "access_token", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )
    return response


@router.get("/me", response_model=UserInfo, responses=error_responses(401))
async def me(user: CurrentUser):
    return user
