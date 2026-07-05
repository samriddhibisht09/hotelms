const API_BASE_URL = "http://127.0.0.1:8000";
const TOKEN_KEY = "staynestToken";
const USER_KEY = "staynestUser";

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function saveToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

function removeToken() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

function saveUser(user) {
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

function getSavedUser() {
  const user = localStorage.getItem(USER_KEY);
  return user ? JSON.parse(user) : null;
}

async function apiRequest(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...options.headers
  };

  if (options.auth) {
    const token = getToken();

    if (!token) {
      window.location.href = "login.html";
      throw new Error("Please login first.");
    }

    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers
  });

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : null;

  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      removeToken();
    }

    const message = data && data.detail ? data.detail : "Something went wrong. Please try again.";
    throw new Error(Array.isArray(message) ? message[0].msg : message);
  }

  return data;
}

function authenticatedRequest(path, options = {}) {
  return apiRequest(path, {
    ...options,
    auth: true
  });
}
