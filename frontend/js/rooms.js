function selectedHotelIdFromUrl() {
  const params = new URLSearchParams(window.location.search);
  return params.get("hotel_id");
}

function selectedRoomIdFromUrl() {
  const params = new URLSearchParams(window.location.search);
  return params.get("room_id");
}

let editingRoom = null;

async function loadOwnerHotelOptions() {
  const select = document.querySelector("select[name='hotel_name']");
  const message = document.querySelector("#roomFormMessage");

  if (!select) {
    return;
  }

  try {
    const user = await loadCurrentUser();
    const hotels = await apiRequest("/hotels");
    const ownerHotels = hotels.filter(function (hotel) {
      return user && hotel.owner_id === user.id;
    });
    const selectedHotelId = selectedHotelIdFromUrl();

    select.innerHTML = `<option value="">Select your hotel</option>`;
    ownerHotels.forEach(function (hotel) {
      const option = document.createElement("option");
      option.value = hotel.id;
      option.textContent = `${hotel.name} - ${hotel.city}`;
      option.selected = selectedHotelId === String(hotel.id);
      select.appendChild(option);
    });

    if (!ownerHotels.length) {
      showMessage(message, "Add a hotel before adding rooms.", "error");
    }
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function loadRoomForEdit(form) {
  const roomId = selectedRoomIdFromUrl();
  const title = document.querySelector(".auth-card h1");
  const hotelSelect = form.hotel_name;

  if (!roomId) {
    return;
  }

  try {
    editingRoom = await authenticatedRequest(`/rooms/${roomId}`);

    if (title) {
      title.textContent = "Edit room";
    }

    hotelSelect.value = String(editingRoom.hotel_id);
    hotelSelect.disabled = true;
    form.room_type.value = editingRoom.room_type;
    form.bed_type.value = editingRoom.bed_type;
    form.capacity.value = editingRoom.capacity;
    form.price_per_night.value = editingRoom.price_per_night;
    form.total_rooms.value = editingRoom.total_rooms;
  } catch (error) {
    const message = document.querySelector("#roomFormMessage");
    showMessage(message, error.message, "error");
  }
}

async function handleAddRoom(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#roomFormMessage");
  const roomId = selectedRoomIdFromUrl();
  const totalRooms = Number(form.total_rooms.value);
  const availableRooms = editingRoom
    ? Math.max(0, Number(editingRoom.available_rooms) + (totalRooms - Number(editingRoom.total_rooms)))
    : totalRooms;
  const payload = {
    hotel_id: Number(form.hotel_name.value),
    room_type: form.room_type.value.trim(),
    bed_type: form.bed_type.value.trim(),
    capacity: Number(form.capacity.value),
    price_per_night: Number(form.price_per_night.value),
    total_rooms: totalRooms,
    available_rooms: availableRooms
  };

  showMessage(message, "Saving room...", "");

  try {
    if (roomId) {
      const updatePayload = { ...payload };
      delete updatePayload.hotel_id;

      await authenticatedRequest(`/rooms/${roomId}`, {
        method: "PUT",
        body: JSON.stringify(updatePayload)
      });
    } else {
      const createPayload = { ...payload };
      delete createPayload.available_rooms;

      await authenticatedRequest("/rooms", {
        method: "POST",
        body: JSON.stringify(createPayload)
      });
    }

    showMessage(message, "Room saved successfully.", "success");

    setTimeout(function () {
      window.location.href = "owner-dashboard.html";
    }, 700);
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  const form = document.querySelector("#addRoomForm");
  const roomsGrid = document.querySelector("#roomsGrid");

  if (form) {
    loadOwnerHotelOptions().then(function () {
      loadRoomForEdit(form);
    });
    form.addEventListener("submit", handleAddRoom);
  }

  if (roomsGrid) {
    loadHotelDetailsPage();
  }
});

function currentHotelId() {
  const params = new URLSearchParams(window.location.search);
  return params.get("id");
}

function renderRoom(room, hotelId, user) {
  const canBook = !user || user.role === "customer";
  const action = canBook
    ? `<button class="btn btn-primary" type="button" data-book-room="${room.id}" data-hotel-id="${hotelId}">Book Room</button>`
    : `<span class="booking-note">Customer accounts can book</span>`;

  return `
    <article class="dashboard-card">
      <div class="card-topline">
        <span class="rating">${room.available_rooms} left</span>
        <span>${room.bed_type}</span>
      </div>
      <h3>${room.room_type}</h3>
      <p>Capacity: ${room.capacity} guest(s)</p>
      <p>Total rooms: ${room.total_rooms}</p>
      <div class="price-row">
        <strong>Rs. ${room.price_per_night}</strong>
        ${action}
      </div>
    </article>
  `;
}

async function loadHotelDetailsPage() {
  const hotelId = currentHotelId();
  const header = document.querySelector("#hotelDetailsHeader");
  const grid = document.querySelector("#roomsGrid");
  const message = document.querySelector("#roomsMessage");

  if (!hotelId) {
    header.innerHTML = `<p class="eyebrow">Missing hotel</p><h1>Hotel not found</h1><p>No hotel id was provided.</p>`;
    grid.innerHTML = "";
    return;
  }

  try {
    const user = getToken() ? await loadCurrentUser() : null;
    const hotel = await apiRequest(`/hotels/${hotelId}`);
    const rooms = await apiRequest(`/hotels/${hotelId}/rooms`);
    const amenities = await apiRequest(`/hotels/${hotelId}/amenities`);
    const amenityText = amenities.length
      ? amenities.map(function (amenity) {
          return amenity.category ? `${amenity.name} (${amenity.category})` : amenity.name;
        }).join(", ")
      : "No amenities listed yet.";

    header.innerHTML = `
      <img class="details-hero-image" src="assets/hotel-placeholder.svg" alt="${hotel.name}">
      <p class="eyebrow">${hotel.hotel_type}</p>
      <h1>${hotel.name}</h1>
      <p>${hotel.description || hotel.address}</p>
      <p><strong>${hotel.city}, ${hotel.state}</strong> - ${hotel.address}</p>
      <p><strong>Amenities:</strong> ${amenityText}</p>
    `;

    if (!rooms.length) {
      grid.innerHTML = `<article class="state-card">No active rooms found for this hotel.</article>`;
      return;
    }

    grid.innerHTML = rooms.map(function (room) {
      return renderRoom(room, hotelId, user);
    }).join("");

    showMessage(message, `${rooms.length} room(s) loaded.`, "success");
  } catch (error) {
    grid.innerHTML = `<article class="state-card">Could not load rooms.</article>`;
    showMessage(message, error.message, "error");
  }
}

async function bookRoom(roomId, hotelId) {
  const message = document.querySelector("#roomsMessage");
  const search = JSON.parse(localStorage.getItem("staynestSearch") || "{}");

  if (!getToken()) {
    window.location.href = "login.html";
    return;
  }

  const user = await loadCurrentUser();

  if (user && user.role !== "customer") {
    showMessage(message, "Only customer accounts can book rooms.", "error");
    return;
  }

  if (!search.checkIn || !search.checkOut || !search.guests) {
    showMessage(message, "Please search with check-in, check-out, and guests before booking.", "error");
    return;
  }

  try {
    await authenticatedRequest("/bookings", {
      method: "POST",
      body: JSON.stringify({
        hotel_id: Number(hotelId),
        room_id: Number(roomId),
        check_in_date: search.checkIn,
        check_out_date: search.checkOut,
        number_of_rooms: 1,
        number_of_guests: Number(search.guests)
      })
    });

    showMessage(message, "Booking created successfully.", "success");
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-book-room]");

  if (button) {
    bookRoom(button.dataset.bookRoom, button.dataset.hotelId);
  }
});
