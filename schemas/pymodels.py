from uuid import UUID,uuid4
from datetime import datetime
from enum import Enum
import re
from typing import Optional,Dict,List,Union,Literal
from pydantic import BaseModel, EmailStr, field_validator, model_validator, Field 






class LocationType(str, Enum):
    SOURCE = "source"
    DESTINATION = "destination"


class AccessRole(str, Enum):
    ADMIN = "admin"
    DEVELOPER = "developer"
    VIEWER = "viewer" 

class ShareStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    ERROR = "error"    

class SourceStatus(str, Enum):
    CONNECTED = "connected"
    ERROR = "error"

class DestinationStatus(str, Enum):
    CONNECTED = "connected"
    ERROR = "error"    
#-----------------------

class AuthBase(BaseModel):
    type: Optional[str] = None
    accessKey: Optional[str] = None
    secretAccessKey: Optional[str] = None
    arn: Optional[str] = None
    consumerArn: Optional[str] = None
    serviceAccountToImpersonate: Optional[str] = None
    accessIdentifiers: Optional[Union[List[Dict], Dict]] = None
    accounts: Optional[List[Dict]] = None


class BucketInfoUpdate(BaseModel):
    """
    Schema for bucket information used in cloud storage locations.
    Contains validation for AWS S3 bucket naming rules and region formats.
    """
    region: Optional[str] = None
    bucket_name: Optional[str] = None
    path: Optional[str] = None
    is_external: Optional[bool] = None

    @field_validator("region")
    def validate_region_format(cls, value):
        """
        Validates cloud region format.

        AWS regions follow pattern: {service}-{direction}-{number}
        Examples: us-east-1, eu-west-2, ap-southeast-1

        GCP regions: us-central1, europe-west1, asia-east1
        Azure regions: eastus, westeurope, southeastasia

        This validator checks for common patterns across cloud providers.
        """
        if value is None:
            return value

        value = value.strip().lower()

        if not value:
            raise ValueError("Region cannot be empty")

        # Maximum reasonable length for region names
        if len(value) > 50:
            raise ValueError("Region name too long (max 50 characters)")

        # AWS region pattern: us-east-1, eu-west-2, ap-southeast-1, etc.
        # Format: {geo}-{direction}-{number} or {geo}-{direction}{number}-{number}
      

        # AWS regions pattern (most common)
        aws_pattern = r'^[a-z]{2,3}-[a-z]+-\d{1,2}$'

        # GCP regions pattern: us-central1, europe-west1
        gcp_pattern = r'^[a-z]+-[a-z]+\d$'

        # Azure regions pattern: eastus, westeurope (no separators)
        azure_pattern = r'^[a-z]{4,20}$'

        # Check if matches any valid pattern
        if not (re.match(aws_pattern, value) or
                re.match(gcp_pattern, value) or
                re.match(azure_pattern, value)):
            raise ValueError(
                f"Invalid region format '{value}'. "
                f"Expected formats: AWS (us-east-1), GCP (us-central1), Azure (eastus)"
            )

        return value

    @field_validator("bucket_name")
    def validate_bucket_name_format(cls, value):
        """
        Validates bucket/container name according to AWS S3 naming rules.

        AWS S3 Bucket Naming Rules:
        1. Length: 3-63 characters
        2. Characters: lowercase letters, numbers, hyphens only
        3. Must start and end with letter or number (not hyphen)
        4. Cannot contain consecutive periods (..)
        5. Cannot be formatted as IP address (192.168.1.1)
        6. Cannot start with 'xn--' (reserved for IDN)
        7. Cannot end with '-s3alias' (reserved)
        8. Must be unique across all AWS accounts (not validated here)

        These rules also generally apply to:
        - GCP Cloud Storage buckets
        - Azure Blob containers (with minor differences)
        """
        if value is None:
            return value

        value = value.strip()

        if not value:
            raise ValueError("Bucket name cannot be empty")

        # Rule 1: Length must be 3-63 characters
        if len(value) < 3:
            raise ValueError(
                f"Bucket name too short ({len(value)} chars). "
                f"Minimum length is 3 characters"
            )
        if len(value) > 63:
            raise ValueError(
                f"Bucket name too long ({len(value)} chars). "
                f"Maximum length is 63 characters"
            )

        # Rule 2: Only lowercase letters, numbers, and hyphens
        import re
        if not re.match(r'^[a-z0-9-]+$', value):
            # Check what invalid characters are present
            invalid_chars = set(re.findall(r'[^a-z0-9-]', value))
            if any(c.isupper() for c in value):
                raise ValueError(
                    f"Bucket name must be lowercase. Found uppercase letters in '{value}'"
                )
            raise ValueError(
                f"Bucket name contains invalid characters: {invalid_chars}. "
                f"Only lowercase letters, numbers, and hyphens are allowed"
            )

        # Rule 3: Must start with letter or number (not hyphen)
        if value.startswith('-'):
            raise ValueError(
                f"Bucket name cannot start with a hyphen. Got: '{value}'"
            )

        # Rule 3: Must end with letter or number (not hyphen)
        if value.endswith('-'):
            raise ValueError(
                f"Bucket name cannot end with a hyphen. Got: '{value}'"
            )

        # Rule 4: Cannot contain consecutive hyphens (AWS allows this but it's bad practice)
        if '--' in value:
            raise ValueError(
                f"Bucket name should not contain consecutive hyphens (--). Got: '{value}'"
            )

        # Rule 5: Cannot be formatted as IP address
        ip_pattern = r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$'
        if re.match(ip_pattern, value):
            raise ValueError(
                f"Bucket name cannot be formatted as an IP address. Got: '{value}'"
            )

        # Rule 6: Cannot start with 'xn--' (reserved for IDN)
        if value.startswith('xn--'):
            raise ValueError(
                f"Bucket name cannot start with 'xn--' (reserved prefix). Got: '{value}'"
            )

        # Rule 7: Cannot end with '-s3alias' (reserved suffix)
        if value.endswith('-s3alias'):
            raise ValueError(
                f"Bucket name cannot end with '-s3alias' (reserved suffix). Got: '{value}'"
            )

        # Rule 8: Cannot start with 'sthree-' (reserved prefix)
        if value.startswith('sthree-'):
            raise ValueError(
                f"Bucket name cannot start with 'sthree-' (reserved prefix). Got: '{value}'"
            )

        return value

    @field_validator("path")
    def validate_path_format(cls, value):
        """
        Validates the path/prefix for cloud storage.

        Path rules:
        1. Cannot be empty (but can be "/" for root)
        2. Cannot contain consecutive slashes (//)
        3. Cannot contain backslashes (Windows-style paths)
        4. Cannot contain certain special characters
        5. Maximum length: 1024 characters (AWS S3 key limit)
        6. Should not start with / (relative path preferred)
        """
        if value is None:
            return value

        value = value.strip()

        if not value:
            raise ValueError("Path cannot be empty. Use '/' for root or provide a valid path")

        # Rule 5: Maximum length
        if len(value) > 1024:
            raise ValueError(
                f"Path too long ({len(value)} chars). Maximum is 1024 characters"
            )

        # Rule 3: No backslashes (common mistake on Windows)
        if '\\' in value:
            raise ValueError(
                f"Path cannot contain backslashes (\\). Use forward slashes (/) instead. Got: '{value}'"
            )

        # Rule 2: No consecutive slashes
        if '//' in value:
            raise ValueError(
                f"Path cannot contain consecutive slashes (//). Got: '{value}'"
            )

        # Rule 4: Check for problematic characters
        # These are technically allowed but can cause issues
        problematic_chars = ['#', '?', '&', '@', '!', '$', "'", '"', '*', '<', '>', '|']
        found_problematic = [char for char in problematic_chars if char in value]
        if found_problematic:
            raise ValueError(
                f"Path contains problematic characters: {found_problematic}. "
                f"These may cause issues with URLs or shell commands"
            )

        # Normalize: remove leading slash if present (store as relative path)
        if value.startswith('/') and value != '/':
            value = value.lstrip('/')

        # Ensure path ends with / for directory paths (except root)
        if value != '/' and not value.endswith('/'):
            value = value + '/'

        return value



#---------------



class LocationBase(BaseModel):
    cloud: str
    product: str
    auth: Dict
    bucket_info: Dict
    location_type: str

    class Config:
        from_attributes = True  


class LocationCreate(LocationBase):
    pass


class LocationResponse(BaseModel):
    cloud: str
    product: str
    auth: Dict
    bucket_info: Dict
    location_type: str
    id: str
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str] = None

    class Config:
        from_attributes = True


class LocationUpdate(BaseModel):
    cloud: Optional[str] = None
    product: Optional[str] = None
    auth: Optional[AuthBase] = None
    bucket_info: Optional[BucketInfoUpdate] = None
    location_type: Optional[str] = None

    class Config:
        from_attributes = True

# ---------------------- Destination Models ----------------------
class DestinationBase(BaseModel):
    name: str = Field(..., description="Name of the destination")
    description: Optional[str] = Field(None, description="Description of this destination", max_length=1000)
    status: Literal["connected", "error"] = Field("connected", description="Destination status")

    # @field_validator("name")
    # def validate_name(cls, value):
    #     if not value.strip():
    #         raise ValueError("Destination name cannot be empty.")
    #     return value
    @field_validator("name")
    def validate_name(cls, value):
        if len(value) > 255:
            raise ValueError("Name too long (max 255 chars)")
        if not value.strip():
            raise ValueError("Name cannot be empty")
        return value.strip()

    @field_validator("status")
    def validate_status(cls, value):
        allowed = ["connected", "error"]
        if value not in allowed:
            raise ValueError(f"Invalid status '{value}'. Allowed values: {allowed}")
        return value


class DestinationCreate(DestinationBase):
    location: "LocationCreate" = Field(..., description="Associated location for this destination")
    error_message: str
    @field_validator("location")
    def validate_location_type(cls, value):
        if value.location_type.lower() != "destination":
            raise ValueError("Location type must be 'destination' for Destination creation.")
        return value


class DestinationUpdate(BaseModel):
    name: Optional[str] = None
    # description: Optional[str] = Field(None, max_length=1000)
    status: Optional[Literal["connected", "error"]] = None
    location: Optional["LocationUpdate"] = None  #  Use partial model

    @field_validator("name")
    def validate_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Destination name cannot be empty.")
        return value

    @field_validator("location")
    def validate_location_type(cls, value):
        """
        Validate location_type *only if provided*.
        Allow partial updates like bucket_info.region without it.
        """
        if value is None:
            return value

        # Handle both dicts and Pydantic models
        if isinstance(value, dict):
            location_type = value.get("location_type")
        else:
            location_type = getattr(value, "location_type", None)

        #  Only validate if provided
        if location_type is not None:
            if location_type.lower() != "destination":
                raise ValueError("Location type must be 'destination' for Destination update.")

        return value




class DestinationResponse(BaseModel):
    name: str
    description: Optional[str] = Field(None, max_length=1000)
    organization_id: str
    status: DestinationStatus
    error_message: Optional[str] = None
    id: str
    location_uuid: Optional[str]
    location: Optional[LocationResponse] = None 

    class Config:
        from_attributes = True


class DestinationUpdateResponse(BaseModel):
    message: str
    destination: DestinationResponse


#------------------------------------------------------



class SourceBase(BaseModel):
    name: str = Field(..., description="Name of the source")
    description: Optional[str] = Field(None, description="Description of this source")
    status: Literal["connected", "error"] = Field("connected", description="Source status")
    error_message: Optional[str]

    @field_validator("name")
    def validate_name(cls, value):
        if len(value) > 255:
            raise ValueError("Name too long (max 255 chars)")
        if not value.strip():
            raise ValueError("Source name cannot be empty")
        return value.strip()

    @field_validator("status")
    def validate_status(cls, value):
        allowed = ["connected", "error"]
        if value not in allowed:
            raise ValueError(f"Invalid status '{value}'. Allowed values: {allowed}")
        return value


class SourceCreate(SourceBase):
    location: "LocationCreate" = Field(..., description="Associated location for this source")

    @field_validator("location")
    def validate_location_type(cls, value):
        if value.location_type.lower() != "source":
            raise ValueError("Location type must be 'source' for Source creation.")
        return value
    
class SourceUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = Field(None, max_length=1000)
    status: Optional[Literal["connected", "error"]] = None
    location: Optional["LocationUpdate"] = None  # ✅ Partial update model

    @field_validator("name")
    def validate_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Source name cannot be empty.")
        return value

    @field_validator("location")
    def validate_location_type(cls, value):
        """
        Validate location_type *only if provided*.
        Allow partial updates (i.e., only bucket_info.region).
        """
        if value is None:
            return value

        if isinstance(value, dict):
            location_type = value.get("location_type")
        else:
            location_type = getattr(value, "location_type", None)

        if location_type is not None and location_type.lower() != "source":
            raise ValueError("Location type must be 'source' for Source update.")

        return value
class SourceResponse(SourceBase):
    organization_id: str
    id: str
    status: SourceStatus
    created_at: datetime
    updated_at: datetime
    location_uuid: Optional[str]
    location: Optional[LocationResponse] = None

    class Config:
        from_attributes = True
class SourceUpdateResponse(BaseModel):
    message: str
    source: SourceResponse  
#-----------------------------------------------

class DataShareBase(BaseModel):
    name: str
    description: Optional[str] = Field(None, max_length=1000)
    source_id: str
    destination_id: str
    schedule: Optional[str] = None
    cronjob_text: Optional[str] = None
    data_transferred: Optional[float] = 0.0
    status: Optional[ShareStatus] = ShareStatus.ACTIVE
    error_message: Optional[str] = None
    is_active: bool = True

    @field_validator("name")
    def validate_name(cls, value):
        if len(value) > 255:
            raise ValueError("Name too long (max 255 chars)")
        if not value.strip():
            raise ValueError("Name cannot be empty")
        return value.strip()

    @field_validator("data_transferred")
    def validate_data_transferred(cls, value):
        if value is not None and value < 0:
            raise ValueError("Data transferred cannot be negative")
        return value


class DataShareCreate(DataShareBase):
    pass


class DataShareUpdate(BaseModel):
    name: Optional[str] = None
    # description: Optional[str] = None
    description: Optional[str] = Field(None, max_length=1000)
    source_id: Optional[str] = None
    destination_id: Optional[str] = None
    schedule: Optional[str] = None
    cronjob_text: Optional[str] = None
    data_transferred: Optional[float] = None
    status: Optional[ShareStatus] = None
    error_message: Optional[str] = None
    is_active: Optional[bool] = None

    class Config:
        extra = "forbid"



class DataShareResponse(DataShareBase):
    id: str

    class Config:
        from_attributes = True

#----------------------------------------------


class SignupRequest(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    organization_name: str

    @field_validator("first_name", "last_name", "organization_name")
    def validate_non_empty(cls, value: str, field):
        """
        Ensure no empty.
        """
        if not value.strip():
            raise ValueError(f"{field.name.replace('_', ' ').title()} cannot be empty.")
        if len(value.strip()) > 255:
            raise ValueError(f"{field.name.replace('_', ' ').title()} too long (max 255 characters)")
        return value.strip().title()

    @field_validator("email")
    def normalize_email(cls, value):
        """Normalize email to lowercase"""
        return value.lower().strip() 


class SignupResponse(BaseModel):
    status: Literal["success", "error"] = "success"
    message: str
    organization_id: str
    user_id: str
    invited_by: Optional[str] = None




class SetPasswordRequest(BaseModel):
    user_id: str
    password: str


#  Validation for password Lines added

    @field_validator("password")
    def validate_password_strength(cls, value):
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters")
        if len(value) > 128:
            raise ValueError("Password too long (max 128 characters)")
        if not any(c.isupper() for c in value):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in value):
            raise ValueError("Password must contain at least one lowercase letter")
        if not any(c.isdigit() for c in value):
            raise ValueError("Password must contain at least one number")
        if not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in value):
            raise ValueError("Password must contain at least one special character")
        return value



class UserSignupRequest(BaseModel):
    user_id: UUID
    email: EmailStr
    password: str
    confirm_password: str

# Validation lines added

    @field_validator("password")
    def validate_password_strength(cls, value):
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters")
        if len(value) > 128:
            raise ValueError("Password too long (max 128 characters)")
        if not any(c.isupper() for c in value):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in value):
            raise ValueError("Password must contain at least one lowercase letter")
        if not any(c.isdigit() for c in value):
            raise ValueError("Password must contain at least one number")
        if not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in value):
            raise ValueError("Password must contain at least one special character")
        return value

    @model_validator(mode='after')
    def check_passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self

class UserSignupResponse(BaseModel):
    status: str = "success"
    message: str




class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class LoginResponse(BaseModel):
    access_token: str
    token_type: str





class ResetPasswordRequest(BaseModel):
    email: EmailStr
    old_password: str = Field(..., min_length=1)
    new_password: str              
    confirm_password: str = Field(..., min_length=1)

    # Validations new password added

    @field_validator("new_password")
    def validate_password_strength(cls, value):
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters")
        if len(value) > 128:
            raise ValueError("Password too long (max 128 characters)")
        if not any(c.isupper() for c in value):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in value):
            raise ValueError("Password must contain at least one lowercase letter")
        if not any(c.isdigit() for c in value):
            raise ValueError("Password must contain at least one number")
        if not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in value):
            raise ValueError("Password must contain at least one special character")
        return value

    @model_validator(mode='after')
    def check_passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New passwords do not match")
        if self.old_password == self.new_password:
            raise ValueError("New password must be different from old password")
        return self

class ResetPasswordResponse(BaseModel):
    message: str



class InviteUserRequest(BaseModel):
    emails: list[EmailStr]
    access: AccessRole = Field(default=AccessRole.VIEWER)
    organization_id: str

    @field_validator("emails")
    def validate_emails(cls, value):
        if not value or len(value) == 0:
            raise ValueError("At least one email is required")
        if len(value) > 50:
            raise ValueError("Cannot invite more than 50 users at once")

        # Normalize and check for duplicates
        normalized = [email.lower().strip() for email in value]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate emails found in the list")

        return value

class InviteUserResponse(BaseModel):
    message: str
    user_ids: list[UUID]  
    invited_by: str







   