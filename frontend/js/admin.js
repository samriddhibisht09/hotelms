function renderAdminCard(title, value, detail) {
  return `
    <article class="dashboard-card admin-stat-card">
      <p class="eyebrow">${title}</p>
      <h3>${value}</h3>
      <p>${detail}</p>
    </article>
  `;
}

function findUser(users, userId) {
  return users.find(function (user) {
    return user.id === userId;
  });
}

function bookingsForHotel(bookings, hotelId) {
  return bookings.filter(function (booking) {
    return booking.hotel_id === hotelId;
  });
}

async function loadAdminDashboard() {
  const statsGrid = document.querySelector("#adminStatsGrid");
  const usersGrid = document.querySelector("#adminUsersGrid");
  const hotelsGrid = document.querySelector("#adminHotelsGrid");
  const bookingsGrid = document.querySelector("#adminBookingsGrid");
  const message = document.querySelector("#adminMessage");

  try {
    const users = await authenticatedRequest("/admin/users");
    const hotels = await authenticatedRequest("/admin/hotels");
    const bookings = await authenticatedRequest("/admin/bookings");
    const activeBookings = bookings.filter(function (booking) {
      return booking.booking_status === "confirmed";
    });
    const revenueBookings = bookings.filter(function (booking) {
      return booking.booking_status !== "cancelled";
    });
    const totalRevenue = revenueBookings.reduce(function (sum, booking) {
      return sum + Number(booking.total_price || 0);
    }, 0);

    statsGrid.innerHTML = [
      renderAdminCard("Assigned Hotels", hotels.length, "Hotels connected to your admin account"),
      renderAdminCard("Confirmed Bookings", activeBookings.length, "Currently active customer bookings"),
      renderAdminCard("Total Booking Value", `Rs. ${totalRevenue.toFixed(2)}`, "Value from confirmed and completed bookings")
    ].join("");

    if (!hotels.length) {
      hotelsGrid.innerHTML = `
        <article class="state-card">
          No hotels are assigned to this admin account yet.
        </article>
      `;
    } else {
      hotelsGrid.innerHTML = hotels.map(function (hotel) {
        const hotelBookings = bookingsForHotel(bookings, hotel.id);
        const confirmedCount = hotelBookings.filter(function (booking) {
          return booking.booking_status === "confirmed";
        }).length;

        return `
          <article class="dashboard-card admin-hotel-card">
            <div class="card-topline">
              <span class="rating">${hotel.is_active ? "active" : "inactive"}</span>
              <span>Hotel #${hotel.id}</span>
            </div>
            <h3>${hotel.name}</h3>
            <p>${hotel.city}, ${hotel.state}</p>
            <p>${hotel.address}</p>
            <div class="mini-list">
              <div class="mini-row"><span>Type</span><strong>${hotel.hotel_type}</strong></div>
              <div class="mini-row"><span>Bookings</span><strong>${hotelBookings.length}</strong></div>
              <div class="mini-row"><span>Confirmed</span><strong>${confirmedCount}</strong></div>
            </div>
          </article>
        `;
      }).join("");
    }

    bookingsGrid.innerHTML = bookings.length ? bookings.map(function (booking) {
      const customer = findUser(users, booking.user_id);
      const customerName = customer ? customer.full_name : `Customer #${booking.user_id}`;
      const customerContact = customer ? `${customer.email} | ${customer.phone_number}` : "";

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
          <div class="mini-list">
            <div class="mini-row"><span>Customer</span><strong>${customerName}</strong></div>
            <div class="mini-row"><span>Contact</span><strong>${customerContact || "Not available"}</strong></div>
            <div class="mini-row"><span>Total</span><strong>Rs. ${booking.total_price}</strong></div>
          </div>
        </article>
      `;
    }).join("") : `<article class="state-card">No bookings found for your assigned hotels.</article>`;

    const customerUsers = users.filter(function (user) {
      return user.role === "customer";
    });

    usersGrid.innerHTML = customerUsers.length ? customerUsers.map(function (user) {
      const userBookings = bookings.filter(function (booking) {
        return booking.user_id === user.id;
      });
      return `
        <article class="dashboard-card">
          <div class="card-topline">
            <span class="rating">${user.role}</span>
            <span>User #${user.id}</span>
          </div>
          <h3>${user.full_name}</h3>
          <p>${user.email}</p>
          <p>${user.phone_number}</p>
          <div class="mini-list">
            <div class="mini-row"><span>Bookings with your hotels</span><strong>${userBookings.length}</strong></div>
          </div>
        </article>
      `;
    }).join("") : `<article class="state-card">No customer accounts are connected to your hotel bookings yet.</article>`;

    showMessage(message, "Admin dashboard loaded.", "success");
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", function () {
  if (document.querySelector("#adminStatsGrid")) {
    loadAdminDashboard();
  }
});
