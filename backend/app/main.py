from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes import ai, admin, amenities, auth, bookings, coupons, documents, hotels, reviews, rooms, users

app = FastAPI(title="Hotel Management System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(hotels.router)
app.include_router(rooms.router)
app.include_router(admin.router)
app.include_router(bookings.router)
app.include_router(reviews.router)
app.include_router(amenities.router)
app.include_router(documents.router)
app.include_router(coupons.router)
app.include_router(ai.router)

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
