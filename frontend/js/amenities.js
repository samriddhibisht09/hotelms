function selectedHotelIdFromUrl() {
  const params = new URLSearchParams(window.location.search);
  return params.get("hotel_id");
}

async function loadAmenityFormOptions() {
  const hotelSelect = document.querySelector("select[name='hotel_id']");
  const message = document.querySelector("#amenityMessage");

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
      showMessage(message, "Add a hotel before adding amenities.", "error");
    } else if (hotelSelect.value) {
      await loadHotelAmenities(hotelSelect.value);
    }
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function loadHotelAmenities(hotelId) {
  const list = document.querySelector("#hotelAmenitiesList");

  if (!list) {
    return;
  }

  if (!hotelId) {
    list.innerHTML = `<p>Select a hotel to view its amenities.</p>`;
    return;
  }

  try {
    const amenities = await apiRequest(`/hotels/${hotelId}/amenities`);

    if (!amenities.length) {
      list.innerHTML = `<p>No amenities attached to this hotel yet.</p>`;
      return;
    }

    list.innerHTML = amenities.map(function (amenity) {
      const label = amenity.category ? `${amenity.name} (${amenity.category})` : amenity.name;

      return `
        <div class="mini-row">
          <span>${label}</span>
          <button class="link-button danger-link" type="button" data-remove-amenity="${amenity.id}">Remove</button>
        </div>
      `;
    }).join("");
  } catch (error) {
    list.innerHTML = `<p>Could not load amenities.</p>`;
  }
}

async function addHotelAmenity(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#amenityMessage");
  const hotelId = form.hotel_id.value;
  const payload = {
    name: form.name.value.trim(),
    category: form.category.value.trim() || null
  };

  showMessage(message, "Adding amenity to hotel...", "");

  try {
    await authenticatedRequest(`/hotels/${hotelId}/amenities`, {
      method: "POST",
      body: JSON.stringify(payload)
    });

    form.reset();
    await loadAmenityFormOptions();
    form.hotel_id.value = hotelId;
    await loadHotelAmenities(hotelId);
    showMessage(message, "Amenity added to hotel successfully.", "success");
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  const form = document.querySelector("#hotelAmenityForm");
  const hotelSelect = document.querySelector("select[name='hotel_id']");
  const list = document.querySelector("#hotelAmenitiesList");

  if (form) {
    loadAmenityFormOptions();
    form.addEventListener("submit", addHotelAmenity);
  }

  if (hotelSelect) {
    hotelSelect.addEventListener("change", function () {
      loadHotelAmenities(hotelSelect.value);
    });
  }

  if (list) {
    list.addEventListener("click", async function (event) {
      const button = event.target.closest("[data-remove-amenity]");
      const message = document.querySelector("#amenityMessage");

      if (!button || !hotelSelect.value) {
        return;
      }

      if (!confirm("Remove this amenity from the hotel?")) {
        return;
      }

      try {
        const result = await authenticatedRequest(`/hotels/${hotelSelect.value}/amenities/${button.dataset.removeAmenity}`, {
          method: "DELETE"
        });

        showMessage(message, result.message || "Amenity removed.", "success");
        await loadHotelAmenities(hotelSelect.value);
      } catch (error) {
        showMessage(message, error.message, "error");
      }
    });
  }
});
