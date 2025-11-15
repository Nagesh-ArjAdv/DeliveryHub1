from fastapi import APIRouter, Depends, HTTPException, status
from typing import List
from sqlmodel import Session, select
from datetime import datetime
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified
from models import Source,Location,User,DataShare
from database import get_session
from validations import validate_location_data
from sqlalchemy.exc import IntegrityError
from uuid import uuid4
from schemas.pymodels import *
from auth_utils import get_current_user
import os
import boto3
from botocore.exceptions import NoCredentialsError, ClientError
from datetime import datetime
from fastapi import Depends, status, HTTPException
from dotenv import load_dotenv

load_dotenv()


router = APIRouter(prefix="/datashare", tags=["DataShares"])

@router.post("/", response_model=DataShareResponse, status_code=status.HTTP_201_CREATED)
async def create_datashare(payload: DataShareCreate,session: Session = Depends(get_session),current_user: User = Depends(get_current_user)):

    """
    Create a DataShare.
    Validates source & destination.
    Tries AWS S3 connection if source is AWS.
    """

    # ---------------- Validate Source ----------------
    source = session.get(Source, payload.source_id)
    if not source:
        raise HTTPException(status_code=404, detail=f"Source '{payload.source_id}' not found")

    source_location = session.get(Location, source.location_uuid)
    if not source_location:
        raise HTTPException(status_code=404, detail="Source location not found")


    # ---------------- Validate Destination ----------------
    destination = session.get(destination, payload.destination_id)
    if not destination:
        raise HTTPException(status_code=404, detail=f"Destination '{payload.destination_id}' not found")

    destination_location = session.get(Location, destination.location_uuid)
    if not destination_location:
        raise HTTPException(status_code=404, detail="Destination location not found")


    # ---------------- Default Status ----------------
    status_value = ShareStatus.ACTIVE
    error_message = None


    # ------------------------------------------------------
    #   AWS S3 VALIDATION (Same style as create_destination)
    # ------------------------------------------------------
    try:
        if source_location.cloud.lower() == "aws":
            
            s3 = boto3.client(
                "s3",
                aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
                aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=os.getenv("AWS_REGION"),
            )

            bucket_info = source_location.bucket_info

            # Extract bucket name safely
            if isinstance(bucket_info, dict):
                bucket_name = bucket_info.get("bucket_name")
            else:
                bucket_name = getattr(bucket_info, "bucket_name", None)

            if not bucket_name:
                raise ValueError("Bucket name missing from source bucket_info")

            # Test access
            s3.list_objects_v2(Bucket=bucket_name, MaxKeys=1)

    except NoCredentialsError:
        status_value = ShareStatus.ERROR
        error_message = "AWS credentials not found. Check environment variables."

    except ClientError as e:
        status_value = ShareStatus.ERROR
        error_message = f"AWS ClientError: {e.response['Error']['Message']}"

    except Exception as e:
        status_value = ShareStatus.ERROR
        error_message = f"Unexpected error: {str(e)}"


    # ---------------- Create DataShare ----------------
    datashare = DataShareCreate(
        name=payload.name.strip(),
        description=payload.description,
        source_id=payload.source_id,
        destination_id=payload.destination_id,
        schedule=payload.schedule.lower() if payload.schedule else None,
        cronjob_text=payload.cronjob_text,
        data_transferred=0.0,
        status=status_value,
        error_message=error_message,
        is_active=True,

        created_by=current_user.id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    session.add(datashare)
    session.commit()
    session.refresh(datashare)


    # ---------------- Response ----------------
    response = DataShareResponse(
        message=(
            "DataShare created successfully"
            if status_value == ShareStatus.ACTIVE
            else "DataShare created, but AWS connection failed"
        ),
        datashare=DataShareResponse.model_validate(datashare, from_attributes=True),
    )

    return response

