function renderBooking(booking) {
  const canCancel = booking.booking_status === "confirmed";
  const canReview = booking.booking_status === "completed" && !booking.has_review;
  const action = canCancel
    ? `<button class="btn btn-danger" type="button" data-cancel-booking="${booking.id}">Cancel Booking</button>`
    : `<span class="booking-note">${booking.has_review ? "Review submitted" : canReview ? "Stay completed" : "No action needed"}</span>`;
  const reviewForm = canReview
    ? `
      <form class="form-stack review-form" data-review-booking="${booking.id}" data-hotel-id="${booking.hotel_id}">
        <label>
          <span>Rating</span>
          <select name="rating" required>
            <option value="">Select rating</option>
            <option value="5">5 - Excellent</option>
            <option value="4">4 - Good</option>
            <option value="3">3 - Average</option>
            <option value="2">2 - Poor</option>
            <option value="1">1 - Bad</option>
          </select>
        </label>
        <label>
          <span>Review</span>
          <textarea name="comment" rows="3" placeholder="Share your stay experience"></textarea>
        </label>
        <button class="btn btn-primary" type="submit">Submit Review</button>
      </form>
    `
    : "";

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
      ${reviewForm}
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

async function submitReview(form) {
  const message = document.querySelector("#bookingsMessage");

  try {
    const result = await authenticatedRequest("/reviews", {
      method: "POST",
      body: JSON.stringify({
        hotel_id: Number(form.dataset.hotelId),
        booking_id: Number(form.dataset.reviewBooking),
        rating: Number(form.elements.rating.value),
        comment: form.elements.comment.value.trim() || null
      })
    });

    showMessage(message, result.id ? "Review submitted successfully." : "Review submitted.", "success");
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

    grid.addEventListener("submit", function (event) {
      const form = event.target.closest("[data-review-booking]");

      if (form) {
        event.preventDefault();
        submitReview(form);
      }
    });
  }
});
