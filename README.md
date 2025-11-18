# DeliveryHub API

FastAPI-based multi-tenant data delivery platform for managing cloud storage sources, destinations, and data sharing workflows.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Configure environment (.env file)
SECRET_KEY=your-secret-key
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_DAYS=7

# Run server
python main.py
# or: uvicorn main:app --reload --port 8000

# API Docs
http://localhost:8000/docs
```

---

## Project Structure

```
DeliveryHub1/
├── main.py              # App entry point + auth endpoints
├── models.py            # Database models (SQLModel ORM)
├── database.py          # SQLite connection setup
├── auth_utils.py        # JWT & password utilities
├── rate_limiter.py      # Brute force protection
├── validations.py       # Cloud-specific validation
├── schemas/pymodels.py  # Pydantic request/response models
├── source/source.py     # Source CRUD endpoints
├── destination/destinations.py  # Destination CRUD endpoints
└── datashare/datashare.py       # DataShare endpoints
```

---

## Core Files Implementation

### main.py (360 lines)
**Purpose**: Application entry point and authentication routes

- **Lines 30-43**: Lifespan handler initializes database on startup
- **Lines 44-57**: FastAPI app creation with router integration
- **Lines 66-124**: `/auth/signup` - Creates organization + admin user
- **Lines 130-163**: `/auth/set-password` - Activates user account
- **Lines 167-214**: `/auth/login` - Returns JWT token (rate limited: 5/min)
- **Lines 218-278**: `/auth/inviteUser` - Bulk user invitation (requires ADMIN/DEVELOPER)
- **Lines 283-316**: `/auth/userSignup` - Invited user registration
- **Lines 323-354**: `/auth/resetPassword` - Password reset with old password verification

### models.py (116 lines)
**Purpose**: SQLModel database table definitions

- **Location** (12-27): Cloud storage config with JSON fields for `auth` and `bucket_info`
- **Source** (30-44): Data source with status tracking (connected/error)
- **Destination** (48-63): Data target with connection status
- **DataShare** (67-82): Links source to destination with scheduling
- **Organization** (86-94): Multi-tenant organization
- **User** (97-115): User with RBAC (admin/developer/viewer) and self-referential invitation tracking

### auth_utils.py (67 lines)
**Purpose**: Authentication infrastructure

- **Lines 16-19**: Load JWT config from environment
- **Lines 22-31**: Bcrypt password hashing/verification
- **Lines 35-41**: JWT token creation with end-of-day expiration
- **Lines 44-51**: Token decoding with expiration handling
- **Lines 55-67**: `get_current_user()` dependency for protected routes

### rate_limiter.py (78 lines)
**Purpose**: IP-based rate limiting using SlowAPI

- **Lines 16-21**: Configurable limits (LOGIN: 5/min, SIGNUP: 3/min, etc.)
- **Lines 24-39**: Client IP extraction (handles X-Forwarded-For proxies)
- **Lines 43-48**: Limiter instance with fixed-window strategy
- **Lines 51-70**: HTTP 429 handler with Retry-After header

### validations.py (559 lines)
**Purpose**: Cloud-specific validation rules

- **Lines 14-83**: AWS/GCP/Azure region constants (100+ regions)
- **Lines 86-141**: Region validation with smart suggestions for typos
- **Lines 143-289**: Bucket naming rules (3-63 chars, lowercase, no reserved prefixes)
- **Lines 291-358**: Path security validation (blocks `..`, `\`, `//`)
- **Lines 360-476**: Main orchestrator validating cloud/product/auth combinations

### schemas/pymodels.py (720 lines)
**Purpose**: Pydantic models with field validators

- **Lines 12-33**: Enums (AccessRole, ShareStatus, SourceStatus, etc.)
- **Lines 47-262**: BucketInfoUpdate with region/bucket_name/path validators
- **Lines 310-398**: Destination CRUD schemas
- **Lines 409-484**: Source CRUD schemas
- **Lines 487-542**: DataShare schemas
- **Lines 546-574**: SignupRequest with name/email validation
- **Lines 579-601**: Password strength validation (8+ chars, mixed case, special chars)
- **Lines 690-712**: InviteUserRequest (max 50 emails, no duplicates)

### source/source.py (228 lines)
**Purpose**: Source CRUD with AWS S3 connection testing

- **Lines 26-118**: `POST /sources/` - Creates source + tests S3 connectivity
- **Lines 120-128**: `GET /sources/` - List all sources
- **Lines 132-137**: `GET /sources/{id}` - Single source
- **Lines 140-168**: `PUT /sources/{id}` - Full update
- **Lines 171-214**: `PATCH /sources/{id}` - Partial update with dict merging
- **Lines 219-227**: `DELETE /sources/{id}` - Delete source

### destination/destinations.py (310 lines)
**Purpose**: Destination CRUD with eager loading

- **Lines 31-121**: `POST /destinations/` - Creates with S3 connection test
- **Lines 126-136**: `GET /destinations/` - List with nested locations (selectinload)
- **Lines 142-157**: `GET /destinations/{id}` - Single with location
- **Lines 161-222**: `PUT /destinations/{id}` - Full update
- **Lines 226-289**: `PATCH /destinations/{id}` - Partial update with `flag_modified()` for JSON
- **Lines 293-309**: `DELETE /destinations/{id}` - Cascade delete (destination + location)

### datashare/datashare.py (135 lines)
**Purpose**: DataShare creation

- **Lines 26-135**: `POST /datashare/` - Validates source/destination exist, tests S3, creates share job

---

## API Endpoints

### Authentication (Rate Limited)
| Method | Endpoint | Rate Limit | Auth |
|--------|----------|------------|------|
| POST | `/auth/signup` | 3/min | No |
| POST | `/auth/set-password` | 5/hour | No |
| POST | `/auth/login` | 5/min | No |
| POST | `/auth/inviteUser` | 10/hour | Yes |
| POST | `/auth/userSignup` | 3/min | No |
| POST | `/auth/resetPassword` | 3/hour | No |

### Sources
| Method | Endpoint | Auth |
|--------|----------|------|
| POST | `/sources/` | Yes |
| GET | `/sources/` | No |
| GET | `/sources/{id}` | No |
| PUT | `/sources/{id}` | No |
| PATCH | `/sources/{id}` | No |
| DELETE | `/sources/{id}` | No |

### Destinations
| Method | Endpoint | Auth |
|--------|----------|------|
| POST | `/destinations/` | Yes |
| GET | `/destinations/` | No |
| GET | `/destinations/{id}` | No |
| PUT | `/destinations/{id}` | No |
| PATCH | `/destinations/{id}` | No |
| DELETE | `/destinations/{id}` | No |

### DataShare
| Method | Endpoint | Auth |
|--------|----------|------|
| POST | `/datashare/` | Yes |

---

## Security Features

1. **JWT Authentication** - Stateless tokens with configurable expiration
2. **Bcrypt Password Hashing** - Automatic salt, timing-safe comparison
3. **Rate Limiting** - Per-IP throttling prevents brute force attacks
4. **Input Validation** - Three layers: Pydantic schemas, business logic, database constraints
5. **Cloud-Specific Validation** - Region, bucket naming, path security checks
6. **RBAC** - Admin/Developer/Viewer roles with permission checks

---

## Environment Variables

```env
# Required
SECRET_KEY=your-jwt-secret
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_DAYS=7

# Optional (AWS S3 testing)
AWS_ACCESS_KEY=AKIA...
AWS_SECRET_ACCESS_KEY=wJal...
AWS_REGION=us-east-1

# Optional (Rate limits)
LOGIN_RATE_LIMIT=5/minute
SIGNUP_RATE_LIMIT=3/minute
```

---

## Dependencies

- **fastapi** - Web framework
- **uvicorn** - ASGI server
- **sqlmodel** - ORM (SQLAlchemy + Pydantic)
- **PyJWT** - JWT tokens
- **passlib/bcrypt** - Password hashing
- **slowapi** - Rate limiting
- **boto3** - AWS SDK
- **python-dotenv** - Environment config
