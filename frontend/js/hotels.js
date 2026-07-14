let allHotels = [];
let roomsByHotelId = {};

function hotelImageUrl(hotel) {
  return "assets/hotel-placeholder.svg";
}

function hotelDetailsUrl(hotelId) {
  const currentParams = new URLSearchParams(window.location.search);
  const detailsParams = new URLSearchParams();

  detailsParams.set("id", hotelId);

  ["check_in", "check_out", "guests"].forEach(function (key) {
    const value = currentParams.get(key);
    if (value) {
      detailsParams.set(key, value);
    }
  });

  return `hotel-details.html?${detailsParams.toString()}`;
}

function renderHotelCard(hotel) {
  const rating = hotel.star_rating ? `${hotel.star_rating} star` : "New";

  return `
    <article class="hotel-card">
      <img src="${hotelImageUrl(hotel)}" alt="${hotel.name}">
      <div class="hotel-card-body">
        <div class="card-topline">
          <span class="rating">${rating}</span>
          <span>${hotel.city}, ${hotel.state}</span>
        </div>
        <h3>${hotel.name}</h3>
        <p>${hotel.description || hotel.address}</p>
        <div class="price-row">
          <strong>${hotel.hotel_type}</strong>
          <a href="${hotelDetailsUrl(hotel.id)}" class="section-link">View details</a>
        </div>
      </div>
    </article>
  `;
}

function renderHotels(hotels, containerId) {
  const container = document.querySelector(containerId);

  if (!container) {
    return;
  }

  if (!hotels.length) {
    container.innerHTML = `<article class="state-card">No hotels are available yet. Please check back soon.</article>`;
    return;
  }

  container.innerHTML = hotels.map(renderHotelCard).join("");
}

function filterHotelList(filters) {
  const city = (filters.city || "").trim().toLowerCase();
  const starRating = filters.starRating || "";
  const hotelType = (filters.hotelType || "").trim().toLowerCase();
  const guests = Number(filters.guests || 0);

  return allHotels.filter(function (hotel) {
    const matchesCity = !city || hotel.city.toLowerCase().includes(city);
    const matchesRating = !starRating || String(hotel.star_rating) === starRating;
    const matchesType = !hotelType || hotel.hotel_type.toLowerCase().includes(hotelType);
    const rooms = roomsByHotelId[hotel.id] || [];
    const matchesGuests = !guests || rooms.some(function (room) {
      return room.is_active && room.available_rooms > 0 && room.capacity >= guests;
    });

    return matchesCity && matchesRating && matchesType && matchesGuests;
  });
}

function currentUrlHotelFilters() {
  const params = new URLSearchParams(window.location.search);

  return {
    city: params.get("city") || "",
    starRating: params.get("star_rating") || "",
    hotelType: params.get("hotel_type") || "",
    checkIn: params.get("check_in") || "",
    checkOut: params.get("check_out") || "",
    guests: params.get("guests") || ""
  };
}

function applyInitialHotelFilters() {
  const filterForm = document.querySelector("#hotelFilterForm");
  const message = document.querySelector("#hotelsMessage");
  const filters = currentUrlHotelFilters();
  const hasFilters = filters.city || filters.starRating || filters.hotelType || filters.guests;

  if (!hasFilters) {
    renderHotels(allHotels, "#hotelsGrid");
    if (message) {
      showMessage(message, `${allHotels.length} hotel(s) loaded.`, "success");
    }
    return;
  }

  if (filterForm) {
    filterForm.city.value = filters.city;
    filterForm.star_rating.value = filters.starRating;
    filterForm.hotel_type.value = filters.hotelType;
  }

  const filtered = filterHotelList(filters);
  renderHotels(filtered, "#hotelsGrid");

  if (message) {
    showMessage(
      message,
      filtered.length
        ? `${filtered.length} hotel(s) found for your search.`
        : "No hotels matched your search.",
      filtered.length ? "success" : "error"
    );
  }
}

async function loadHotels() {
  const message = document.querySelector("#hotelsMessage");

  try {
    allHotels = await apiRequest("/hotels");
    const roomEntries = await Promise.all(
      allHotels.map(async function (hotel) {
        try {
          const rooms = await apiRequest(`/hotels/${hotel.id}/rooms`);
          return [hotel.id, rooms];
        } catch (error) {
          return [hotel.id, []];
        }
      })
    );
    roomsByHotelId = Object.fromEntries(roomEntries);
    applyInitialHotelFilters();
    renderHotels(allHotels.slice(0, 3), "#featuredHotels");
  } catch (error) {
    renderHotels([], "#hotelsGrid");
    renderHotels([], "#featuredHotels");

    if (message) {
      showMessage(message, error.message, "error");
    }
  }
}

function filterHotels(event) {
  event.preventDefault();

  const form = event.target;
  const params = new URLSearchParams(window.location.search);
  const city = form.city.value.trim();
  const starRating = form.star_rating.value;
  const hotelType = form.hotel_type.value.trim();
  const guests = params.get("guests") || "";

  if (city) {
    params.set("city", city);
  } else {
    params.delete("city");
  }
  if (starRating) {
    params.set("star_rating", starRating);
  } else {
    params.delete("star_rating");
  }
  if (hotelType) {
    params.set("hotel_type", hotelType);
  } else {
    params.delete("hotel_type");
  }
  window.history.replaceState(null, "", `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ""}`);

  const filtered = filterHotelList({
    city,
    starRating,
    hotelType,
    guests
  });

  renderHotels(filtered, "#hotelsGrid");

  const message = document.querySelector("#hotelsMessage");
  if (message) {
    showMessage(
      message,
      filtered.length
        ? `${filtered.length} hotel(s) match your filters.`
        : "No hotels matched your filters.",
      filtered.length ? "success" : "error"
    );
  }
}

document.addEventListener("DOMContentLoaded", function () {
  const filterForm = document.querySelector("#hotelFilterForm");
  const addHotelForm = document.querySelector("#addHotelForm");

  if (document.querySelector("#hotelsGrid") || document.querySelector("#featuredHotels")) {
    loadHotels();
  }

  if (filterForm) {
    filterForm.addEventListener("submit", filterHotels);
  }

  if (addHotelForm) {
    loadHotelForEdit(addHotelForm);
    addHotelForm.addEventListener("submit", handleAddHotel);
  }
});

function hotelEditId() {
  const params = new URLSearchParams(window.location.search);
  return params.get("id");
}

async function loadHotelForEdit(form) {
  const hotelId = hotelEditId();
  const title = document.querySelector(".auth-card h1");

  if (!hotelId) {
    return;
  }

  try {
    const hotel = await authenticatedRequest(`/hotels/${hotelId}`);

    if (title) {
      title.textContent = "Edit hotel";
    }

    form.name.value = hotel.name;
    form.description.value = hotel.description || "";
    form.address.value = hotel.address;
    form.city.value = hotel.city;
    form.state.value = hotel.state;
    form.pincode.value = hotel.pincode;
    form.star_rating.value = hotel.star_rating || "";
    form.hotel_type.value = hotel.hotel_type;
  } catch (error) {
    const message = document.querySelector("#hotelFormMessage");
    showMessage(message, error.message, "error");
  }
}

async function handleAddHotel(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#hotelFormMessage");
  const payload = {
    name: form.name.value.trim(),
    description: form.description.value.trim() || null,
    address: form.address.value.trim(),
    city: form.city.value.trim(),
    state: form.state.value.trim(),
    pincode: form.pincode.value.trim(),
    star_rating: form.star_rating.value ? Number(form.star_rating.value) : null,
    hotel_type: form.hotel_type.value.trim()
  };

  showMessage(message, "Saving hotel...", "");

  try {
    const hotelId = hotelEditId();

    await authenticatedRequest(hotelId ? `/hotels/${hotelId}` : "/hotels", {
      method: hotelId ? "PUT" : "POST",
      body: JSON.stringify(payload)
    });

    showMessage(message, "Hotel saved successfully. Redirecting to dashboard...", "success");

    setTimeout(function () {
      window.location.href = "owner-dashboard.html";
    }, 900);
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}
