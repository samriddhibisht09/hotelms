import json
from pathlib import Path
import unittest
from datetime import UTC, datetime, timedelta

from backend.app.rag.chunker import chunk_text
from backend.app.rag.cleaner import clean_text
from backend.app.services.intent_detector import detect_intent
from backend.app.services import assistant_confirmation, assistant_state
from backend.app.services.ai_agent import handle_assistant_message


class ChatbotDeterministicTests(unittest.TestCase):
    def test_evaluation_set_has_at_least_40_complete_cases(self):
        path = Path(__file__).parents[1] / "evaluations" / "chatbot_cases.jsonl"
        cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertGreaterEqual(len(cases), 40)
        required = {"question", "user_role", "required_context", "expected_intent", "expected_source", "must_appear", "must_not_appear"}
        self.assertTrue(all(required <= case.keys() for case in cases))

    def test_greetings_and_acknowledgements_never_route_to_data(self):
        self.assertEqual(detect_intent("Hi")["intent"], "GREETING")
        self.assertEqual(detect_intent("ok")["intent"], "ACKNOWLEDGEMENT")
        self.assertEqual(detect_intent("thanks")["source"], "conversational")
        self.assertEqual(detect_intent("fine")["intent"], "ACKNOWLEDGEMENT")
        self.assertEqual(detect_intent("yes")["source"], "conversational")

    def test_core_structured_routing_and_entities(self):
        result = detect_intent("show me cheap hotels in Goa under 5000")
        self.assertEqual(result["intent"], "SEARCH_HOTELS")
        self.assertEqual(result["source"], "structured")
        self.assertEqual(result["entities"]["city"], "Goa")
        self.assertEqual(result["entities"]["max_price"], 5000)
        self.assertEqual(detect_intent("how many bookings does my hotel have?", role="hotel_owner")["intent"], "OWNER_BOOKING_COUNT")
        self.assertEqual(detect_intent("can I cancel booking 12?")["intent"], "CANCEL_BOOKING")
        self.assertEqual(detect_intent("which hotel has the best rating?")["intent"], "RECOMMEND_HOTELS")
        followup = detect_intent("can I cancel it?", history=[{"role": "user", "content": "booking 12"}])
        self.assertEqual(followup["intent"], "CANCEL_BOOKING")
        self.assertEqual(followup["entities"]["booking_id"], 12)

    def test_requested_booking_phrases_are_structured(self):
        booking = detect_intent("book a hotel for me under seven thousand")
        self.assertEqual(booking["intent"], "BOOK_ROOM")
        self.assertEqual(booking["entities"]["max_price"], 7000)
        search = detect_intent("find a five-star hotel in Goa below 8000")
        self.assertEqual(search["intent"], "SEARCH_HOTELS")
        self.assertEqual(search["entities"], {"city": "Goa", "max_price": 8000, "star_rating": 5})
        self.assertEqual(detect_intent("the second one")["entities"]["selection_index"], 2)
        self.assertEqual(detect_intent("1")["entities"]["selection_index"], 1)
        self.assertEqual(detect_intent("for two people")["entities"]["guest_count"], 2)

    def test_anonymous_booking_asks_for_city_without_database_access(self):
        key = assistant_state.state_key(None, "booking-city-test")
        response = handle_assistant_message(
            object(), "book a hotel for me under 7000", context={"session_id": "booking-city-test"}
        )
        self.assertEqual(response["type"], "form_required")
        self.assertEqual(response["missing_fields"], ["city"])
        self.assertEqual(assistant_state.get_action_state(key)["entities"]["max_price"], 7000)
        assistant_state.clear_action_state(key)

    def test_policy_routes_to_unstructured_source(self):
        self.assertEqual(detect_intent("what is the cancellation policy?")["source"], "unstructured")
        self.assertEqual(detect_intent("does the hotel allow pets?")["intent"], "ASK_PET_POLICY")

    def test_book_it_and_natural_dates_are_deterministic(self):
        result = detect_intent("Book it for me from 25 July 2027 to 28 July 2027 for two guests")
        self.assertEqual(result["intent"], "BOOK_ROOM")
        self.assertEqual(result["entities"]["check_in"], "2027-07-25")
        self.assertEqual(result["entities"]["check_out"], "2027-07-28")
        self.assertEqual(result["entities"]["guest_count"], 2)
        ordinal = detect_intent("Book from 26th July 2027 to 29th July 2027 for two guests")
        self.assertEqual(ordinal["entities"]["check_in"], "2027-07-26")
        self.assertEqual(ordinal["entities"]["check_out"], "2027-07-29")

    def test_action_state_is_isolated_and_clearable(self):
        assistant_state.save_action_state("user:1", "BOOK_ROOM", {"hotel_id": 2}, ["check_in"])
        assistant_state.save_action_state("user:2", "BOOK_ROOM", {"hotel_id": 3}, ["check_in"])
        self.assertEqual(assistant_state.get_action_state("user:1")["entities"]["hotel_id"], 2)
        assistant_state.clear_action_state("user:1")
        self.assertIsNone(assistant_state.get_action_state("user:1"))
        self.assertEqual(assistant_state.get_action_state("user:2")["entities"]["hotel_id"], 3)
        assistant_state.clear_action_state("user:2")

    def test_bare_guest_followup_is_collected(self):
        key = assistant_state.state_key(9001, "test")
        assistant_state.save_action_state(
            key,
            "BOOK_ROOM",
            {"hotel_id": 1, "check_in": "2027-07-25", "check_out": "2027-07-28"},
            ["guest_count"],
        )
        user = type("User", (), {"id": 9001, "role": "customer"})()
        class EmptyQuery:
            def filter(self, *args): return self
            def first(self): return None
        class EmptyDb:
            def query(self, model): return EmptyQuery()
        response = handle_assistant_message(EmptyDb(), "three", current_user=user, context={"session_id": "test"})
        self.assertNotIn("guest_count", response.get("missing_fields", []))
        assistant_state.clear_action_state(key)

    def test_confirmation_is_single_use_and_expires(self):
        token = assistant_confirmation.create_confirmation(7, "BOOK_ROOM", {"room_id": 1})
        self.assertIsNone(assistant_confirmation.consume_confirmation(token, 8))
        self.assertIsNotNone(assistant_confirmation.consume_confirmation(token, 7))
        self.assertIsNone(assistant_confirmation.consume_confirmation(token, 7))
        expired = assistant_confirmation.create_confirmation(7, "BOOK_ROOM", {})
        assistant_confirmation._PENDING_ACTIONS[expired]["expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
        self.assertIsNone(assistant_confirmation.consume_confirmation(expired, 7))

    def test_chunker_preserves_content_and_limits_size(self):
        text = "First policy sentence. " * 30 + "\n\nSecond section. " * 30
        chunks = chunk_text(text, chunk_size=240, overlap=30)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk.strip() and len(chunk) <= 240 for chunk in chunks))

    def test_cleaner_preserves_section_breaks(self):
        cleaned = clean_text("# Policy\n\n  First   paragraph.  \n\n## Refunds\n\nRefund details.")
        self.assertIn("# Policy\n\nFirst paragraph.", cleaned)
        self.assertIn("\n\n## Refunds\n\n", cleaned)

    def test_markdown_chunks_keep_their_own_heading(self):
        text = "# Global Policy\n\nOverview text.\n\n## Cancellation\n\nCancel up to 48 hours before arrival.\n\n## Pets\n\nPets are not allowed."
        chunks = chunk_text(text, chunk_size=180, overlap=20)
        cancellation = [chunk for chunk in chunks if chunk.startswith("## Cancellation")]
        pets = [chunk for chunk in chunks if chunk.startswith("## Pets")]
        self.assertTrue(cancellation)
        self.assertTrue(pets)
        self.assertNotIn("Pets are not allowed", cancellation[0])


if __name__ == "__main__":
    unittest.main()
