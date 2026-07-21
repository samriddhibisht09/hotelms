# StayNest assistant actions

## Request flow

The widget sends the JWT, recent conversation history, and structured context containing a per-tab session ID plus selected hotel/room IDs to `POST /ai/assistant`. Intent detection extracts safe candidate entities. The orchestrator routes supported actions to `ACTION_HANDLERS`; only deterministic Python handlers query or modify PostgreSQL. Missing fields are stored per authenticated user (or anonymous browser session) for 15 minutes. Mutations create a user-bound, single-use confirmation token that expires after 10 minutes.

## Booking flow

`BOOK_ROOM` accepts “book it,” “reserve this room,” hotel names, ISO dates, dates such as “25 July 2027,” guest counts, room IDs, and ordinal room selection. It requires authentication, hotel, check-in, check-out, guests, and a selected room. Availability is computed from overlapping confirmed bookings for the requested dates. Capacity, hotel/room relationship, dates, availability, nights, and price are revalidated immediately before insertion. A booking is inserted only through `create_booking_record` after explicit confirmation, and the returned response contains the real booking ID.

The REST booking endpoint uses the same booking service, so browser and assistant validation cannot drift. Cancelling a booking still requires a single-use confirmation and scopes the booking to the current customer. Reviews require an owned completed booking, a 1–5 rating, no existing review, and confirmation. Coupon checks use live coupon status and dates; the current schema has no coupon-usage or booking-discount columns, so coupon validation is supported but applying a discount to a conversational booking is not persisted yet.

## Compatible request example

```json
{
  "question": "Book it for me from 25 July 2027 to 28 July 2027 for two guests",
  "hotel_id": 26,
  "history": [],
  "context": {
    "session_id": "browser-generated-id",
    "hotel_id": 26,
    "hotel_name": "Calangute Beach Resort",
    "room_id": null,
    "room_name": null
  }
}
```

New response fields are additive, preserving the old `type`, `message`, `data`, `suggestions`, and `confirmation_token` fields. Action responses also include `intent`, `status`, `missing_fields`, `options`, `booking_summary`, and `action_token`.

## Manual checks

Customer: log in, select a hotel, say “book it for me,” provide dates and guests, select a numbered room, inspect the total, and press Confirm. Verify the returned ID under My Bookings. Try “okay” and verify it does not confirm. Try Cancel and verify no booking is created. Test “cancel booking ID” only with a booking owned by the logged-in customer.

Owner: log in as an owner and verify booking attempts are refused. Confirm that existing owned-hotel booking, occupancy, revenue, room, check-in, review, document, and RAG queries still work only for owned hotels.

Admin: log in as an admin and verify customer booking mutations are refused while existing platform reports, hotel selection, documents, trends, users, revenue, and RAG queries remain available.

## Production limitations

Conversation and confirmation state is in process memory. It is isolated by user/session and protected by locks, but it is lost on restart and is not shared across multiple workers. Replace the state services with Redis or database persistence before multi-worker production deployment. Concurrent booking requests are rechecked but are not protected by a PostgreSQL advisory lock or serializable transaction, so very high concurrency can still race. Coupon redemption/usage limits and discounted booking totals require explicit schema and business-rule support. Profile updates are not exposed because the project has no existing safe profile-update endpoint.
