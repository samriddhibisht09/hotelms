const aiChatForm = document.querySelector("#aiChatForm");
const aiChatInput = document.querySelector("#aiChatInput");
const aiChatMessages = document.querySelector("#aiChatMessages");
const aiChatSend = document.querySelector("#aiChatSend");
const aiSuggestionButtons = document.querySelectorAll("[data-ai-suggestion]");

function formatChatText(message) {
  return message
    .replace(/\*\*/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function appendChatMessage(message, type) {
  const messageElement = document.createElement("div");
  const textElement = document.createElement("p");

  messageElement.className = `ai-message ai-message-${type}`;
  textElement.textContent = formatChatText(message);
  messageElement.appendChild(textElement);
  aiChatMessages.appendChild(messageElement);
  aiChatMessages.scrollTop = aiChatMessages.scrollHeight;

  return messageElement;
}

async function sendAssistantMessage(question) {
  const baseUrl = typeof API_BASE_URL === "string" ? API_BASE_URL : "";
  const headers = { "Content-Type": "application/json" };
  const token = typeof getToken === "function" ? getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${baseUrl}/ai/assistant`, {
    method: "POST",
    headers,
    body: JSON.stringify({ question, context: { session_id: sessionStorage.getItem("staynest-chat-session") || "legacy-chat" } })
  });
  const responseText = await response.text();
  let data;
  try { data = responseText ? JSON.parse(responseText) : {}; }
  catch (error) {
    console.error("Assistant request failed", { status: response.status, responseText, error });
    throw new Error("The server returned an invalid response.");
  }
  if (!response.ok) {
    const error = new Error(data.detail || data.message || `Assistant request failed (${response.status}).`);
    console.error("Assistant request failed", { status: response.status, responseText, error });
    throw error;
  }
  return data;
}

if (aiChatForm && aiChatInput && aiChatMessages && aiChatSend) {
  aiSuggestionButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      aiChatInput.value = button.dataset.aiSuggestion || "";
      aiChatInput.focus();
    });
  });

  aiChatForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const question = aiChatInput.value.trim();

    if (!question) {
      return;
    }

    appendChatMessage(question, "user");
    aiChatInput.value = "";
    aiChatSend.disabled = true;

    const typingMessage = appendChatMessage("StayNest AI is typing...", "typing");

    try {
      const data = await sendAssistantMessage(question);
      typingMessage.remove();
      appendChatMessage(data.message || data.answer || "I could not process that response.", "bot");
    } catch (error) {
      typingMessage.remove();
      appendChatMessage(error.message || "I could not reach the assistant. Please try again.", "bot");
    } finally {
      aiChatSend.disabled = false;
      aiChatInput.focus();
    }
  });
}
