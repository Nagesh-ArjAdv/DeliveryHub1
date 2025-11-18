from fastapi import FastAPI, APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session, select
from datetime import datetime
import uuid
from contextlib import asynccontextmanager
from schemas.pymodels import *
from database import init_database, get_session
from destination import destinations
from datashare import datashare
from source import source
from models import User, Organization
from auth_utils import hash_password, verify_password, create_access_token, get_current_user


# Import rate limiting module for brute force protection
from rate_limiter import (
    limiter,
    setup_rate_limiting,
    LOGIN_RATE_LIMIT,
    SIGNUP_RATE_LIMIT,
    PASSWORD_RESET_RATE_LIMIT,
    SET_PASSWORD_RATE_LIMIT,
    INVITE_USER_RATE_LIMIT,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan event handler for FastAPI application.

    Handles startup and shutdown events:
    - Startup: Initialize database tables
    - Shutdown: Clean up resources (if needed)
    """
    # Startup
    init_database()
    yield
    # Shutdown (if needed in future)

app = FastAPI(title="Delivery Hub API", version="2.0.0", lifespan=lifespan)


# Initialize rate limiting middleware and error handlers
# This MUST be called before defining routes that use rate limiting
setup_rate_limiting(app)


app.include_router(destinations.router)
app.include_router(source.router)
app.include_router(datashare.router)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])

@app.get("/")
async def read_root():
    return {"message": "Welcome to DeliveryHub FastAPI application!"}



@auth_router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(SIGNUP_RATE_LIMIT)  # Rate limit: 3 requests per minute per IP
async def signup(
    request: Request,  # Required for rate limiting to identify client
    payload: SignupRequest,
    session: Session = Depends(get_session)
):
    """
    Create a new organization and admin user account.

    Rate Limited: 3 requests per minute per IP address.
    This prevents automated account creation and spam registrations.

    The rate limit is intentionally strict because:
    1. Legitimate users rarely need to create multiple accounts
    2. Prevents bot farms from creating fake accounts
    3. Protects email system from being abused for spam
    """
    first_name = payload.first_name
    last_name = payload.last_name
    email = payload.email
    organization_name = payload.organization_name

    existing_user = session.exec(select(User).where(User.email == email)).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already exists")

    org = Organization(
        id=str(uuid.uuid4()),
        name=organization_name,
        description=f"Organization for {first_name} {last_name}",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(org)
    session.commit()
    session.refresh(org)

    user = User(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        first_name=first_name,
        last_name=last_name,
        email=email,
        hashed_password="",
        access=AccessRole.ADMIN,
        is_active=False,
        created_at=datetime.utcnow(),
        last_login=datetime.utcnow(),
    )
    session.add(user)
    session.commit()
    session.refresh(user)

    return SignupResponse(
        message="Signup successful. Please complete your registration to activate your account.",
        organization_id=org.id,
        user_id=user.id,
    )





@auth_router.post("/set-password")
@limiter.limit(SET_PASSWORD_RATE_LIMIT)  # Rate limit: 5 requests per hour per IP
async def set_password(
    request: Request,  # Required for rate limiting
    payload: SetPasswordRequest,
    session: Session = Depends(get_session)
):
    """
    Set password for a newly created user account.

    Rate Limited: 5 requests per hour per IP address.
    This protects against:
    1. Brute force attacks on user IDs
    2. Abuse of password reset links
    3. Enumeration of valid user IDs
    """
    user = session.exec(select(User).where(User.id == payload.user_id)).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.is_active:
        raise HTTPException(status_code=400, detail="User is already active")

    # Hash and set password
    user.hashed_password = hash_password(payload.password)
    user.is_active = True
    session.add(user)
    session.commit()
    session.refresh(user)

    return {
        "status": "success",
        "message": "Password set successfully. You can now log in."
    }



@auth_router.post("/login", response_model=LoginResponse)
@limiter.limit(LOGIN_RATE_LIMIT)  # Rate limit: 5 requests per minute per IP
async def login(
    request: Request,  # Required for rate limiting to track client IP
    payload: LoginRequest,
    session: Session = Depends(get_session)
):
    """
    Authenticate user and return JWT access token.

    Rate Limited: 5 requests per minute per IP address.

    CRITICAL SECURITY FEATURE:
    This is the most important rate limit in the application because:
    1. Brute force attacks: Attackers try thousands of password combinations
    2. Credential stuffing: Using leaked passwords from other breaches
    3. Dictionary attacks: Trying common passwords systematically

    Why 5 per minute?
    - Legitimate user might mistype password 2-3 times
    - 5 attempts gives buffer for human error
    - Still blocks automated attacks (would need 288 attempts/hour max)
    - After 5 failed attempts, 1 minute cooldown

    What happens when limit is exceeded:
    - Returns HTTP 429 Too Many Requests
    - Response includes Retry-After header
    - Client must wait before next attempt
    """
    email = payload.email
    password = payload.password

    if not all([email, password]):
        raise HTTPException(status_code=400, detail="Email and password required")

    user = session.exec(select(User).where(User.email == email.lower())).first()
    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="User account is inactive")

    access_token = create_access_token({"sub": user.email})
    user.last_login = datetime.utcnow()
    session.add(user)
    session.commit()

    return {"access_token": access_token, "token_type": "bearer"}



@auth_router.post("/inviteUser", response_model=InviteUserResponse)
@limiter.limit(INVITE_USER_RATE_LIMIT)  # Rate limit: 10 requests per hour per IP
async def invite_user(
    request: Request,  # Required for rate limiting
    payload: InviteUserRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session)
):
    """
    Invite new users to an organization.

    Rate Limited: 10 requests per hour per IP address.
    This prevents:
    1. Mass invitation spam
    2. Email system abuse
    3. Unauthorized bulk account creation
    """
    # Permission check
    if current_user.access not in [AccessRole.ADMIN, AccessRole.DEVELOPER]:
        raise HTTPException(status_code=403, detail="You don't have permission for this action")

    # Org validation
    org = session.get(Organization, payload.organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    # The currently logged-in user is the inviter
    invited_by_id = current_user.id

    created_user_ids = []

    for email in payload.emails:
        email = email.lower()
        existing_user = session.exec(select(User).where(User.email == email)).first()
        if existing_user:
            continue

        user = User(
            organization_id=payload.organization_id,
            first_name="",
            last_name="",
            email=email,
            access=payload.access,
            is_active=False,
            hashed_password=hash_password(str(uuid.uuid4())),
            invited_by=invited_by_id,
        )

        session.add(user)
        session.commit()
        session.refresh(user)
        created_user_ids.append(user.id)

    if not created_user_ids:
        raise HTTPException(status_code=400, detail="All users already exist")

    return InviteUserResponse(
        message=f"{len(created_user_ids)} user(s) invited successfully",
        user_ids=created_user_ids,
        invited_by=str(invited_by_id)
    )




@auth_router.post("/userSignup", response_model=UserSignupResponse)
@limiter.limit(SIGNUP_RATE_LIMIT)  # Rate limit: 3 requests per minute per IP
async def user_signup(
    request: Request,  # Required for rate limiting
    payload: UserSignupRequest,
    session: Session = Depends(get_session)
):
    """
    Complete signup for an invited user.

    Rate Limited: 3 requests per minute per IP address.
    Same as regular signup - prevents automated abuse.
    """
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")

    user = session.get(User, str(payload.user_id))
    if not user:
        raise HTTPException(status_code=404, detail="Invalid or expired invitation link")

    if user.is_active:
        raise HTTPException(status_code=400, detail="User already activated")

    if user.email.lower() != payload.email.lower():
        raise HTTPException(status_code=400, detail="Email does not match the invited user")

    # Activate the user
    user.hashed_password = hash_password(payload.password)
    user.is_active = True

    session.add(user)
    session.commit()

    return UserSignupResponse(message="User signup completed successfully")



@auth_router.post("/resetPassword", response_model=ResetPasswordResponse)
@limiter.limit(PASSWORD_RESET_RATE_LIMIT)  # Rate limit: 3 requests per hour per IP
async def reset_password(
    request: Request,  # Required for rate limiting
    payload: ResetPasswordRequest,
    session: Session = Depends(get_session)
):
    """
    Reset user password after verifying old password.

    Rate Limited: 3 requests per hour per IP address.

    VERY STRICT because:
    1. Password reset is a sensitive operation
    2. Attackers might try to enumerate valid emails
    3. Can be used for account takeover attempts
    4. Email systems have their own rate limits
    """
    user = session.exec(select(User).where(User.email == payload.email.lower())).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Verify old password
    if not verify_password(payload.old_password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid old password")

    # Update to new password (validation already done in schema)
    user.hashed_password = hash_password(payload.new_password)
    session.add(user)
    session.commit()

    return ResetPasswordResponse(message="Password successfully reset")


app.include_router(auth_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)