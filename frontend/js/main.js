const navToggle = document.querySelector(".nav-toggle");
const navLinks = document.querySelector(".nav-links");
const navActions = document.querySelector(".nav-actions");
const searchForm = document.querySelector("#hotelSearchForm");
const searchMessage = document.querySelector("#searchMessage");
const checkInInput = document.querySelector("#checkInInput");
const checkOutInput = document.querySelector("#checkOutInput");
let selectedChatHotelId = null;
let selectedChatHotelName = "";
let selectedChatRoomId = null;
let selectedChatRoomName = "";
const chatSessionId = window.crypto && window.crypto.randomUUID
  ? window.crypto.randomUUID()
  : `chat-${Date.now()}-${Math.random().toString(16).slice(2)}`;
const CHAT_SUGGESTIONS_BY_ROLE = {
  customer: [
    "Find hotels in Goa",
    "My bookings",
    "What is the cancellation policy?",
    "Recommend a stay"
  ],
  hotel_owner: [
    "Today's check-ins",
    "Occupancy",
    "Revenue summary",
    "Hotel documents"
  ],
  admin: [
    "Platform summary",
    "Search users",
    "Booking trends",
    "Failed indexing"
  ]
};

function currentChatSuggestions() {
  const user = typeof getSavedUser === "function" ? getSavedUser() : null;
  const role = user && user.role ? user.role : "customer";
  return CHAT_SUGGESTIONS_BY_ROLE[role] || CHAT_SUGGESTIONS_BY_ROLE.customer;
}

function getTodayDate() {
  return new Date().toISOString().split("T")[0];
}

function setMinimumDates() {
  const today = getTodayDate();

  if (checkInInput) {
    checkInInput.min = today;
  }

  if (checkOutInput) {
    checkOutInput.min = today;
  }
}

function formatChatText(message) {
  return message
    .replace(/\*\*/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function createChatMessage(messagesElement, message, type) {
  const messageElement = document.createElement("div");
  const textElement = document.createElement("p");

  messageElement.className = `ai-message ai-message-${type}`;
  textElement.textContent = formatChatText(message);
  messageElement.appendChild(textElement);
  messagesElement.appendChild(messageElement);
  messagesElement.scrollTop = messagesElement.scrollHeight;

  return messageElement;
}

function createAssistantDataView(messagesElement, response) {
  if (response && response.booking_summary) {
    const summary = response.booking_summary;
    const card = document.createElement("div");
    const title = document.createElement("strong");
    const details = document.createElement("span");
    card.className = "ai-result-item ai-booking-summary";
    title.textContent = `${summary.hotel_name || "Hotel"} | ${summary.room_type || "Room"}`;
    details.textContent = `${summary.check_in || summary.check_in_date || ""} to ${summary.check_out || summary.check_out_date || ""} | ${summary.guest_count || summary.number_of_guests || 0} guest(s) | ${summary.nights || ""} night(s) | Rs. ${Math.round(summary.total_price || 0)}`;
    card.appendChild(title);
    card.appendChild(details);
    messagesElement.appendChild(card);
  }

  if (response && response.type === "room_list" && Array.isArray(response.options) && response.options.length) {
    const optionList = document.createElement("div");
    optionList.className = "ai-result-list";
    response.options.forEach(function (item, index) {
      const row = document.createElement("button");
      const title = document.createElement("strong");
      const meta = document.createElement("span");
      row.type = "button";
      row.className = "ai-result-item";
      title.textContent = `${index + 1}. ${item.room_type || item.name || "Option"}`;
      const availabilityText = item.total_price != null
        ? ` | total Rs. ${Math.round(item.total_price)}`
        : " | availability checked after dates";
      meta.textContent = `${item.bed_type || ""} | capacity ${item.capacity || "-"} | Rs. ${Math.round(item.price_per_night || 0)} per night${availabilityText}`;
      row.addEventListener("click", function () {
        selectedChatRoomId = Number(item.id);
        selectedChatRoomName = item.room_type || "Selected room";
        row.setAttribute("aria-pressed", "true");
      });
      row.appendChild(title);
      row.appendChild(meta);
      optionList.appendChild(row);
    });
    messagesElement.appendChild(optionList);
    messagesElement.scrollTop = messagesElement.scrollHeight;
    return;
  }

  if (!response || response.data === null || response.data === undefined) {
    return;
  }

  if ((response.type === "metric_summary" || response.type === "booking_count") && !Array.isArray(response.data)) {
    const metricGrid = document.createElement("div");
    metricGrid.className = "ai-metric-grid";

    const metricData = response.type === "booking_count" && response.data.by_status
      ? { total: response.data.total, ...response.data.by_status }
      : response.data;

    Object.keys(metricData).forEach(function (key) {
      const card = document.createElement("div");
      const label = document.createElement("span");
      const value = document.createElement("strong");

      card.className = "ai-metric-card";
      label.textContent = key.replace(/_/g, " ");
      value.textContent = String(metricData[key]);
      card.appendChild(label);
      card.appendChild(value);
      metricGrid.appendChild(card);
    });

    messagesElement.appendChild(metricGrid);
    messagesElement.scrollTop = messagesElement.scrollHeight;
    return;
  }

  if (!Array.isArray(response.data) || !response.data.length) {
    return;
  }

  const dataElement = document.createElement("div");
  dataElement.className = "ai-result-list";

  response.data.slice(0, 6).forEach(function (item) {
    const row = document.createElement("div");
    row.className = "ai-result-item";

    const title = document.createElement("strong");
    const meta = document.createElement("span");

    if (response.type === "hotels") {
      title.textContent = item.name || "Hotel";
      meta.textContent = `${item.city || ""}${item.star_rating ? ` | ${item.star_rating} star` : ""}${item.min_price ? ` | from Rs. ${Math.round(item.min_price)}` : ""}${item.revenue ? ` | revenue Rs. ${Math.round(item.revenue)}` : ""}`;
      if (item.id) {
        row.tabIndex = 0;
        row.setAttribute("role", "button");
        row.addEventListener("click", function () {
          selectedChatHotelId = item.id;
          selectedChatHotelName = item.name || "";
          updateSelectedHotelContext();
        });
      }
    } else if (response.type === "bookings") {
      title.textContent = `Booking #${item.id} | ${item.hotel_name || "Hotel"}`;
      meta.textContent = `${item.check_in_date || ""} to ${item.check_out_date || ""} | ${item.status || ""} | Rs. ${Math.round(item.total_price || 0)}`;
    } else if (response.type === "room_list") {
      title.textContent = item.room_type || "Room";
      meta.textContent = `${item.bed_type || ""} | ${item.capacity || 1} guest(s) | Rs. ${Math.round(item.price_per_night || 0)} per night | ${item.available_rooms || 0} available`;
    } else if (response.type === "user_list") {
      title.textContent = item.full_name || "User";
      meta.textContent = `${item.email || ""} | ${item.role || ""}`;
    } else if (response.type === "review_list") {
      title.textContent = `${item.rating || "-"} star review`;
      meta.textContent = item.comment || "No comment added.";
    } else if (response.type === "document_list") {
      title.textContent = item.title || item.filename || "Document";
      meta.textContent = `${item.hotel_name || ""} | ${item.document_type || ""} | ${item.has_extracted_text ? "indexed text available" : "no extracted text"}`;
    } else if (response.type === "coupon_list") {
      title.textContent = item.code || "Coupon";
      meta.textContent = `${item.discount_type || ""} | ${item.discount_value || 0} | valid to ${item.valid_to || ""}`;
    } else if (response.type === "chart_data") {
      title.textContent = item.date || "Trend";
      meta.textContent = `bookings ${item.bookings || 0} | cancelled ${item.cancelled || 0}`;
    } else {
      title.textContent = item.name || item.title || `Item #${item.id || ""}`;
      meta.textContent = item.description || "";
    }

    row.appendChild(title);
    row.appendChild(meta);
    dataElement.appendChild(row);
  });

  messagesElement.appendChild(dataElement);
  messagesElement.scrollTop = messagesElement.scrollHeight;
}

function updateSelectedHotelFromResponse(response) {
  if (!response || !response.data || Array.isArray(response.data)) {
    return;
  }

  const selectedId = response.data.selected_hotel_id || response.data.hotel_id;
  const selectedHotel = response.data.hotel || {};

  if (selectedId) {
    selectedChatHotelId = Number(selectedId);
    selectedChatHotelName = selectedHotel.name || selectedChatHotelName || "";
    updateSelectedHotelContext();
  }
}

function updateSelectedHotelContext() {
  const context = document.querySelector("#selectedHotelContext");

  if (!context) {
    return;
  }

  if (!selectedChatHotelId) {
    context.hidden = false;
    context.textContent = "No hotel selected";
    return;
  }

  context.hidden = false;
  context.textContent = selectedChatHotelName ? `Selected: ${selectedChatHotelName}` : "Hotel selected";
}

function createConfirmationPanel(messagesElement, response, onConfirm, onCancel) {
  if (response.type !== "confirmation_required" || !response.confirmation_token) {
    return;
  }

  const panel = document.createElement("div");
  const confirmButton = document.createElement("button");
  const cancelButton = document.createElement("button");

  panel.className = "ai-confirmation-panel";
  confirmButton.type = "button";
  confirmButton.className = "btn btn-accent";
  confirmButton.textContent = "Confirm";
  cancelButton.type = "button";
  cancelButton.className = "btn btn-ghost";
  cancelButton.textContent = "Cancel";

  confirmButton.addEventListener("click", function () {
    confirmButton.disabled = true;
    cancelButton.disabled = true;
    onConfirm(response.confirmation_token);
  });

  cancelButton.addEventListener("click", function () {
    panel.remove();
    if (typeof onCancel === "function") {
      onCancel();
    }
  });

  panel.appendChild(confirmButton);
  panel.appendChild(cancelButton);
  messagesElement.appendChild(panel);
  messagesElement.scrollTop = messagesElement.scrollHeight;
}

function updateChatSuggestions(container, suggestions, input) {
  container.innerHTML = "";
  if (!Array.isArray(suggestions) || !suggestions.length) {
    return;
  }
  suggestions.slice(0, 4).forEach(function (question) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = question;
    button.addEventListener("click", function () {
      input.value = question;
      input.focus();
    });
    container.appendChild(button);
  });
}

function currentChatHotelId() {
  if (selectedChatHotelId) {
    return selectedChatHotelId;
  }

  const pageName = window.location.pathname.split("/").pop() || "index.html";

  if (pageName !== "hotel-details.html") {
    return null;
  }

  const params = new URLSearchParams(window.location.search);
  const hotelId = Number(params.get("id"));

  return Number.isInteger(hotelId) && hotelId > 0 ? hotelId : null;
}

async function sendGlobalChatMessage(question, history = []) {
  const baseUrl = typeof API_BASE_URL === "string" ? API_BASE_URL : "";
  const hotelId = currentChatHotelId();
  const context = {
    session_id: chatSessionId,
    hotel_id: hotelId || null,
    hotel_name: selectedChatHotelName || null,
    room_id: selectedChatRoomId || null,
    room_name: selectedChatRoomName || null
  };
  const payload = hotelId ? { question, hotel_id: hotelId, history, context } : { question, history, context };
  const headers = {
    "Content-Type": "application/json"
  };
  const token = typeof getToken === "function" ? getToken() : null;

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  return requestAssistantJson(`${baseUrl}/ai/assistant`, {
    method: "POST",
    headers: headers,
    body: JSON.stringify(payload)
  });
}

async function requestAssistantJson(url, options) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(function () { controller.abort(); }, 20000);
  let response;
  let responseText = "";
  try {
    response = await fetch(url, { ...options, signal: controller.signal });
    responseText = await response.text();
    let data;
    try {
      data = responseText ? JSON.parse(responseText) : {};
    } catch (error) {
      throw new Error("The server returned an invalid response.");
    }
    if (!response.ok) {
      const detail = typeof data.detail === "string" ? data.detail : data.message;
      const error = new Error(detail || `Assistant request failed (${response.status}).`);
      error.status = response.status;
      error.responseData = data;
      throw error;
    }
    return data;
  } catch (error) {
    console.error("Assistant request failed", { status: response ? response.status : null, responseText, error });
    if (error.name === "AbortError") {
      throw new Error("The assistant request timed out. Please try again.");
    }
    throw error;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

async function confirmAssistantAction(confirmationToken) {
  const baseUrl = typeof API_BASE_URL === "string" ? API_BASE_URL : "";
  const headers = {
    "Content-Type": "application/json"
  };
  const token = typeof getToken === "function" ? getToken() : null;

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  return requestAssistantJson(`${baseUrl}/ai/assistant/confirm`, {
    method: "POST",
    headers: headers,
    body: JSON.stringify({ confirmation_token: confirmationToken })
  });

}

function createStayNestChatWidget() {
  if (document.querySelector("#staynestChatWidget")) {
    return;
  }

  const widget = document.createElement("section");
  widget.className = "ai-widget";
  widget.id = "staynestChatWidget";
  widget.setAttribute("aria-label", "StayNest AI assistant");

  widget.innerHTML = `
    <button class="ai-widget-toggle" type="button" aria-expanded="false" aria-controls="staynestChatPanel">
      <span>StayNest AI</span>
    </button>
    <div class="ai-widget-panel" id="staynestChatPanel" hidden>
      <div class="ai-widget-header">
        <div>
          <p class="eyebrow">StayNest AI</p>
          <h2>Ask about your stay</h2>
          <p class="ai-selected-context" id="selectedHotelContext" hidden></p>
        </div>
        <button class="ai-widget-close" type="button" aria-label="Close StayNest AI">Close</button>
      </div>
      <div class="ai-chat-messages" id="aiChatMessages" role="log" aria-live="polite" aria-label="StayNest AI conversation">
        <div class="ai-message ai-message-bot">
          <p>Hi, I am StayNest AI. Ask me about hotels, rooms, policies, amenities, or booking help.</p>
        </div>
      </div>
      <div class="ai-suggestions" aria-label="Suggested questions">
        ${currentChatSuggestions().map(function (question) {
          return `<button type="button" data-ai-suggestion="${question}">${question.replace("What is the ", "").replace("?", "")}</button>`;
        }).join("")}
      </div>
      <form class="ai-chat-form" id="aiChatForm">
        <label class="sr-only" for="aiChatInput">Ask StayNest AI</label>
        <input type="text" id="aiChatInput" placeholder="Ask StayNest AI..." autocomplete="off" required>
        <button class="ai-voice-button" id="aiVoiceStart" type="button" aria-label="Ask with your voice" title="Ask with your voice">
          <span class="ai-microphone-icon" aria-hidden="true"></span>
          <span class="ai-voice-button-text sr-only">Microphone</span>
        </button>
        <button class="btn btn-accent" id="aiChatSend" type="submit">Send</button>
        <div class="ai-voice-feedback" aria-live="polite">
          <span id="aiVoiceStatus"></span>
          <button class="ai-stop-speaking" id="aiVoiceStop" type="button" hidden>Stop speaking</button>
        </div>
      </form>
    </div>
  `;

  document.body.appendChild(widget);

  const toggle = widget.querySelector(".ai-widget-toggle");
  const closeButton = widget.querySelector(".ai-widget-close");
  const panel = widget.querySelector("#staynestChatPanel");
  const form = widget.querySelector("#aiChatForm");
  const input = widget.querySelector("#aiChatInput");
  const sendButton = widget.querySelector("#aiChatSend");
  const voiceButton = widget.querySelector("#aiVoiceStart");
  const voiceButtonText = widget.querySelector(".ai-voice-button-text");
  const voiceStatus = widget.querySelector("#aiVoiceStatus");
  const stopSpeakingButton = widget.querySelector("#aiVoiceStop");
  const messages = widget.querySelector("#aiChatMessages");
  const suggestions = widget.querySelector(".ai-suggestions");
  const suggestionButtons = widget.querySelectorAll("[data-ai-suggestion]");
  const conversationHistory = [];
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const recognition = SpeechRecognition ? new SpeechRecognition() : null;
  let recognitionState = "idle";
  let isSendingMessage = false;
  updateSelectedHotelContext();

  function setVoiceState(state, message = "") {
    recognitionState = state;
    voiceStatus.textContent = message;
    voiceButton.classList.toggle("is-listening", state === "listening");
    voiceButton.classList.toggle("is-processing", state === "processing");
    voiceButtonText.textContent = state === "listening" ? "Listening" : "Microphone";
    voiceButton.setAttribute("aria-label", state === "listening" ? "Listening for your question" : "Ask with your voice");
    voiceButton.disabled = !recognition || state === "listening" || state === "processing" || isSendingMessage;
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    stopSpeakingButton.hidden = true;
  }

  // Text-to-speech: only microphone-originated answers are read aloud.
  function speakAnswer(answer) {
    if (!("speechSynthesis" in window) || typeof window.SpeechSynthesisUtterance !== "function") {
      voiceStatus.textContent = "Spoken answers are not supported in this browser.";
      return;
    }

    if (recognition && recognitionState === "listening") {
      recognition.abort();
    }

    stopSpeaking();
    const utterance = new SpeechSynthesisUtterance(answer);
    utterance.lang = "en-IN";
    utterance.onstart = function () {
      stopSpeakingButton.hidden = false;
    };
    utterance.onend = function () {
      stopSpeakingButton.hidden = true;
    };
    utterance.onerror = function () {
      stopSpeakingButton.hidden = true;
      voiceStatus.textContent = "The answer could not be read aloud.";
    };
    window.speechSynthesis.speak(utterance);
  }

  function buildSpokenAnswer(answer, response) {
    if (!response || response.type !== "hotels" || !Array.isArray(response.data) || !response.data.length) {
      return answer;
    }

    const hotelDetails = response.data.slice(0, 6).map(function (hotel, index) {
      const details = [
        hotel.city ? `in ${hotel.city}` : "",
        hotel.star_rating ? `rated ${hotel.star_rating} star` : "",
        hotel.min_price ? `starting from ${Math.round(hotel.min_price)} rupees per night` : ""
      ].filter(Boolean).join(", ");

      return `${index + 1}, ${hotel.name || "Hotel"}${details ? `, ${details}` : ""}.`;
    }).join(" ");

    return `${answer} Here are the hotel details. ${hotelDetails}`;
  }

  // Existing text chatbot pipeline: every question still uses /ai/assistant once.
  async function sendAssistantMessage(question, askedByVoice = false) {
    const trimmedQuestion = question.trim();

    if (!trimmedQuestion || isSendingMessage) {
      return;
    }

    isSendingMessage = true;
    stopSpeaking();
    createChatMessage(messages, trimmedQuestion, "user");
    input.value = "";
    sendButton.disabled = true;
    setVoiceState(askedByVoice ? "processing" : "idle", askedByVoice ? "Processing..." : "");

    const typingMessage = createChatMessage(messages, "StayNest AI is typing...", "typing");

    try {
      const data = await sendGlobalChatMessage(trimmedQuestion, conversationHistory.slice(-6));
      typingMessage.remove();
      const answer = data.message || data.answer || "Sorry, something went wrong.";
      updateSelectedHotelFromResponse(data);
      createChatMessage(messages, answer, "bot");
      createAssistantDataView(messages, data);
      createConfirmationPanel(messages, data, async function (confirmationToken) {
        try {
          const confirmation = await confirmAssistantAction(confirmationToken);
          createChatMessage(messages, confirmation.message || "Action completed.", "bot");
          createAssistantDataView(messages, confirmation);
        } catch (error) {
          createChatMessage(messages, error.message || "I could not complete that action. Please try again.", "bot");
        }
      }, function () {
        sendAssistantMessage("Cancel");
      });
      updateChatSuggestions(suggestions, data.suggestions, input);
      conversationHistory.push({ role: "user", content: trimmedQuestion });
      conversationHistory.push({ role: "assistant", content: answer });
      if (conversationHistory.length > 8) {
        conversationHistory.splice(0, conversationHistory.length - 8);
      }
      if (askedByVoice) {
        speakAnswer(buildSpokenAnswer(answer, data));
      }
    } catch (error) {
      typingMessage.remove();
      createChatMessage(messages, error.message || "I could not reach the assistant. Please try again.", "bot");
      if (askedByVoice) {
        voiceStatus.textContent = "Your question could not be processed. Please try again.";
      }
    } finally {
      isSendingMessage = false;
      sendButton.disabled = false;
      setVoiceState("idle", voiceStatus.textContent === "Processing..." ? "" : voiceStatus.textContent);
      input.focus();
    }
  }

  // Speech-to-text: Web Speech API fills the existing input, then uses the same sender.
  function startVoiceRecognition() {
    if (!recognition || recognitionState !== "idle" || isSendingMessage) {
      return;
    }

    stopSpeaking();
    input.value = "";
    setVoiceState("listening", "Listening...");

    try {
      recognition.start();
    } catch (error) {
      setVoiceState("idle", "Voice recognition is already active. Please try again.");
    }
  }

  if (recognition) {
    recognition.lang = "en-IN";
    recognition.interimResults = false; 
    recognition.continuous = false; // handles one spoken request at a time, then stops automatically
    recognition.maxAlternatives = 1;

    recognition.onresult = function (event) {
      const transcript = event.results[0][0].transcript.trim();
      if (!transcript) {
        setVoiceState("idle", "No speech was detected. Please try again.");
        return;
      }

      input.value = transcript;
      setVoiceState("processing", "Processing...");
      sendAssistantMessage(transcript, true);
    };

    recognition.onerror = function (event) {
      const errorMessages = {
        "not-allowed": "Microphone permission was denied. Allow microphone access and try again.",
        "service-not-allowed": "Voice recognition is blocked by the browser.",
        "no-speech": "No speech was detected. Please try again.",
        "audio-capture": "No working microphone was found.",
        network: "Voice recognition is temporarily unavailable. Check your connection."
      };
      setVoiceState("idle", errorMessages[event.error] || "Voice recognition failed. Please try again.");
    };

    recognition.onend = function () {
      if (recognitionState === "listening") {
        setVoiceState("idle", "No speech was detected. Please try again.");
      }
    };
  } else {
    voiceButton.title = "Voice input is not supported in this browser";
    setVoiceState("idle", "Voice input is unavailable in this browser.");
  }

  function openChat() {
    panel.hidden = false;
    widget.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
    input.focus();
  }

  function closeChat() {
    if (recognition && recognitionState === "listening") {
      recognition.abort();
    }
    stopSpeaking();
    panel.hidden = true;
    widget.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
    toggle.focus();
  }

  toggle.addEventListener("click", function () {
    if (panel.hidden) {
      openChat();
    } else {
      closeChat();
    }
  });

  closeButton.addEventListener("click", closeChat);
  voiceButton.addEventListener("click", startVoiceRecognition);
  stopSpeakingButton.addEventListener("click", stopSpeaking);

  suggestionButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      input.value = button.dataset.aiSuggestion || "";
      input.focus();
    });
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    sendAssistantMessage(input.value, false);
  });
}

if (navToggle) {
  navToggle.addEventListener("click", function () {
    const isOpen = navToggle.getAttribute("aria-expanded") === "true";

    navToggle.setAttribute("aria-expanded", String(!isOpen));
    navLinks.classList.toggle("is-open");
    navActions.classList.toggle("is-open");
  });
}

if (checkInInput && checkOutInput) {
  checkInInput.addEventListener("change", function () {
    checkOutInput.min = checkInInput.value || getTodayDate();
  });
}

if (searchForm) {
  searchForm.addEventListener("submit", function (event) {
    event.preventDefault();

    const city = document.querySelector("#cityInput").value.trim();
    const checkIn = checkInInput.value;
    const checkOut = checkOutInput.value;
    const guests = document.querySelector("#guestsInput").value;

    if (checkOut <= checkIn) {
      searchMessage.textContent = "Check-out date must be after check-in date.";
      return;
    }

    const searchData = {
      city: city,
      checkIn: checkIn,
      checkOut: checkOut,
      guests: guests
    };

    localStorage.setItem("staynestSearch", JSON.stringify(searchData));
    searchMessage.textContent = "Opening hotels that match your trip...";

    setTimeout(function () {
      const params = new URLSearchParams();
      params.set("city", city);
      params.set("check_in", checkIn);
      params.set("check_out", checkOut);
      params.set("guests", guests);
      window.location.href = `hotels.html?${params.toString()}`;
    }, 500);
  });
}

setMinimumDates();
createStayNestChatWidget();
