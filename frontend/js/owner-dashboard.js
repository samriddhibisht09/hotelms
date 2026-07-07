async function loadOwnerHotels() {
  const grid = document.querySelector("#ownerHotelsGrid");
  const message = document.querySelector("#ownerMessage");
  const bookingsGrid = document.querySelector("#ownerBookingsGrid");

  try {
    const user = await loadCurrentUser();
    const hotels = await apiRequest("/hotels");
    const admins = await authenticatedRequest("/admins");
    const ownerHotels = hotels.filter(function (hotel) {
      return user && hotel.owner_id === user.id;
    });
    const roomsByHotel = {};

    if (!ownerHotels.length) {
      grid.innerHTML = `<article class="state-card">No hotels found for your account yet.</article>`;
      return;
    }

    await Promise.all(ownerHotels.map(async function (hotel) {
      roomsByHotel[hotel.id] = await apiRequest(`/hotels/${hotel.id}/rooms`);
    }));

    grid.innerHTML = ownerHotels.map(function (hotel) {
      const rooms = roomsByHotel[hotel.id] || [];
      const adminOptions = [
        `<option value="">No admin assigned</option>`,
        ...admins.map(function (admin) {
          const selected = hotel.admin_id === admin.id ? "selected" : "";
          return `<option value="${admin.id}" ${selected}>${admin.full_name}</option>`;
        })
      ].join("");
      const roomList = rooms.length
        ? rooms.map(function (room) {
            return `
              <div class="mini-row">
                <span>${room.room_type} - Rs. ${room.price_per_night}</span>
                <span class="mini-actions">
                  <a class="section-link" href="add-room.html?hotel_id=${hotel.id}&room_id=${room.id}">Edit room</a>
                  <button class="link-button danger-link" type="button" data-delete-room="${room.id}">Delete room</button>
                </span>
              </div>
            `;
          }).join("")
        : `<p>No rooms added yet.</p>`;

      return `
        <article class="dashboard-card">
          <img class="dashboard-card-image" src="assets/hotel-placeholder.svg" alt="${hotel.name}">
          <div class="card-topline">
            <span class="rating">${hotel.star_rating || "New"}</span>
            <span>${hotel.city}, ${hotel.state}</span>
          </div>
          <h3>${hotel.name}</h3>
          <p>${hotel.description || hotel.address}</p>
          <div class="price-row">
            <strong>${hotel.hotel_type}</strong>
            <a class="section-link" href="add-room.html?hotel_id=${hotel.id}">Add room</a>
          </div>
          <div class="mini-list">
            ${roomList}
          </div>
          <div class="mini-list">
            <label class="mini-field">
              <span>Assigned admin</span>
              <select data-admin-select="${hotel.id}">
                ${adminOptions}
              </select>
            </label>
            <button class="btn btn-ghost" type="button" data-assign-admin="${hotel.id}">Save admin</button>
          </div>
          <div class="card-actions">
            <a class="section-link" href="add-hotel.html?id=${hotel.id}">Edit hotel</a>
            <a class="section-link" href="manage-amenities.html?hotel_id=${hotel.id}">Manage amenities</a>
            <a class="section-link" href="manage-documents.html?hotel_id=${hotel.id}">Manage documents</a>
            <button class="link-button danger-link" type="button" data-delete-hotel="${hotel.id}">Delete hotel</button>
          </div>
        </article>
      `;
    }).join("");

    if (bookingsGrid) {
      await loadOwnerBookings(bookingsGrid);
    }

    showMessage(message, `${ownerHotels.length} owner hotel(s) loaded.`, "success");
  } catch (error) {
    grid.innerHTML = `<article class="state-card">Could not load owner hotels.</article>`;
    showMessage(message, error.message, "error");
  }
}

async function assignHotelAdmin(hotelId) {
  const message = document.querySelector("#ownerMessage");
  const select = document.querySelector(`[data-admin-select="${hotelId}"]`);
  const adminId = select && select.value ? Number(select.value) : null;

  try {
    await authenticatedRequest(`/hotels/${hotelId}/admin`, {
      method: "PUT",
      body: JSON.stringify({ admin_id: adminId })
    });

    showMessage(message, "Hotel admin assignment saved.", "success");
    await loadOwnerHotels();
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function deleteRoom(roomId) {
  const message = document.querySelector("#ownerMessage");

  if (!confirm("Delete this room from listings?")) {
    return;
  }

  try {
    const result = await authenticatedRequest(`/rooms/${roomId}`, {
      method: "DELETE"
    });

    showMessage(message, result.message || "Room deleted.", "success");
    await loadOwnerHotels();
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function loadOwnerBookings(grid) {
  const bookings = await authenticatedRequest("/bookings/owner");

  if (!bookings.length) {
    grid.innerHTML = `<article class="state-card">No customer bookings for your hotels yet.</article>`;
    return;
  }

  grid.innerHTML = bookings.map(function (booking) {
    return `
      <article class="dashboard-card">
        <div class="card-topline">
          <span class="rating">${booking.booking_status}</span>
          <span>Booking #${booking.id}</span>
        </div>
        <h3>${booking.hotel_name}</h3>
        <p>${booking.room_type} - ${booking.bed_type}</p>
        <p>${booking.check_in_date} to ${booking.check_out_date}</p>
        <p>${booking.number_of_guests} guest(s), ${booking.number_of_rooms} room(s)</p>
        <div class="price-row">
          <strong>Rs. ${booking.total_price}</strong>
          <span class="booking-note">${booking.booking_status}</span>
        </div>
      </article>
    `;
  }).join("");
}

async function deleteHotel(hotelId) {
  const message = document.querySelector("#ownerMessage");

  if (!confirm("Delete this hotel from listings?")) {
    return;
  }

  try {
    const result = await authenticatedRequest(`/hotels/${hotelId}`, {
      method: "DELETE"
    });

    showMessage(message, result.message || "Hotel deleted.", "success");
    await loadOwnerHotels();
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  if (document.querySelector("#ownerHotelsGrid")) {
    loadOwnerHotels();
  }

  document.addEventListener("click", function (event) {
    const button = event.target.closest("[data-delete-hotel]");

    if (button) {
      deleteHotel(button.dataset.deleteHotel);
    }

    const roomButton = event.target.closest("[data-delete-room]");

    if (roomButton) {
      deleteRoom(roomButton.dataset.deleteRoom);
    }

    const assignButton = event.target.closest("[data-assign-admin]");

    if (assignButton) {
      assignHotelAdmin(assignButton.dataset.assignAdmin);
    }
  });
});
