"""Web authentication endpoints: anonymous sessions, accounts, Google and Discord sign-in.

Identity is always server-derived: anonymous subjects are minted here, account
subjects are account IDs from the database, and external identities (Google, Discord) come only from
a server-side verified code redemption. No route accepts a user identifier from the body.

Browser-cookie endpoints (refresh, logout, Google/Discord start) require the custom
``X-Chisa-Client`` header; together with ``SameSite=Lax`` cookies this blocks
cross-site request forgery because a foreign page cannot send custom headers to
this origin without a CORS preflight that the API never approves. Every
account-mutating endpoint (register, verification, reset, password change)
requires it too.

E-mail-triggering endpoints (register, resend verification, forgot password)
always answer ``202 {"status": "accepted"}`` and deliver mail in a background
task after the response, so neither the body nor the timing reveals whether an
address has an account.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_account_auth_service,
    get_account_email_dispatcher,
    get_discord_identity_provider,
    get_google_identity_provider,
    get_guest_thread_transfer_service,
)
from app.application.security.account_email import AccountEmailDispatcher
from app.application.security.accounts import (
    AccountAuthService,
    AccountLinkRequiredError,
    AccountPendingDeletionError,
    AccountTokenInvalidError,
    EmailClaimRequiredError,
    EmailNotVerifiedError,
    ExternalIdentityRejectedError,
    InvalidCredentialsError,
    LastLoginMethodError,
    SessionInvalidError,
)
from app.application.security.anonymous_session import AnonymousWebSessionService
from app.application.security.guest_transfer import (
    GuestThreadTransferService,
    GuestTransferDeniedError,
)
from app.application.security.oauth_flow import new_oauth_transaction, state_matches
from app.config.settings import settings
from app.domain.interfaces.accounts import IExternalIdentityProvider
from app.domain.models.account import (
    Account,
    AccountPolicyError,
    IssuedAccountSession,
    OutboundAccountEmail,
    normalize_email,
)
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.logging.logger import get_logger
from app.infrastructure.security.jwt_authenticator import (
    AuthenticationError,
    JwtAuthenticator,
    get_token_authenticator,
)
from app.infrastructure.security.oauth_transaction import (
    OAUTH_TRANSACTION_TTL,
    OAuthTransactionError,
    decode_oauth_transaction,
    encode_oauth_transaction,
)
from app.interface.api.dependencies.errors import require_client_header
from app.interface.api.dependencies.human_check import require_human
from app.interface.api.dependencies.security import CurrentPrincipal, get_current_principal
from app.interface.api.pending_deletion import pending_deletion_params, pending_deletion_response
from app.interface.api.schemas.auth import (
    AcceptedResponse,
    AccountSessionResponse,
    AccountSummary,
    AccountTokenRequest,
    AnonymousSessionResponse,
    AuthCapabilitiesResponse,
    ChangePasswordRequest,
    CurrentIdentityResponse,
    DiscordStartRequest,
    DiscordStartResponse,
    EmailPasswordRequest,
    EmailRequest,
    GoogleStartRequest,
    GoogleStartResponse,
    GuestTransferRequest,
    GuestTransferResponse,
    ResetPasswordRequest,
    StatusResponse,
)

log = get_logger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "chisa_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"
OAUTH_COOKIE = "chisa_oauth"
OAUTH_COOKIE_PATH_ROOT = "/api/v1/auth"
_INVALID_CREDENTIALS = "Email hoặc mật khẩu không đúng."
_EMAIL_NOT_VERIFIED = (
    "Email chưa được xác minh. Hãy mở liên kết trong email, hoặc gửi lại email xác minh."
)
INVALID_LINK = "Liên kết không hợp lệ hoặc đã hết hạn."
_LAST_LOGIN_METHOD = "Không thể huỷ liên kết phương thức đăng nhập cuối cùng."
_GUEST_SESSION_INVALID = "Phiên vãng lai không hợp lệ hoặc đã hết hạn."
_EMAIL_UNAVAILABLE = "Đăng ký và khôi phục bằng email tạm thời chưa được bật."

AccountService = Annotated[AccountAuthService, Depends(get_account_auth_service)]
DbSession = Annotated[AsyncSession, Depends(get_db_session)]
EmailDispatcher = Annotated[AccountEmailDispatcher, Depends(get_account_email_dispatcher)]
GuestTransfer = Annotated[GuestThreadTransferService, Depends(get_guest_thread_transfer_service)]
TokenAuthenticator = Annotated[JwtAuthenticator, Depends(get_token_authenticator)]


def _bearer_principal(request: Request) -> PrincipalContext | None:
    """The optional form of ``get_current_principal``: no header is a visitor, a bad one is 401."""
    if request.headers.get("Authorization") is None:
        return None
    return get_current_principal(request)


def _summary(account: Account) -> AccountSummary:
    return AccountSummary(
        email=account.email,
        email_verified=account.email_verified,
        has_password=account.has_password,
        providers=list(account.linked_providers),
    )


def _set_refresh_cookie(response: Response, issued: IssuedAccountSession) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=issued.refresh_expires_in,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
    )


def _session_payload(issued: IssuedAccountSession) -> dict[str, Any]:
    return AccountSessionResponse(
        access_token=issued.access_token,
        expires_in=issued.access_expires_in,
        subject_id=str(issued.account.id),
        account=_summary(issued.account),
    ).model_dump()


def account_session_response(issued: IssuedAccountSession, status_code: int) -> JSONResponse:
    response = JSONResponse(status_code=status_code, content=_session_payload(issued))
    response.headers["Cache-Control"] = "no-store"
    _set_refresh_cookie(response, issued)
    return response


async def _throttle_login_email(email: str, action: str = "login") -> None:
    """Per-address throttle against distributed abuse (the IP limit is separate).

    ``login`` keeps its historical key; e-mail-triggering actions use their own
    buckets so they cannot lock a user out of signing in. Without Redis they are
    refused, while signing in stays available.
    """
    try:
        normalized = normalize_email(email)
    except AccountPolicyError:
        return
    bucket = "auth-email" if action == "login" else f"auth-email-{action}"
    await throttle_identity(bucket, normalized, fail_closed=action != "login")


async def throttle_identity(bucket: str, identity: str, *, fail_closed: bool = False) -> None:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    try:
        allowed, _, retry_after = await redis_service.consume_token_bucket(
            key=f"chisa:ratelimit:{bucket}:v1:{digest}",
            capacity=settings.AUTH_LOGIN_PER_EMAIL_PER_MINUTE,
            refill_period_seconds=60,
            now=time.time(),
        )
    except Exception as error:
        log.error("Identity throttle unavailable", error_type=type(error).__name__)
        if fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service temporarily unavailable",
            ) from error
        return
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )


def _require_email_delivery(dispatcher: AccountEmailDispatcher) -> None:
    if not dispatcher.enabled:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=_EMAIL_UNAVAILABLE)


def _accepted(
    background: BackgroundTasks,
    dispatcher: AccountEmailDispatcher,
    outbound: OutboundAccountEmail | None,
) -> JSONResponse:
    """Uniform 202; mail (if any) is sent after the response has been written."""
    if outbound is not None:
        background.add_task(dispatcher.deliver, outbound)
    response = JSONResponse(
        status_code=status.HTTP_202_ACCEPTED, content=AcceptedResponse().model_dump()
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _account_principal(request: Request) -> PrincipalContext:
    principal = _bearer_principal(request)
    if principal is None or principal.authentication != "account":
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


# Anonymous sessions are kept for compatibility.


@router.post("/anonymous-session", response_model=AnonymousSessionResponse)
async def issue_anonymous_session(
    request: Request, authenticator: TokenAuthenticator
) -> AnonymousSessionResponse:
    """Mint a new anonymous session or rotate a verified *anonymous* web session.

    Account sessions are never converted into anonymous tokens: that would let a
    logged-out (revoked) account keep minting credentials for its subject.
    """
    principal = _bearer_principal(request)
    if principal is not None and (
        principal.source != "web"
        or principal.kind != "user"
        or principal.authentication != "anonymous"
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    service = AnonymousWebSessionService(authenticator, settings.JWT_EXPIRE_MINUTES)
    session = service.issue(principal)
    return AnonymousSessionResponse(
        access_token=session.access_token,
        expires_in=session.expires_in_seconds,
        subject_id=session.subject_id,
    )


@router.post("/guest-transfer", response_model=GuestTransferResponse)
async def transfer_guest_threads(
    body: GuestTransferRequest,
    request: Request,
    session: DbSession,
    accounts: AccountService,
    transfer: GuestTransfer,
    authenticator: TokenAuthenticator,
) -> JSONResponse:
    """Move this browser's guest threads into the signed-in account (IAM-008).

    Two verified credentials are required: the account access token (who receives) and the
    guest's signed session token (proof the caller holds that guest session). The guest
    identity is read from the token, never from a client-supplied ID, so another person's
    thread cannot be named. The browser calls this only after the person agreed.
    """
    require_client_header(request)
    account_principal = _account_principal(request)
    await throttle_identity("auth-guest-transfer", account_principal.subject_id)
    account = await accounts.get_account(session, uuid.UUID(account_principal.subject_id))
    if account is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        guest_principal = authenticator.authenticate_token(body.guest_token)
        moved = await transfer.transfer(account_principal, guest_principal)
    except (AuthenticationError, GuestTransferDeniedError) as error:
        raise HTTPException(status_code=400, detail=_GUEST_SESSION_INVALID) from error
    log.info("Guest threads transferred to account", moved=moved)
    response = JSONResponse(content=GuestTransferResponse(moved=moved).model_dump())
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/capabilities", response_model=AuthCapabilitiesResponse)
async def auth_capabilities(dispatcher: EmailDispatcher) -> AuthCapabilitiesResponse:
    return AuthCapabilitiesResponse(
        google=settings.google_oauth_enabled,
        discord=settings.discord_oauth_enabled,
        password_registration=dispatcher.enabled,
        turnstile_site_key=settings.turnstile_site_key,
        account_deletion=True,
    )


@router.post(
    "/register",
    response_model=AcceptedResponse,
    status_code=202,
    dependencies=[Depends(require_human)],
)
async def register(
    body: EmailPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    session: DbSession,
    service: AccountService,
    dispatcher: EmailDispatcher,
) -> JSONResponse:
    """Create an unverified account (or e-mail the existing owner). Never signs in."""
    require_client_header(request)
    _require_email_delivery(dispatcher)
    await _throttle_login_email(body.email, "register")
    try:
        outbound = await service.register(session, body.email, body.password)
    except AccountPolicyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    await session.commit()
    log.info("Account registration accepted", email_queued=outbound is not None)
    return _accepted(background, dispatcher, outbound)


@router.post("/verify-email", response_model=StatusResponse)
async def verify_email(
    body: AccountTokenRequest, request: Request, session: DbSession, service: AccountService
) -> JSONResponse:
    require_client_header(request)
    try:
        await service.verify_email(session, body.token)
    except AccountTokenInvalidError as error:
        raise HTTPException(status_code=400, detail=INVALID_LINK) from error
    await session.commit()
    log.info("Account e-mail verified")
    response = JSONResponse(content={"status": "verified"})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post(
    "/verify-email/resend",
    response_model=AcceptedResponse,
    status_code=202,
    dependencies=[Depends(require_human)],
)
async def resend_verification(
    body: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    session: DbSession,
    service: AccountService,
    dispatcher: EmailDispatcher,
) -> JSONResponse:
    require_client_header(request)
    _require_email_delivery(dispatcher)
    await _throttle_login_email(body.email, "resend")
    outbound = await service.resend_verification(session, body.email)
    await session.commit()
    return _accepted(background, dispatcher, outbound)


@router.post(
    "/password/forgot",
    response_model=AcceptedResponse,
    status_code=202,
    dependencies=[Depends(require_human)],
)
async def forgot_password(
    body: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    session: DbSession,
    service: AccountService,
    dispatcher: EmailDispatcher,
) -> JSONResponse:
    require_client_header(request)
    _require_email_delivery(dispatcher)
    await _throttle_login_email(body.email, "forgot")
    outbound = await service.request_password_reset(session, body.email)
    await session.commit()
    log.info("Password reset requested", email_queued=outbound is not None)
    return _accepted(background, dispatcher, outbound)


@router.post("/password/reset", response_model=StatusResponse)
async def reset_password(
    body: ResetPasswordRequest, request: Request, session: DbSession, service: AccountService
) -> JSONResponse:
    """Redeem a single-use reset link. All refresh sessions are revoked; sign in again."""
    require_client_header(request)
    try:
        await service.reset_password(session, body.token, body.new_password)
    except AccountPolicyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except AccountTokenInvalidError as error:
        raise HTTPException(status_code=400, detail=INVALID_LINK) from error
    await session.commit()
    log.info("Password reset completed")
    response = JSONResponse(content={"status": "password_reset"})
    response.headers["Cache-Control"] = "no-store"
    clear_refresh_cookie(response)
    return response


@router.post("/password/change", response_model=AccountSessionResponse)
async def change_password(
    body: ChangePasswordRequest, request: Request, session: DbSession, service: AccountService
) -> JSONResponse:
    """Authenticated change: every other session is revoked; this browser gets a new one."""
    require_client_header(request)
    principal = _account_principal(request)
    await throttle_identity("auth-password-change", principal.subject_id)
    try:
        issued = await service.change_password(
            session, uuid.UUID(principal.subject_id), body.current_password, body.new_password
        )
    except InvalidCredentialsError as error:
        raise HTTPException(status_code=401, detail="Mật khẩu hiện tại không đúng.") from error
    except AccountPolicyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    await session.commit()
    log.info("Password changed")
    return account_session_response(issued, status.HTTP_200_OK)


@router.post(
    "/login",
    response_model=AccountSessionResponse,
    dependencies=[Depends(require_human)],
    responses={status.HTTP_409_CONFLICT: {"description": "account_pending_deletion"}},
)
async def login(
    body: EmailPasswordRequest,
    request: Request,
    session: DbSession,
    service: AccountService,
) -> JSONResponse:
    require_client_header(request)
    await _throttle_login_email(body.email)
    try:
        issued = await service.login(session, body.email, body.password)
    except InvalidCredentialsError as error:
        log.info("Account login rejected")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=_INVALID_CREDENTIALS
        ) from error
    except EmailNotVerifiedError as error:
        log.info("Account login rejected", reason_code="email_unverified")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=_EMAIL_NOT_VERIFIED
        ) from error
    except AccountPendingDeletionError as pending:
        await session.commit()
        return pending_deletion_response(pending)
    await session.commit()
    log.info("Account login succeeded", auth_method="password")
    return account_session_response(issued, status.HTTP_200_OK)


@router.post("/refresh", response_model=AccountSessionResponse)
async def refresh(request: Request, session: DbSession, service: AccountService) -> JSONResponse:
    require_client_header(request)
    try:
        issued = await service.refresh(session, request.cookies.get(REFRESH_COOKIE, ""))
    except SessionInvalidError:
        response = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "Session expired"},
        )
        clear_refresh_cookie(response)
        return response
    await session.commit()
    return account_session_response(issued, status.HTTP_200_OK)


@router.post("/logout", status_code=204)
async def logout(request: Request, session: DbSession, service: AccountService) -> Response:
    require_client_header(request)
    await service.logout(session, request.cookies.get(REFRESH_COOKIE))
    await session.commit()
    log.info("Account logout")
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response)
    return response


@router.get("/me", response_model=CurrentIdentityResponse)
async def me(
    principal: CurrentPrincipal, session: DbSession, service: AccountService
) -> CurrentIdentityResponse:
    account = None
    if principal.authentication == "account":
        found = await service.get_account(session, uuid.UUID(principal.subject_id))
        if found is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        account = _summary(found)
    return CurrentIdentityResponse(
        authenticated=principal.authentication == "account",
        authentication=principal.authentication,
        subject_id=principal.subject_id,
        account=account,
    )


# External identity providers use Authorization Code with PKCE.


GoogleProvider = Annotated[IExternalIdentityProvider | None, Depends(get_google_identity_provider)]
DiscordProvider = Annotated[
    IExternalIdentityProvider | None, Depends(get_discord_identity_provider)
]


def _oauth_cookie_path(provider_name: str) -> str:
    # One cookie path per provider keeps concurrent transactions from colliding.
    return f"{OAUTH_COOKIE_PATH_ROOT}/{provider_name}"


async def _start_oauth(
    request: Request,
    provider: IExternalIdentityProvider | None,
    provider_name: str,
    intent: str,
) -> JSONResponse:
    """Create a browser-bound OAuth transaction and return the authorization URL.

    Linking requires a verified *account* access token; the account to link is
    taken from that token, never from request parameters.
    """
    require_client_header(request)
    if provider is None:
        raise HTTPException(status_code=503, detail=f"{provider_name} sign-in is not configured")
    link_account_id = None
    if intent == "link":
        principal = _bearer_principal(request)
        if principal is None or principal.authentication != "account":
            raise HTTPException(status_code=401, detail="Authentication required")
        link_account_id = uuid.UUID(principal.subject_id)
    transaction = new_oauth_transaction(link_account_id)
    url = provider.authorization_url(
        state=transaction.state,
        nonce=transaction.nonce,
        code_challenge=transaction.code_challenge,
    )
    response = JSONResponse(content={"authorization_url": url})
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        OAUTH_COOKIE,
        encode_oauth_transaction(transaction),
        max_age=int(OAUTH_TRANSACTION_TTL.total_seconds()),
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path=_oauth_cookie_path(provider_name),
    )
    return response


@router.post("/google/start", response_model=GoogleStartResponse)
async def google_start(
    body: GoogleStartRequest,
    request: Request,
    provider: GoogleProvider,
) -> JSONResponse:
    """Return Google's authorization URL for a new browser-bound OAuth transaction."""
    return await _start_oauth(request, provider, "google", body.intent)


@router.post("/discord/start", response_model=DiscordStartResponse)
async def discord_start(
    body: DiscordStartRequest,
    request: Request,
    provider: DiscordProvider,
) -> JSONResponse:
    """Return Discord's authorization URL (scopes ``identify email``, PKCE, state)."""
    return await _start_oauth(request, provider, "discord", body.intent)


def _app_redirect(
    provider_name: str = "google", separator: str = "?", **params: str
) -> RedirectResponse:
    target = settings.PUBLIC_APP_URL.rstrip("/") + "/"
    response = RedirectResponse(f"{target}{separator}{urlencode(params)}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.delete_cookie(
        OAUTH_COOKIE,
        path=_oauth_cookie_path(provider_name),
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
    )
    return response


_SIGN_IN_FAILURES: dict[type[Exception], str] = {
    AccountLinkRequiredError: "link_required",
    EmailClaimRequiredError: "claim_email",
    ExternalIdentityRejectedError: "rejected",
    SessionInvalidError: "rejected",
}


async def _holds_linking_session(
    request: Request,
    session: AsyncSession,
    service: AccountAuthService,
    link_account_id: uuid.UUID | None,
) -> bool:
    """Defense in depth: a link must be completed by the browser that started it."""
    if link_account_id is None:
        return True
    current = await service.account_for_refresh_token(session, request.cookies.get(REFRESH_COOKIE))
    return current is not None and current.id == link_account_id


async def _complete_oauth(
    request: Request,
    session: AsyncSession,
    service: AccountAuthService,
    provider: IExternalIdentityProvider | None,
    provider_name: str,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
) -> RedirectResponse:
    """Complete a provider sign-in. Every failure redirects with a coarse, non-sensitive code."""

    def fail(reason: str) -> RedirectResponse:
        return _app_redirect(provider_name, auth_error=reason)

    if provider is None:
        return fail("unavailable")
    if error:
        return fail("cancelled")
    try:
        transaction = decode_oauth_transaction(request.cookies.get(OAUTH_COOKIE))
    except OAuthTransactionError:
        return fail("expired")
    if not state_matches(transaction.state, state) or not code:
        log.warning("OAuth callback rejected", provider=provider_name, reason_code="state_mismatch")
        return fail("state")

    if not await _holds_linking_session(request, session, service, transaction.link_account_id):
        return fail("session")

    try:
        identity = await provider.exchange_code(
            code=code, code_verifier=transaction.code_verifier, nonce=transaction.nonce
        )
    except Exception as exc:  # provider adapters raise typed, token-free errors
        log.warning(
            "OAuth identity verification failed",
            provider=provider_name,
            error_type=type(exc).__name__,
        )
        return fail("failed")

    try:
        issued = await service.sign_in_with_external_identity(
            session, identity, link_to_account_id=transaction.link_account_id
        )
    except AccountPendingDeletionError as pending:
        await session.commit()
        # A fragment never reaches server logs or Referer headers, unlike a query string.
        return _app_redirect(
            provider_name,
            "#",
            auth_error="account_pending_deletion",
            **pending_deletion_params(pending),
        )
    except tuple(_SIGN_IN_FAILURES) as sign_in_error:
        return fail(
            next(
                reason
                for failure, reason in _SIGN_IN_FAILURES.items()
                if isinstance(sign_in_error, failure)
            )
        )
    await session.commit()
    log.info(
        "OAuth sign-in completed",
        provider=provider_name,
        linked=transaction.link_account_id is not None,
    )
    response = _app_redirect(provider_name, auth=provider_name)
    _set_refresh_cookie(response, issued)
    return response


@router.get("/google/callback", include_in_schema=False)
async def google_callback(
    request: Request,
    session: DbSession,
    service: AccountService,
    provider: GoogleProvider,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=128)] = None,
) -> RedirectResponse:
    return await _complete_oauth(
        request, session, service, provider, "google", code=code, state=state, error=error
    )


@router.get("/discord/callback", include_in_schema=False)
async def discord_callback(
    request: Request,
    session: DbSession,
    service: AccountService,
    provider: DiscordProvider,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=128)] = None,
) -> RedirectResponse:
    return await _complete_oauth(
        request, session, service, provider, "discord", code=code, state=state, error=error
    )


@router.delete("/identities/{provider_name}", response_model=AccountSummary)
async def unlink_identity(
    provider_name: Literal["google", "discord"],
    request: Request,
    session: DbSession,
    service: AccountService,
) -> JSONResponse:
    """Unlink a provider from the signed-in account; the last sign-in method is protected."""
    require_client_header(request)
    principal = _account_principal(request)
    try:
        account = await service.unlink_external_identity(
            session, uuid.UUID(principal.subject_id), provider_name
        )
    except SessionInvalidError as error:
        raise HTTPException(status_code=401, detail="Authentication required") from error
    except ExternalIdentityRejectedError as error:
        raise HTTPException(status_code=404, detail="Provider is not linked") from error
    except LastLoginMethodError as error:
        raise HTTPException(status_code=409, detail=_LAST_LOGIN_METHOD) from error
    await session.commit()
    log.info("External identity unlinked", provider=provider_name)
    response = JSONResponse(content=_summary(account).model_dump())
    response.headers["Cache-Control"] = "no-store"
    return response
