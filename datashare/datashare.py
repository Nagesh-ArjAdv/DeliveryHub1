from fastapi import APIRouter, Depends, HTTPException, status , BackgroundTasks
from typing import List
from sqlmodel import Session, select
from datetime import datetime
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified
from models import Source,Location,User,DataShare,Destination
from database import get_session
from validations import validate_location_data
from sqlalchemy.exc import IntegrityError
from uuid import uuid4
from schemas.pymodels import *
from auth_utils import get_current_user
from datetime import datetime
from fastapi import Depends, status, HTTPException
from helper_functions import test_s3_connection , perform_data_transfer
from dotenv import load_dotenv

load_dotenv()


router = APIRouter(prefix="/datashare", tags=["DataShares"])


@router.post("/", response_model=DataShareResponse, status_code=status.HTTP_201_CREATED)
async def create_datashare(
    payload: DataShareCreate,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Create a DataShare linking source to destination.
    Validates both exist and belong to user's organization.
    Tests AWS S3 connectivity and optionally triggers data transfer.
    """

    # ---------------- Validate Source ----------------
    source = session.get(Source, payload.source_id)
    if not source:
        raise HTTPException(status_code=404, detail=f"Source '{payload.source_id}' not found")

    # Multi-tenancy check
    if source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="Source does not belong to your organization")

    source_location = session.get(Location, source.location_uuid)
    if not source_location:
        raise HTTPException(status_code=404, detail="Source location not found")

    # ---------------- Validate Destination ----------------
    dest = session.get(Destination, payload.destination_id)  # FIXED: was 'destination' (lowercase)
    if not dest:
        raise HTTPException(status_code=404, detail=f"Destination '{payload.destination_id}' not found")

    # Multi-tenancy check
    if dest.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="Destination does not belong to your organization")

    destination_location = session.get(Location, dest.location_uuid)
    if not destination_location:
        raise HTTPException(status_code=404, detail="Destination location not found")

    # ---------------- Prevent duplicate shares ----------------
    existing_share = session.exec(
        select(DataShare).where(
            DataShare.source_id == payload.source_id,
            DataShare.destination_id == payload.destination_id,
            DataShare.is_active == True
        )
    ).first()
    if existing_share:
        raise HTTPException(
            status_code=400,
            detail=f"Active DataShare already exists between this source and destination (ID: {existing_share.id})"
        )

    # ---------------- Test S3 Connection ----------------
    status_value = ShareStatus.ACTIVE
    error_message = None

    if source_location.cloud.lower() == "aws":
        success, error = test_s3_connection(source_location.bucket_info)
        if not success:
            status_value = ShareStatus.ERROR
            error_message = error

    # ---------------- Create DataShare ----------------
    datashare = DataShare(  # FIXED: was DataShareCreate
        id=str(uuid4()),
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
    )

    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    # ---------------- Trigger Data Transfer (if active) ----------------
    if status_value == ShareStatus.ACTIVE and source_location.cloud.lower() == "aws":
        background_tasks.add_task(
            perform_data_transfer,
            datashare.id,
            source_location.bucket_info,
            destination_location.bucket_info
        )

    return DataShareResponse.model_validate(datashare, from_attributes=True)


@router.get("/", response_model=List[DataShareResponse])
def get_all_datashares(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
    include_inactive: bool = False
):
    """
    List all DataShares for the current user's organization.
    By default, only active shares are returned.
    """
    # Get all sources and destinations for user's organization
    org_sources = session.exec(
        select(Source.id).where(Source.organization_id == current_user.organization_id)
    ).all()

    if not org_sources:
        return []

    # Build query
    query = select(DataShare).where(DataShare.source_id.in_(org_sources))

    if not include_inactive:
        query = query.where(DataShare.is_active == True)

    datashares = session.exec(query).all()

    if not datashares:
        raise HTTPException(status_code=404, detail="No DataShares found")

    return datashares


@router.get("/{datashare_id}", response_model=DataShareResponse)
def get_datashare_by_id(
    datashare_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Get a single DataShare by ID.
    Validates ownership through source's organization.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate organization ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    return datashare


@router.put("/{datashare_id}", response_model=DataShareResponse)
def update_datashare(
    datashare_id: str,
    payload: DataShareUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Full update of a DataShare.
    Can change source/destination but validates they exist and belong to organization.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    # If changing source, validate new source
    if payload.source_id and payload.source_id != datashare.source_id:
        new_source = session.get(Source, payload.source_id)
        if not new_source:
            raise HTTPException(status_code=404, detail=f"Source '{payload.source_id}' not found")
        if new_source.organization_id != current_user.organization_id:
            raise HTTPException(status_code=403, detail="New source does not belong to your organization")

    # If changing destination, validate new destination
    if payload.destination_id and payload.destination_id != datashare.destination_id:
        new_dest = session.get(Destination, payload.destination_id)
        if not new_dest:
            raise HTTPException(status_code=404, detail=f"Destination '{payload.destination_id}' not found")
        if new_dest.organization_id != current_user.organization_id:
            raise HTTPException(status_code=403, detail="New destination does not belong to your organization")

    # Update fields
    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if value is not None:
            setattr(datashare, key, value)

    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    return datashare


@router.patch("/{datashare_id}", response_model=DataShareResponse)
def patch_datashare(
    datashare_id: str,
    payload: DataShareUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Partial update of a DataShare.
    Only updates provided fields.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    # Update only provided fields
    update_data = payload.model_dump(exclude_unset=True)

    for key, value in update_data.items():
        # Validate source/destination if being changed
        if key == "source_id" and value:
            new_source = session.get(Source, value)
            if not new_source or new_source.organization_id != current_user.organization_id:
                raise HTTPException(status_code=403, detail="Invalid source")

        if key == "destination_id" and value:
            new_dest = session.get(Destination, value)
            if not new_dest or new_dest.organization_id != current_user.organization_id:
                raise HTTPException(status_code=403, detail="Invalid destination")

        setattr(datashare, key, value)

    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    return datashare


@router.delete("/{datashare_id}")
def delete_datashare(
    datashare_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
    hard_delete: bool = False
):
    """
    Delete a DataShare.
    Default is soft delete (sets is_active=False).
    Use hard_delete=True for permanent removal.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    if hard_delete:
        session.delete(datashare)
        message = "DataShare permanently deleted"
    else:
        datashare.is_active = False
        datashare.status = ShareStatus.PAUSED
        session.add(datashare)
        message = "DataShare deactivated (soft delete)"

    session.commit()

    return {"message": message, "datashare_id": datashare_id}


@router.post("/{datashare_id}/pause", response_model=DataShareResponse)
def pause_datashare(
    datashare_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Pause an active DataShare.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    if datashare.status == ShareStatus.PAUSED:
        raise HTTPException(status_code=400, detail="DataShare is already paused")

    datashare.status = ShareStatus.PAUSED
    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    return datashare


@router.post("/{datashare_id}/resume", response_model=DataShareResponse)
def resume_datashare(
    datashare_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Resume a paused DataShare.
    Optionally triggers a new data transfer.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    if datashare.status == ShareStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="DataShare is already active")

    if not datashare.is_active:
        raise HTTPException(status_code=400, detail="Cannot resume a deleted DataShare")

    datashare.status = ShareStatus.ACTIVE
    datashare.error_message = None
    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    # Optionally trigger transfer on resume
    source_location = session.get(Location, source.location_uuid)
    dest = session.get(Destination, datashare.destination_id)
    if dest:
        dest_location = session.get(Location, dest.location_uuid)
        if source_location and dest_location and source_location.cloud.lower() == "aws":
            background_tasks.add_task(
                perform_data_transfer,
                datashare.id,
                source_location.bucket_info,
                dest_location.bucket_info
            )

    return datashare


@router.post("/{datashare_id}/trigger", response_model=DataShareResponse)
def trigger_transfer(
    datashare_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Manually trigger a data transfer for an active DataShare.
    """
    datashare = session.get(DataShare, datashare_id)
    if not datashare:
        raise HTTPException(status_code=404, detail="DataShare not found")

    # Validate ownership
    source = session.get(Source, datashare.source_id)
    if not source or source.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="DataShare does not belong to your organization")

    if datashare.status != ShareStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Cannot trigger transfer for non-active DataShare")

    source_location = session.get(Location, source.location_uuid)
    dest = session.get(Destination, datashare.destination_id)
    if not dest:
        raise HTTPException(status_code=404, detail="Destination not found")

    dest_location = session.get(Location, dest.location_uuid)

    if not source_location or not dest_location:
        raise HTTPException(status_code=404, detail="Location configuration missing")

    if source_location.cloud.lower() != "aws":
        raise HTTPException(status_code=400, detail="Only AWS S3 transfers are currently supported")

    # Trigger transfer
    background_tasks.add_task(
        perform_data_transfer,
        datashare.id,
        source_location.bucket_info,
        dest_location.bucket_info
    )

    datashare.error_message = "Transfer triggered"
    session.add(datashare)
    session.commit()
    session.refresh(datashare)

    return datashare
