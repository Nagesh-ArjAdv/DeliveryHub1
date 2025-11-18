from fastapi import HTTPException, status
from typing import Dict, Optional
import re
from models import Location


# These are the officially supported regions for each cloud provider.
# Keeping them as constants makes it easy to update when new regions are added.

AWS_REGIONS = [
    # US Regions
    "us-east-1",      # N. Virginia (oldest, most services)
    "us-east-2",      # Ohio
    "us-west-1",      # N. California
    "us-west-2",      # Oregon
    # Europe
    "eu-west-1",      # Ireland
    "eu-west-2",      # London
    "eu-west-3",      # Paris
    "eu-central-1",   # Frankfurt
    "eu-central-2",   # Zurich
    "eu-north-1",     # Stockholm
    "eu-south-1",     # Milan
    "eu-south-2",     # Spain
    # Asia Pacific
    "ap-south-1",     # Mumbai
    "ap-south-2",     # Hyderabad
    "ap-northeast-1", # Tokyo
    "ap-northeast-2", # Seoul
    "ap-northeast-3", # Osaka
    "ap-southeast-1", # Singapore
    "ap-southeast-2", # Sydney
    "ap-southeast-3", # Jakarta
    "ap-southeast-4", # Melbourne
    "ap-east-1",      # Hong Kong
    # South America
    "sa-east-1",      # São Paulo
    # Middle East
    "me-south-1",     # Bahrain
    "me-central-1",   # UAE
    # Africa
    "af-south-1",     # Cape Town
    # Canada
    "ca-central-1",   # Central Canada
    # China (special)
    "cn-north-1",     # Beijing
    "cn-northwest-1", # Ningxia
]

GCP_REGIONS = [
    # Americas
    "us-central1", "us-east1", "us-east4", "us-west1", "us-west2",
    "us-west3", "us-west4", "northamerica-northeast1", "northamerica-northeast2",
    "southamerica-east1", "southamerica-west1",
    # Europe
    "europe-west1", "europe-west2", "europe-west3", "europe-west4",
    "europe-west6", "europe-north1", "europe-central2",
    # Asia Pacific
    "asia-east1", "asia-east2", "asia-northeast1", "asia-northeast2",
    "asia-northeast3", "asia-south1", "asia-south2", "asia-southeast1",
    "asia-southeast2", "australia-southeast1", "australia-southeast2",
]

AZURE_REGIONS = [
    # Americas
    "eastus", "eastus2", "westus", "westus2", "westus3", "centralus",
    "northcentralus", "southcentralus", "westcentralus", "canadacentral",
    "canadaeast", "brazilsouth", "brazilsoutheast",
    # Europe
    "northeurope", "westeurope", "uksouth", "ukwest", "francecentral",
    "francesouth", "switzerlandnorth", "switzerlandwest", "germanywestcentral",
    "norwayeast", "norwaywest", "swedencentral",
    # Asia Pacific
    "eastasia", "southeastasia", "japaneast", "japanwest", "koreacentral",
    "koreasouth", "centralindia", "southindia", "westindia", "australiaeast",
    "australiasoutheast", "australiacentral",
    # Middle East & Africa
    "uaenorth", "uaecentral", "southafricanorth", "southafricawest",
]


def validate_region_for_cloud(region: str, cloud: str) -> None:
    """
    Validates that the region is valid for the specified cloud provider.

    Args:
        region: The region string to validate (e.g., "us-east-1")
        cloud: The cloud provider ("aws", "gcp", "azure")

    Raises:
        HTTPException: If region is invalid for the cloud provider

    Why this validation matters:
    - Prevents deployment errors when connecting to non-existent regions
    - Ensures data compliance (some data must stay in specific regions)
    - Optimizes latency by validating region choices early
    """
    region = region.lower().strip()
    cloud = cloud.lower()

    if cloud == "aws":
        if region not in AWS_REGIONS:
            # Provide helpful suggestion for common mistakes
            similar = [r for r in AWS_REGIONS if region in r or r in region]
            suggestion = f" Did you mean: {', '.join(similar[:3])}?" if similar else ""
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "region": f"Invalid AWS region '{region}'.{suggestion} "
                              f"See: https://docs.aws.amazon.com/general/latest/gr/rande.html"
                }
            )

    elif cloud == "gcp":
        if region not in GCP_REGIONS:
            similar = [r for r in GCP_REGIONS if region.replace("-", "") in r.replace("-", "")]
            suggestion = f" Did you mean: {', '.join(similar[:3])}?" if similar else ""
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "region": f"Invalid GCP region '{region}'.{suggestion} "
                              f"See: https://cloud.google.com/compute/docs/regions-zones"
                }
            )

    elif cloud == "azure":
        if region not in AZURE_REGIONS:
            similar = [r for r in AZURE_REGIONS if region in r]
            suggestion = f" Did you mean: {', '.join(similar[:3])}?" if similar else ""
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "region": f"Invalid Azure region '{region}'.{suggestion} "
                              f"See: https://azure.microsoft.com/en-us/global-infrastructure/geographies/"
                }
            )


def validate_bucket_name_for_cloud(bucket_name: str, cloud: str) -> None:
    """
    Validates bucket/container name according to cloud provider rules.

    Args:
        bucket_name: The bucket name to validate
        cloud: The cloud provider ("aws", "gcp", "azure")

    Raises:
        HTTPException: If bucket name violates naming rules

    AWS S3 Bucket Naming Rules (strictest):
    - 3-63 characters long
    - Lowercase letters, numbers, and hyphens only
    - Must start and end with letter or number
    - Cannot be formatted as IP address
    - Cannot use certain reserved prefixes/suffixes

    GCP Cloud Storage:
    - 3-63 characters (or up to 222 with dots, max 63 per component)
    - Lowercase letters, numbers, hyphens, underscores, dots
    - Must start and end with letter or number
    - Cannot contain "google" or "g00gle" variations

    Azure Blob Container:
    - 3-63 characters
    - Lowercase letters, numbers, and hyphens only
    - Must start with letter or number
    - Cannot have consecutive hyphens
    """
    bucket_name = bucket_name.strip()

    # Common validation for all clouds
    if len(bucket_name) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "bucket_name": f"Bucket name too short ({len(bucket_name)} chars). "
                               f"Minimum length is 3 characters."
            }
        )

    if len(bucket_name) > 63:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "bucket_name": f"Bucket name too long ({len(bucket_name)} chars). "
                               f"Maximum length is 63 characters."
            }
        )

    # Cloud-specific validation
    if cloud == "aws":
        # AWS S3: lowercase, numbers, hyphens only
        if not re.match(r'^[a-z0-9][a-z0-9-]*[a-z0-9]$', bucket_name):
            if any(c.isupper() for c in bucket_name):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "AWS S3 bucket names must be lowercase."}
                )
            if bucket_name.startswith('-') or bucket_name.endswith('-'):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "AWS S3 bucket names cannot start or end with hyphen."}
                )
            if '_' in bucket_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "AWS S3 bucket names cannot contain underscores. Use hyphens instead."}
                )
            if '.' in bucket_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "AWS S3 bucket names should not contain periods (dots) for SSL compatibility."}
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "AWS S3 bucket names can only contain lowercase letters, numbers, and hyphens."}
            )

        # Check for IP address format
        if re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', bucket_name):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Bucket name cannot be formatted as an IP address."}
            )

        # Reserved prefixes
        if bucket_name.startswith('xn--'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Bucket name cannot start with 'xn--' (reserved for IDN)."}
            )

        if bucket_name.startswith('sthree-'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Bucket name cannot start with 'sthree-' (reserved by AWS)."}
            )

        # Reserved suffixes
        if bucket_name.endswith('-s3alias'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Bucket name cannot end with '-s3alias' (reserved by AWS)."}
            )

    elif cloud == "gcp":
        # GCP: lowercase, numbers, hyphens, underscores (no dots for simplicity)
        if not re.match(r'^[a-z0-9][a-z0-9_-]*[a-z0-9]$', bucket_name):
            if any(c.isupper() for c in bucket_name):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "GCP bucket names must be lowercase."}
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "GCP bucket names can only contain lowercase letters, numbers, hyphens, and underscores."}
            )

        # Cannot contain "google" variations
        if 'google' in bucket_name or 'g00gle' in bucket_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "GCP bucket names cannot contain 'google' or similar terms."}
            )

    elif cloud == "azure":
        # Azure: lowercase, numbers, hyphens only (similar to AWS)
        if not re.match(r'^[a-z0-9][a-z0-9-]*[a-z0-9]$', bucket_name):
            if any(c.isupper() for c in bucket_name):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"bucket_name": "Azure container names must be lowercase."}
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Azure container names can only contain lowercase letters, numbers, and hyphens."}
            )

        # No consecutive hyphens in Azure
        if '--' in bucket_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"bucket_name": "Azure container names cannot have consecutive hyphens (--)."}
            )


def validate_path_format(path: str) -> str:
    """
    Validates and normalizes the storage path/prefix.

    Args:
        path: The path to validate (e.g., "data/exports/")

    Returns:
        Normalized path string

    Raises:
        HTTPException: If path format is invalid

    Path validation rules:
    1. Cannot be empty
    2. Maximum 1024 characters (AWS S3 key limit)
    3. No backslashes (Windows-style paths)
    4. No consecutive slashes
    5. No dangerous special characters
    6. Normalizes to end with trailing slash
    """
    path = path.strip()

    if not path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"path": "Path cannot be empty. Use '/' for root or specify a valid path."}
        )

    if len(path) > 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"path": f"Path too long ({len(path)} chars). Maximum is 1024 characters."}
        )

    # No backslashes (Windows paths)
    if '\\' in path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"path": "Path cannot contain backslashes (\\). Use forward slashes (/) instead."}
        )

    # No consecutive slashes
    if '//' in path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"path": "Path cannot contain consecutive slashes (//)."}
        )

    # Check for dangerous characters that could cause security issues
    dangerous_chars = ['..', '\x00', '\n', '\r']
    for char in dangerous_chars:
        if char in path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"path": f"Path contains invalid characters. Found: '{repr(char)}'"}
            )

    # Normalize: remove leading slash (store as relative)
    if path.startswith('/') and path != '/':
        path = path.lstrip('/')

    # Ensure trailing slash for directory paths
    if path != '/' and not path.endswith('/'):
        path = path + '/'

    return path


def validate_location_data(location_data: Dict, partial: bool = False) -> Location:
    """
    Validate payload for creating or updating a Location.

    This is the main validation function that orchestrates all location validations.
    It validates:
    - Cloud provider (aws, gcp, azure)
    - Product/service compatibility with cloud
    - Bucket information (region, bucket name, path)
    - Authentication credentials

    Args:
        location_data: Dictionary containing location configuration
        partial: If True, only validates fields that are present (for PATCH updates)

    Returns:
        Location object if validation passes

    Raises:
        HTTPException: If any validation fails with detailed error message
    """
    cloud = (location_data.get("cloud") or "").lower()
    product = (location_data.get("product") or "").lower()
    auth = location_data.get("auth") or {}
    bucket_info = location_data.get("bucket_info") or {}

    # Define valid cloud/product combinations
    # This mapping ensures users can only use products available on their cloud provider
    valid_products = {
        "aws": ["s3", "snowflake", "databricks", "redshift", "sftp"],
        "gcp": ["gcs", "bigquery", "snowflake", "databricks"],
        "azure": ["blobstorage", "snowflake", "databricks"],
    }

    # --- Cloud Validation ---
    # Validates that the cloud provider is supported
    if not partial or "cloud" in location_data:
        if not cloud:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"cloud": "Cloud is required."})
        if cloud not in valid_products:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"cloud": f"Invalid cloud: {cloud}. Supported: aws, gcp, azure"})

    # --- Product Validation ---
    # Validates that the product is compatible with the selected cloud
    if not partial or "product" in location_data:
        if not product:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"product": "Product is required."})
        if product not in valid_products.get(cloud, []):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "product": f"Invalid product '{product}' for cloud '{cloud}'. "
                               f"Valid options: {', '.join(valid_products.get(cloud, []))}."
                },
            )

    # --- Bucket Info Validation ---
    # Validates region, bucket name, and path with cloud-specific rules
    if not partial or "bucket_info" in location_data:
        region = bucket_info.get("region")
        bucket_name = bucket_info.get("bucket_name")
        path = bucket_info.get("path")
        is_external = bucket_info.get("is_external")

        # Check required fields exist
        if not region:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"region": "Region is required."})
        if not bucket_name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"bucket_name": "Bucket name is required."})
        if not path:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"path": "Path is required."})
        if is_external is None:   # ✅ allows False
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"is_external": "is_external is required."})

        # Validate region format and existence for the cloud provider
        validate_region_for_cloud(region, cloud)

        # Validate bucket name follows cloud provider naming rules
        validate_bucket_name_for_cloud(bucket_name, cloud)

        # Validate and normalize path format
        normalized_path = validate_path_format(path)
        # Update the path in bucket_info with normalized version
        bucket_info["path"] = normalized_path

    # --- Auth Validation ---
    if not partial or "auth" in location_data:
        if not isinstance(auth, dict):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"auth": "Auth must be a JSON object."})

        auth_type = auth.get("type")
        required_keys = []

        # ---- AWS / S3 ----
        if cloud == "aws" and product == "s3":
            if not auth_type:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"auth": "Auth 'type' is required for AWS S3."})
            if auth_type not in ["ASSUME_ROLE", "CONSUMER_ROLE", "ACCESS_KEY"]:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                    detail={"auth": f"Invalid auth type '{auth_type}' for AWS S3. Allowed: ASSUME_ROLE, CONSUMER_ROLE, ACCESS_KEY."})
            
            if auth_type == "ASSUME_ROLE":
                required_keys = ["arn"]
            elif auth_type == "CONSUMER_ROLE":
                required_keys = ["arn", "consumerArn"]
            elif auth_type == "ACCESS_KEY":
                required_keys = ["accessKey", "secretAccessKey"]

          # --- Final key check ---
        missing = [k for k in required_keys if k not in auth]
        if missing:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail={"auth": f"Missing required keys for {cloud} {product}: {', '.join(missing)}"})

    return Location(**location_data)        

        # # ---- GCP / GCS ----
        # elif cloud == "gcp" and product == "gcs":
        #     if not auth_type:
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"auth": "Auth 'type' is required for GCP GCS."})
        #     if auth_type not in ["EXTERNAL_ACCESS", "IMPERSONATION"]:
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"auth": f"Invalid auth type '{auth_type}' for GCP GCS. Allowed: EXTERNAL_ACCESS, IMPERSONATION."})

        #     if auth_type == "IMPERSONATION":
        #         required_keys = ["serviceAccountToImpersonate"]

        # # ---- Azure Blob ----
        # elif cloud == "azure" and product == "blobstorage":
        #     access_identifiers = auth.get("accessIdentifiers")
        #     if not access_identifiers or not isinstance(access_identifiers, dict):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"auth": "accessIdentifiers (dict) is required for Azure Blob Storage."})

        #     apps = access_identifiers.get("consumerManagedApplications")
        #     if not apps or not isinstance(apps, list):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"auth": "consumerManagedApplications must be a list with at least one item."})

        #     for app in apps:
        #         if "applicationId" not in app:
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={"auth": "Each application must include 'applicationId'."})

        # # ---- Snowflake ----
        # elif product == "snowflake" and cloud in ["aws", "gcp", "azure"]:
        #     access_identifiers = auth.get("accessIdentifiers")
        #     if not access_identifiers or not isinstance(access_identifiers, list):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"accessIdentifiers": "List of accessIdentifiers is required for Snowflake."})
        #     for idx, entry in enumerate(access_identifiers):
        #         if not entry.get("organizationName"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accessIdentifiers[{idx}].organizationName": "organizationName is required."})
        #         if not entry.get("accountName"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accessIdentifiers[{idx}].accountName": "accountName is required."})

        # # ---- Databricks ----
        # elif product == "databricks" and cloud in ["aws", "gcp", "azure"]:
        #     access_identifiers = auth.get("accessIdentifiers")
        #     if not access_identifiers or not isinstance(access_identifiers, list):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"accessIdentifiers": "List of accessIdentifiers is required for Databricks."})
        #     for idx, entry in enumerate(access_identifiers):
        #         if not entry.get("metastoreId"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accessIdentifiers[{idx}].metastoreId": "metastoreId is required."})

        # # ---- Redshift ----
        # elif cloud == "aws" and product == "redshift":
        #     accounts = auth.get("accounts")
        #     if not accounts or not isinstance(accounts, list):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"accounts": "accounts must be a non-empty list for Redshift."})
        #     for idx, acc in enumerate(accounts):
        #         if not acc.get("accountId"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accounts[{idx}].accountId": "accountId is required."})

        # # ---- SFTP ----
        # elif cloud == "aws" and product == "sftp":
        #     access_identifiers = auth.get("accessIdentifiers")
        #     if not access_identifiers or not isinstance(access_identifiers, list):
        #         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                             detail={"accessIdentifiers": "List of accessIdentifiers is required for SFTP."})
        #     for idx, entry in enumerate(access_identifiers):
        #         if not entry.get("label"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accessIdentifiers[{idx}].label": "label is required."})
        #         if not entry.get("publicKey"):
        #             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
        #                                 detail={f"accessIdentifiers[{idx}].publicKey": "publicKey is required."})

      



