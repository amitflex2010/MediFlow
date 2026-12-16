from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core import mail
from app.core.config import get_settings
from app.core.limits import check, limit
from app.core.permissions import ROLE_PERMISSIONS, Role
from app.db.session import get_db
from app.modules.identity import service
from app.modules.identity.schemas import (
    EmailIn,
    LoginIn,
    MembershipOut,
    MeOut,
    OneTimeTokenOut,
    RefreshIn,
    SetPasswordIn,
    TokenOut,
)
from app.modules.patients import service as patient_service
from app.modules.patients.schemas import PatientRegister

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "refresh_token"


def _respond(response: Response, access: str, refresh: str) -> TokenOut:
    s = get_settings()
    response.set_cookie(
        COOKIE,
        refresh,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )
    return TokenOut(access_token=access, expires_in=s.access_token_minutes * 60)


@router.post("/login", response_model=TokenOut, dependencies=[limit("login", 30, 600)])
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    access, refresh = service.login(db, data.email, data.password)
    return _respond(response, access, refresh)


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    body: RefreshIn | None = None,
    db: Session = Depends(get_db),
) -> TokenOut:
    raw = (body.refresh_token if body else None) or request.cookies.get(COOKIE)
    access, new_refresh = service.refresh(db, raw)
    return _respond(response, access, new_refresh)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    body: RefreshIn | None = None,
    db: Session = Depends(get_db),
) -> None:
    service.logout(db, (body.refresh_token if body else None) or request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/api/v1/auth")


@router.post(
    "/password-reset/request",
    response_model=OneTimeTokenOut,
    dependencies=[limit("reset", 10, 3600)],
)
def request_reset(
    data: EmailIn, background: BackgroundTasks, db: Session = Depends(get_db)
) -> OneTimeTokenOut:
    check(db, "reset-email", data.email.lower(), 3, 3600)
    made = service.request_password_reset(db, data.email)
    raw = None
    if made:
        purpose, token = made
        if purpose == "activation":
            background.add_task(mail.invite, data.email, token)
        else:
            background.add_task(mail.reset, data.email, token)
            raw = token
    dev = get_settings().environment == "development"
    # Same response whether or not the account exists (no user enumeration).
    return OneTimeTokenOut(
        message="If the account exists, a reset link has been sent.", token=raw if dev else None
    )


@router.post("/password-reset/confirm", status_code=204, dependencies=[limit("set-password", 20, 3600)])
def confirm_reset(data: SetPasswordIn, db: Session = Depends(get_db)) -> None:
    service.consume_token(db, "password_reset", data.token, data.password)


@router.post("/activate", status_code=204, dependencies=[limit("set-password", 20, 3600)])
def activate(data: SetPasswordIn, db: Session = Depends(get_db)) -> None:
    service.consume_token(db, "activation", data.token, data.password)


@router.get("/me", response_model=MeOut)
def me(p: Principal = Depends(get_principal)) -> MeOut:
    perms = sorted({x.value for m in p.memberships for x in ROLE_PERMISSIONS[Role(m.role)]})
    return MeOut(
        id=p.user.id,
        email=p.user.email,
        full_name=p.user.full_name,
        tenant_id=p.user.tenant_id,
        tenant_status=p.tenant.status if p.tenant else None,
        roles=[MembershipOut.model_validate(m) for m in p.memberships],
        permissions=perms,
    )


@router.post(
    "/register-patient",
    response_model=TokenOut,
    status_code=201,
    dependencies=[limit("sign-up", 10, 3600)],
)
def register_patient(data: PatientRegister, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    """Patient self-registration: creates the account and own profile, and signs the patient in."""
    user, _ = patient_service.register_patient_account(db, data)
    access, refresh = service.start_session(db, user)
    return _respond(response, access, refresh)
