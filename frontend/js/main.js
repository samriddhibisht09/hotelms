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

async function sendGlobalChatMessage(question) {
  const baseUrl = typeof API_BASE_URL === "string" ? API_BASE_URL : "";
  const response = await fetch(`${baseUrl}/ai/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({ question })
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
  const suggestionButtons = widget.querySelectorAll("[data-ai-suggestion]");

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
      const data = await sendGlobalChatMessage(question);
      typingMessage.remove();
      createChatMessage(messages, data.answer || "Sorry, something went wrong.", "bot");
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

    // Later phases will read this data on hotels.html when the listing page is built.
    localStorage.setItem("staynestSearch", JSON.stringify(searchData));
    searchMessage.textContent = "Opening hotels that match your trip...";

    setTimeout(function () {
      window.location.href = "hotels.html";
    }, 500);
  });
}

setMinimumDates();
createStayNestChatWidget();
