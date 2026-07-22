from datetime import datetime, date
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


BCRYPT_MAX_PASSWORD_BYTES = 72


def validate_bcrypt_password(password: str) -> str:
    if len(password.encode("utf-8")) > BCRYPT_MAX_PASSWORD_BYTES:
        raise ValueError("Password must be 72 bytes or fewer")
    return password


class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    phone_number: str
    password: str
    role: str = "customer"

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt_limit(cls, password: str) -> str:
        return validate_bcrypt_password(password)


class UserLogin(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt_limit(cls, password: str) -> str:
        return validate_bcrypt_password(password)


class UserOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    phone_number: str
    role: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class HotelBase(BaseModel):
    name: str
    description: Optional[str] = None
    address: str
    city: str
    state: str
    pincode: str
    star_rating: Optional[int] = None
    hotel_type: str


class HotelCreate(HotelBase):
    pass


class HotelUpdate(HotelBase):
    pass


class HotelOut(HotelBase):
    id: int
    owner_id: int
    admin_id: Optional[int] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class HotelAdminUpdate(BaseModel):
    admin_id: Optional[int] = None


class RoomBase(BaseModel):
    room_type: str
    bed_type: str
    capacity: int
    price_per_night: Decimal
    total_rooms: int


class OwnerRoomCreate(RoomBase):
    hotel_id: int


class RoomUpdate(RoomBase):
    available_rooms: int


class RoomOut(RoomBase):
    id: int
    hotel_id: int
    available_rooms: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class BookingCreate(BaseModel):
    hotel_id: int
    room_id: int
    check_in_date: date
    check_out_date: date
    number_of_rooms: int
    number_of_guests: int
    coupon_code: Optional[str] = None


class BookingOut(BaseModel):
    id: int#####
    user_id: int
    hotel_id: int
    room_id: int
    check_in_date: date
    check_out_date: date
    number_of_rooms: int
    number_of_guests: int
    total_price: Decimal
    booking_status: str
    created_at: datetime

    class Config:
        from_attributes = True


class BookingDetailOut(BookingOut):
    hotel_name: str
    room_type: str
    bed_type: str
    has_review: bool = False


class ReviewCreate(BaseModel):
    hotel_id: int
    booking_id: int
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = None


class ReviewOut(BaseModel):
    id: int####i wouldnt know the review id before review create 
    user_id: int
    hotel_id: int
    booking_id: int
    rating: int
    comment: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class AmenityCreate(BaseModel):
    name: str
    category: Optional[str] = None


class AmenityOut(BaseModel):
    id: int
    name: str
    category: Optional[str]

    class Config:
        from_attributes = True


class HotelDocumentCreate(BaseModel):
    title: str
    document_type: str
    original_filename: str
    content_type: str = "application/octet-stream"
    file_data: str
    description: Optional[str] = None


class HotelDocumentOut(BaseModel):
    id: int
    hotel_id: int
    uploaded_by_id: int
    title: str
    document_type: str
    original_filename: str
    content_type: str
    file_size: int
    description: Optional[str]
    extracted_text: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class CouponCreate(BaseModel):
    code: str
    discount_type: str
    discount_value: Decimal
    min_booking_amount: Decimal = Decimal("0")
    max_discount: Optional[Decimal] = None
    valid_from: datetime
    valid_to: datetime
    is_active: bool = True


class CouponOut(BaseModel):
    id: int
    code: str
    discount_type: str
    discount_value: Decimal
    min_booking_amount: Decimal
    max_discount: Optional[Decimal]
    valid_from: datetime
    valid_to: datetime
    is_active: bool

    class Config:
        from_attributes = True


class TravelPlannerRequest(BaseModel):
    destination: str = Field(..., min_length=1)
    check_in: date
    check_out: date
    budget: Decimal = Field(..., ge=Decimal("10000"))
    adults: int = Field(..., ge=1)
    children: int = Field(default=0, ge=0)
    travel_style: str = "Budget"


class TravelPlannerHotelRecommendation(BaseModel):
    hotel_id: int
    name: str
    room_type: str
    estimated_stay_cost: Decimal
    reason: str


class TravelPlannerDay(BaseModel):
    day: int
    morning: str
    afternoon: str
    evening: str
    estimated_daily_cost: Decimal


class TravelPlannerResponse(BaseModel):
    recommended_hotel: TravelPlannerHotelRecommendation
    days: list[TravelPlannerDay]
    estimated_total_cost: Decimal
    local_transportation: list[str]
    travel_tips: list[str]
    packing_suggestions: list[str]
    weather_reminder: str


class AssistantMessage(BaseModel):
    role: str
    content: str = Field(..., min_length=1)


class AssistantContext(BaseModel):
    session_id: Optional[str] = None
    hotel_id: Optional[int] = Field(default=None, gt=0)
    hotel_name: Optional[str] = None
    room_id: Optional[int] = Field(default=None, gt=0)
    room_name: Optional[str] = None


class AssistantRequest(BaseModel):
    question: str = Field(..., min_length=1)
    hotel_id: Optional[int] = Field(default=None, gt=0)
    history: list[AssistantMessage] = Field(default_factory=list)
    context: Optional[AssistantContext] = None


class AssistantResponse(BaseModel):
    type: str
    message: str
    data: Any = None
    suggestions: list[str] = Field(default_factory=list)
    pending_action: Optional[dict[str, Any]] = None
    confirmation_token: Optional[str] = None
    intent: Optional[str] = None
    status: str = "answered"
    missing_fields: list[str] = Field(default_factory=list)
    options: list[Any] = Field(default_factory=list)
    booking_summary: Optional[dict[str, Any]] = None
    action_token: Optional[str] = None


class AssistantConfirmRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=1)
