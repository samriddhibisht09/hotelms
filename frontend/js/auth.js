function showMessage(element, message, type) {
  if (!element) {
    return;
  }

  element.textContent = message;
  element.className = `form-message ${type || ""}`.trim();
}

function requireAuth() {
  if (!getToken()) {
    window.location.href = "login.html";
  }
}

function logout() {
  removeToken();
  window.location.href = "login.html";
}

async function loadCurrentUser() {
  if (!getToken()) {
    return null;
  }

  try {
    const user = await authenticatedRequest("/me");
    saveUser(user);
    return user;
  } catch (error) {
    removeToken();
    return null;
  }
}

function updateNavbarAuthState() {
  const navActions = document.querySelector(".nav-actions");
  const navLinks = document.querySelector(".nav-links");
  const currentPage = window.location.pathname.split("/").pop() || "index.html";
  const activeClass = function (page) {
    return currentPage === page ? ` class="active"` : "";
  };

  if (!navActions) {
    return;
  }

  const user = getSavedUser();
  const isOwner = user && (user.role === "hotel_owner" || user.role === "admin");
  const isAdmin = user && user.role === "admin";

  if (navLinks) {
    if (isAdmin) {
      navLinks.innerHTML = `
        <a href="index.html"${activeClass("index.html")}>Home</a>
        <a href="admin-dashboard.html"${activeClass("admin-dashboard.html")}>Admin Dashboard</a>
      `;
    } else if (isOwner) {
      navLinks.innerHTML = `
        <a href="index.html"${activeClass("index.html")}>Home</a>
        <a href="owner-dashboard.html"${activeClass("owner-dashboard.html")}>Owner Dashboard</a>
      `;
    } else {
      navLinks.innerHTML = `
        <a href="index.html"${activeClass("index.html")}>Home</a>
        <a href="hotels.html"${activeClass("hotels.html")}>Hotels</a>
        <a href="bookings.html"${activeClass("bookings.html")}>My Bookings</a>
      `;
    }
  }

  if (!getToken()) {
    navActions.innerHTML = `
      <a href="login.html" class="btn btn-ghost">Login</a>
      <a href="signup.html" class="btn btn-primary">Sign Up</a>
    `;
    return;
  }

  navActions.innerHTML = `
    <span class="nav-user">${user ? user.full_name : "Account"}</span>
    <button class="btn btn-ghost" type="button" data-logout>Logout</button>
  `;

  const logoutButton = navActions.querySelector("[data-logout]");
  logoutButton.addEventListener("click", logout);
}

async function handleLogin(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#authMessage");
  const payload = {
    email: form.email.value.trim(),
    password: form.password.value
  };

  showMessage(message, "Logging in...", "");

  try {
    const result = await apiRequest("/login", {
      method: "POST",
      body: JSON.stringify(payload)
    });

    saveToken(result.access_token);
    const user = await loadCurrentUser();
    showMessage(message, "Login successful. Redirecting...", "success");

    setTimeout(function () {
      if (user && user.role === "admin") {
        window.location.href = "admin-dashboard.html";
      } else if (user && user.role === "hotel_owner") {
        window.location.href = "owner-dashboard.html";
      } else {
        window.location.href = "hotels.html";
      }
    }, 700);
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

async function handleSignup(event) {
  event.preventDefault();

  const form = event.target;
  const message = document.querySelector("#authMessage");
  const payload = {
    full_name: form.full_name.value.trim(),
    email: form.email.value.trim(),
    phone_number: form.phone_number.value.trim(),
    password: form.password.value,
    role: form.role.value
  };

  showMessage(message, "Creating account...", "");

  try {
    await apiRequest("/signup", {
      method: "POST",
      body: JSON.stringify(payload)
    });

    showMessage(message, "Account created. Please login now.", "success");

    setTimeout(function () {
      window.location.href = "login.html";
    }, 900);
  } catch (error) {
    showMessage(message, error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", async function () {
  const loginForm = document.querySelector("#loginForm");
  const signupForm = document.querySelector("#signupForm");
  const protectedPage = document.body.dataset.protected === "true";
  const ownerPages = ["owner-dashboard.html", "add-hotel.html", "add-room.html", "manage-amenities.html", "manage-documents.html"];
  const adminPages = ["admin-dashboard.html"];
  const customerPages = ["hotels.html", "hotel-details.html", "bookings.html"];
  const currentPage = window.location.pathname.split("/").pop();

  if (protectedPage) {
    requireAuth();
  }

  updateNavbarAuthState();

  if (getToken()) {
    const user = await loadCurrentUser();

    if (ownerPages.includes(currentPage) && user && user.role !== "hotel_owner" && user.role !== "admin") {
      window.location.href = "hotels.html";
      return;
    }

    if (adminPages.includes(currentPage) && user && user.role !== "admin") {
      window.location.href = "hotels.html";
      return;
    }

    if (customerPages.includes(currentPage) && user && (user.role === "hotel_owner" || user.role === "admin")) {
      window.location.href = user.role === "admin" ? "admin-dashboard.html" : "owner-dashboard.html";
      return;
    }

    updateNavbarAuthState();
  }

  if (loginForm) {
    loginForm.addEventListener("submit", handleLogin);
  }

  if (signupForm) {
    signupForm.addEventListener("submit", handleSignup);
  }
});
