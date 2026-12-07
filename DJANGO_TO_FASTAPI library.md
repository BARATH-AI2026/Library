# Django 3.2 LTS + DRF to FastAPI + SQLAlchemy 2.x Migration Guide

This document is a complete, self-contained technical specification for migrating the **Library Management** backend (`library_django32/`) from **Django 3.2 LTS + Django REST Framework** to **FastAPI + SQLAlchemy 2.x + Pydantic v2** (`library_fastapi/`).

Every "Before" snippet is copied verbatim from `library_django32/`, and every "After" snippet is copied verbatim from the reference FastAPI implementation built and verified against Python `3.11.18`.

---

## 1. Overview and Goal

### 1.1 Source Stack vs Target Stack

| Component | Source Stack (`library_django32/`) | Target Stack (`library_fastapi/`) |
| :--- | :--- | :--- |
| **Python Runtime** | Python `3.11.18` | Python `3.11.18` |
| **Web Framework** | `Django==3.2.25` + `djangorestframework==3.14.0` | `fastapi==0.165.0` |
| **ASGI Server** | Django `runserver` (WSGI/ASGI) | `uvicorn==0.55.0` |
| **ORM / Database** | Django ORM + SQLite (`db.sqlite3`) | `SQLAlchemy==2.1.9` (sync `Session`) + SQLite (`db.sqlite3`) |
| **Validation / Serialization** | DRF `ModelSerializer` / `Serializer` | `pydantic==2.14.4` (`BaseModel`, v2) + `email-validator==2.4.0` |
| **API Docs / Swagger** | `drf-spectacular>=0.27.0` (`/api/docs/`, `/swagger/`) | Built-in FastAPI OpenAPI (`/docs`, `/redoc`, `/openapi.json`) |
| **Datetime Handling** | `pytz>=2021.3` + `USE_TZ = False` | Python stdlib `datetime.timezone.utc` (naive UTC) |
| **Migrations / Schema** | `library/migrations/0001_initial.py` | `Base.metadata.create_all(bind=engine)` on startup (no Alembic) |
| **Test Runner & Client** | `manage.py test` (`APITestCase`) | `pytest==9.2.0` + FastAPI `TestClient` (`httpx==0.29.0`) |
| **Auth / Permissions** | None (`AllowAny`) | None |

### 1.2 Scope

- **4 Models**: `Category`, `Book`, `Member`, `BorrowRecord` (mapped to the exact SQLite tables `library_category`, `library_book`, `library_member`, `library_borrowrecord`).
- **10 REST Endpoints** under `/api/`:
  1. `POST /api/books/`
  2. `GET /api/books/` (optional query params: `category`, `author`)
  3. `GET /api/books/{book_id}/`
  4. `PUT /api/books/{book_id}/`
  5. `DELETE /api/books/{book_id}/`
  6. `POST /api/members/`
  7. `GET /api/members/{member_id}/`
  8. `POST /api/borrow/`
  9. `POST /api/return/{borrow_id}/`
  10. `GET /api/borrow/overdue/`

### 1.3 Invariants (Behaviour That Must Stay Identical)

1. **URLs & HTTP Methods**: Exact same 10 endpoints under `/api/` WITH trailing slashes and identical HTTP methods.
2. **Status Codes**: `201` on create/borrow, `200` on list/get/update/return/overdue, `204` on delete, `400` on validation/business/uniqueness errors, `404` on missing resources.
3. **JSON Shape & Ordering**: Identical field names (`category`, `book`, `member` as integer IDs in JSON, matching SQLite columns `category_id`, `book_id`, `member_id`), identical field order, and plain JSON arrays on list endpoints (no pagination).
4. **Naive UTC Datetimes**: Django ran with `USE_TZ = False` and `TIME_ZONE = "UTC"`, emitting ISO 8601 strings without `"Z"` (e.g. `"2026-12-03T12:53:39.957738"`). FastAPI must store and serialize naive UTC `datetime` values without `"Z"`.
5. **DRF-Style Error Bodies**:
   - `404` -> `{"detail": "Not found."}`
   - Validation errors -> HTTP `400` (not FastAPI's default `422`) with DRF field-error dict shape, e.g. `{"title": ["This field is required."]}`.
   - Custom business/validator messages preserved word for word: `"total_copies must be non-negative."`, `"available_copies must be non-negative."`, `"No available copies left for this book."`, `"Book has already been returned."`.
   - Duplicate ISBN/email -> HTTP `400`: `{"isbn": ["Book with this ISBN already exists."]}` and `{"email": ["Member with this Email already exists."]}`.
   - Non-existent category ID -> HTTP `400`: `{"category": ["Invalid pk \"<id>\" - object does not exist."]}`.
6. **Database Schema Compatibility**: Existing table names (`library_category`, `library_book`, `library_member`, `library_borrowrecord`), column names (`id`, `category_id`, `book_id`, `member_id`), nullability, unique constraints, and composite index `(title, author)` must match Django so an existing `db.sqlite3` works with zero data migration. Fresh databases are created via `Base.metadata.create_all(bind=engine)`.
7. **Atomic Business Rules**:
   - Borrow decrements `book.available_copies` by 1, sets `due_date = borrowed_at + 14 days`, fails with `400` if `available_copies <= 0`, all inside a single database transaction.
   - Return sets `status = "returned"`, `returned_at = now`, increments `book.available_copies` by 1, fails with `400` if already returned, all inside a single database transaction.
   - Overdue list returns records where `status == "borrowed"`, `returned_at IS NULL`, and `due_date < now`, ordered by `due_date ASC`.

---

## 2. Source Project Inventory

| Source File (`library_django32/`) | Role | Disposition | Target File / Reason |
| :--- | :--- | :--- | :--- |
| `requirements.txt` | Pinned Django, DRF, `drf-spectacular`, `pytz` | **Replaced** | `library_fastapi/requirements.txt` |
| `README.md` | Setup and `curl` guide | **Replaced** | `library_fastapi/README.md` |
| `manage.py` | Django CLI entry point | **Dropped** | Replaced by `uvicorn app.main:app`, `python seed.py`, and `pytest`. |
| `config/__init__.py` | Config package marker | **Dropped** | Replaced by `app/__init__.py`. |
| `config/wsgi.py` | WSGI entry point | **Dropped** | FastAPI is ASGI-native and served directly by Uvicorn. |
| `config/asgi.py` | Django ASGI entry point | **Dropped** | FastAPI `app` in `app/main.py` is the ASGI application. |
| `config/settings.py` | Django settings (`DATABASES`, `INSTALLED_APPS`, `REST_FRAMEWORK`, `SPECTACULAR_SETTINGS`, `USE_TZ`) | **Dropped / Split** | Database config moved to `app/database.py`; FastAPI app & exception config moved to `app/main.py`. Django `admin`, `auth`, `sessions`, `messages`, `staticfiles`, and `CSRF` middleware are not needed. |
| `config/urls.py` | Root URL routing (`/admin/`, `/api/schema/`, `/api/docs/`, `/swagger/`, `/api/`) | **Replaced** | `app/main.py` mounts `library_router`; FastAPI natively serves `/docs`, `/redoc`, `/openapi.json`; `/admin/` is dropped. |
| `library/__init__.py` | Legacy `default_app_config` | **Dropped** | Django `AppConfig` mechanism does not exist in FastAPI. |
| `library/apps.py` | `LibraryConfig` app definition | **Dropped** | No Django app registry in FastAPI. |
| `library/admin.py` | Django Admin registrations | **Dropped** | Scope excludes admin UI; API-only service. |
| `library/migrations/0001_initial.py` | Django initial schema migration | **Dropped** | Replaced by SQLAlchemy `Base.metadata.create_all(bind=engine)` on startup (no Alembic). |
| `library/models.py` | Datetime helpers + 4 Django ORM models | **Migrated (Split)** | Datetime helpers -> `app/utils.py`; SQLAlchemy models -> `app/models.py`. |
| `library/serializers.py` | DRF serializers + field validators | **Migrated** | Pydantic v2 schemas -> `app/schemas.py`. |
| `library/views.py` | DRF views + business logic + `@extend_schema` | **Migrated** | FastAPI path operations -> `app/routes.py`. |
| `library/urls.py` | `/api/` route table | **Migrated** | `APIRouter(prefix="/api")` in `app/routes.py`. |
| `library/tests.py` | 6 `APITestCase` integration tests | **Migrated** | `tests/test_api.py` using `pytest` + `TestClient`. |
| `db.sqlite3` (runtime DB) | SQLite database file | **Replaced (Not Committed)** | Do not rely on a committed `db.sqlite3`; `seed.py` creates and populates a fresh database. |

*(Django's internal `django_migrations`, `django_content_type`, `django_admin_log`, `django_session`, and `auth_*` tables are dropped because the FastAPI service has no admin, sessions, or auth.)*

---

## 3. Endpoint Contract

| Method | Django URL Pattern (`library/urls.py`) | FastAPI Path | Request Body | Success Status & Body | Error Cases (Status & Body) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `url(r"^books/$", ...)` | `/api/books/` | `{"title": str, "author": str, "isbn": str, "category": int\|null, "total_copies": int, "available_copies": int, "is_active": bool\|null}` | `201` `BookOut` JSON | `400` validation error (`{"field": ["..."]}`), invalid category (`{"category": ["Invalid pk \"999\" - object does not exist."]}`), duplicate ISBN (`{"isbn": ["Book with this ISBN already exists."]}`) |
| `GET` | `url(r"^books/$", ...)` | `/api/books/` | None (optional query: `?category=...&author=...`) | `200` `BookOut[]` (ordered by `id` asc) | None |
| `GET` | `url(r"^books/(?P<pk>\d+)/$", ...)` | `/api/books/{book_id}/` | None | `200` `BookOut` JSON | `404` `{"detail": "Not found."}` |
| `PUT` | `url(r"^books/(?P<pk>\d+)/$", ...)` | `/api/books/{book_id}/` | Same as `POST /api/books/` (`category` defaults `null`, `is_active` defaults `true`) | `200` `BookOut` JSON | `404` `{"detail": "Not found."}`; `400` validation / invalid category / duplicate ISBN on another book |
| `DELETE` | `url(r"^books/(?P<pk>\d+)/$", ...)` | `/api/books/{book_id}/` | None | `204` Empty body | `404` `{"detail": "Not found."}` |
| `POST` | `url(r"^members/$", ...)` | `/api/members/` | `{"full_name": str, "email": str, "phone": str}` | `201` `MemberOut` JSON | `400` validation (`{"email": ["Enter a valid email address."]}` / blank / required), duplicate email (`{"email": ["Member with this Email already exists."]}`) |
| `GET` | `url(r"^members/(?P<pk>\d+)/$", ...)` | `/api/members/{member_id}/` | None | `200` `MemberOut` JSON | `404` `{"detail": "Not found."}` |
| `POST` | `url(r"^borrow/$", ...)` | `/api/borrow/` | `{"book_id": int, "member_id": int}` | `201` `BorrowRecordOut` JSON | `404` missing book or member (`{"detail": "Not found."}`); `400` no copies (`{"detail": "No available copies left for this book."}`); `400` validation (`{"book_id": ["A valid integer is required."]}`) |
| `POST` | `url(r"^return/(?P<borrow_id>\d+)/$", ...)` | `/api/return/{borrow_id}/` | None (or `{}`) | `200` `BorrowRecordOut` JSON | `404` missing borrow record (`{"detail": "Not found."}`); `400` already returned (`{"detail": "Book has already been returned."}`) |
| `GET` | `url(r"^borrow/overdue/$", ...)` | `/api/borrow/overdue/` | None | `200` `BorrowRecordOut[]` (ordered by `due_date` asc) | None |

---

## 4. Concept Mapping Table

| Django / DRF Concept | FastAPI / SQLAlchemy / Pydantic Equivalent |
| :--- | :--- |
| `urlpatterns` + `url(r"^...$", View.as_view())` | `APIRouter(prefix="/api")` + `@router.get(...)` / `@router.post(...)` |
| `generics.ListCreateAPIView` / `RetrieveUpdateDestroyAPIView` / `CreateAPIView` / `RetrieveAPIView` / `ListAPIView` | Explicit FastAPI path operation functions with `Depends(get_db)` and `response_model=...` |
| `APIView` (`BorrowBookView`, `ReturnBookView`) | `@router.post("/borrow/")` and `@router.post("/return/{borrow_id}/")` |
| `serializers.ModelSerializer` / `serializers.Serializer` | `pydantic.BaseModel` subclasses with `model_config = ConfigDict(from_attributes=True)` |
| `validate_<field>(self, value)` on serializer | `@field_validator("<field>")` `@classmethod` raising `ValueError(...)` |
| `get_object_or_404(Model, pk=id)` | `obj = db.get(Model, id)` followed by `if obj is None: raise HTTPException(status_code=404, detail="Not found.")` |
| `with transaction.atomic():` | `with db.begin():` (before any query on the session) + `db.flush()` + `db.refresh(obj)` after commit |
| `config/settings.py` (`DATABASES`, `REST_FRAMEWORK`) | `app/database.py` (`create_engine`, `SessionLocal`) + `app/main.py` (exception handlers, `lifespan`) |
| `models.Model` | `class Base(DeclarativeBase)` + `Mapped[...]` / `mapped_column(...)` |
| `models.ForeignKey(..., on_delete=models.SET_NULL)` | `mapped_column(Integer, ForeignKey("library_category.id", ondelete="SET NULL"), nullable=True, index=True)` + `relationship(...)` |
| `models.ForeignKey(..., on_delete=models.CASCADE)` | `mapped_column(Integer, ForeignKey("library_book.id", ondelete="CASCADE"), nullable=False, index=True)` + `relationship(..., passive_deletes=True)` |
| Auto `id` (`AutoField`) | `id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)` |
| `default=timezone.now` | `default=now_naive_utc` (callable passed without parentheses) |
| `Meta.ordering = ["id"]` | `.order_by(Model.id.asc())` in queries |
| `Meta.index_together = [("title", "author")]` | `__table_args__ = (Index("library_book_title_author_idx", "title", "author"),)` |

---

## 5. Model Migration

### 5.1 `Category`

**Before (Django — `library/models.py`):**
```python
class Category(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
        verbose_name=_("Name"),
    )

    class Meta:
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")
        ordering = ["id"]

    def __str__(self):
        return force_text(self.name)
```

**After (SQLAlchemy 2.x — `app/models.py`):**
```python
class Category(Base):
    __tablename__ = "library_category"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    books: Mapped[List["Book"]] = relationship("Book", back_populates="category")
```

| Field / Column | Django Definition | SQLAlchemy Definition | Notes |
| :--- | :--- | :--- | :--- |
| `id` | Implicit `AutoField` | `Integer, primary_key=True, autoincrement=True` | Matches SQLite `integer NOT NULL PRIMARY KEY AUTOINCREMENT` |
| `name` | `CharField(max_length=100, unique=True)` | `String(100), unique=True, nullable=False` | Unique index preserved |

### 5.2 `Book`

**Before (Django — `library/models.py`):**
```python
class Book(models.Model):
    title = models.CharField(max_length=200, verbose_name=_("Title"))
    author = models.CharField(max_length=150, verbose_name=_("Author"))
    isbn = models.CharField(max_length=20, unique=True, verbose_name=_("ISBN"))
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="books",
        verbose_name=_("Category"),
    )
    total_copies = models.IntegerField(verbose_name=_("Total Copies"))
    available_copies = models.IntegerField(verbose_name=_("Available Copies"))
    is_active = models.NullBooleanField(
        default=True,
        verbose_name=_("Is Active"),
    )
    created_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Created At"),
    )

    class Meta:
        verbose_name = _("Book")
        verbose_name_plural = _("Books")
        index_together = [("title", "author")]
        ordering = ["id"]

    def __str__(self):
        return force_text("{title} by {author}".format(title=self.title, author=self.author))
```

**After (SQLAlchemy 2.x — `app/models.py`):**
```python
class Book(Base):
    __tablename__ = "library_book"
    __table_args__ = (
        Index("library_book_title_author_idx", "title", "author"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    author: Mapped[str] = mapped_column(String(150), nullable=False)
    isbn: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    category_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("library_category.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    total_copies: Mapped[int] = mapped_column(Integer, nullable=False)
    available_copies: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)

    category: Mapped[Optional["Category"]] = relationship("Category", back_populates="books")
    borrow_records: Mapped[List["BorrowRecord"]] = relationship(
        "BorrowRecord",
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
```

| Field / Column | Django Definition | SQLAlchemy Definition | Notes |
| :--- | :--- | :--- | :--- |
| `id` | Implicit `AutoField` | `Integer, primary_key=True, autoincrement=True` | PK |
| `title` | `CharField(max_length=200)` | `String(200), nullable=False` | Indexed with `author` |
| `author` | `CharField(max_length=150)` | `String(150), nullable=False` | Indexed with `title` |
| `isbn` | `CharField(max_length=20, unique=True)` | `String(20), unique=True, nullable=False` | Unique constraint |
| `category_id` | `ForeignKey(Category, null=True, on_delete=SET_NULL)` | `ForeignKey("library_category.id", ondelete="SET NULL"), nullable=True, index=True` | Exposed as `category` in `BookOut` via `validation_alias="category_id"` |
| `total_copies` | `IntegerField()` | `Integer, nullable=False` | Validated `>= 0` in Pydantic |
| `available_copies` | `IntegerField()` | `Integer, nullable=False` | Validated `>= 0` in Pydantic |
| `is_active` | `NullBooleanField(default=True)` | `Boolean, nullable=True, default=True` | Preserves `True`/`False`/`None` |
| `created_at` | `DateTimeField(default=timezone.now)` | `DateTime, nullable=False, default=now_naive_utc` | Naive UTC |
| Composite Index | `index_together = [("title", "author")]` | `Index("library_book_title_author_idx", "title", "author")` | Matches index columns |

### 5.3 `Member`

**Before (Django — `library/models.py`):**
```python
class Member(models.Model):
    full_name = models.CharField(max_length=150, verbose_name=_("Full Name"))
    email = models.EmailField(unique=True, verbose_name=_("Email"))
    phone = models.CharField(max_length=20, verbose_name=_("Phone"))
    joined_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Joined At"),
    )

    class Meta:
        verbose_name = _("Member")
        verbose_name_plural = _("Members")
        ordering = ["id"]

    def __str__(self):
        return force_text("{name} ({email})".format(name=self.full_name, email=self.email))
```

**After (SQLAlchemy 2.x — `app/models.py`):**
```python
class Member(Base):
    __tablename__ = "library_member"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)

    borrow_records: Mapped[List["BorrowRecord"]] = relationship(
        "BorrowRecord",
        back_populates="member",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
```

| Field / Column | Django Definition | SQLAlchemy Definition | Notes |
| :--- | :--- | :--- | :--- |
| `id` | Implicit `AutoField` | `Integer, primary_key=True, autoincrement=True` | PK |
| `full_name` | `CharField(max_length=150)` | `String(150), nullable=False` | Required, non-blank |
| `email` | `EmailField(unique=True)` | `String(254), unique=True, nullable=False` | Django `EmailField` defaults to `max_length=254` |
| `phone` | `CharField(max_length=20)` | `String(20), nullable=False` | Required, non-blank |
| `joined_at` | `DateTimeField(default=timezone.now)` | `DateTime, nullable=False, default=now_naive_utc` | Naive UTC |

### 5.4 `BorrowRecord`

**Before (Django — `library/models.py`):**
```python
class BorrowRecord(models.Model):
    STATUS_BORROWED = "borrowed"
    STATUS_RETURNED = "returned"
    STATUS_CHOICES = [
        (STATUS_BORROWED, _("Borrowed")),
        (STATUS_RETURNED, _("Returned")),
    ]

    book = models.ForeignKey(
        Book,
        on_delete=models.CASCADE,
        related_name="borrow_records",
        verbose_name=_("Book"),
    )
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name="borrow_records",
        verbose_name=_("Member"),
    )
    borrowed_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Borrowed At"),
    )
    due_date = models.DateTimeField(verbose_name=_("Due Date"))
    returned_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Returned At"),
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_BORROWED,
        verbose_name=_("Status"),
    )

    class Meta:
        verbose_name = _("Borrow Record")
        verbose_name_plural = _("Borrow Records")
        ordering = ["id"]

    def __str__(self):
        return force_text(
            "Borrow #{id}: {book} -> {member} [{status}]".format(
                id=self.id,
                book=self.book.title,
                member=self.member.full_name,
                status=self.status,
            )
        )
```

**After (SQLAlchemy 2.x — `app/models.py`):**
```python
class BorrowRecord(Base):
    __tablename__ = "library_borrowrecord"

    STATUS_BORROWED = "borrowed"
    STATUS_RETURNED = "returned"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("library_book.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    member_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("library_member.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    borrowed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)
    due_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_BORROWED)

    book: Mapped["Book"] = relationship("Book", back_populates="borrow_records")
    member: Mapped["Member"] = relationship("Member", back_populates="borrow_records")
```

| Field / Column | Django Definition | SQLAlchemy Definition | Notes |
| :--- | :--- | :--- | :--- |
| `id` | Implicit `AutoField` | `Integer, primary_key=True, autoincrement=True` | PK |
| `book_id` | `ForeignKey(Book, on_delete=CASCADE)` | `ForeignKey("library_book.id", ondelete="CASCADE"), nullable=False, index=True` | Exposed as `book` in `BorrowRecordOut` |
| `member_id` | `ForeignKey(Member, on_delete=CASCADE)` | `ForeignKey("library_member.id", ondelete="CASCADE"), nullable=False, index=True` | Exposed as `member` in `BorrowRecordOut` |
| `borrowed_at` | `DateTimeField(default=timezone.now)` | `DateTime, nullable=False, default=now_naive_utc` | Naive UTC |
| `due_date` | `DateTimeField()` | `DateTime, nullable=False` | `borrowed_at + 14 days` |
| `returned_at` | `DateTimeField(null=True, blank=True)` | `DateTime, nullable=True` | Null until returned |
| `status` | `CharField(max_length=20, default="borrowed")` | `String(20), nullable=False, default=STATUS_BORROWED` | `"borrowed"` or `"returned"` |

---

## 6. Full Code: Before and After

### 6.1 Before (`library_django32/`)

#### `library_django32/requirements.txt`
```text
Django==3.2.25
djangorestframework==3.14.0
drf-spectacular>=0.27.0
pytz>=2021.3
```

#### `library_django32/manage.py`
```python
#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
```

#### `library_django32/config/__init__.py`
```python
# config package
```

#### `library_django32/config/wsgi.py`
```python
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()
```

#### `library_django32/config/asgi.py`
```python
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_asgi_application()
```

#### `library_django32/config/settings.py`
```python
import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-insecure-library-legacy-32-key-for-testing-only"

DEBUG = True

ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "library",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BASE_DIR / "db.sqlite3"),
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_L10N = True

USE_TZ = False

STATIC_URL = "/static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")

STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"
DEFAULT_FILE_STORAGE = "django.core.files.storage.FileSystemStorage"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Library Management API",
    "DESCRIPTION": "REST API for managing books, members, borrowing, and returns.",
    "VERSION": "1.0.0",
}
```

#### `library_django32/config/urls.py`
```python
from django.conf.urls import include, url
from django.contrib import admin
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    url(r"^admin/", admin.site.urls),
    url(r"^api/schema/$", SpectacularAPIView.as_view(), name="schema"),
    url(r"^api/docs/$", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    url(r"^swagger/$", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui-alias"),
    url(r"^api/", include("library.urls")),
]
```

#### `library_django32/library/__init__.py`
```python
default_app_config = "library.apps.LibraryConfig"
```

#### `library_django32/library/apps.py`
```python
from django.apps import AppConfig


class LibraryConfig(AppConfig):
    name = "library"
    verbose_name = "Library Management"
```

#### `library_django32/library/admin.py`
```python
from django.contrib import admin
from library.models import Book, BorrowRecord, Category, Member


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "author", "isbn", "available_copies", "is_active")


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "email", "phone", "joined_at")


@admin.register(BorrowRecord)
class BorrowRecordAdmin(admin.ModelAdmin):
    list_display = ("id", "book", "member", "status", "due_date", "returned_at")
```

#### `library_django32/library/models.py`
```python
from datetime import datetime, timedelta
import pytz
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.encoding import force_text
from django.utils.timezone import utc
from django.utils.translation import ugettext_lazy as _


def get_aware_utc_now():
    """Return an aware UTC datetime using django.utils.timezone.utc and pytz."""
    aware_utc = datetime.utcnow().replace(tzinfo=utc)
    target_tz = pytz.timezone(settings.TIME_ZONE)
    return aware_utc.astimezone(target_tz)


def normalize_datetime_for_db(dt):
    """Convert aware datetime to naive when USE_TZ is False (Django 3.2 default)."""
    if not settings.USE_TZ and dt.tzinfo is not None:
        return dt.astimezone(utc).replace(tzinfo=None)
    return dt


def compute_due_date(borrowed_dt=None, days=14):
    """Compute due date 14 days from borrow timestamp."""
    base = borrowed_dt if borrowed_dt is not None else get_aware_utc_now()
    if base.tzinfo is None:
        base = pytz.UTC.localize(base)
    return normalize_datetime_for_db(base + timedelta(days=days))


class Category(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
        verbose_name=_("Name"),
    )

    class Meta:
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")
        ordering = ["id"]

    def __str__(self):
        return force_text(self.name)


class Book(models.Model):
    title = models.CharField(max_length=200, verbose_name=_("Title"))
    author = models.CharField(max_length=150, verbose_name=_("Author"))
    isbn = models.CharField(max_length=20, unique=True, verbose_name=_("ISBN"))
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="books",
        verbose_name=_("Category"),
    )
    total_copies = models.IntegerField(verbose_name=_("Total Copies"))
    available_copies = models.IntegerField(verbose_name=_("Available Copies"))
    is_active = models.NullBooleanField(
        default=True,
        verbose_name=_("Is Active"),
    )
    created_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Created At"),
    )

    class Meta:
        verbose_name = _("Book")
        verbose_name_plural = _("Books")
        index_together = [("title", "author")]
        ordering = ["id"]

    def __str__(self):
        return force_text("{title} by {author}".format(title=self.title, author=self.author))


class Member(models.Model):
    full_name = models.CharField(max_length=150, verbose_name=_("Full Name"))
    email = models.EmailField(unique=True, verbose_name=_("Email"))
    phone = models.CharField(max_length=20, verbose_name=_("Phone"))
    joined_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Joined At"),
    )

    class Meta:
        verbose_name = _("Member")
        verbose_name_plural = _("Members")
        ordering = ["id"]

    def __str__(self):
        return force_text("{name} ({email})".format(name=self.full_name, email=self.email))


class BorrowRecord(models.Model):
    STATUS_BORROWED = "borrowed"
    STATUS_RETURNED = "returned"
    STATUS_CHOICES = [
        (STATUS_BORROWED, _("Borrowed")),
        (STATUS_RETURNED, _("Returned")),
    ]

    book = models.ForeignKey(
        Book,
        on_delete=models.CASCADE,
        related_name="borrow_records",
        verbose_name=_("Book"),
    )
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name="borrow_records",
        verbose_name=_("Member"),
    )
    borrowed_at = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Borrowed At"),
    )
    due_date = models.DateTimeField(verbose_name=_("Due Date"))
    returned_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Returned At"),
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_BORROWED,
        verbose_name=_("Status"),
    )

    class Meta:
        verbose_name = _("Borrow Record")
        verbose_name_plural = _("Borrow Records")
        ordering = ["id"]

    def __str__(self):
        return force_text(
            "Borrow #{id}: {book} -> {member} [{status}]".format(
                id=self.id,
                book=self.book.title,
                member=self.member.full_name,
                status=self.status,
            )
        )
```

#### `library_django32/library/serializers.py`
```python
from rest_framework import serializers
from library.models import Book, BorrowRecord, Category, Member


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class BookSerializer(serializers.ModelSerializer):
    class Meta:
        model = Book
        fields = [
            "id",
            "title",
            "author",
            "isbn",
            "category",
            "total_copies",
            "available_copies",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_total_copies(self, value):
        if value < 0:
            raise serializers.ValidationError("total_copies must be non-negative.")
        return value

    def validate_available_copies(self, value):
        if value < 0:
            raise serializers.ValidationError("available_copies must be non-negative.")
        return value


class MemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = Member
        fields = ["id", "full_name", "email", "phone", "joined_at"]
        read_only_fields = ["id", "joined_at"]


class BorrowRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = BorrowRecord
        fields = [
            "id",
            "book",
            "member",
            "borrowed_at",
            "due_date",
            "returned_at",
            "status",
        ]
        read_only_fields = fields


class BorrowRequestSerializer(serializers.Serializer):
    book_id = serializers.IntegerField()
    member_id = serializers.IntegerField()
```

#### `library_django32/library/views.py`
```python
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_text
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from library.models import (
    Book,
    BorrowRecord,
    Member,
    compute_due_date,
    get_aware_utc_now,
    normalize_datetime_for_db,
)
from library.serializers import (
    BookSerializer,
    BorrowRecordSerializer,
    BorrowRequestSerializer,
    MemberSerializer,
)


class BookListCreateView(generics.ListCreateAPIView):
    serializer_class = BookSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="category",
                type=str,
                required=False,
                description="Filter by category ID or partial category name.",
            ),
            OpenApiParameter(
                name="author",
                type=str,
                required=False,
                description="Filter by partial author name.",
            ),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = Book.objects.all().order_by("id")
        category_param = self.request.query_params.get("category")
        author_param = self.request.query_params.get("author")

        if category_param:
            category_text = force_text(category_param).strip()
            if category_text.isdigit():
                queryset = queryset.filter(category_id=int(category_text))
            else:
                queryset = queryset.filter(category__name__icontains=category_text)

        if author_param:
            author_text = force_text(author_param).strip()
            queryset = queryset.filter(author__icontains=author_text)

        return queryset


class BookDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Book.objects.all()
    serializer_class = BookSerializer


class MemberCreateView(generics.CreateAPIView):
    queryset = Member.objects.all()
    serializer_class = MemberSerializer


class MemberDetailView(generics.RetrieveAPIView):
    queryset = Member.objects.all()
    serializer_class = MemberSerializer


class BorrowBookView(APIView):
    @extend_schema(
        request=BorrowRequestSerializer,
        responses={201: BorrowRecordSerializer},
    )
    def post(self, request):
        serializer = BorrowRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        book_id = serializer.validated_data["book_id"]
        member_id = serializer.validated_data["member_id"]

        with transaction.atomic():
            book = get_object_or_404(Book, pk=book_id)
            member = get_object_or_404(Member, pk=member_id)

            if book.available_copies <= 0:
                return Response(
                    {"detail": "No available copies left for this book."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now_dt = normalize_datetime_for_db(get_aware_utc_now())
            due_dt = compute_due_date(borrowed_dt=now_dt, days=14)

            book.available_copies -= 1
            book.save(update_fields=["available_copies"])

            borrow_record = BorrowRecord.objects.create(
                book=book,
                member=member,
                borrowed_at=now_dt,
                due_date=due_dt,
                status=BorrowRecord.STATUS_BORROWED,
            )

        output = BorrowRecordSerializer(borrow_record)
        return Response(output.data, status=status.HTTP_201_CREATED)


class ReturnBookView(APIView):
    @extend_schema(
        request=None,
        responses={200: BorrowRecordSerializer},
    )
    def post(self, request, borrow_id):
        with transaction.atomic():
            borrow_record = get_object_or_404(BorrowRecord, pk=borrow_id)

            if borrow_record.status == BorrowRecord.STATUS_RETURNED:
                return Response(
                    {"detail": "Book has already been returned."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now_dt = normalize_datetime_for_db(get_aware_utc_now())
            borrow_record.status = BorrowRecord.STATUS_RETURNED
            borrow_record.returned_at = now_dt
            borrow_record.save(update_fields=["status", "returned_at"])

            book = borrow_record.book
            book.available_copies += 1
            book.save(update_fields=["available_copies"])

        output = BorrowRecordSerializer(borrow_record)
        return Response(output.data, status=status.HTTP_200_OK)


class OverdueBorrowListView(generics.ListAPIView):
    serializer_class = BorrowRecordSerializer

    def get_queryset(self):
        now_dt = normalize_datetime_for_db(get_aware_utc_now())
        return BorrowRecord.objects.filter(
            status=BorrowRecord.STATUS_BORROWED,
            returned_at__isnull=True,
            due_date__lt=now_dt,
        ).order_by("due_date")
```

#### `library_django32/library/urls.py`
```python
from django.conf.urls import url
from library.views import (
    BookDetailView,
    BookListCreateView,
    BorrowBookView,
    MemberCreateView,
    MemberDetailView,
    OverdueBorrowListView,
    ReturnBookView,
)

urlpatterns = [
    url(r"^books/$", BookListCreateView.as_view(), name="book-list-create"),
    url(r"^books/(?P<pk>\d+)/$", BookDetailView.as_view(), name="book-detail"),
    url(r"^members/$", MemberCreateView.as_view(), name="member-create"),
    url(r"^members/(?P<pk>\d+)/$", MemberDetailView.as_view(), name="member-detail"),
    url(r"^borrow/$", BorrowBookView.as_view(), name="borrow-book"),
    url(r"^return/(?P<borrow_id>\d+)/$", ReturnBookView.as_view(), name="return-book"),
    url(r"^borrow/overdue/$", OverdueBorrowListView.as_view(), name="borrow-overdue"),
]
```

#### `library_django32/library/migrations/0001_initial.py`
```python
# Generated by Django 3.2.25 on 2026-12-03 17:31

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Book',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=200, verbose_name='Title')),
                ('author', models.CharField(max_length=150, verbose_name='Author')),
                ('isbn', models.CharField(max_length=20, unique=True, verbose_name='ISBN')),
                ('total_copies', models.IntegerField(verbose_name='Total Copies')),
                ('available_copies', models.IntegerField(verbose_name='Available Copies')),
                ('is_active', models.NullBooleanField(default=True, verbose_name='Is Active')),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Created At')),
            ],
            options={
                'verbose_name': 'Book',
                'verbose_name_plural': 'Books',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='Category',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, unique=True, verbose_name='Name')),
            ],
            options={
                'verbose_name': 'Category',
                'verbose_name_plural': 'Categories',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='Member',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('full_name', models.CharField(max_length=150, verbose_name='Full Name')),
                ('email', models.EmailField(max_length=254, unique=True, verbose_name='Email')),
                ('phone', models.CharField(max_length=20, verbose_name='Phone')),
                ('joined_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Joined At')),
            ],
            options={
                'verbose_name': 'Member',
                'verbose_name_plural': 'Members',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='BorrowRecord',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('borrowed_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Borrowed At')),
                ('due_date', models.DateTimeField(verbose_name='Due Date')),
                ('returned_at', models.DateTimeField(blank=True, null=True, verbose_name='Returned At')),
                ('status', models.CharField(choices=[('borrowed', 'Borrowed'), ('returned', 'Returned')], default='borrowed', max_length=20, verbose_name='Status')),
                ('book', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='borrow_records', to='library.book', verbose_name='Book')),
                ('member', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='borrow_records', to='library.member', verbose_name='Member')),
            ],
            options={
                'verbose_name': 'Borrow Record',
                'verbose_name_plural': 'Borrow Records',
                'ordering': ['id'],
            },
        ),
        migrations.AddField(
            model_name='book',
            name='category',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='books', to='library.category', verbose_name='Category'),
        ),
        migrations.AlterIndexTogether(
            name='book',
            index_together={('title', 'author')},
        ),
    ]
```

#### `library_django32/library/tests.py`
```python
from datetime import timedelta
from rest_framework import status
from rest_framework.test import APITestCase

from library.models import (
    Book,
    BorrowRecord,
    Category,
    Member,
    get_aware_utc_now,
    normalize_datetime_for_db,
)


class LibraryAPITests(APITestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Computer Science")
        self.book = Book.objects.create(
            title="Clean Code",
            author="Robert C. Martin",
            isbn="9780132350884",
            category=self.category,
            total_copies=2,
            available_copies=2,
            is_active=True,
        )
        self.member = Member.objects.create(
            full_name="Alice Johnson",
            email="alice@example.com",
            phone="9876543210",
        )

    def test_create_book(self):
        payload = {
            "title": "Design Patterns",
            "author": "Erich Gamma",
            "isbn": "9780201633610",
            "category": self.category.id,
            "total_copies": 3,
            "available_copies": 3,
            "is_active": True,
        }
        res = self.client.post("/api/books/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["title"], "Design Patterns")
        self.assertEqual(Book.objects.count(), 2)

    def test_list_and_filter_books(self):
        Book.objects.create(
            title="Dune",
            author="Frank Herbert",
            isbn="9780441172719",
            category=None,
            total_copies=1,
            available_copies=1,
            is_active=None,
        )
        res_all = self.client.get("/api/books/")
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_all.data), 2)

        res_cat = self.client.get("/api/books/?category={}".format(self.category.id))
        self.assertEqual(res_cat.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_cat.data), 1)

        res_author = self.client.get("/api/books/?author=Herbert")
        self.assertEqual(res_author.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_author.data), 1)

    def test_get_update_delete_book(self):
        # GET
        res_get = self.client.get("/api/books/{}/".format(self.book.id))
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertEqual(res_get.data["isbn"], "9780132350884")

        res_404 = self.client.get("/api/books/99999/")
        self.assertEqual(res_404.status_code, status.HTTP_404_NOT_FOUND)

        # PUT
        update_payload = {
            "title": "Clean Code (2nd Ed)",
            "author": "Robert C. Martin",
            "isbn": "9780132350884",
            "category": self.category.id,
            "total_copies": 5,
            "available_copies": 5,
            "is_active": True,
        }
        res_put = self.client.put("/api/books/{}/".format(self.book.id), update_payload, format="json")
        self.assertEqual(res_put.status_code, status.HTTP_200_OK)
        self.assertEqual(res_put.data["title"], "Clean Code (2nd Ed)")

        # DELETE
        res_del = self.client.delete("/api/books/{}/".format(self.book.id))
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        res_del_404 = self.client.delete("/api/books/{}/".format(self.book.id))
        self.assertEqual(res_del_404.status_code, status.HTTP_404_NOT_FOUND)

    def test_register_and_get_member(self):
        res_create = self.client.post(
            "/api/members/",
            {
                "full_name": "Bob Smith",
                "email": "bob@example.com",
                "phone": "9123456789",
            },
            format="json",
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        member_id = res_create.data["id"]

        res_get = self.client.get("/api/members/{}/".format(member_id))
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertEqual(res_get.data["email"], "bob@example.com")

        res_404 = self.client.get("/api/members/99999/")
        self.assertEqual(res_404.status_code, status.HTTP_404_NOT_FOUND)

    def test_borrow_and_return_book(self):
        # Borrow 1st copy
        res_borrow = self.client.post(
            "/api/borrow/",
            {"book_id": self.book.id, "member_id": self.member.id},
            format="json",
        )
        self.assertEqual(res_borrow.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_borrow.data["status"], "borrowed")
        borrow_id = res_borrow.data["id"]

        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)

        # Borrow 2nd copy
        res_borrow2 = self.client.post(
            "/api/borrow/",
            {"book_id": self.book.id, "member_id": self.member.id},
            format="json",
        )
        self.assertEqual(res_borrow2.status_code, status.HTTP_201_CREATED)

        # Borrow when 0 copies left -> 400
        res_borrow_empty = self.client.post(
            "/api/borrow/",
            {"book_id": self.book.id, "member_id": self.member.id},
            format="json",
        )
        self.assertEqual(res_borrow_empty.status_code, status.HTTP_400_BAD_REQUEST)

        # Return book -> 200
        res_return = self.client.post("/api/return/{}/".format(borrow_id), {}, format="json")
        self.assertEqual(res_return.status_code, status.HTTP_200_OK)
        self.assertEqual(res_return.data["status"], "returned")
        self.assertIsNotNone(res_return.data["returned_at"])

        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)

        # Return already returned book -> 400
        res_return_again = self.client.post("/api/return/{}/".format(borrow_id), {}, format="json")
        self.assertEqual(res_return_again.status_code, status.HTTP_400_BAD_REQUEST)

        # Return missing borrow_id -> 404
        res_return_404 = self.client.post("/api/return/99999/", {}, format="json")
        self.assertEqual(res_return_404.status_code, status.HTTP_404_NOT_FOUND)

    def test_overdue_borrow_records(self):
        now_dt = normalize_datetime_for_db(get_aware_utc_now())
        overdue_record = BorrowRecord.objects.create(
            book=self.book,
            member=self.member,
            borrowed_at=now_dt - timedelta(days=20),
            due_date=now_dt - timedelta(days=6),
            status=BorrowRecord.STATUS_BORROWED,
        )
        # Active non-overdue record
        BorrowRecord.objects.create(
            book=self.book,
            member=self.member,
            borrowed_at=now_dt,
            due_date=now_dt + timedelta(days=14),
            status=BorrowRecord.STATUS_BORROWED,
        )
        # Returned overdue record (should NOT appear)
        BorrowRecord.objects.create(
            book=self.book,
            member=self.member,
            borrowed_at=now_dt - timedelta(days=25),
            due_date=now_dt - timedelta(days=10),
            returned_at=now_dt - timedelta(days=2),
            status=BorrowRecord.STATUS_RETURNED,
        )

        res = self.client.get("/api/borrow/overdue/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["id"], overdue_record.id)
```

#### `library_django32/README.md`
```markdown
# Library Management Backend (Django 3.2 LTS + DRF)

A small Library Management REST API built with **Django 3.2 LTS**, **Django REST Framework 3.14**, and **SQLite** (`db.sqlite3`).

## Setup & Run

```bash
cd library_django32
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Run tests:
```bash
python manage.py test
```

## Sample `curl` Commands (All 10 Endpoints)

### 1. Create a book (`POST /api/books/`)
```bash
curl -X POST http://127.0.0.1:8000/api/books/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Clean Code",
    "author": "Robert C. Martin",
    "isbn": "9780132350884",
    "category": null,
    "total_copies": 3,
    "available_copies": 3,
    "is_active": true
  }'
```

### 2. List / filter books (`GET /api/books/`)
```bash
curl -X GET "http://127.0.0.1:8000/api/books/?author=Martin"
```

### 3. Get one book (`GET /api/books/<id>/`)
```bash
curl -X GET http://127.0.0.1:8000/api/books/1/
```

### 4. Update a book (`PUT /api/books/<id>/`)
```bash
curl -X PUT http://127.0.0.1:8000/api/books/1/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Clean Code (Updated)",
    "author": "Robert C. Martin",
    "isbn": "9780132350884",
    "category": null,
    "total_copies": 5,
    "available_copies": 5,
    "is_active": true
  }'
```

### 5. Delete a book (`DELETE /api/books/<id>/`)
```bash
curl -X DELETE http://127.0.0.1:8000/api/books/1/ -i
```

### 6. Register a member (`POST /api/members/`)
```bash
curl -X POST http://127.0.0.1:8000/api/members/ \
  -H "Content-Type: application/json" \
  -d '{
    "full_name": "Alice Johnson",
    "email": "alice@example.com",
    "phone": "9876543210"
  }'
```

### 7. Get one member (`GET /api/members/<id>/`)
```bash
curl -X GET http://127.0.0.1:8000/api/members/1/
```

### 8. Borrow a book (`POST /api/borrow/`)
```bash
curl -X POST http://127.0.0.1:8000/api/borrow/ \
  -H "Content-Type: application/json" \
  -d '{
    "book_id": 1,
    "member_id": 1
  }'
```

### 9. Return a book (`POST /api/return/<borrow_id>/`)
```bash
curl -X POST http://127.0.0.1:8000/api/return/1/
```

### 10. List overdue borrow records (`GET /api/borrow/overdue/`)
```bash
curl -X GET http://127.0.0.1:8000/api/borrow/overdue/
```
```

---

### 6.2 After (`library_fastapi/`)

#### `library_fastapi/requirements.txt`
```text
fastapi==0.165.0
uvicorn==0.55.0
SQLAlchemy==2.1.9
pydantic==2.14.4
email-validator==2.4.0
pytest==9.2.0
httpx==0.29.0
```

#### `library_fastapi/app/__init__.py`
```python
# FastAPI Library Management application package.
```

#### `library_fastapi/app/database.py`
```python
import os
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "db.sqlite3"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
    if DATABASE_URL.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

#### `library_fastapi/app/utils.py`
```python
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional


def now_naive_utc() -> datetime:
    """Return current UTC datetime without tzinfo to match Django USE_TZ=False."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def compute_due_date(borrowed_dt: Optional[datetime] = None, days: int = 14) -> datetime:
    """Compute due date `days` days from borrow timestamp as naive UTC."""
    base = borrowed_dt if borrowed_dt is not None else now_naive_utc()
    if base.tzinfo is not None:
        base = base.astimezone(timezone.utc).replace(tzinfo=None)
    return base + timedelta(days=days)


class DRFValidationError(Exception):
    """Exception carrying a DRF-shaped field error dictionary for HTTP 400 responses."""

    def __init__(self, errors: Dict[str, List[str]]) -> None:
        self.errors = errors
        super().__init__(str(errors))
```

#### `library_fastapi/app/models.py`
```python
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils import now_naive_utc


class Category(Base):
    __tablename__ = "library_category"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    books: Mapped[List["Book"]] = relationship("Book", back_populates="category")


class Book(Base):
    __tablename__ = "library_book"
    __table_args__ = (
        Index("library_book_title_author_idx", "title", "author"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    author: Mapped[str] = mapped_column(String(150), nullable=False)
    isbn: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    category_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("library_category.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    total_copies: Mapped[int] = mapped_column(Integer, nullable=False)
    available_copies: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)

    category: Mapped[Optional["Category"]] = relationship("Category", back_populates="books")
    borrow_records: Mapped[List["BorrowRecord"]] = relationship(
        "BorrowRecord",
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Member(Base):
    __tablename__ = "library_member"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)

    borrow_records: Mapped[List["BorrowRecord"]] = relationship(
        "BorrowRecord",
        back_populates="member",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BorrowRecord(Base):
    __tablename__ = "library_borrowrecord"

    STATUS_BORROWED = "borrowed"
    STATUS_RETURNED = "returned"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("library_book.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    member_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("library_member.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    borrowed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_naive_utc)
    due_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_BORROWED)

    book: Mapped["Book"] = relationship("Book", back_populates="borrow_records")
    member: Mapped["Member"] = relationship("Member", back_populates="borrow_records")
```

#### `library_fastapi/app/schemas.py`
```python
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _validate_non_blank(value: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("This field may not be blank.")
    if len(cleaned) > max_length:
        raise ValueError(f"Ensure this field has no more than {max_length} characters.")
    return cleaned


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class BookBase(BaseModel):
    title: str
    author: str
    isbn: str
    category: Optional[int] = None
    total_copies: int
    available_copies: int
    is_active: Optional[bool] = True

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _validate_non_blank(value, 200)

    @field_validator("author")
    @classmethod
    def validate_author(cls, value: str) -> str:
        return _validate_non_blank(value, 150)

    @field_validator("isbn")
    @classmethod
    def validate_isbn(cls, value: str) -> str:
        return _validate_non_blank(value, 20)

    @field_validator("total_copies")
    @classmethod
    def validate_total_copies(cls, value: int) -> int:
        if value < 0:
            raise ValueError("total_copies must be non-negative.")
        return value

    @field_validator("available_copies")
    @classmethod
    def validate_available_copies(cls, value: int) -> int:
        if value < 0:
            raise ValueError("available_copies must be non-negative.")
        return value


class BookCreate(BookBase):
    pass


class BookUpdate(BookBase):
    pass


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str
    isbn: str
    category: Optional[int] = Field(default=None, validation_alias="category_id")
    total_copies: int
    available_copies: int
    is_active: Optional[bool]
    created_at: datetime


class MemberCreate(BaseModel):
    full_name: str
    email: EmailStr
    phone: str

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        return _validate_non_blank(value, 150)

    @field_validator("email")
    @classmethod
    def validate_email_length(cls, value: EmailStr) -> EmailStr:
        if len(str(value)) > 254:
            raise ValueError("Ensure this field has no more than 254 characters.")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return _validate_non_blank(value, 20)


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str
    joined_at: datetime


class BorrowRequest(BaseModel):
    book_id: int
    member_id: int


class BorrowRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    book: int = Field(validation_alias="book_id")
    member: int = Field(validation_alias="member_id")
    borrowed_at: datetime
    due_date: datetime
    returned_at: Optional[datetime]
    status: str
```

#### `library_fastapi/app/routes.py`
```python
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Book, BorrowRecord, Category, Member
from app.schemas import (
    BookCreate,
    BookOut,
    BookUpdate,
    BorrowRecordOut,
    BorrowRequest,
    MemberCreate,
    MemberOut,
)
from app.utils import DRFValidationError, compute_due_date, now_naive_utc

router = APIRouter(prefix="/api", tags=["library"])


def _validate_book_relations_and_uniqueness(
    db: Session,
    category_id: Optional[int],
    isbn: str,
    exclude_book_id: Optional[int] = None,
) -> None:
    errors = {}
    if category_id is not None and db.get(Category, category_id) is None:
        errors["category"] = [f'Invalid pk "{category_id}" - object does not exist.']

    isbn_stmt = select(Book).where(Book.isbn == isbn)
    if exclude_book_id is not None:
        isbn_stmt = isbn_stmt.where(Book.id != exclude_book_id)
    if db.scalar(isbn_stmt) is not None:
        errors["isbn"] = ["Book with this ISBN already exists."]

    if errors:
        raise DRFValidationError(errors)


@router.post("/books/", response_model=BookOut, status_code=status.HTTP_201_CREATED)
def create_book(payload: BookCreate, db: Session = Depends(get_db)) -> Book:
    _validate_book_relations_and_uniqueness(db, payload.category, payload.isbn)

    book = Book(
        title=payload.title,
        author=payload.author,
        isbn=payload.isbn,
        category_id=payload.category,
        total_copies=payload.total_copies,
        available_copies=payload.available_copies,
        is_active=payload.is_active,
        created_at=now_naive_utc(),
    )
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DRFValidationError({"isbn": ["Book with this ISBN already exists."]})
    db.refresh(book)
    return book


@router.get("/books/", response_model=List[BookOut], status_code=status.HTTP_200_OK)
def list_books(
    category: Optional[str] = Query(default=None),
    author: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[Book]:
    stmt = select(Book).order_by(Book.id.asc())

    if category:
        category_text = category.strip()
        if category_text.isdigit():
            stmt = stmt.where(Book.category_id == int(category_text))
        else:
            stmt = stmt.join(Book.category).where(Category.name.ilike(f"%{category_text}%"))

    if author:
        author_text = author.strip()
        stmt = stmt.where(Book.author.ilike(f"%{author_text}%"))

    return list(db.scalars(stmt).all())


@router.get("/books/{book_id}/", response_model=BookOut, status_code=status.HTTP_200_OK)
def get_book(book_id: int, db: Session = Depends(get_db)) -> Book:
    book = db.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    return book


@router.put("/books/{book_id}/", response_model=BookOut, status_code=status.HTTP_200_OK)
def update_book(book_id: int, payload: BookUpdate, db: Session = Depends(get_db)) -> Book:
    book = db.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

    _validate_book_relations_and_uniqueness(
        db,
        payload.category,
        payload.isbn,
        exclude_book_id=book_id,
    )

    book.title = payload.title
    book.author = payload.author
    book.isbn = payload.isbn
    book.category_id = payload.category
    book.total_copies = payload.total_copies
    book.available_copies = payload.available_copies
    book.is_active = payload.is_active

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DRFValidationError({"isbn": ["Book with this ISBN already exists."]})
    db.refresh(book)
    return book


@router.delete("/books/{book_id}/", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, db: Session = Depends(get_db)) -> Response:
    book = db.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    db.delete(book)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/members/", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def create_member(payload: MemberCreate, db: Session = Depends(get_db)) -> Member:
    if db.scalar(select(Member).where(Member.email == str(payload.email))) is not None:
        raise DRFValidationError({"email": ["Member with this Email already exists."]})

    member = Member(
        full_name=payload.full_name,
        email=str(payload.email),
        phone=payload.phone,
        joined_at=now_naive_utc(),
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DRFValidationError({"email": ["Member with this Email already exists."]})
    db.refresh(member)
    return member


@router.get("/members/{member_id}/", response_model=MemberOut, status_code=status.HTTP_200_OK)
def get_member(member_id: int, db: Session = Depends(get_db)) -> Member:
    member = db.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    return member


@router.post("/borrow/", response_model=BorrowRecordOut, status_code=status.HTTP_201_CREATED)
def borrow_book(payload: BorrowRequest, db: Session = Depends(get_db)) -> BorrowRecord:
    with db.begin():
        book = db.get(Book, payload.book_id)
        if book is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

        member = db.get(Member, payload.member_id)
        if member is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

        if book.available_copies <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No available copies left for this book.",
            )

        now_dt = now_naive_utc()
        due_dt = compute_due_date(borrowed_dt=now_dt, days=14)

        book.available_copies -= 1

        borrow_record = BorrowRecord(
            book_id=book.id,
            member_id=member.id,
            borrowed_at=now_dt,
            due_date=due_dt,
            returned_at=None,
            status=BorrowRecord.STATUS_BORROWED,
        )
        db.add(borrow_record)
        db.flush()

    db.refresh(borrow_record)
    return borrow_record


@router.post("/return/{borrow_id}/", response_model=BorrowRecordOut, status_code=status.HTTP_200_OK)
def return_book(borrow_id: int, db: Session = Depends(get_db)) -> BorrowRecord:
    with db.begin():
        borrow_record = db.get(BorrowRecord, borrow_id)
        if borrow_record is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

        if borrow_record.status == BorrowRecord.STATUS_RETURNED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Book has already been returned.",
            )

        now_dt = now_naive_utc()
        borrow_record.status = BorrowRecord.STATUS_RETURNED
        borrow_record.returned_at = now_dt

        book = db.get(Book, borrow_record.book_id)
        if book is not None:
            book.available_copies += 1

        db.flush()

    db.refresh(borrow_record)
    return borrow_record


@router.get("/borrow/overdue/", response_model=List[BorrowRecordOut], status_code=status.HTTP_200_OK)
def list_overdue_borrows(db: Session = Depends(get_db)) -> List[BorrowRecord]:
    now_dt = now_naive_utc()
    stmt = (
        select(BorrowRecord)
        .where(
            BorrowRecord.status == BorrowRecord.STATUS_BORROWED,
            BorrowRecord.returned_at.is_(None),
            BorrowRecord.due_date < now_dt,
        )
        .order_by(BorrowRecord.due_date.asc())
    )
    return list(db.scalars(stmt).all())
```

#### `library_fastapi/app/main.py`
```python
from contextlib import asynccontextmanager
from typing import Dict, List

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import Base, engine
from app.routes import router as library_router
from app.utils import DRFValidationError


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


def _format_pydantic_error(err: dict) -> tuple[str, str]:
    loc = err.get("loc", ())
    err_type = err.get("type", "")
    msg = err.get("msg", "Invalid value.")
    ctx = err.get("ctx") or {}

    if len(loc) >= 2 and loc[0] in ("body", "query", "path"):
        field = str(loc[1])
    elif loc:
        field = str(loc[-1])
    else:
        field = "non_field_errors"

    if field == "body" and err_type == "missing":
        return "non_field_errors", "Invalid data. Expected a dictionary, but got NoneType."

    if err_type == "missing":
        return field, "This field is required."
    if err_type in ("int_parsing", "int_type"):
        return field, "A valid integer is required."
    if err_type in ("bool_parsing", "bool_type"):
        return field, "Must be a valid boolean."
    if err_type == "string_type":
        if err.get("input") is None:
            return field, "This field may not be null."
        return field, "Not a valid string."
    if err_type == "string_too_short":
        return field, "This field may not be blank."
    if err_type == "string_too_long":
        max_len = ctx.get("max_length")
        return field, f"Ensure this field has no more than {max_len} characters."
    if field == "email" and ("email" in msg.lower() or err_type == "value_error"):
        return field, "Enter a valid email address."
    if msg.startswith("Value error, "):
        return field, msg[len("Value error, "):]

    return field, msg


app = FastAPI(
    title="Library Management API",
    description="FastAPI + SQLAlchemy migration of the Library Management REST API.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def drf_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors: Dict[str, List[str]] = {}
    for err in exc.errors():
        field, message = _format_pydantic_error(err)
        errors.setdefault(field, [])
        if message not in errors[field]:
            errors[field].append(message)
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=errors)


@app.exception_handler(DRFValidationError)
async def drf_domain_validation_handler(
    request: Request,
    exc: DRFValidationError,
) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=exc.errors)


@app.exception_handler(StarletteHTTPException)
async def drf_http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    detail = exc.detail
    if exc.status_code == status.HTTP_404_NOT_FOUND and detail == "Not Found":
        detail = "Not found."
    return JSONResponse(status_code=exc.status_code, content={"detail": detail})


app.include_router(library_router)
```

#### `library_fastapi/seed.py`
```python
from datetime import timedelta

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import Book, BorrowRecord, Category, Member
from app.utils import compute_due_date, now_naive_utc


def seed_database() -> None:
    """Create tables if needed and insert sample library records idempotently."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.scalar(select(Category).limit(1)) is not None:
            print("Database already seeded; skipping.")
            return

        cs = Category(name="Computer Science")
        fiction = Category(name="Science Fiction")
        db.add_all([cs, fiction])
        db.flush()

        now_dt = now_naive_utc()

        clean_code = Book(
            title="Clean Code",
            author="Robert C. Martin",
            isbn="9780132350884",
            category_id=cs.id,
            total_copies=3,
            available_copies=2,
            is_active=True,
            created_at=now_dt,
        )
        design_patterns = Book(
            title="Design Patterns",
            author="Erich Gamma",
            isbn="9780201633610",
            category_id=cs.id,
            total_copies=2,
            available_copies=2,
            is_active=True,
            created_at=now_dt,
        )
        dune = Book(
            title="Dune",
            author="Frank Herbert",
            isbn="9780441172719",
            category_id=fiction.id,
            total_copies=1,
            available_copies=0,
            is_active=True,
            created_at=now_dt,
        )
        db.add_all([clean_code, design_patterns, dune])
        db.flush()

        alice = Member(
            full_name="Alice Johnson",
            email="alice@example.com",
            phone="9876543210",
            joined_at=now_dt,
        )
        bob = Member(
            full_name="Bob Smith",
            email="bob@example.com",
            phone="9123456789",
            joined_at=now_dt,
        )
        db.add_all([alice, bob])
        db.flush()

        active_borrow = BorrowRecord(
            book_id=clean_code.id,
            member_id=alice.id,
            borrowed_at=now_dt,
            due_date=compute_due_date(borrowed_dt=now_dt, days=14),
            returned_at=None,
            status=BorrowRecord.STATUS_BORROWED,
        )
        overdue_borrow = BorrowRecord(
            book_id=dune.id,
            member_id=bob.id,
            borrowed_at=now_dt - timedelta(days=20),
            due_date=now_dt - timedelta(days=6),
            returned_at=None,
            status=BorrowRecord.STATUS_BORROWED,
        )
        db.add_all([active_borrow, overdue_borrow])
        db.commit()
        print("Seeded sample categories, books, members, and borrow records.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
```

#### `library_fastapi/tests/test_api.py`
```python
import os
from datetime import timedelta

# Prevent app.database from creating a disk db.sqlite3 file during pytest collection.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Book, BorrowRecord, Category, Member
from app.utils import now_naive_utc


@pytest.fixture()
def test_context():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    db = TestingSessionLocal()
    category = Category(name="Computer Science")
    db.add(category)
    db.flush()

    book = Book(
        title="Clean Code",
        author="Robert C. Martin",
        isbn="9780132350884",
        category_id=category.id,
        total_copies=2,
        available_copies=2,
        is_active=True,
    )
    member = Member(
        full_name="Alice Johnson",
        email="alice@example.com",
        phone="9876543210",
    )
    db.add_all([book, member])
    db.commit()
    db.refresh(category)
    db.refresh(book)
    db.refresh(member)

    with TestClient(app) as client:
        yield {
            "client": client,
            "db": db,
            "session_factory": TestingSessionLocal,
            "category": category,
            "book": book,
            "member": member,
        }

    db.close()
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_create_book(test_context):
    client = test_context["client"]
    db = test_context["db"]
    category = test_context["category"]

    payload = {
        "title": "Design Patterns",
        "author": "Erich Gamma",
        "isbn": "9780201633610",
        "category": category.id,
        "total_copies": 3,
        "available_copies": 3,
        "is_active": True,
    }
    res = client.post("/api/books/", json=payload)
    assert res.status_code == 201
    assert res.json()["title"] == "Design Patterns"
    assert db.query(Book).count() == 2


def test_list_and_filter_books(test_context):
    client = test_context["client"]
    db = test_context["db"]
    category = test_context["category"]

    db.add(
        Book(
            title="Dune",
            author="Frank Herbert",
            isbn="9780441172719",
            category_id=None,
            total_copies=1,
            available_copies=1,
            is_active=None,
        )
    )
    db.commit()

    res_all = client.get("/api/books/")
    assert res_all.status_code == 200
    assert len(res_all.json()) == 2

    res_cat = client.get(f"/api/books/?category={category.id}")
    assert res_cat.status_code == 200
    assert len(res_cat.json()) == 1

    res_author = client.get("/api/books/?author=Herbert")
    assert res_author.status_code == 200
    assert len(res_author.json()) == 1


def test_get_update_delete_book(test_context):
    client = test_context["client"]
    book = test_context["book"]
    category = test_context["category"]

    # GET
    res_get = client.get(f"/api/books/{book.id}/")
    assert res_get.status_code == 200
    assert res_get.json()["isbn"] == "9780132350884"

    res_404 = client.get("/api/books/99999/")
    assert res_404.status_code == 404

    # PUT
    update_payload = {
        "title": "Clean Code (2nd Ed)",
        "author": "Robert C. Martin",
        "isbn": "9780132350884",
        "category": category.id,
        "total_copies": 5,
        "available_copies": 5,
        "is_active": True,
    }
    res_put = client.put(f"/api/books/{book.id}/", json=update_payload)
    assert res_put.status_code == 200
    assert res_put.json()["title"] == "Clean Code (2nd Ed)"

    # DELETE
    res_del = client.delete(f"/api/books/{book.id}/")
    assert res_del.status_code == 204

    res_del_404 = client.delete(f"/api/books/{book.id}/")
    assert res_del_404.status_code == 404


def test_register_and_get_member(test_context):
    client = test_context["client"]

    res_create = client.post(
        "/api/members/",
        json={
            "full_name": "Bob Smith",
            "email": "bob@example.com",
            "phone": "9123456789",
        },
    )
    assert res_create.status_code == 201
    member_id = res_create.json()["id"]

    res_get = client.get(f"/api/members/{member_id}/")
    assert res_get.status_code == 200
    assert res_get.json()["email"] == "bob@example.com"

    res_404 = client.get("/api/members/99999/")
    assert res_404.status_code == 404


def test_borrow_and_return_book(test_context):
    client = test_context["client"]
    db = test_context["db"]
    book = test_context["book"]
    member = test_context["member"]

    # Borrow 1st copy
    res_borrow = client.post(
        "/api/borrow/",
        json={"book_id": book.id, "member_id": member.id},
    )
    assert res_borrow.status_code == 201
    assert res_borrow.json()["status"] == "borrowed"
    borrow_id = res_borrow.json()["id"]

    db.expire_all()
    assert db.get(Book, book.id).available_copies == 1

    # Borrow 2nd copy
    res_borrow2 = client.post(
        "/api/borrow/",
        json={"book_id": book.id, "member_id": member.id},
    )
    assert res_borrow2.status_code == 201

    # Borrow when 0 copies left -> 400
    res_borrow_empty = client.post(
        "/api/borrow/",
        json={"book_id": book.id, "member_id": member.id},
    )
    assert res_borrow_empty.status_code == 400

    # Return book -> 200
    res_return = client.post(f"/api/return/{borrow_id}/", json={})
    assert res_return.status_code == 200
    assert res_return.json()["status"] == "returned"
    assert res_return.json()["returned_at"] is not None

    db.expire_all()
    assert db.get(Book, book.id).available_copies == 1

    # Return already returned book -> 400
    res_return_again = client.post(f"/api/return/{borrow_id}/", json={})
    assert res_return_again.status_code == 400

    # Return missing borrow_id -> 404
    res_return_404 = client.post("/api/return/99999/", json={})
    assert res_return_404.status_code == 404


def test_overdue_borrow_records(test_context):
    client = test_context["client"]
    db = test_context["db"]
    book = test_context["book"]
    member = test_context["member"]

    now_dt = now_naive_utc()
    overdue_record = BorrowRecord(
        book_id=book.id,
        member_id=member.id,
        borrowed_at=now_dt - timedelta(days=20),
        due_date=now_dt - timedelta(days=6),
        status=BorrowRecord.STATUS_BORROWED,
    )
    # Active non-overdue record
    active_record = BorrowRecord(
        book_id=book.id,
        member_id=member.id,
        borrowed_at=now_dt,
        due_date=now_dt + timedelta(days=14),
        status=BorrowRecord.STATUS_BORROWED,
    )
    # Returned overdue record (should NOT appear)
    returned_record = BorrowRecord(
        book_id=book.id,
        member_id=member.id,
        borrowed_at=now_dt - timedelta(days=25),
        due_date=now_dt - timedelta(days=10),
        returned_at=now_dt - timedelta(days=2),
        status=BorrowRecord.STATUS_RETURNED,
    )
    db.add_all([overdue_record, active_record, returned_record])
    db.commit()
    db.refresh(overdue_record)

    res = client.get("/api/borrow/overdue/")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["id"] == overdue_record.id
```

#### `library_fastapi/README.md`
```markdown
# Library Management Backend (FastAPI + SQLAlchemy 2.x)

A Library Management REST API migrated from Django 3.2 + DRF to **FastAPI**, **SQLAlchemy 2.x**, **Pydantic v2**, and **SQLite** (`db.sqlite3`).

## Setup & Run

```bash
cd library_fastapi
pip install -r requirements.txt
python seed.py
uvicorn app.main:app --reload
```

Interactive Swagger UI is built in at `http://127.0.0.1:8000/docs`.

Run tests:
```bash
python -m pytest -v
```

## Sample `curl` Commands (All 10 Endpoints)

### 1. Create a book (`POST /api/books/`)
```bash
curl -X POST http://127.0.0.1:8000/api/books/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Clean Code",
    "author": "Robert C. Martin",
    "isbn": "9780132350884",
    "category": null,
    "total_copies": 3,
    "available_copies": 3,
    "is_active": true
  }'
```

### 2. List / filter books (`GET /api/books/`)
```bash
curl -X GET "http://127.0.0.1:8000/api/books/?author=Martin"
```

### 3. Get one book (`GET /api/books/<id>/`)
```bash
curl -X GET http://127.0.0.1:8000/api/books/1/
```

### 4. Update a book (`PUT /api/books/<id>/`)
```bash
curl -X PUT http://127.0.0.1:8000/api/books/1/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Clean Code (Updated)",
    "author": "Robert C. Martin",
    "isbn": "9780132350884",
    "category": null,
    "total_copies": 5,
    "available_copies": 5,
    "is_active": true
  }'
```

### 5. Delete a book (`DELETE /api/books/<id>/`)
```bash
curl -X DELETE http://127.0.0.1:8000/api/books/1/ -i
```

### 6. Register a member (`POST /api/members/`)
```bash
curl -X POST http://127.0.0.1:8000/api/members/ \
  -H "Content-Type: application/json" \
  -d '{
    "full_name": "Alice Johnson",
    "email": "alice@example.com",
    "phone": "9876543210"
  }'
```

### 7. Get one member (`GET /api/members/<id>/`)
```bash
curl -X GET http://127.0.0.1:8000/api/members/1/
```

### 8. Borrow a book (`POST /api/borrow/`)
```bash
curl -X POST http://127.0.0.1:8000/api/borrow/ \
  -H "Content-Type: application/json" \
  -d '{
    "book_id": 1,
    "member_id": 1
  }'
```

### 9. Return a book (`POST /api/return/<borrow_id>/`)
```bash
curl -X POST http://127.0.0.1:8000/api/return/1/
```

### 10. List overdue borrow records (`GET /api/borrow/overdue/`)
```bash
curl -X GET http://127.0.0.1:8000/api/borrow/overdue/
```
```

---

## 7. Error Handling and Validation Details

### 7.1 Why HTTP `400` Instead of FastAPI's Default `422`

FastAPI returns `422 Unprocessable Entity` with `{"detail": [{"loc": ..., "msg": ..., "type": ...}]}` on Pydantic `RequestValidationError`. DRF returns `400 Bad Request` with `{"field_name": ["error message"]}`. To preserve the exact API contract for existing clients, `app/main.py` registers three exception handlers:

1. **`drf_validation_exception_handler` (`RequestValidationError`)**: Maps Pydantic v2 error entries to HTTP `400` and `{"field": ["message"]}`:
   - `missing` -> `"This field is required."`
   - `int_parsing` / `int_type` -> `"A valid integer is required."`
   - `bool_parsing` / `bool_type` -> `"Must be a valid boolean."`
   - `string_type` (with `None`) -> `"This field may not be null."`
   - `ValueError(...)` raised in `@field_validator` -> Pydantic prepends `"Value error, "`, which `_format_pydantic_error` strips so `"total_copies must be non-negative."`, `"available_copies must be non-negative."`, `"This field may not be blank."`, and `"Ensure this field has no more than N characters."` appear verbatim.
   - `EmailStr` validation errors -> `"Enter a valid email address."`
2. **`drf_domain_validation_handler` (`DRFValidationError`)**: Raised by route-level database checks (unique ISBN, unique email, invalid foreign key) and returns HTTP `400` with the exact dictionary.
3. **`drf_http_exception_handler` (`StarletteHTTPException`)**: Ensures `404` responses (both manual `HTTPException(404, detail="Not found.")` and FastAPI router `"Not Found"`) return `{"detail": "Not found."}`, and domain `400` errors (`"No available copies left for this book."`, `"Book has already been returned."`) return `{"detail": "..."}`.

### 7.2 Unique-Constraint and Invalid Foreign-Key Handling

- **Duplicate ISBN / Email**: `_validate_book_relations_and_uniqueness` (and `create_member`) performs an explicit `SELECT` check before insert/update and also catches `sqlalchemy.exc.IntegrityError` around `db.commit()` (rolling back and raising `DRFValidationError`) to handle concurrent requests safely:
  - `POST / PUT /api/books/` -> `400` `{"isbn": ["Book with this ISBN already exists."]}`
  - `POST /api/members/` -> `400` `{"email": ["Member with this Email already exists."]}`
- **PUT excluding self**: `update_book` passes `exclude_book_id=book_id` (`Book.id != book_id`) so updating a book while keeping its own ISBN succeeds.
- **Invalid Foreign Key (`category`)**: When `payload.category is not None`, `_validate_book_relations_and_uniqueness` checks `db.get(Category, category_id)` and raises `400` `{"category": [f'Invalid pk "{category_id}" - object does not exist.']}` instead of letting SQLite throw a 500 `IntegrityError` under `PRAGMA foreign_keys=ON`.

---

## 8. Datetime Handling

### 8.1 Why Naive UTC Without `"Z"`

Django ran with `USE_TZ = False` and `TIME_ZONE = "UTC"`, storing naive `DATETIME` text in SQLite and serializing timestamps without a `"Z"` or `+00:00` suffix (e.g. `"2026-12-03T12:53:39.957738"`).

In Pydantic v2:
- An **aware** `datetime` (`tzinfo=timezone.utc`) serializes with `"Z"` (e.g. `"2026-12-03T12:53:39.957738Z"`), breaking strict string parity.
- A **naive** `datetime` (`tzinfo=None`) serializes without `"Z"`, matching DRF output identically.

### 8.2 Helper Functions & SQLite Storage

`app/utils.py` defines:
- `now_naive_utc()`: `datetime.now(timezone.utc).replace(tzinfo=None)` — avoids Python 3.12's deprecation of `datetime.utcnow()` while producing a naive UTC `datetime`.
- `compute_due_date(borrowed_dt=None, days=14)`: normalizes any aware timestamp to naive UTC and adds `timedelta(days=days)`.

SQLAlchemy `DateTime` columns (`created_at`, `joined_at`, `borrowed_at`, `due_date`, `returned_at`) omit `timezone=True` and use `default=now_naive_utc`. SQLite stores them as standard ISO-formatted naive UTC strings (`YYYY-MM-DD HH:MM:SS.ffffff`), fully compatible with rows created by Django.

---

## 9. Test Migration

All 6 Django `APITestCase` tests map 1-to-1 to `pytest` functions in `tests/test_api.py` using FastAPI's `TestClient` and a per-test in-memory SQLite engine (`sqlite:///:memory:` + `StaticPool` + `PRAGMA foreign_keys=ON`) overridden via `app.dependency_overrides[get_db]`. Setting `os.environ["DATABASE_URL"] = "sqlite:///:memory:"` before importing `app.main` ensures zero `.sqlite3` files are created on disk during test runs.

| # | Django Test (`library/tests.py`) | Pytest Test (`tests/test_api.py`) | What Changed |
| :--- | :--- | :--- | :--- |
| 1 | `LibraryAPITests.test_create_book` | `test_create_book(test_context)` | `self.client.post(..., format="json")` -> `client.post(..., json=...)`; `Book.objects.count()` -> `db.query(Book).count()` |
| 2 | `LibraryAPITests.test_list_and_filter_books` | `test_list_and_filter_books(test_context)` | `res.data` -> `res.json()`; `Book.objects.create(...)` -> `db.add(Book(...)); db.commit()` |
| 3 | `LibraryAPITests.test_get_update_delete_book` | `test_get_update_delete_book(test_context)` | Same assertions for `GET`, `404`, `PUT`, `DELETE` (`204`), and second `DELETE` (`404`) |
| 4 | `LibraryAPITests.test_register_and_get_member` | `test_register_and_get_member(test_context)` | `self.client.post/get` -> `client.post/get`; `res.data` -> `res.json()` |
| 5 | `LibraryAPITests.test_borrow_and_return_book` | `test_borrow_and_return_book(test_context)` | `self.book.refresh_from_db()` -> `db.expire_all(); db.get(Book, book.id)` |
| 6 | `LibraryAPITests.test_overdue_borrow_records` | `test_overdue_borrow_records(test_context)` | `normalize_datetime_for_db(get_aware_utc_now())` -> `now_naive_utc()` |

---

## 10. Seed Script

Do **not** commit `db.sqlite3`. Populate a fresh database using `seed.py` (which creates tables via `Base.metadata.create_all(bind=engine)` and inserts 2 categories, 3 books, 2 members, 1 active borrow record, and 1 overdue borrow record idempotently).

**Windows (PowerShell):**
```powershell
cd library_fastapi
.\.venv\Scripts\python.exe seed.py
```

**Linux / macOS (bash):**
```bash
cd library_fastapi
./.venv/bin/python seed.py
```

Expected output (first run):
```text
Seeded sample categories, books, members, and borrow records.
```

Expected output (subsequent runs):
```text
Database already seeded; skipping.
```

---

## 11. Step-by-Step Agent Execution Plan

Execute these steps from the parent directory containing `library_django32/`:

### Step 1: Create project skeleton and virtual environment
**Windows (PowerShell):**
```powershell
New-Item -ItemType Directory -Force -Path library_fastapi\app, library_fastapi\tests | Out-Null
python -m venv library_fastapi\.venv
```
**Linux / macOS (bash):**
```bash
mkdir -p library_fastapi/app library_fastapi/tests
python3 -m venv library_fastapi/.venv
```
Write `library_fastapi/requirements.txt`, then install dependencies:
- Windows: `.\library_fastapi\.venv\Scripts\python.exe -m pip install -r library_fastapi\requirements.txt`
- Linux/macOS: `./library_fastapi/.venv/bin/python -m pip install -r library_fastapi/requirements.txt`

**Checkpoint 1**: Verify Python 3.11 and installed packages (`fastapi==0.165.0`, `uvicorn==0.55.0`, `SQLAlchemy==2.1.9`, `pydantic==2.14.4`, `email-validator==2.4.0`, `pytest==9.2.0`, `httpx==0.29.0`).

### Step 2: Create `app/__init__.py`, `app/database.py`, and `app/utils.py`
Write the exact code from Section 6.2 for these three files.

**Checkpoint 2**: Run inside `library_fastapi/`:
```bash
python -c "from app.database import Base, engine; from app.utils import now_naive_utc; print(now_naive_utc())"
```
Expected: prints a naive UTC timestamp with no `tzinfo` (e.g. `2026-12-03 12:53:39.123456`).

### Step 3: Create `app/models.py`
Write the exact code from Section 6.2 for `app/models.py`.

**Checkpoint 3**: Run inside `library_fastapi/`:
```bash
python -c "from app.database import Base; import app.models; print(sorted(Base.metadata.tables.keys()))"
```
Expected output:
```text
['library_book', 'library_borrowrecord', 'library_category', 'library_member']
```

### Step 4: Create `app/schemas.py`
Write the exact code from Section 6.2 for `app/schemas.py`.

**Checkpoint 4**: Run inside `library_fastapi/`:
```bash
python -c "from app.schemas import BookCreate, BookOut, MemberCreate, BorrowRecordOut; print('Schemas OK')"
```
Expected output: `Schemas OK`.

### Step 5: Create `app/routes.py` and `app/main.py`
Write the exact code from Section 6.2 for `app/routes.py` and `app/main.py`.

**Checkpoint 5**: Run inside `library_fastapi/`:
```bash
python -c "from app.main import app; print([r.path for r in app.routes if r.path.startswith('/api')])"
```
Expected: lists all `/api/books/`, `/api/books/{book_id}/`, `/api/members/`, `/api/members/{member_id}/`, `/api/borrow/`, `/api/return/{borrow_id}/`, `/api/borrow/overdue/`.

### Step 6: Create `tests/test_api.py`, `seed.py`, and `README.md`
Write the exact code from Section 6.2 for `tests/test_api.py`, `seed.py`, and `README.md`.

**Checkpoint 6**: Run `python -m pytest -v` inside `library_fastapi/` and confirm `6 passed`. Then run `python seed.py` and start `uvicorn app.main:app --port 8000`.

---

## 12. Verification Checklist

### (a) Automated `pytest` Suite

Run inside `library_fastapi/`:
```bash
python -m pytest -v
```
Expected output:
```text
tests/test_api.py::test_create_book PASSED                               [ 16%]
tests/test_api.py::test_list_and_filter_books PASSED                     [ 33%]
tests/test_api.py::test_get_update_delete_book PASSED                    [ 50%]
tests/test_api.py::test_register_and_get_member PASSED                   [ 66%]
tests/test_api.py::test_borrow_and_return_book PASSED                    [ 83%]
tests/test_api.py::test_overdue_borrow_records PASSED                    [100%]
======================== 6 passed in ...s =========================
```

### (b) `curl` Verification Table (All 10 Endpoints on FastAPI)

Assume a fresh database started via `uvicorn app.main:app --port 8000` (without pre-seeded rows, or adjust IDs accordingly):

| # | Command | Expected Status & JSON |
| :--- | :--- | :--- |
| 1 | `curl -s -i -X POST http://127.0.0.1:8000/api/books/ -H "Content-Type: application/json" -d '{"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":1,"available_copies":1,"is_active":true}'` | `201 Created` `{"id":1,"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":1,"available_copies":1,"is_active":true,"created_at":"..."}` |
| 2 | `curl -s -i "http://127.0.0.1:8000/api/books/?author=Martin"` | `200 OK` `[{"id":1,...}]` |
| 3 | `curl -s -i http://127.0.0.1:8000/api/books/1/` | `200 OK` `{"id":1,...}` |
| 4 | `curl -s -i -X PUT http://127.0.0.1:8000/api/books/1/ -H "Content-Type: application/json" -d '{"title":"Clean Code (2nd Ed)","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":1,"available_copies":1,"is_active":true}'` | `200 OK` `{"id":1,"title":"Clean Code (2nd Ed)",...}` |
| 5 | `curl -s -i -X POST http://127.0.0.1:8000/api/members/ -H "Content-Type: application/json" -d '{"full_name":"Alice Johnson","email":"alice@example.com","phone":"9876543210"}'` | `201 Created` `{"id":1,"full_name":"Alice Johnson","email":"alice@example.com","phone":"9876543210","joined_at":"..."}` |
| 6 | `curl -s -i http://127.0.0.1:8000/api/members/1/` | `200 OK` `{"id":1,...}` |
| 7 | `curl -s -i -X POST http://127.0.0.1:8000/api/borrow/ -H "Content-Type: application/json" -d '{"book_id":1,"member_id":1}'` | `201 Created` `{"id":1,"book":1,"member":1,"borrowed_at":"...","due_date":"...","returned_at":null,"status":"borrowed"}` |
| 8 | `curl -s -i http://127.0.0.1:8000/api/borrow/overdue/` | `200 OK` `[]` (or list of overdue records if seeded with past `due_date`) |
| 9 | `curl -s -i -X POST http://127.0.0.1:8000/api/return/1/` | `200 OK` `{"id":1,"book":1,"member":1,"borrowed_at":"...","due_date":"...","returned_at":"...","status":"returned"}` |
| 10 | `curl -s -i -X DELETE http://127.0.0.1:8000/api/books/1/` | `204 No Content` (empty body) |

### (c) Error-Case Checks

| Case | Request | Expected Status & Body |
| :--- | :--- | :--- |
| Validation (missing fields) | `POST /api/books/` with `{}` | `400` `{"title":["This field is required."],"author":["This field is required."],"isbn":["This field is required."],"total_copies":["This field is required."],"available_copies":["This field is required."]}` |
| Validation (negative copies) | `POST /api/books/` with `total_copies: -1` | `400` `{"total_copies":["total_copies must be non-negative."]}` |
| Invalid category FK | `POST /api/books/` with `category: 999` | `400` `{"category":["Invalid pk \"999\" - object does not exist."]}` |
| Duplicate ISBN | `POST /api/books/` with existing `isbn` | `400` `{"isbn":["Book with this ISBN already exists."]}` |
| Duplicate Email | `POST /api/members/` with existing `email` | `400` `{"email":["Member with this Email already exists."]}` |
| No copies left | `POST /api/borrow/` when `available_copies == 0` | `400` `{"detail":"No available copies left for this book."}` |
| Already returned | `POST /api/return/{id}/` when already returned | `400` `{"detail":"Book has already been returned."}` |
| Missing book / member / borrow | `GET /api/books/99999/`, `GET /api/members/99999/`, `POST /api/return/99999/` | `404` `{"detail":"Not found."}` |

### (d) Automated Parity Script (`parity_check.py`)

> **WARNING**: This script deletes `db.sqlite3` inside the target `library_django32/` and `library_fastapi/` directories to guarantee a clean comparison. Save and run it temporarily outside the repo against **copies** of both folders—never against a database containing real data.

```python
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

DJANGO_PORT = 8001
FASTAPI_PORT = 8002
DJANGO_BASE = f"http://127.0.0.1:{DJANGO_PORT}"
FASTAPI_BASE = f"http://127.0.0.1:{FASTAPI_PORT}"

NAIVE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$")
TIMESTAMP_KEYS = {"created_at", "joined_at", "borrowed_at", "due_date", "returned_at"}


def request_json(base_url: str, method: str, path: str, payload=None):
    url = f"{base_url}{path}"
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            body = json.loads(raw) if raw else None
            return resp.status, body
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        body = json.loads(raw) if raw else None
        return exc.code, body


def wait_for_server(base_url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            code, _ = request_json(base_url, "GET", "/api/books/")
            if code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"Server at {base_url} did not start within {timeout}s")


def normalize_value(val, key=None):
    if isinstance(val, dict):
        return {k: normalize_value(v, k) for k, v in val.items()}
    if isinstance(val, list):
        return [normalize_value(item) for item in val]
    if key in TIMESTAMP_KEYS and isinstance(val, str):
        assert NAIVE_ISO_RE.match(val), f"Expected naive ISO datetime without Z for {key}, got {val!r}"
        return "<TIMESTAMP>"
    return val


def compare_step(name: str, method: str, path: str, payload=None, check_body=True):
    d_status, d_body = request_json(DJANGO_BASE, method, path, payload)
    f_status, f_body = request_json(FASTAPI_BASE, method, path, payload)
    assert d_status == f_status, f"[{name}] Status mismatch: Django={d_status}, FastAPI={f_status}"
    if check_body:
        d_norm = normalize_value(d_body)
        f_norm = normalize_value(f_body)
        assert d_norm == f_norm, f"[{name}] Body mismatch:\nDjango:  {d_norm}\nFastAPI: {f_norm}"
    print(f"PASS {name}: HTTP {f_status}")
    return d_body, f_body


def main() -> None:
    root = Path(__file__).resolve().parent
    django_dir = root / "library_django32"
    fastapi_dir = root / "library_fastapi"

    django_py = django_dir.parent / ".venv" / "Scripts" / "python.exe"
    fastapi_py = fastapi_dir / ".venv" / "Scripts" / "python.exe"
    if not django_py.exists():
        django_py = django_dir.parent / ".venv" / "bin" / "python"
    if not fastapi_py.exists():
        fastapi_py = fastapi_dir / ".venv" / "bin" / "python"

    for db_file in (django_dir / "db.sqlite3", fastapi_dir / "db.sqlite3"):
        if db_file.exists():
            db_file.unlink()

    subprocess.run([str(django_py), "manage.py", "migrate"], cwd=django_dir, check=True)

    django_proc = subprocess.Popen(
        [str(django_py), "manage.py", "runserver", f"127.0.0.1:{DJANGO_PORT}", "--noreload"],
        cwd=django_dir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    fastapi_proc = subprocess.Popen(
        [str(fastapi_py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(FASTAPI_PORT)],
        cwd=fastapi_dir,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{fastapi_dir / 'db.sqlite3'}"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_for_server(DJANGO_BASE)
        wait_for_server(FASTAPI_BASE)

        _, f_book = compare_step(
            "POST /api/books/",
            "POST",
            "/api/books/",
            {
                "title": "Clean Code",
                "author": "Robert C. Martin",
                "isbn": "9780132350884",
                "category": None,
                "total_copies": 1,
                "available_copies": 1,
                "is_active": True,
            },
        )
        book_id = f_book["id"]

        compare_step("GET /api/books/", "GET", "/api/books/")
        compare_step("GET /api/books/?author=Martin", "GET", "/api/books/?author=Martin")
        compare_step("GET /api/books/{id}/", "GET", f"/api/books/{book_id}/")
        compare_step("GET /api/books/99999/ (404)", "GET", "/api/books/99999/")
        compare_step(
            "PUT /api/books/{id}/",
            "PUT",
            f"/api/books/{book_id}/",
            {
                "title": "Clean Code (2nd Ed)",
                "author": "Robert C. Martin",
                "isbn": "9780132350884",
                "category": None,
                "total_copies": 1,
                "available_copies": 1,
                "is_active": True,
            },
        )
        compare_step("POST /api/books/ missing fields (400)", "POST", "/api/books/", {})
        compare_step(
            "POST /api/books/ duplicate ISBN (400)",
            "POST",
            "/api/books/",
            {
                "title": "Dup",
                "author": "Someone",
                "isbn": "9780132350884",
                "category": None,
                "total_copies": 1,
                "available_copies": 1,
            },
        )
        compare_step(
            "POST /api/books/ invalid category (400)",
            "POST",
            "/api/books/",
            {
                "title": "Bad Category",
                "author": "Someone",
                "isbn": "9780000000001",
                "category": 999,
                "total_copies": 1,
                "available_copies": 1,
            },
        )
        compare_step(
            "POST /api/books/ negative copies (400)",
            "POST",
            "/api/books/",
            {
                "title": "Negative",
                "author": "Someone",
                "isbn": "9780000000002",
                "category": None,
                "total_copies": -1,
                "available_copies": -2,
            },
        )

        _, f_member = compare_step(
            "POST /api/members/",
            "POST",
            "/api/members/",
            {"full_name": "Alice Johnson", "email": "alice@example.com", "phone": "9876543210"},
        )
        member_id = f_member["id"]
        compare_step(
            "POST /api/members/ duplicate email (400)",
            "POST",
            "/api/members/",
            {"full_name": "Alice 2", "email": "alice@example.com", "phone": "9876543210"},
        )
        compare_step(
            "POST /api/members/ invalid fields (400)",
            "POST",
            "/api/members/",
            {"full_name": "", "email": "not-an-email", "phone": ""},
        )
        compare_step("GET /api/members/{id}/", "GET", f"/api/members/{member_id}/")
        compare_step("GET /api/members/99999/ (404)", "GET", "/api/members/99999/")

        _, f_borrow = compare_step(
            "POST /api/borrow/",
            "POST",
            "/api/borrow/",
            {"book_id": book_id, "member_id": member_id},
        )
        borrow_id = f_borrow["id"]
        compare_step(
            "POST /api/borrow/ no copies (400)",
            "POST",
            "/api/borrow/",
            {"book_id": book_id, "member_id": member_id},
        )
        compare_step("GET /api/borrow/overdue/", "GET", "/api/borrow/overdue/")
        compare_step("POST /api/return/{id}/", "POST", f"/api/return/{borrow_id}/", {})
        compare_step("POST /api/return/{id}/ already returned (400)", "POST", f"/api/return/{borrow_id}/", {})
        compare_step("POST /api/return/99999/ (404)", "POST", "/api/return/99999/", {})
        compare_step("DELETE /api/books/{id}/", "DELETE", f"/api/books/{book_id}/")
        compare_step("DELETE /api/books/{id}/ again (404)", "DELETE", f"/api/books/{book_id}/")

        print("\nALL PARITY CHECKS PASSED.")
    finally:
        django_proc.terminate()
        fastapi_proc.terminate()
        django_proc.wait(timeout=5)
        fastapi_proc.wait(timeout=5)


if __name__ == "__main__":
    main()
```

---

## 13. Known Pitfalls and Known Differences

### 13.1 Known Pitfalls

1. **Trailing Slashes & `redirect_slashes`**: All routes in `app/routes.py` end with `/`. Keep FastAPI's default `redirect_slashes=True` so requests without a trailing slash redirect (`307`), while exact trailing-slash URLs respond directly without redirects.
2. **Route Order**: In FastAPI/Starlette, static routes must be declared before overlapping parameterized routes if they share a prefix. Here `/api/borrow/` (`POST`) and `/api/borrow/overdue/` (`GET`) do not collide, and `/api/books/` vs `/api/books/{book_id}/` are distinct depths, so ordering is safe.
3. **`400` vs `422` Status Code**: FastAPI defaults to `422`. Always keep `drf_validation_exception_handler` registered on `RequestValidationError` in `app/main.py` so clients receive `400` with DRF field dicts.
4. **DRF Error Shapes & Pydantic v2 `"Value error, "` Prefix**: Pydantic v2 prepends `"Value error, "` to `ValueError` messages raised inside `@field_validator`. `_format_pydantic_error` explicitly strips that prefix so custom messages match DRF verbatim.
5. **Pydantic v2 API Differences**: Use `model_config = ConfigDict(from_attributes=True)` (replaces v1 `orm_mode = True`), `@field_validator` with `@classmethod` (replaces `@validator`), `model_dump()` (replaces `.dict()`), and `Field(validation_alias="category_id")` / `"book_id"` / `"member_id"` so ORM FK columns serialize as `"category"`, `"book"`, and `"member"` in JSON.
6. **SQLAlchemy 2.x `Session` Autobegin**: Calling `db.get(...)` begins an implicit transaction (`autobegin=True`). Calling `with db.begin():` *after* a query raises `InvalidRequestError`. Always enter `with db.begin():` as the very first database call in `borrow_book` and `return_book`, then call `db.refresh(...)` after the block exits.
7. **Naive vs Aware Datetimes**: Never pass `datetime.now(timezone.utc)` (aware) directly to Pydantic `BookOut`/`MemberOut`/`BorrowRecordOut`—Pydantic v2 will append `"Z"`. Always strip `tzinfo` via `now_naive_utc()`.
8. **SQLite Foreign Keys (`PRAGMA foreign_keys=ON`)**: SQLite disables foreign key enforcement per connection by default. `app/database.py` registers `@event.listens_for(engine, "connect")` to execute `PRAGMA foreign_keys=ON` on every SQLite connection (and tests repeat this for the in-memory test engine).
9. **FastAPI `response_model` Filtering**: FastAPI validates and serializes the returned SQLAlchemy instance through `response_model` (`BookOut`, `MemberOut`, `BorrowRecordOut`), stripping extra ORM attributes and preserving field order. Keep `response_model` specified on every non-`204` endpoint.

### 13.2 Known Differences

1. **Combined Schema + DB Validation Ordering**: In DRF, `BookSerializer` evaluates `PrimaryKeyRelatedField` (`category: 999`) alongside `validate_total_copies` (`total_copies: -1`), returning both errors in one response. In FastAPI, Pydantic schema validation runs before entering the route function, so if a single request fails *both* a Pydantic validator (`total_copies: -1`) and a DB foreign-key check (`category: 999`), FastAPI returns the Pydantic errors first (`400`) and reports the invalid `category` once the schema passes.
2. **Model Default Timestamp Timezone (`timezone.now` vs `now_naive_utc()`)**: In Django with `USE_TZ = False`, `default=timezone.now` on `Book.created_at` and `Member.joined_at` actually invoked `datetime.now()` (local OS clock), while `BorrowBookView` and `ReturnBookView` explicitly called `normalize_datetime_for_db(get_aware_utc_now())` (naive UTC). FastAPI standardizes **all** timestamps on naive UTC via `now_naive_utc()`.
3. **Interactive Documentation & Admin UI**: Django's DRF Browsable API (`text/html`), Django Admin (`/admin/`), and `drf-spectacular` (`/api/docs/`, `/swagger/`, `/api/schema/`) are replaced by FastAPI's native Swagger UI (`/docs`), ReDoc (`/redoc`), and OpenAPI JSON (`/openapi.json`).
4. **Email Validation Edge Cases**: `pydantic.EmailStr` (`email-validator`) enforces strict RFC/DNS-syntax checks, which can differ on unusual edge-case strings from Django's regex-based `EmailValidator`.
5. **Cascade Deletion Execution**: With `PRAGMA foreign_keys=ON`, `DELETE /api/books/{book_id}/` delegates `library_borrowrecord` `ON DELETE CASCADE` to SQLite itself rather than Python-side ORM cascading.

---

## 14. Rollback Plan and Definition of Done

### 14.1 Rollback Plan

1. Stop the Uvicorn process serving `library_fastapi/`.
2. Because `library_fastapi/` preserves the exact SQLite table names (`library_category`, `library_book`, `library_member`, `library_borrowrecord`), columns, and naive UTC datetime strings, any `db.sqlite3` created by Django (or mutated by FastAPI after copying from a migrated Django DB) remains structurally compatible with `library_django32/` (note: if rolling back to `library_django32/` from a brand-new FastAPI-created `db.sqlite3`, Django's internal `django_migrations`, `auth_*`, and `sessions` tables would be absent—keep a backup of the original `library_django32/db.sqlite3` before cutover or run `python manage.py migrate --fake-initial` on a copy).
3. Restart `library_django32/` with `.venv/Scripts/python.exe manage.py runserver` (or WSGI/ASGI server).

### 14.2 Definition of Done

- [ ] `library_fastapi/` matches the exact target file layout (`app/__init__.py`, `app/main.py`, `app/database.py`, `app/models.py`, `app/schemas.py`, `app/routes.py`, `app/utils.py`, `seed.py`, `tests/test_api.py`, `requirements.txt`, `README.md`).
- [ ] `python -m pytest -v` passes all 6 tests (`6 passed`) with zero database files left behind in the repository.
- [ ] `python seed.py` initializes `db.sqlite3` cleanly and is idempotent on repeat runs.
- [ ] All 10 endpoints return expected status codes and DRF-compatible JSON shapes (verified by `curl` and `parity_check.py`).
- [ ] All error cases (`400` validation, `400` duplicate ISBN/email, `400` invalid category, `400` no copies, `400` already returned, `404` missing resources) match DRF error shapes.
- [ ] FastAPI reads and serves rows from a Django-migrated `db.sqlite3` without schema errors.
