function renderBooking(booking) {
  const canCancel = booking.booking_status === "confirmed";
  const action = canCancel
    ? `<button class="btn btn-danger" type="button" data-cancel-booking="${booking.id}">Cancel Booking</button>`
    : `<span class="booking-note">No action needed</span>`;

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
        ${action}
      </div>
    </article>
  `;
}

async function loadBookings() {
  const grid = document.querySelector("#bookingsGrid");
  const message = document.querySelector("#bookingsMessage");

  try {
    const bookings = await authenticatedRequest("/bookings/my");

    if (!bookings.length) {
      grid.innerHTML = `<article class="state-card">You do not have any bookings yet.</article>`;
      return;
    }

    grid.innerHTML = bookings.map(renderBooking).join("");
    showMessage(message, `${bookings.length} booking(s) loaded.`, "success");
  } catch (error) {
    grid.innerHTML = `<article class="state-card">Could not load bookings.</article>`;
    showMessage(message, error.message, "error");
  }
}

async function cancelBooking(bookingId) {
  const message = document.querySelector("#bookingsMessage");

  if (!confirm("Cancel this booking?")) {
    return;
  }

  try {
    const result = await authenticatedRequest(`/bookings/${bookingId}/cancel`, {
      method: "PUT"
    });

    showMessage(message, result.message || "Booking cancelled.", "success");
    await loadBookings();
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  const grid = document.querySelector("#bookingsGrid");

  if (grid) {
    loadBookings();

    grid.addEventListener("click", function (event) {
      const button = event.target.closest("[data-cancel-booking]");

      if (button) {
        cancelBooking(button.dataset.cancelBooking);
      }
    });
  }
});
