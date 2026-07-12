function selectedHotelIdFromUrl() {
  const params = new URLSearchParams(window.location.search);
  return params.get("hotel_id");
}

function fileToDataUrl(file) {
  return new Promise(function (resolve, reject) {
    const reader = new FileReader();

    reader.onload = function () {
      resolve(reader.result);
    };

    reader.onerror = function () {
      reject(new Error("Could not read selected file."));
    };

    reader.readAsDataURL(file);
  });
}

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function documentPreviewText(text) {
  if (!text || !text.trim()) {
    return "No extracted text is available for this document.";
  }

  const cleanedText = text.replace(/\s+/g, " ").trim();
  return cleanedText.length > 900 ? `${cleanedText.slice(0, 900)}...` : cleanedText;
}

async function loadDocumentHotelOptions() {
  const hotelSelect = document.querySelector("select[name='hotel_id']");
  const message = document.querySelector("#documentMessage");

  try {
    const user = await loadCurrentUser();
    const hotels = await apiRequest("/hotels");
    const ownerHotels = hotels.filter(function (hotel) {
      return user && hotel.owner_id === user.id;
    });
    const selectedHotelId = selectedHotelIdFromUrl();

    hotelSelect.innerHTML = `<option value="">Select a hotel</option>`;
    ownerHotels.forEach(function (hotel) {
      const option = document.createElement("option");
      option.value = hotel.id;
      option.textContent = `${hotel.name} - ${hotel.city}`;
      option.selected = selectedHotelId === String(hotel.id);
      hotelSelect.appendChild(option);
    });

    if (!ownerHotels.length) {
      showMessage(message, "Add a hotel before uploading documents.", "error");
    } else if (hotelSelect.value) {
      await loadHotelDocuments(hotelSelect.value);
    }
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function loadHotelDocuments(hotelId) {
  const list = document.querySelector("#hotelDocumentsList");

  if (!list) {
    return;
  }

  if (!hotelId) {
    list.innerHTML = `<p>Select a hotel to view its documents.</p>`;
    return;
  }

  try {
    const documents = await authenticatedRequest(`/hotels/${hotelId}/documents`);

    if (!documents.length) {
      list.innerHTML = `<p>No documents uploaded for this hotel yet.</p>`;
      return;
    }

    list.innerHTML = documents.map(function (hotelDocument) {
      return `
        <div class="document-row">
          <div class="document-row-header">
            <span>
            <strong>${hotelDocument.title}</strong><br>
            ${hotelDocument.document_type} | ${hotelDocument.original_filename} | ${formatFileSize(hotelDocument.file_size)}
            </span>
            <span class="mini-actions">
              <button class="link-button" type="button" data-download-document="${hotelDocument.id}">Download</button>
              <button class="link-button danger-link" type="button" data-delete-document="${hotelDocument.id}">Delete</button>
            </span>
          </div>
          <details class="document-preview">
            <summary>View extracted text</summary>
            <p>${documentPreviewText(hotelDocument.extracted_text)}</p>
          </details>
        </div>
      `;
    }).join("");
  } catch (error) {
    list.innerHTML = `<p>Could not load documents.</p>`;
  }
}

async function uploadHotelDocument(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#documentMessage");
  const hotelId = form.hotel_id.value;
  const file = form.document_file.files[0];

  if (!file) {
    showMessage(message, "Please select a document.", "error");
    return;
  }

  showMessage(message, "Uploading document...", "");

  try {
    const fileData = await fileToDataUrl(file);

    await authenticatedRequest(`/hotels/${hotelId}/documents`, {
      method: "POST",
      body: JSON.stringify({
        title: form.title.value.trim(),
        document_type: form.document_type.value,
        original_filename: file.name,
        content_type: file.type || "application/octet-stream",
        description: form.description.value.trim() || null,
        file_data: fileData
      })
    });

    form.reset();
    await loadDocumentHotelOptions();
    form.hotel_id.value = hotelId;
    await loadHotelDocuments(hotelId);
    showMessage(message, "Document uploaded successfully.", "success");
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function downloadHotelDocument(hotelId, documentId) {
  const message = document.querySelector("#documentMessage");

  try {
    const response = await fetch(`${API_BASE_URL}/hotels/${hotelId}/documents/${documentId}/download`, {
      headers: {
        Authorization: `Bearer ${getToken()}`
      }
    });

    if (!response.ok) {
      throw new Error("Could not download document.");
    }

    const blob = await response.blob();
    const disposition = response.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="?([^"]+)"?/);
    const filename = match ? match[1] : "hotel-document";
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  const form = document.querySelector("#hotelDocumentForm");
  const hotelSelect = document.querySelector("select[name='hotel_id']");
  const list = document.querySelector("#hotelDocumentsList");

  if (form) {
    loadDocumentHotelOptions();
    form.addEventListener("submit", uploadHotelDocument);
  }

  if (hotelSelect) {
    hotelSelect.addEventListener("change", function () {
      loadHotelDocuments(hotelSelect.value);
    });
  }

  if (list) {
    list.addEventListener("click", async function (event) {
      const deleteButton = event.target.closest("[data-delete-document]");
      const downloadButton = event.target.closest("[data-download-document]");
      const message = document.querySelector("#documentMessage");

      if (!hotelSelect.value) {
        return;
      }

      if (downloadButton) {
        downloadHotelDocument(hotelSelect.value, downloadButton.dataset.downloadDocument);
      }

      if (deleteButton) {
        if (!confirm("Delete this document?")) {
          return;
        }

        try {
          const result = await authenticatedRequest(`/hotels/${hotelSelect.value}/documents/${deleteButton.dataset.deleteDocument}`, {
            method: "DELETE"
          });

          showMessage(message, result.message || "Document deleted.", "success");
          await loadHotelDocuments(hotelSelect.value);
        } catch (error) {
          showMessage(message, error.message, "error");
        }
      }
    });
  }
});
