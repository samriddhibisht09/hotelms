# Hotel Management System

A hotel booking and management project built with FastAPI, PostgreSQL, SQLAlchemy, Alembic, JWT authentication, and a static HTML/CSS/JavaScript frontend.

## Structure

```text
hotel-management-system/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── db/
│   │   ├── main.py
│   │   ├── models.py
│   │   └── schemas.py
│   ├── alembic/
│   ├── alembic.ini
│   └── requirements.txt
├── frontend/
│   ├── assets/
│   ├── css/
│   ├── js/
│   └── *.html
├── docs/
└── main.py
```

## Backend Layout

- `backend/app/main.py`: FastAPI app setup, CORS, router registration, and frontend mount.
- `backend/app/api/routes/`: API endpoints grouped by feature.
- `backend/app/api/deps.py`: shared route dependencies and role checks.
- `backend/app/core/`: configuration and security utilities.
- `backend/app/db/`: database session and SQLAlchemy base.
- `backend/app/models.py`: SQLAlchemy database models.
- `backend/app/schemas.py`: Pydantic request/response schemas.
- `backend/alembic/`: database migration files.
- `uploads/`: ignored local storage for uploaded hotel documents.

The root `main.py` only re-exports the FastAPI app for compatibility with:

```powershell
uvicorn main:app --reload
```

You can also run the backend directly from the organized backend package:

```powershell
uvicorn backend.app.main:app --reload
```
