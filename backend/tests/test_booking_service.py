import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException

from backend.app.schemas import BookingCreate
from backend.app.services.booking_service import available_room_count, validate_booking


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *args):
        return self

    def all(self):
        return self.rows


class _OverlapDb:
    def __init__(self, rows):
        self.rows = rows

    def query(self, model):
        return _Query(self.rows)


class BookingServiceTests(unittest.TestCase):
    def booking_data(self, **overrides):
        values = {
            "hotel_id": 1,
            "room_id": 2,
            "check_in_date": date.today() + timedelta(days=2),
            "check_out_date": date.today() + timedelta(days=4),
            "number_of_rooms": 1,
            "number_of_guests": 2,
        }
        values.update(overrides)
        return BookingCreate(**values)

    def test_non_customer_cannot_book(self):
        with self.assertRaises(HTTPException) as error:
            validate_booking(None, SimpleNamespace(role="hotel_owner"), self.booking_data())
        self.assertEqual(error.exception.status_code, 403)

    def test_past_check_in_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            validate_booking(None, SimpleNamespace(role="customer"), self.booking_data(check_in_date=date.today() - timedelta(days=1)))
        self.assertEqual(error.exception.status_code, 400)

    def test_invalid_date_order_is_rejected(self):
        check_in = date.today() + timedelta(days=3)
        with self.assertRaises(HTTPException) as error:
            validate_booking(None, SimpleNamespace(role="customer"), self.booking_data(check_in_date=check_in, check_out_date=check_in))
        self.assertEqual(error.exception.status_code, 400)

    def test_non_positive_counts_are_rejected(self):
        with self.assertRaises(HTTPException):
            validate_booking(None, SimpleNamespace(role="customer"), self.booking_data(number_of_guests=0))

    def test_overlap_availability_uses_confirmed_room_counts(self):
        room = SimpleNamespace(id=2, total_rooms=5, price_per_night=Decimal("1000"))
        bookings = [SimpleNamespace(number_of_rooms=2), SimpleNamespace(number_of_rooms=1)]
        self.assertEqual(
            available_room_count(_OverlapDb(bookings), room, date.today() + timedelta(days=2), date.today() + timedelta(days=4)),
            2,
        )


if __name__ == "__main__":
    unittest.main()
