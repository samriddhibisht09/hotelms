const navToggle = document.querySelector(".nav-toggle");
const navLinks = document.querySelector(".nav-links");
const navActions = document.querySelector(".nav-actions");
const searchForm = document.querySelector("#hotelSearchForm");
const searchMessage = document.querySelector("#searchMessage");
const checkInInput = document.querySelector("#checkInInput");
const checkOutInput = document.querySelector("#checkOutInput");
const CHAT_SUGGESTIONS = [
  "What is the cancellation policy?",
  "Are pets allowed?",
  "What amenities are available?",
  "What is the check-in time?"
];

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
  if (!response || !Array.isArray(response.data) || !response.data.length) {
    return;
  }

  const dataElement = document.createElement("div");
  dataElement.className = "ai-result-list";

  response.data.slice(0, 6).forEach(function (item) {
    const row = document.createElement("div");
    row.className = "ai-result-item";

    const title = document.createElement("strong");
    const meta = document.createElement("span");

    if (response.type === "hotel_search") {
      title.textContent = item.name || "Hotel";
      meta.textContent = `${item.city || ""}${item.star_rating ? ` | ${item.star_rating} star` : ""}${item.min_price ? ` | from Rs. ${Math.round(item.min_price)}` : ""}`;
    } else if (response.type === "booking_list") {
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

function updateChatSuggestions(container, suggestions, input) {
  if (!Array.isArray(suggestions) || !suggestions.length) {
    return;
  }

  container.innerHTML = "";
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
  const payload = hotelId ? { question, hotel_id: hotelId, history } : { question, history };
  const headers = {
    "Content-Type": "application/json"
  };
  const token = typeof getToken === "function" ? getToken() : null;

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${baseUrl}/ai/assistant`, {
    method: "POST",
    headers: headers,
    body: JSON.stringify(payload)
  });

  if (!response.ok) {
    throw new Error("AI chat request failed");
  }

  return response.json();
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
        </div>
        <button class="ai-widget-close" type="button" aria-label="Close StayNest AI">Close</button>
      </div>
      <div class="ai-chat-messages" id="aiChatMessages" role="log" aria-live="polite" aria-label="StayNest AI conversation">
        <div class="ai-message ai-message-bot">
          <p>Hi, I am StayNest AI. Ask me about hotels, rooms, policies, amenities, or booking help.</p>
        </div>
      </div>
      <div class="ai-suggestions" aria-label="Suggested questions">
        ${CHAT_SUGGESTIONS.map(function (question) {
          return `<button type="button" data-ai-suggestion="${question}">${question.replace("What is the ", "").replace("?", "")}</button>`;
        }).join("")}
      </div>
      <form class="ai-chat-form" id="aiChatForm">
        <label class="sr-only" for="aiChatInput">Ask StayNest AI</label>
        <input type="text" id="aiChatInput" placeholder="Ask StayNest AI..." autocomplete="off" required>
        <button class="btn btn-accent" id="aiChatSend" type="submit">Send</button>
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
  const messages = widget.querySelector("#aiChatMessages");
  const suggestions = widget.querySelector(".ai-suggestions");
  const suggestionButtons = widget.querySelectorAll("[data-ai-suggestion]");
  const conversationHistory = [];

  function openChat() {
    panel.hidden = false;
    widget.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
    input.focus();
  }

  function closeChat() {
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

  suggestionButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      input.value = button.dataset.aiSuggestion || "";
      input.focus();
    });
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();

    const question = input.value.trim();

    if (!question) {
      return;
    }

    createChatMessage(messages, question, "user");
    input.value = "";
    sendButton.disabled = true;

    const typingMessage = createChatMessage(messages, "StayNest AI is typing...", "typing");

    try {
      const data = await sendGlobalChatMessage(question, conversationHistory.slice(-6));
      typingMessage.remove();
      const answer = data.message || data.answer || "Sorry, something went wrong.";
      createChatMessage(messages, answer, "bot");
      createAssistantDataView(messages, data);
      updateChatSuggestions(suggestions, data.suggestions, input);
      conversationHistory.push({ role: "user", content: question });
      conversationHistory.push({ role: "assistant", content: answer });
      if (conversationHistory.length > 8) {
        conversationHistory.splice(0, conversationHistory.length - 8);
      }
    } catch (error) {
      typingMessage.remove();
      createChatMessage(messages, "Sorry, something went wrong.", "bot");
    } finally {
      sendButton.disabled = false;
      input.focus();
    }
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
