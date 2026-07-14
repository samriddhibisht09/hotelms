const plannerForm = document.querySelector("#travelPlannerForm");
const plannerMessage = document.querySelector("#plannerMessage");
const plannerResults = document.querySelector("#plannerResults");
const plannerSubmit = document.querySelector("#travelPlannerSubmit");

function setPlannerMessage(message, type = "") {
  if (!plannerMessage) {
    return;
  }

  plannerMessage.textContent = message;
  plannerMessage.className = `form-message page-message ${type}`.trim();
}

function formatCurrency(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0
  }).format(Number(value || 0));
}

function tripNights(checkIn, checkOut) {
  const start = new Date(checkIn);
  const end = new Date(checkOut);
  return Math.round((end - start) / (1000 * 60 * 60 * 24));
}

function validatePlannerForm(form) {
  const destination = form.destination.value.trim();
  const checkIn = form.check_in.value;
  const checkOut = form.check_out.value;
  const budget = Number(form.budget.value);
  const adults = Number(form.adults.value);
  const nights = tripNights(checkIn, checkOut);

  if (!destination) {
    return "Destination city is required.";
  }
  if (!checkIn || !checkOut || nights <= 0) {
    return "Check-out date must be after check-in date.";
  }
  if (!budget || budget < 20000) {
    return "Budget must be at least Rs. 20,000.";
  }
  if (!adults || adults < 1) {
    return "At least one adult is required.";
  }

  return "";
}

function renderList(title, items) {
  const values = Array.isArray(items) ? items.filter(Boolean) : [];
  if (!values.length) {
    return "";
  }

  return `
    <article class="planner-result-card">
      <h3>${title}</h3>
      <ul class="planner-list">
        ${values.map(function (item) {
          return `<li>${item}</li>`;
        }).join("")}
      </ul>
    </article>
  `;
}

function renderPlannerResults(plan) {
  const hotel = plan.recommended_hotel;

  plannerResults.innerHTML = `
    <article class="planner-result-card">
      <p class="eyebrow">Recommended hotel</p>
      <h3>${hotel.name}</h3>
      <p><strong>Room:</strong> ${hotel.room_type}</p>
      <p><strong>Estimated stay cost:</strong> ${formatCurrency(hotel.estimated_stay_cost)}</p>
      <p>${hotel.reason}</p>
      <a class="btn btn-primary" href="hotel-details.html?id=${hotel.hotel_id}">Book Now</a>
    </article>

    <article class="planner-result-card">
      <h3>Day-by-day itinerary</h3>
      <div class="planner-day-grid">
        ${plan.days.map(function (day) {
          return `
            <section class="planner-day-card">
              <h4>Day ${day.day}</h4>
              <p><strong>Morning:</strong> ${day.morning}</p>
              <p><strong>Afternoon:</strong> ${day.afternoon}</p>
              <p><strong>Evening:</strong> ${day.evening}</p>
              <p><strong>Estimated daily cost:</strong> ${formatCurrency(day.estimated_daily_cost)}</p>
            </section>
          `;
        }).join("")}
      </div>
    </article>

    <article class="planner-result-card">
      <h3>Estimated total trip cost</h3>
      <p class="planner-total">${formatCurrency(plan.estimated_total_cost)}</p>
    </article>

    ${renderList("Local transportation", plan.local_transportation)}
    ${renderList("Travel tips", plan.travel_tips)}
    ${renderList("Packing suggestions", plan.packing_suggestions)}

    <article class="planner-result-card">
      <h3>Weather reminder</h3>
      <p>${plan.weather_reminder}</p>
    </article>
  `;
}

if (plannerForm) {
  const today = new Date().toISOString().split("T")[0];
  plannerForm.check_in.min = today;
  plannerForm.check_out.min = today;

  plannerForm.check_in.addEventListener("change", function () {
    plannerForm.check_out.min = plannerForm.check_in.value || today;
  });

  plannerForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const validationError = validatePlannerForm(plannerForm);
    if (validationError) {
      setPlannerMessage(validationError, "error");
      return;
    }

    const payload = {
      destination: plannerForm.destination.value.trim(),
      check_in: plannerForm.check_in.value,
      check_out: plannerForm.check_out.value,
      budget: Number(plannerForm.budget.value),
      adults: Number(plannerForm.adults.value),
      children: Number(plannerForm.children.value || 0),
      travel_style: plannerForm.travel_style.value
    };

    plannerSubmit.disabled = true;
    plannerSubmit.textContent = "Generating...";
    setPlannerMessage("StayNest AI is planning your itinerary...", "success");
    plannerResults.innerHTML = `<article class="state-card">Generating your itinerary...</article>`;

    try {
      const plan = await apiRequest("/ai/travel-planner", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      renderPlannerResults(plan);
      setPlannerMessage("Itinerary generated successfully.", "success");
    } catch (error) {
      plannerResults.innerHTML = `<article class="state-card">No itinerary generated yet.</article>`;
      setPlannerMessage(error.message || "Sorry, something went wrong.", "error");
    } finally {
      plannerSubmit.disabled = false;
      plannerSubmit.textContent = "Generate My Itinerary";
    }
  });
}
