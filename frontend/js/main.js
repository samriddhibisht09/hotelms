const navToggle = document.querySelector(".nav-toggle");
const navLinks = document.querySelector(".nav-links");
const navActions = document.querySelector(".nav-actions");
const searchForm = document.querySelector("#hotelSearchForm");
const searchMessage = document.querySelector("#searchMessage");
const checkInInput = document.querySelector("#checkInInput");
const checkOutInput = document.querySelector("#checkOutInput");

function getTodayDate() {
  return new Date().toISOString().split("T")[0];
}

function setMinimumDates() {
  const today = getTodayDate();

  if (checkInInput) {
    checkInInput.min = today;
  }

  if (checkOutInput) {
    checkOutInput.min = today;
  }
}

if (navToggle) {
  navToggle.addEventListener("click", function () {
    const isOpen = navToggle.getAttribute("aria-expanded") === "true";

    navToggle.setAttribute("aria-expanded", String(!isOpen));
    navLinks.classList.toggle("is-open");
    navActions.classList.toggle("is-open");
  });
}

if (checkInInput && checkOutInput) {
  checkInInput.addEventListener("change", function () {
    checkOutInput.min = checkInInput.value || getTodayDate();
  });
}

if (searchForm) {
  searchForm.addEventListener("submit", function (event) {
    event.preventDefault();

    const city = document.querySelector("#cityInput").value.trim();
    const checkIn = checkInInput.value;
    const checkOut = checkOutInput.value;
    const guests = document.querySelector("#guestsInput").value;

    if (checkOut <= checkIn) {
      searchMessage.textContent = "Check-out date must be after check-in date.";
      return;
    }

    const searchData = {
      city: city,
      checkIn: checkIn,
      checkOut: checkOut,
      guests: guests
    };

    // Later phases will read this data on hotels.html when the listing page is built.
    localStorage.setItem("staynestSearch", JSON.stringify(searchData));
    searchMessage.textContent = "Opening hotels that match your trip...";

    setTimeout(function () {
      window.location.href = "hotels.html";
    }, 500);
  });
}

setMinimumDates();
