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

async function sendAiChatMessage(question) {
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
      const data = await sendAiChatMessage(question);
      typingMessage.remove();
      appendChatMessage(data.answer || "Sorry, something went wrong.", "bot");
    } catch (error) {
      typingMessage.remove();
      appendChatMessage("Sorry, something went wrong.", "bot");
    } finally {
      aiChatSend.disabled = false;
      aiChatInput.focus();
    }
  });
}
