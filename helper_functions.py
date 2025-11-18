from sqlmodel import select
from models import DataShare
from database import get_session
from uuid import uuid4
from schemas.pymodels import *
import os
import boto3
from botocore.exceptions import NoCredentialsError, ClientError


def get_s3_client():
    """Create and return configured S3 client"""
    return boto3.client(
        "s3",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION"),
    )

def test_s3_connection(bucket_info: dict) -> tuple[bool, Optional[str]]:
    """Test AWS S3 bucket connectivity."""
    try:
        s3 = get_s3_client()  # Reuse client creation
        
        # Extract bucket name consistently
        bucket_name = bucket_info.get("bucket_name") if isinstance(bucket_info, dict) else getattr(bucket_info, "bucket_name", None)
        
        if not bucket_name:
            return False, "Bucket name missing from bucket_info"
        
        s3.list_objects_v2(Bucket=bucket_name, MaxKeys=1)
        return True, None
        
    except NoCredentialsError:
        return False, "AWS credentials not found. Check environment variables."
    except ClientError as e:
        return False, f"AWS ClientError: {e.response['Error']['Message']}"
    except Exception as e:
        return False, f"Unexpected error: {str(e)}"
    


def perform_data_transfer(datashare_id: str, source_bucket: dict, dest_bucket: dict):
    """
    Background task to perform actual data transfer between S3 buckets.
    This is a basic implementation - production would need more robust handling.
    """
    from database import engine
    from sqlmodel import Session as SyncSession

    with SyncSession(engine) as session:
        datashare = session.get(DataShare, datashare_id)
        if not datashare:
            return

        try:
            s3 = get_s3_client()

            source_bucket_name = source_bucket.get("bucket_name")
            source_path = source_bucket.get("path", "")
            dest_bucket_name = dest_bucket.get("bucket_name")
            dest_path = dest_bucket.get("path", "")

            # List objects in source
            response = s3.list_objects_v2(
                Bucket=source_bucket_name,
                Prefix=source_path,
                MaxKeys=100  # Limit for demo
            )

            total_size = 0
            objects_transferred = 0

            if "Contents" in response:
                for obj in response["Contents"]:
                    source_key = obj["Key"]
                    # Replace source path with destination path
                    dest_key = source_key.replace(source_path, dest_path, 1)

                    # Copy object
                    copy_source = {"Bucket": source_bucket_name, "Key": source_key}
                    s3.copy_object(
                        CopySource=copy_source,
                        Bucket=dest_bucket_name,
                        Key=dest_key
                    )

                    total_size += obj["Size"]
                    objects_transferred += 1

            # Update datashare with transfer info
            datashare.data_transferred = (datashare.data_transferred or 0) + (total_size / (1024 * 1024))  # Convert to MB
            datashare.status = ShareStatus.ACTIVE
            datashare.error_message = f"Successfully transferred {objects_transferred} objects"
            session.add(datashare)
            session.commit()

        except Exception as e:
            datashare.status = ShareStatus.ERROR
            datashare.error_message = f"Transfer failed: {str(e)}"
            session.add(datashare)
            session.commit()
