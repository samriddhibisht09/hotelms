# StayNest chatbot audit

## Flow and current capability

The main site widget sends authenticated requests and recent history to `POST /ai/assistant`. The route resolves the optional JWT user, applies deterministic and Groq-assisted intent/entity detection, and dispatches to SQLAlchemy handlers for live data or hotel/global RAG for policies. The response returns typed data to the frontend; browser speech recognition can capture a question and speech synthesis can read concise answers. A second legacy/public `POST /ai/chat` endpoint remains RAG-only and returns no private account data.

Structured answers include hotel search and minimum room price, hotel/room/amenity lists, ratings from reviews, customer booking lists/count/status, owner operations and revenue scoped through owned hotels, admin summaries, and coupon records. RAG answers include global StayNest guidance and uploaded hotel policies, cancellation rules, check-in/out rules, pet rules, amenities explanations, and other indexed documents. Conversational greetings and acknowledgements use fixed responses. Unknown questions receive clarification/fallback rather than an unrestricted general-knowledge answer.

## Findings before changes

- Global chunks existed but RAG returned early without a hotel id, making StayNest-wide knowledge unreachable.
- Vector retrieval always filled `top_k`; no relevance threshold prevented unrelated context from reaching Groq.
- Character chunking split words and headings, metadata was limited to source/hotel/document, and duplicate identity stored full content in a unique index.
- Every recent user message was concatenated into retrieval and assistant handler text, allowing unrelated history to dilute the latest query.
- The public RAG route did not expose bookings, but it also bypassed structured routing. The main widget correctly used the structured assistant.
- Customer booking queries filter by `user_id`; owner booking/metrics queries join to hotels filtered by `owner_id`; admin access is role-gated. Hotel document upload/list/download/delete verifies owner/admin scope. Cancellation confirmation tokens are bound to the current user.
- Risk remained if a caller supplied a hotel id to a customer-facing public policy question: this exposes hotel policy, which is public information, not guest data. Uploaded policy documents must therefore not contain guest personal data.
- Seeded hotel documents contained useful check-in, cancellation, refund, amenity and pet detail, but several global topics were absent. Some seeded rules are demo data, not confirmed production rules.
- Normalized 384-dimensional MiniLM embeddings match `Vector(384)` and cosine distance is converted correctly with `1 - distance`. Hybrid ranking was simplistic and keyword filtering could discard useful semantic results.
- Voice integration exists in `frontend/js/main.js`; recognition and synthesis are capability-checked. The separate homepage chat file has no voice or history.

## Implemented design

Live price, availability, ratings, booking counts/status, owner metrics, and coupons remain database sourced. Global and hotel policies are document sourced. Retrieval now searches global chunks alone when no hotel is selected, and global plus the selected hotel's chunks when one is selected. A relevance floor prevents filling results with weak matches. Metadata and SHA-256 chunk identity support safer re-indexing. The prompt labels scope, forbids guessing and private/internal disclosure, and favours short speech-ready answers.

## Remaining limitations

Intent resolution still combines rules with a remote classifier, so only deterministic routes can be fully unit tested without Groq. Follow-ups such as ordinal hotel selection need explicit frontend selection state rather than prose history. Availability is represented by stored `available_rooms` and does not calculate arbitrary date-range inventory in assistant search. Uploaded document quality and contradictions are owner-controlled; there is no reranker or conflict-version workflow. The legacy homepage RAG endpoint is intentionally preserved for compatibility.
