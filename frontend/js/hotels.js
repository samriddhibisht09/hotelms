let allHotels = [];

function hotelImageUrl(hotel) {
  return "assets/hotel-placeholder.svg";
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
          <a href="hotel-details.html?id=${hotel.id}" class="section-link">View details</a>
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

async function loadHotels() {
  const message = document.querySelector("#hotelsMessage");

  try {
    allHotels = await apiRequest("/hotels");
    renderHotels(allHotels, "#hotelsGrid");
    renderHotels(allHotels.slice(0, 3), "#featuredHotels");

    if (message) {
      showMessage(message, `${allHotels.length} hotel(s) loaded.`, "success");
    }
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
  const city = form.city.value.trim().toLowerCase();
  const starRating = form.star_rating.value;
  const hotelType = form.hotel_type.value.trim().toLowerCase();

  const filtered = allHotels.filter(function (hotel) {
    const matchesCity = !city || hotel.city.toLowerCase().includes(city);
    const matchesRating = !starRating || String(hotel.star_rating) === starRating;
    const matchesType = !hotelType || hotel.hotel_type.toLowerCase().includes(hotelType);

    return matchesCity && matchesRating && matchesType;
  });

  renderHotels(filtered, "#hotelsGrid");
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
