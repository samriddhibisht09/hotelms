from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.config import UPLOAD_DIR
from backend.app.core.security import get_password_hash
from backend.app.db.session import SessionLocal
from backend.app.models import (
    Amenity,
    Booking,
    Coupon,
    DocumentChunk,
    Hotel,
    HotelAmenity,
    HotelDocument,
    Review,
    Room,
    User,
)


DEMO_PASSWORD = "StayNest@123"
DEMO_DOMAIN = "staynest.demo"
DEMO_BOOKING_START_DATE = date(2026, 4, 11)
DEMO_TOP_UP_START_DATE = date(2025, 11, 12)


def get_or_create_user(
    db: Session,
    created: dict[str, int],
    full_name: str,
    email: str,
    phone_number: str,
    role: str,
) -> User:
    user = db.query(User).filter(func.lower(User.email) == email.lower()).first()
    if user:
        return user

    user = User(
        full_name=full_name,
        email=email,
        phone_number=phone_number,
        hashed_password=get_password_hash(DEMO_PASSWORD),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    created["users"] += 1
    return user


def get_or_create_hotel(
    db: Session,
    created: dict[str, int],
    owner: User,
    admin: User,
    data: dict,
) -> Hotel:
    hotel = db.query(Hotel).filter(func.lower(Hotel.name) == data["name"].lower()).first()
    if hotel:
        changed = False
        if hotel.owner_id != owner.id:
            hotel.owner_id = owner.id
            changed = True
        if hotel.admin_id != admin.id:
            hotel.admin_id = admin.id
            changed = True
        if changed:
            db.commit()
            db.refresh(hotel)
        return hotel

    hotel = Hotel(
        owner_id=owner.id,
        admin_id=admin.id,
        name=data["name"],
        description=data["description"],
        address=data["address"],
        city=data["city"],
        state=data["state"],
        pincode=data["pincode"],
        star_rating=data["star_rating"],
        hotel_type=data["hotel_type"],
        is_active=True,
    )
    db.add(hotel)
    db.commit()
    db.refresh(hotel)
    created["hotels"] += 1
    return hotel


def get_or_create_amenity(db: Session, created: dict[str, int], name: str, category: str) -> Amenity:
    amenity = db.query(Amenity).filter(func.lower(Amenity.name) == name.lower()).first()
    if amenity:
        return amenity

    amenity = Amenity(name=name, category=category)
    db.add(amenity)
    db.commit()
    db.refresh(amenity)
    created["amenities"] += 1
    return amenity


def attach_amenity(db: Session, hotel: Hotel, amenity: Amenity) -> None:
    exists = (
        db.query(HotelAmenity)
        .filter(HotelAmenity.hotel_id == hotel.id, HotelAmenity.amenity_id == amenity.id)
        .first()
    )
    if exists:
        return

    db.add(HotelAmenity(hotel_id=hotel.id, amenity_id=amenity.id))
    db.commit()


def sync_hotel_amenities(db: Session, hotel: Hotel, amenities: list[Amenity]) -> None:
    wanted_ids = {amenity.id for amenity in amenities}
    existing_links = db.query(HotelAmenity).filter(HotelAmenity.hotel_id == hotel.id).all()

    for link in existing_links:
        if link.amenity_id not in wanted_ids:
            db.delete(link)

    db.commit()

    for amenity in amenities:
        attach_amenity(db, hotel, amenity)


def get_or_create_room(
    db: Session,
    created: dict[str, int],
    hotel: Hotel,
    room_type: str,
    bed_type: str,
    capacity: int,
    price: Decimal,
    total_rooms: int,
) -> Room:
    room = (
        db.query(Room)
        .filter(Room.hotel_id == hotel.id, func.lower(Room.room_type) == room_type.lower())
        .first()
    )
    if room:
        return room

    room = Room(
        hotel_id=hotel.id,
        room_type=room_type,
        bed_type=bed_type,
        capacity=capacity,
        price_per_night=price,
        total_rooms=total_rooms,
        available_rooms=total_rooms,
        is_active=True,
    )
    db.add(room)
    db.commit()
    db.refresh(room)
    created["rooms"] += 1
    return room


def get_or_create_booking(
    db: Session,
    created: dict[str, int],
    user: User,
    hotel: Hotel,
    room: Room,
    check_in: date,
    nights: int,
    rooms: int,
    guests: int,
    status: str,
) -> Booking:
    check_out = check_in + timedelta(days=nights)
    booking = (
        db.query(Booking)
        .filter(
            Booking.user_id == user.id,
            Booking.hotel_id == hotel.id,
            Booking.room_id == room.id,
            Booking.check_in_date == check_in,
            Booking.check_out_date == check_out,
        )
        .first()
    )
    if booking:
        return booking

    booking = Booking(
        user_id=user.id,
        hotel_id=hotel.id,
        room_id=room.id,
        check_in_date=check_in,
        check_out_date=check_out,
        number_of_rooms=rooms,
        number_of_guests=guests,
        total_price=Decimal(room.price_per_night) * Decimal(nights) * Decimal(rooms),
        booking_status=status,
        created_at=datetime.combine(check_in - timedelta(days=18), datetime.min.time()),
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    created["bookings"] += 1
    return booking


def get_or_create_review(
    db: Session,
    created: dict[str, int],
    booking: Booking,
    rating: int,
    comment: str,
) -> Review | None:
    if db.query(Review).filter(Review.booking_id == booking.id).first():
        return None

    review = Review(
        user_id=booking.user_id,
        hotel_id=booking.hotel_id,
        booking_id=booking.id,
        rating=rating,
        comment=comment,
        created_at=datetime.combine(booking.check_out_date + timedelta(days=2), datetime.min.time()),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    created["reviews"] += 1
    return review


def get_or_create_coupon(
    db: Session,
    created: dict[str, int],
    code: str,
    discount_type: str,
    discount_value: Decimal,
    min_booking_amount: Decimal,
    max_discount: Decimal | None,
    valid_days: int,
) -> Coupon:
    coupon = db.query(Coupon).filter(func.lower(Coupon.code) == code.lower()).first()
    if coupon:
        return coupon

    now = datetime.utcnow()
    coupon = Coupon(
        code=code,
        discount_type=discount_type,
        discount_value=discount_value,
        min_booking_amount=min_booking_amount,
        max_discount=max_discount,
        valid_from=now - timedelta(days=7),
        valid_to=now + timedelta(days=valid_days),
        is_active=True,
    )
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    created["coupons"] += 1
    return coupon


def document_source(document: HotelDocument) -> str:
    return f"hotel_document:{document.id}:{document.original_filename}"


def index_document_text(db: Session, document: HotelDocument) -> int:
    try:
        from backend.app.rag.indexing import index_text
    except Exception:
        return 0

    try:
        return index_text(
            db,
            document_source(document),
            document.extracted_text or "",
            hotel_id=document.hotel_id,
            document_id=document.id,
        )
    except Exception:
        db.rollback()
        return 0


def get_or_create_document(
    db: Session,
    created: dict[str, int],
    hotel: Hotel,
    owner: User,
    title: str,
    document_type: str,
    text: str,
) -> HotelDocument:
    document = (
        db.query(HotelDocument)
        .filter(
            HotelDocument.hotel_id == hotel.id,
            func.lower(HotelDocument.title) == title.lower(),
            func.lower(HotelDocument.document_type) == document_type.lower(),
        )
        .first()
    )
    if document:
        if document.extracted_text != text:
            db.query(DocumentChunk).filter(DocumentChunk.source == document_source(document)).delete(
                synchronize_session=False
            )
            document.extracted_text = text
            document.file_size = len(text.encode("utf-8"))
            Path(document.file_path).write_text(text, encoding="utf-8")
            db.commit()
            db.refresh(document)
            created["document_chunks"] += index_document_text(db, document)
            return document

        if not db.query(DocumentChunk.id).filter(DocumentChunk.source == document_source(document)).first():
            created["document_chunks"] += index_document_text(db, document)
        return document

    upload_dir = Path(UPLOAD_DIR) / "seed-documents" / str(hotel.id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{document_type.lower().replace(' ', '_')}.txt"
    file_path = upload_dir / stored_filename
    file_path.write_text(text, encoding="utf-8")

    document = HotelDocument(
        hotel_id=hotel.id,
        uploaded_by_id=owner.id,
        title=title,
        document_type=document_type,
        original_filename=f"{hotel.name.lower().replace(' ', '_')}_{stored_filename}",
        stored_filename=stored_filename,
        file_path=str(file_path),
        content_type="text/plain",
        file_size=len(text.encode("utf-8")),
        description=f"Seeded {document_type.lower()} for {hotel.name}.",
        extracted_text=text,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    created["documents"] += 1
    created["document_chunks"] += index_document_text(db, document)
    return document


def hotel_profile(index: int, city: str, hotel_type: str) -> dict:
    cancellation_hours = [24, 48, 72, 24, 48][index % 5]
    check_in_times = ["1:00 PM", "2:00 PM", "3:00 PM"]
    check_out_times = ["10:00 AM", "11:00 AM", "12:00 PM"]
    pet_allowed = city in {"Goa", "Pune", "Bangalore"} and index % 4 != 1
    has_pool = hotel_type in {"Luxury", "Resort"} or index % 3 == 0
    breakfast_included = hotel_type in {"Luxury", "Resort", "Business"} and index % 5 != 2
    airport_shuttle = city in {"Delhi", "Mumbai", "Goa", "Hyderabad"} and index % 2 == 0
    free_parking = city not in {"Mumbai"} and index % 4 != 2

    return {
        "check_in": check_in_times[index % len(check_in_times)],
        "check_out": check_out_times[index % len(check_out_times)],
        "early_check_in_fee": 750 + (index % 4) * 250,
        "late_check_out_fee": 500 + (index % 5) * 200,
        "cancellation_hours": cancellation_hours,
        "refund_days": 5 + (index % 4),
        "group_notice_days": 5 + (index % 5),
        "pet_allowed": pet_allowed,
        "pet_fee": 800 + (index % 3) * 300,
        "pet_weight": 12 + (index % 4) * 5,
        "has_pool": has_pool,
        "pool_hours": ["6:00 AM to 9:00 PM", "7:00 AM to 8:00 PM", "6:30 AM to 10:00 PM"][index % 3],
        "breakfast_included": breakfast_included,
        "breakfast_price": 350 + (index % 4) * 100,
        "breakfast_hours": ["7:00 AM to 10:30 AM", "6:30 AM to 10:00 AM", "7:30 AM to 11:00 AM"][index % 3],
        "airport_shuttle": airport_shuttle,
        "free_parking": free_parking,
        "parking_fee": 250 + (index % 4) * 150,
        "smoking_fee": 3000 + (index % 5) * 1000,
    }


def hotel_policy_text(hotel: Hotel, profile: dict) -> str:
    parking_line = (
        "One complimentary parking space is included with every booking."
        if profile["free_parking"]
        else f"On-site parking is limited and costs INR {profile['parking_fee']} per day."
    )
    shuttle_line = (
        "Airport shuttle service is available with 24 hours advance notice."
        if profile["airport_shuttle"]
        else "Airport shuttle service is not available at this hotel."
    )

    return f"""
{hotel.name} Hotel Policy
Address: {hotel.address}, {hotel.city}, {hotel.state}, India.
Standard check-in time is {profile["check_in"]} and standard check-out time is {profile["check_out"]}.
Early check-in before 10:00 AM may incur a charge of INR {profile["early_check_in_fee"]} subject to availability.
Late check-out up to two hours after standard check-out costs INR {profile["late_check_out_fee"]}. Later departures may be charged as one additional night's stay.
Guests must provide a valid government-issued photo ID at check-in.
Smoking is prohibited inside guest rooms. A cleaning fee of INR {profile["smoking_fee"]} applies for violations.
{parking_line}
{shuttle_line}
Lost and found items are stored for 90 days and may be couriered at the guest's expense.
Reception contact: +91-1800-555-0101. Emergency medical assistance: +91-1800-555-0199.
"""


def cancellation_policy_text(hotel: Hotel, profile: dict) -> str:
    return f"""
{hotel.name} Cancellation Policy
Guests may cancel free of charge up to {profile["cancellation_hours"]} hours before check-in.
Cancellations made within {profile["cancellation_hours"]} hours of check-in are charged one night's stay.
No-shows are charged 100 percent of the booking amount.
Refunds are processed within {profile["refund_days"]} to {profile["refund_days"] + 2} business days to the original payment method.
Date changes are subject to room availability and current room pricing.
Group bookings of more than four rooms require {profile["group_notice_days"]} days' notice for free cancellation.
"""


def amenities_guide_text(hotel: Hotel, amenity_names: list[str], profile: dict) -> str:
    breakfast_line = (
        f"Breakfast is complimentary and served from {profile['breakfast_hours']}."
        if profile["breakfast_included"]
        else f"Breakfast is not complimentary and can be purchased for INR {profile['breakfast_price']} per person from {profile['breakfast_hours']}."
    )
    pool_line = (
        f"Swimming pool hours are {profile['pool_hours']}. Children under 12 must be accompanied by an adult."
        if profile["has_pool"]
        else "This hotel does not have a swimming pool."
    )
    pet_line = (
        f"Pets are allowed with a maximum of two pets per booking. Pet weight must not exceed {profile['pet_weight']} kg. A pet cleaning fee of INR {profile['pet_fee']} per stay applies."
        if profile["pet_allowed"]
        else "Pets are not allowed at this hotel, except registered service animals where required by law."
    )

    return f"""
{hotel.name} Amenities Guide
Available amenities include: {", ".join(amenity_names)}.
{breakfast_line}
Wi-Fi is complimentary for all guests. Premium and suite rooms receive higher speed access.
{pool_line}
{pet_line}
Room service is available 24 hours at participating hotels.
Laundry requests placed before 10:00 AM are usually returned the same evening.
"""


def seed_users(db: Session, created: dict[str, int]) -> tuple[list[User], list[User], list[User]]:
    admin_data = [
        ("Aarav Mehra", f"admin@{DEMO_DOMAIN}", "+91-9876500001"),
        ("Nandita Suri", f"admin2@{DEMO_DOMAIN}", "+91-9876500002"),
        ("Vikram Bhatia", f"admin3@{DEMO_DOMAIN}", "+91-9876500003"),
    ]
    admins = [
        get_or_create_user(db, created, name, email, phone, "admin")
        for name, email, phone in admin_data
    ]

    owner_names = [
        "Rohan Kapoor",
        "Priya Nair",
        "Arjun Reddy",
        "Meera Iyer",
        "Kabir Malhotra",
    ]
    owners = [
        get_or_create_user(
            db,
            created,
            name,
            f"owner{i + 1}@{DEMO_DOMAIN}",
            f"+91-98765100{i + 1:02d}",
            "hotel_owner",
        )
        for i, name in enumerate(owner_names)
    ]

    customer_names = [
        "Ananya Sharma",
        "Vihaan Gupta",
        "Ishaan Verma",
        "Diya Patel",
        "Aditi Rao",
        "Karan Singh",
        "Nisha Menon",
        "Ritika Bose",
        "Samar Khanna",
        "Neha Kulkarni",
        "Devansh Jain",
        "Tara Chatterjee",
        "Siddharth Bansal",
        "Pooja Nambiar",
        "Yash Agarwal",
        "Maya Thomas",
        "Rahul Sethi",
        "Sneha Pillai",
        "Aditya Joshi",
        "Kavya Deshmukh",
    ]
    customers = [
        get_or_create_user(
            db,
            created,
            name,
            f"customer{i + 1}@{DEMO_DOMAIN}",
            f"+91-98765200{i + 1:02d}",
            "customer",
        )
        for i, name in enumerate(customer_names)
    ]
    return admins, owners, customers


HOTEL_DATA = [
    ("The Imperial Meridian", "Delhi", "Delhi", "Connaught Place, Janpath Road", "110001", 5, "Luxury", 28.6315, 77.2167),
    ("StayNest Heritage Haveli", "Jaipur", "Rajasthan", "MI Road, Panch Batti", "302001", 4, "Heritage", 26.9124, 75.7873),
    ("Marine Drive Grand", "Mumbai", "Maharashtra", "Netaji Subhash Chandra Bose Road", "400020", 5, "Luxury", 18.9432, 72.8234),
    ("Bandra Urban Retreat", "Mumbai", "Maharashtra", "Hill Road, Bandra West", "400050", 4, "Boutique", 19.0607, 72.8362),
    ("Indiranagar Business Hotel", "Bangalore", "Karnataka", "100 Feet Road, Indiranagar", "560038", 4, "Business", 12.9719, 77.6412),
    ("Whitefield Tech Suites", "Bangalore", "Karnataka", "ITPL Main Road, Whitefield", "560066", 5, "Business", 12.9698, 77.7499),
    ("Hitech City Plaza", "Hyderabad", "Telangana", "Madhapur Main Road", "500081", 4, "Business", 17.4483, 78.3915),
    ("Banjara Hills Residency", "Hyderabad", "Telangana", "Road No. 12, Banjara Hills", "500034", 5, "Luxury", 17.4156, 78.4347),
    ("Calangute Beach Resort", "Goa", "Goa", "Holiday Street, Calangute", "403516", 4, "Resort", 15.5439, 73.7553),
    ("Panjim Riverside Inn", "Goa", "Goa", "DB Marg, Panaji", "403001", 3, "Boutique", 15.4909, 73.8278),
    ("T Nagar Comfort Stay", "Chennai", "Tamil Nadu", "GN Chetty Road, T Nagar", "600017", 4, "Business", 13.0418, 80.2341),
    ("Marina Bay Chennai", "Chennai", "Tamil Nadu", "Kamarajar Salai, Triplicane", "600005", 5, "Luxury", 13.0500, 80.2824),
    ("Koregaon Park Suites", "Pune", "Maharashtra", "North Main Road, Koregaon Park", "411001", 4, "Boutique", 18.5362, 73.8938),
    ("Hinjewadi Executive Hotel", "Pune", "Maharashtra", "Phase 1, Hinjewadi", "411057", 4, "Business", 18.5913, 73.7389),
    ("Aerocity Transit Hotel", "Delhi", "Delhi", "Asset Area 4, Aerocity", "110037", 4, "Airport", 28.5562, 77.1000),
]


AMENITIES = [
    ("Free WiFi", "Connectivity"),
    ("Swimming Pool", "Leisure"),
    ("Gym", "Fitness"),
    ("Spa", "Wellness"),
    ("Restaurant", "Dining"),
    ("Airport Shuttle", "Transport"),
    ("Free Parking", "Parking"),
    ("Pet Friendly", "Guest Services"),
    ("Room Service", "Dining"),
    ("Laundry", "Guest Services"),
    ("Air Conditioning", "Comfort"),
    ("Business Center", "Business"),
]


ROOM_TYPES = [
    ("Standard Room", "Queen Bed", 2, Decimal("4200.00"), 18),
    ("Deluxe Room", "King Bed", 3, Decimal("6200.00"), 14),
    ("Premium Room", "King Bed", 4, Decimal("8200.00"), 10),
    ("Executive Suite", "King Bed + Sofa Bed", 5, Decimal("12500.00"), 6),
]


def seed_hotels_amenities_rooms_documents(
    db: Session,
    created: dict[str, int],
    admins: list[User],
    owners: list[User],
) -> tuple[list[Hotel], list[Room]]:
    amenities = [get_or_create_amenity(db, created, name, category) for name, category in AMENITIES]
    amenity_by_name = {amenity.name: amenity for amenity in amenities}
    hotels: list[Hotel] = []
    rooms: list[Room] = []

    for i, (name, city, state, address, pincode, stars, hotel_type, lat, lon) in enumerate(HOTEL_DATA):
        owner = owners[i % len(owners)]
        admin = admins[i % len(admins)]
        profile = hotel_profile(i, city, hotel_type)
        image_url = f"https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=1200&q=80&sig={i}"
        description = (
            f"{name} is a {stars}-star {hotel_type.lower()} hotel in {city}, India, "
            f"designed for comfortable business and leisure stays. Coordinates: {lat}, {lon}. "
            f"Thumbnail image: {image_url}."
        )
        hotel = get_or_create_hotel(
            db,
            created,
            owner,
            admin,
            {
                "name": name,
                "description": description,
                "address": address,
                "city": city,
                "state": state,
                "pincode": pincode,
                "star_rating": stars,
                "hotel_type": hotel_type,
            },
        )
        hotels.append(hotel)

        selected_names = ["Free WiFi", "Restaurant", "Room Service", "Laundry", "Air Conditioning"]
        if profile["has_pool"]:
            selected_names.append("Swimming Pool")
        if hotel_type in {"Luxury", "Business"} or i % 2 == 0:
            selected_names.append("Gym")
        if hotel_type in {"Luxury", "Resort"} and i % 3 != 1:
            selected_names.append("Spa")
        if profile["airport_shuttle"]:
            selected_names.append("Airport Shuttle")
        if profile["free_parking"]:
            selected_names.append("Free Parking")
        if profile["pet_allowed"]:
            selected_names.append("Pet Friendly")
        if hotel_type in {"Business", "Airport"}:
            selected_names.append("Business Center")

        selected = [amenity_by_name[name] for name in selected_names]
        sync_hotel_amenities(db, hotel, selected)

        for room_type, bed_type, capacity, base_price, total_rooms in ROOM_TYPES:
            city_multiplier = Decimal("1.25") if city in {"Mumbai", "Delhi", "Goa"} else Decimal("1.00")
            room = get_or_create_room(
                db,
                created,
                hotel,
                room_type,
                bed_type,
                capacity,
                (base_price * city_multiplier).quantize(Decimal("0.01")),
                total_rooms,
            )
            rooms.append(room)

        amenity_names = [amenity.name for amenity in selected]
        get_or_create_document(db, created, hotel, owner, "Hotel Policy", "policy", hotel_policy_text(hotel, profile))
        get_or_create_document(db, created, hotel, owner, "Cancellation Policy", "cancellation", cancellation_policy_text(hotel, profile))
        get_or_create_document(db, created, hotel, owner, "Amenities Guide", "amenities", amenities_guide_text(hotel, amenity_names, profile))

    return hotels, rooms


def seed_bookings_reviews(db: Session, created: dict[str, int], customers: list[User], hotels: list[Hotel]) -> None:
    review_comments = [
        "Excellent location, smooth check-in and very helpful staff.",
        "Clean rooms and reliable service throughout the stay.",
        "Great breakfast spread and comfortable bedding.",
        "Professional front desk team and quick room service.",
        "Good value for the price and close to major city spots.",
        "Well maintained property with a relaxed atmosphere.",
    ]

    bookings: list[Booking] = []
    base_date = DEMO_BOOKING_START_DATE
    for i in range(80):
        hotel = hotels[i % len(hotels)]
        hotel_rooms = db.query(Room).filter(Room.hotel_id == hotel.id).order_by(Room.id).all()
        room = hotel_rooms[i % len(hotel_rooms)]
        user = customers[i % len(customers)]
        nights = 1 + (i % 4)
        number_of_rooms = 1 + (1 if i % 17 == 0 else 0)
        guests = min(room.capacity * number_of_rooms, 1 + (i % max(room.capacity, 2)))
        check_in = base_date + timedelta(days=i * 3)
        status = ["completed", "completed", "cancelled", "completed", "completed"][i % 5]
        if check_in + timedelta(days=nights) < date.today():
            status = "completed" if status != "cancelled" else "cancelled"

        bookings.append(
            get_or_create_booking(
                db,
                created,
                user,
                hotel,
                room,
                check_in,
                nights,
                number_of_rooms,
                guests,
                status,
            )
        )

    reviewable_bookings = [
        booking
        for booking in bookings
        if booking.booking_status == "completed"
        or (booking.booking_status == "confirmed" and booking.check_out_date <= date.today())
    ]
    for i, booking in enumerate(reviewable_bookings[:60]):
        get_or_create_review(
            db,
            created,
            booking,
            4 + (1 if i % 3 != 0 else 0),
            review_comments[i % len(review_comments)],
        )

    review_count = db.query(Review).count()
    top_up_index = 0
    while review_count < 60:
        hotel = hotels[top_up_index % len(hotels)]
        room = db.query(Room).filter(Room.hotel_id == hotel.id).order_by(Room.id).first()
        user = customers[top_up_index % len(customers)]
        check_in = DEMO_TOP_UP_START_DATE + timedelta(days=top_up_index)
        booking = get_or_create_booking(
            db,
            created,
            user,
            hotel,
            room,
            check_in,
            2,
            1,
            min(room.capacity, 2),
            "completed",
        )
        get_or_create_review(
            db,
            created,
            booking,
            4 + (1 if top_up_index % 2 == 0 else 0),
            review_comments[top_up_index % len(review_comments)],
        )
        review_count = db.query(Review).count()
        top_up_index += 1


def seed_coupons(db: Session, created: dict[str, int]) -> None:
    coupon_data = [
        ("FIRSTBOOK", "percentage", Decimal("15.00"), Decimal("2500.00"), Decimal("1500.00"), 180),
        ("SUMMER25", "percentage", Decimal("25.00"), Decimal("5000.00"), Decimal("3000.00"), 120),
        ("WEEKEND10", "percentage", Decimal("10.00"), Decimal("3000.00"), Decimal("1000.00"), 90),
        ("STAYNEST50", "fixed", Decimal("500.00"), Decimal("2000.00"), None, 365),
        ("BUSINESS20", "percentage", Decimal("20.00"), Decimal("8000.00"), Decimal("2500.00"), 150),
        ("FAMILY15", "percentage", Decimal("15.00"), Decimal("6000.00"), Decimal("2000.00"), 210),
    ]
    for coupon in coupon_data:
        get_or_create_coupon(db, created, *coupon)


def print_summary(created: dict[str, int]) -> None:
    print("Created:")
    print(f"- {created['users']} Users")
    print(f"- {created['hotels']} Hotels")
    print(f"- {created['rooms']} Rooms")
    print(f"- {created['amenities']} Amenities")
    print(f"- {created['bookings']} Bookings")
    print(f"- {created['reviews']} Reviews")
    print(f"- {created['coupons']} Coupons")
    print(f"- {created['documents']} Documents")
    print(f"- {created['document_chunks']} Document Chunks")


def main() -> None:
    created = {
        "users": 0,
        "hotels": 0,
        "rooms": 0,
        "amenities": 0,
        "bookings": 0,
        "reviews": 0,
        "coupons": 0,
        "documents": 0,
        "document_chunks": 0,
    }

    with SessionLocal() as db:
        admins, owners, customers = seed_users(db, created)
        hotels, _rooms = seed_hotels_amenities_rooms_documents(db, created, admins, owners)
        seed_bookings_reviews(db, created, customers, hotels)
        seed_coupons(db, created)

    print_summary(created)


if __name__ == "__main__":
    main()
