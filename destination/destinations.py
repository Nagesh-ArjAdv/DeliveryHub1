from fastapi import APIRouter, Depends, HTTPException , status
from typing import List 
from sqlmodel import Session, select
from sqlalchemy.orm import joinedload
from datetime import datetime
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified
from models import Destination,Location,User
from database import get_session
from validations import validate_location_data
from sqlalchemy.exc import IntegrityError
from uuid import uuid4
from schemas.pymodels import *
from auth_utils import get_current_user
from helper_functions import test_s3_connection
from datetime import datetime
from fastapi import Depends, status, HTTPException
from dotenv import load_dotenv

load_dotenv()

router = APIRouter(prefix="/destinations", tags=["Destinations"])



@router.post("/", response_model=DestinationUpdateResponse, status_code=status.HTTP_201_CREATED)
async def create_destination(
    payload: DestinationCreate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Create a Destination along with its associated Location.
    Validates both literal + nested Location fields.
    Tries to connect to AWS S3 if applicable.
    """
    validate_location_data(payload.location.model_dump())

    status_value = DestinationStatus.CONNECTED
    error_message = None

    # Use your helper function instead of duplicating logic
    if payload.location.cloud.lower() == "aws":
        success, error = test_s3_connection(payload.location.bucket_info)
        if not success:
            status_value = DestinationStatus.ERROR
            error_message = error

    # Create location
    location = Location(
        cloud=payload.location.cloud.lower(),
        product=payload.location.product.lower(),
        auth=payload.location.auth,
        bucket_info=payload.location.bucket_info,
        location_type=payload.location.location_type.lower(),
        created_by=current_user.id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(location)
    session.commit()
    session.refresh(location)

    # Create destination
    destination = Destination(
        name=payload.name.strip(),
        description=payload.description,
        status=status_value,
        error_message=error_message,
        created_by=current_user.id,
        location_uuid=location.id,
        organization_id=current_user.organization_id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    session.add(destination)
    session.commit()
    session.refresh(destination)
    
    response = DestinationUpdateResponse(
        message="Destination created successfully" if status_value == DestinationStatus.CONNECTED else "Destination creation failed",
        destination=DestinationResponse.model_validate(destination, from_attributes=True)
    )

    return response



@router.get("", response_model=List[DestinationResponse])
def get_all_destinations(session: Session = Depends(get_session)):
    """
    Fetch all destinations with nested location details.
    """
    destinations = session.exec(select(Destination).options(selectinload(Destination.location))).all()

    if not destinations:
        raise HTTPException(status_code=404, detail="No destinations found")

    return destinations





@router.get("/{destination_id}", response_model=DestinationResponse)
def get_single_destination(destination_id: str, session: Session = Depends(get_session)):
    """
    Fetch single destinations with nested location details.
    """
    stmt = (
        select(Destination)
        .where(Destination.id == destination_id)
        .options(selectinload(Destination.location))  
    )
    dest = session.exec(stmt).first()

    if not dest:
        raise HTTPException(status_code=404, detail="Destination not found")

    return dest



@router.put("/{destination_id}", response_model=DestinationUpdateResponse)
def update_destination(destination_id: str, payload: DestinationCreate, session: Session = Depends(get_session)):
    """
    Update an existing Destination along with its associated Location.

    Steps:
    1. Fetch the Destination using the provided ID; return 404 if not found.
    2. Validate the incoming Location data with full (non-partial) validation.
    3. Update Destination fields including timestamps.
    4. Fetch the linked Location and update its fields.
       - If a field is a dictionary (e.g., auth, bucket_info), merge it and mark it modified.
       - Otherwise, replace the field value directly.
    5. Commit both Destination and Location updates in the database.
    6. Convert the updated Destination into a response model and return a success message.

    Returns:
        dict: {
            "message": "Destination updated successfully",
            "destination": <DestinationResponse>
        }
    """
    destination = session.get(Destination, destination_id)
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    validated_data = validate_location_data(payload.location.model_dump(), partial=False)

    destination.name = payload.name
    destination.description = payload.description
    destination.status = payload.status
    destination.updated_at = datetime.utcnow()

    location = session.get(Location, destination.location_uuid)
    if not location:
        raise HTTPException(status_code=404, detail=f"Linked location not found for UUID: {destination.location_uuid}")

    for key, value in validated_data.model_dump().items():
        if hasattr(location, key):
            if key in ["auth", "bucket_info"]:
                setattr(location, key, value)
                flag_modified(location, key)
            else:
                setattr(location, key, value)


    location.updated_at = datetime.utcnow()
    
    destination.location_uuid = location.id

    session.add(destination)
    session.add(location)
    session.commit()
    session.refresh(destination)
    session.refresh(location)

    destination.location = location
    response_data = DestinationResponse.model_validate(destination, from_attributes=True)

    return {
        "message": "Destination updated successfully",
        "destination": response_data
    }


   
@router.patch("/{destination_id}", response_model=DestinationUpdateResponse)
def patch_destination(destination_id: str,payload: DestinationUpdate,session: Session = Depends(get_session)):
    """
    Partially update an existing Destination and its associated Location.
    
    """
    destination = session.get(Destination, destination_id)
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    update_fields = payload.model_dump(exclude_unset=True)

    if "name" in update_fields:
        destination.name = payload.name.strip()
    if "description" in update_fields:
        destination.description = payload.description
    if "status" in update_fields:
        destination.status = payload.status

    destination.updated_at = datetime.utcnow()

    # --- Patch Location ---
    if payload.location:
        location_data = (
            payload.location.model_dump(exclude_unset=True)
            if not isinstance(payload.location, dict)
            else payload.location
        )

        validate_location_data(location_data, partial=True)

        location = session.get(Location, destination.location_uuid)
        if not location:
            raise HTTPException(404, f"Linked location not found for UUID {destination.location_uuid}")

        for key, value in location_data.items():
            if hasattr(location, key):
                current_val = getattr(location, key)
                if isinstance(current_val, dict) and isinstance(value, dict):
                    current_val.update(value)
                    setattr(location, key, current_val)
                    flag_modified(location, key)
                else:
                    setattr(location, key, value)
                    if key in ["auth", "bucket_info"]:
                        flag_modified(location, key)

        location.updated_at = datetime.utcnow()
        session.add(location)

    session.add(destination)
    session.commit()

    stmt = (
        select(Destination)
        .where(Destination.id == destination_id)
        .options(selectinload(Destination.location))
    )
    destination = session.exec(stmt).first()

    return {
        "message": "Destination updated successfully",
        "destination": DestinationResponse.model_validate(destination, from_attributes=True),
    }



@router.delete("/{destination_id}")
def delete_destination(destination_id: str, session: Session = Depends(get_session)):
    """
    Delete a destination and its associated location.
    """
    destination = session.get(Destination, destination_id)
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    location = session.get(Location, destination.location_uuid)

    session.delete(destination)
    if location:
        session.delete(location)
    session.commit()

    return {"message": "Destination deleted successfully"}
