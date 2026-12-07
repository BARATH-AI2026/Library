# Django 3.2 LTS to Django 5.2 LTS, Technical Migration Document

This document is a complete, self-contained technical specification for upgrading the **Library Management** backend (`library_django32/`) from **Django 3.2 LTS** to **Django 5.2 LTS**. It is written for autonomous AI coding agents so the full upgrade can be executed step by step without human assistance.

---

## 1. Overview and Goal

### 1.1 Source Stack vs Target Stack

| Component | Source Stack (Current) | Target Stack (Upgraded) |
| :--- | :--- | :--- |
| **Framework** | Django 3.2 LTS (`3.2.25`) | Django 5.2 LTS (`5.2.x`) |
| **REST Framework** | `djangorestframework 3.14.0` + `drf-spectacular>=0.27.0` | Latest DRF (`3.15.x` / `3.16.x`) + `drf-spectacular>=0.27.0` supporting Django 5.2 |
| **Python Runtime** | Python 3.10 (runs on 3.10/3.11) | Python 3.12 (Python 3.10+ minimum for Django 5.2) |
| **Timezone Library** | `pytz` (`django.utils.timezone.utc`) | Standard library `zoneinfo` (`datetime.timezone.utc`) |
| **Database** | SQLite (`db.sqlite3`) | SQLite (`db.sqlite3`, existing data preserved) |
| **Auth / Permissions** | None (`AllowAny`) | None (`AllowAny`) |

### 1.2 Scope

- **4 Models** in app `library`: `Category`, `Book`, `Member`, `BorrowRecord`
- **10 REST Endpoints** under `/api/`:
  1. `POST /api/books/`
  2. `GET /api/books/` (optional query params: `category`, `author`)
  3. `GET /api/books/<id>/`
  4. `PUT /api/books/<id>/`
  5. `DELETE /api/books/<id>/`
  6. `POST /api/members/`
  7. `GET /api/members/<id>/`
  8. `POST /api/borrow/`
  9. `POST /api/return/<borrow_id>/`
  10. `GET /api/borrow/overdue/`

### 1.3 Invariants (What Must Stay Identical)

1. **URLs & HTTP Methods**: Exact same `/api/...` routes with trailing slashes and HTTP verbs.
2. **JSON Response Shapes & Field Names**: Identical serializer field names, ordering, and types (`id`, `title`, `author`, `isbn`, `category`, `total_copies`, `available_copies`, `is_active`, `created_at`, etc.).
3. **HTTP Status Codes**:
   - `201 Created` for book creation, member registration, and borrowing
   - `200 OK` for list, retrieve, update, return, and overdue list
   - `204 No Content` for book deletion
   - `400 Bad Request` when no copies remain to borrow or a borrow record is already returned
   - `404 Not Found` for missing book, member, or borrow record
4. **Existing Database Data**: Existing rows in `db.sqlite3` (`Category`, `Book`, `Member`, `BorrowRecord`) must remain intact with zero data loss.

---

## 2. Version Matrix

| Package / Runtime | Source (Django 3.2 LTS) | Intermediate Hop (Django 4.2 LTS) | Target (Django 5.2 LTS) |
| :--- | :--- | :--- | :--- |
| **Python** | `3.10` (tested on `3.11`) | `3.10` – `3.12` | `3.12` (minimum `3.10+`) |
| **Django** | `3.2.25` | `4.2.x` (`>=4.2,<4.3`) | `5.2.x` (`>=5.2,<5.3`) |
| **djangorestframework** | `3.14.0` | `>=3.14,<3.16` | Latest release supporting Django 5.2 (e.g. `>=3.15.2`) |
| **Timezone Support** | `pytz>=2021.3` | `zoneinfo` (stdlib) or `pytz` (deprecated in 4.x) | `zoneinfo` (Python stdlib; `pytz` removed) |
| **Database** | SQLite (`db.sqlite3`) | SQLite (`db.sqlite3`) | SQLite (`db.sqlite3`) |

> **IMPORTANT AGENT INSTRUCTION**: Before pinning exact patch versions in `requirements.txt` for the `4.2` and `5.2` stages, the agent **must** verify the latest supported patch releases and Python compatibility matrices against the official Django release notes (`https://docs.djangoproject.com/en/5.2/releases/5.2/`) and Django REST Framework release notes (`https://www.django-rest-framework.org/community/release-notes/`).

---

## 3. Upgrade Path Strategy

### 3.1 Why Step `3.2 -> 4.2 LTS -> 5.2 LTS` Instead of Jumping Directly

Upgrading directly from Django `3.2` to `5.2` skips **two major deprecation cycles** (`4.0/4.1/4.2` and `5.0/5.1`). Stepping through **Django 4.2 LTS** provides critical safety guarantees:
1. **Deprecation Warnings Before Removal**: Features removed in Django `4.0` (`url()`, `ugettext_lazy`, `force_text`, `NullBooleanField`) must be fixed to reach `4.2`, while features removed in `5.0`/`5.1` (`USE_L10N`, `django.utils.timezone.utc`, `STATICFILES_STORAGE`, `DEFAULT_FILE_STORAGE`, `Meta.index_together`, `pytz` default) emit explicit `RemovedInDjango50Warning` / `RemovedInDjango51Warning` messages on Django `4.2`.
2. **Safe Index Migration (`index_together` -> `Meta.indexes`)**: Django `4.2` supports **both** `index_together` and `Meta.indexes` and automatically generates a non-destructive `migrations.RenameIndex` operation. Django `5.1+` removes `Meta.index_together` completely.
3. **Isolated Test Verification**: Running `python manage.py test` after each hop pinpoints regressions immediately to either the `3.2 -> 4.2` delta or the `4.2 -> 5.2` delta.

### 3.2 Stage-by-Stage `requirements.txt` and `pip` Commands

#### Stage 0: Source (`3.2 LTS`)
`requirements.txt`:
```text
Django==3.2.25
djangorestframework==3.14.0
drf-spectacular>=0.27.0
pytz>=2021.3
```

#### Stage 1: Intermediate Hop (`4.2 LTS`)
`requirements.txt`:
```text
Django>=4.2,<4.3
djangorestframework>=3.14.0,<3.16
drf-spectacular>=0.27.0
pytz>=2023.3
```
Command:
```bash
pip install --upgrade -r requirements.txt
```

#### Stage 2: Target (`5.2 LTS`)
`requirements.txt`:
```text
Django>=5.2,<5.3
djangorestframework>=3.15.2
drf-spectacular>=0.27.0
```
*(Note: `pytz` is removed completely once migrated to Python stdlib `zoneinfo` and `datetime.timezone.utc`.)*
Command:
```bash
pip install --upgrade -r requirements.txt
pip uninstall -y pytz
```

---

## 4. Breaking-Change Inventory

| Legacy Code / Pattern | Removed / Deprecated Version | Replacement in Django 5.2 LTS | Files Affected | Risk Level |
| :--- | :--- | :--- | :--- | :--- |
| `from django.conf.urls import url, include` (`url(r'^...$')`) | Deprecated in `3.1`, **removed in `4.0`** | `from django.urls import include, re_path` (`re_path(r'^...$', ...)` or `path(...)`) | `config/urls.py`, `library/urls.py` | **High** (Startup `ImportError`) |
| `from django.utils.translation import ugettext_lazy as _` | Deprecated in `3.0`, **removed in `4.0`** | `from django.utils.translation import gettext_lazy as _` | `library/models.py` | **High** (Startup `ImportError`) |
| `from django.utils.encoding import force_text` | Deprecated in `3.0`, **removed in `4.0`** | `from django.utils.encoding import force_str` | `library/models.py`, `library/views.py` | **High** (Startup `ImportError`) |
| `models.NullBooleanField(...)` | Deprecated in `3.1`, **removed in `4.0`** | `models.BooleanField(null=True, ...)` | `library/models.py` (+ new migration) | **High** (System check / `AttributeError` in `4.0+`) |
| `default_app_config = "library.apps.LibraryConfig"` | Deprecated in `3.2`, **removed in `4.1`** | Remove `default_app_config` from `library/__init__.py`; Django auto-discovers `LibraryConfig` in `library/apps.py` | `library/__init__.py` | **Medium** (Warning in `3.2`/`4.0`, ignored/removed in `4.1+`) |
| `USE_L10N = True` | Deprecated in `4.0`, **removed in `5.0`** | Remove `USE_L10N` setting completely (localization formatting is always enabled) | `config/settings.py` | **Medium** (RemovedInDjango50Warning -> no-op/config error) |
| `STATICFILES_STORAGE` & `DEFAULT_FILE_STORAGE` | Deprecated in `4.2`, **removed in `5.1`** | `STORAGES = {"default": {"BACKEND": "..."}, "staticfiles": {"BACKEND": "..."}}` | `config/settings.py` | **High** (`ImproperlyConfigured` / ignored in `5.1+`) |
| `from django.utils.timezone import utc` | Deprecated in `4.1`, **removed in `5.0`** | `from datetime import timezone as dt_timezone` (`dt_timezone.utc`) | `library/models.py` | **High** (Startup `ImportError` in `5.0+`) |
| `import pytz` (`pytz.timezone`, `pytz.UTC`) | Deprecated in `4.0`, **removed in `5.0`** (Django uses `zoneinfo`) | `from zoneinfo import ZoneInfo` and `datetime.timezone.utc` | `library/models.py`, `requirements.txt` | **Medium** (Timezone behavior & dependency cleanup) |
| `USE_TZ = False` | Default changed from `False` to `True` in **`5.0`** (`USE_TZ = False` discouraged/removed in `5.0` migration) | Set `USE_TZ = True` and ensure all datetimes are timezone-aware (`timezone.now()` / `ZoneInfo`) | `config/settings.py`, `library/models.py`, `library/views.py`, `library/tests.py` | **High** (Naive vs aware `TypeError` & timestamp shifts) |
| Missing `DEFAULT_AUTO_FIELD` | Warning `models.W042` added in `3.2` | Set `DEFAULT_AUTO_FIELD = "django.db.models.AutoField"` in `settings.py` (or `LibraryConfig.default_auto_field`) to preserve existing SQLite PK types without altering tables | `config/settings.py`, `library/apps.py` | **Medium** (Unwanted `AlterField` migrations if set to `BigAutoField`) |
| `Meta.index_together = [("title", "author")]` | Deprecated in `4.2`, **removed in `5.1`** | `Meta.indexes = [models.Index(fields=["title", "author"], name="library_book_title_author_idx")]` + `RenameIndex` migration during `4.2` hop | `library/models.py` (+ new migration) | **High** (`TypeError` / invalid `Meta` option in `5.1+`) |

---

## 5. Full Code, Before and After

Every affected file is shown in full below for both **Django 3.2 LTS ("Before")** and **Django 5.2 LTS ("After")**.

### 5.1 `config/settings.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
```python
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
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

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

---

### 5.2 `config/urls.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
```python
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("swagger/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui-alias"),
    path("api/", include("library.urls")),
]
```

---

### 5.3 `library/urls.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
```python
from django.urls import path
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
    path("books/", BookListCreateView.as_view(), name="book-list-create"),
    path("books/<int:pk>/", BookDetailView.as_view(), name="book-detail"),
    path("members/", MemberCreateView.as_view(), name="member-create"),
    path("members/<int:pk>/", MemberDetailView.as_view(), name="member-detail"),
    path("borrow/", BorrowBookView.as_view(), name="borrow-book"),
    path("return/<int:borrow_id>/", ReturnBookView.as_view(), name="return-book"),
    path("borrow/overdue/", OverdueBorrowListView.as_view(), name="borrow-overdue"),
]
```

---

### 5.4 `library/__init__.py`

#### Before (Django 3.2 LTS)
```python
default_app_config = "library.apps.LibraryConfig"
```

#### After (Django 5.2 LTS)
```python
# AppConfig is auto-discovered via library/apps.py in Django 3.2+ / 5.2
```

---

### 5.5 `library/apps.py`

#### Before (Django 3.2 LTS)
```python
from django.apps import AppConfig


class LibraryConfig(AppConfig):
    name = "library"
    verbose_name = "Library Management"
```

#### After (Django 5.2 LTS)
```python
from django.apps import AppConfig


class LibraryConfig(AppConfig):
    default_auto_field = "django.db.models.AutoField"
    name = "library"
    verbose_name = "Library Management"
```

---

### 5.6 `library/models.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
```python
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.translation import gettext_lazy as _


def get_aware_utc_now():
    """Return an aware datetime in configured TIME_ZONE using stdlib zoneinfo."""
    aware_utc = datetime.now(dt_timezone.utc)
    target_tz = ZoneInfo(settings.TIME_ZONE)
    return aware_utc.astimezone(target_tz)


def normalize_datetime_for_db(dt):
    """Ensure datetime matches USE_TZ setting (aware when USE_TZ=True)."""
    if settings.USE_TZ:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=dt_timezone.utc)
        return dt
    if dt.tzinfo is not None:
        return dt.astimezone(dt_timezone.utc).replace(tzinfo=None)
    return dt


def compute_due_date(borrowed_dt=None, days=14):
    """Compute due date 14 days from borrow timestamp."""
    base = borrowed_dt if borrowed_dt is not None else get_aware_utc_now()
    if base.tzinfo is None and settings.USE_TZ:
        base = base.replace(tzinfo=dt_timezone.utc)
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
        return force_str(self.name)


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
    is_active = models.BooleanField(
        null=True,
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
        indexes = [
            models.Index(fields=["title", "author"], name="library_book_title_author_idx"),
        ]
        ordering = ["id"]

    def __str__(self):
        return force_str("{title} by {author}".format(title=self.title, author=self.author))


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
        return force_str("{name} ({email})".format(name=self.full_name, email=self.email))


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
        return force_str(
            "Borrow #{id}: {book} -> {member} [{status}]".format(
                id=self.id,
                book=self.book.title,
                member=self.member.full_name,
                status=self.status,
            )
        )
```

---

### 5.7 `library/serializers.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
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

---

### 5.8 `library/views.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
```python
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_str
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
            category_text = force_str(category_param).strip()
            if category_text.isdigit():
                queryset = queryset.filter(category_id=int(category_text))
            else:
                queryset = queryset.filter(category__name__icontains=category_text)

        if author_param:
            author_text = force_str(author_param).strip()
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

---

### 5.9 `library/tests.py`

#### Before (Django 3.2 LTS)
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

#### After (Django 5.2 LTS)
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

        res_cat = self.client.get(f"/api/books/?category={self.category.id}")
        self.assertEqual(res_cat.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_cat.data), 1)

        res_author = self.client.get("/api/books/?author=Herbert")
        self.assertEqual(res_author.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_author.data), 1)

    def test_get_update_delete_book(self):
        # GET
        res_get = self.client.get(f"/api/books/{self.book.id}/")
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
        res_put = self.client.put(f"/api/books/{self.book.id}/", update_payload, format="json")
        self.assertEqual(res_put.status_code, status.HTTP_200_OK)
        self.assertEqual(res_put.data["title"], "Clean Code (2nd Ed)")

        # DELETE
        res_del = self.client.delete(f"/api/books/{self.book.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        res_del_404 = self.client.delete(f"/api/books/{self.book.id}/")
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

        res_get = self.client.get(f"/api/members/{member_id}/")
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
        res_return = self.client.post(f"/api/return/{borrow_id}/", {}, format="json")
        self.assertEqual(res_return.status_code, status.HTTP_200_OK)
        self.assertEqual(res_return.data["status"], "returned")
        self.assertIsNotNone(res_return.data["returned_at"])

        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)

        # Return already returned book -> 400
        res_return_again = self.client.post(f"/api/return/{borrow_id}/", {}, format="json")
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

---

## 6. Settings Migration Details

1. **`USE_L10N` Removal**:
   - In Django `3.2`, `USE_L10N = True` enabled localized formatting.
   - Deprecated in `4.0` and removed in `5.0`. Delete `USE_L10N = True` from `config/settings.py`.
2. **`USE_TZ` Default Change & Naive Datetimes**:
   - In Django `3.2`, `USE_TZ` defaulted to `False` (and `settings.py` explicitly set `USE_TZ = False`).
   - In Django `5.0+`, `USE_TZ` defaults to `True`. Setting `USE_TZ = True` makes `timezone.now()` return timezone-aware UTC datetimes (`tzinfo=datetime.timezone.utc`).
   - **Effect on existing SQLite rows**: SQLite stores datetimes as text strings without timezone offsets. Existing naive rows created under `USE_TZ = False` are automatically interpreted by Django ORM in `TIME_ZONE = "UTC"` when read back. If `Book.created_at` or `Member.joined_at` were previously written in local machine time (not UTC), see Pitfall #1 in Section 10 regarding timestamp alignment.
   - **Effect on DRF JSON output**: With `USE_TZ = True` and `TIME_ZONE = "UTC"`, DRF formats aware UTC datetimes with a trailing `Z` (e.g. `"2026-12-03T12:00:00Z"` instead of `"2026-12-03T12:00:00"`). If strict character-for-character legacy naive timestamp formatting without `Z` is required by a downstream client, keep `USE_TZ = False` during the `4.2` hop (note: `USE_TZ = False` raises a deprecation warning in `4.0` and is **still valid** in `4.2`, though discouraged; in `5.0+` `USE_TZ = True` is the standard default).
3. **`pytz` -> `zoneinfo`**:
   - Django `4.0` switched default timezone implementation from `pytz` to Python 3.9+ stdlib `zoneinfo`.
   - Django `5.0` removed `pytz` support completely (`USE_DEPRECATED_PYTZ` removed).
   - Replace `import pytz` + `pytz.timezone(...)` with `from zoneinfo import ZoneInfo` + `ZoneInfo(settings.TIME_ZONE)`, and replace `from django.utils.timezone import utc` with `from datetime import timezone as dt_timezone` (`dt_timezone.utc`).
4. **`STATICFILES_STORAGE` and `DEFAULT_FILE_STORAGE` -> `STORAGES`**:
   - Deprecated in Django `4.2` (`RemovedInDjango51Warning`) and **removed in Django `5.1`**.
   - Replace both top-level settings with the `STORAGES` dictionary shown in Section 5.1 ("After").
5. **`DEFAULT_AUTO_FIELD` and Migration Implications**:
   - In Django `3.2`, omitting `DEFAULT_AUTO_FIELD` triggers `models.W042` and defaults primary keys to `AutoField` (`INTEGER` in SQLite).
   - Setting `DEFAULT_AUTO_FIELD = "django.db.models.AutoField"` (and `LibraryConfig.default_auto_field = "django.db.models.AutoField"`) silences `W042` **without** generating `AlterField` migrations on `Category.id`, `Book.id`, `Member.id`, and `BorrowRecord.id`.
   - Changing it to `BigAutoField` instead would generate `AlterField` migrations for every primary key and foreign key. **Keep `AutoField` to preserve the existing `db.sqlite3` schema cleanly.**

---

## 7. Database and Migrations

### 7.1 Impact of `NullBooleanField` and `index_together` Changes

Inspect `library/migrations/0001_initial.py`:
- `Book.is_active` was created as `models.NullBooleanField(default=True, verbose_name='Is Active')`.
- `Book` Meta index was created via `migrations.AlterIndexTogether(name='book', index_together={('title', 'author')})`.

When migrating models:
1. **`NullBooleanField` -> `BooleanField(null=True)`**:
   - Historical migration `0001_initial.py` can remain untouched (Django 4.x/5.x still keeps `models.NullBooleanField` stub solely for historical migrations, or it resolves cleanly).
   - Changing `Book.is_active` in `models.py` to `models.BooleanField(null=True, default=True, verbose_name=_("Is Active"))` requires generating a new migration `0002_...` containing `migrations.AlterField(model_name='book', name='is_active', field=models.BooleanField(default=True, null=True, verbose_name='Is Active'))`.
   - In SQLite, `NullBooleanField` and `BooleanField(null=True)` have the exact same column type (`bool NULL`); **zero data loss occurs**.
2. **`index_together` -> `Meta.indexes`**:
   - **CRITICAL**: Perform this change during the **Django 4.2 LTS** hop, **before** upgrading to Django `5.1`/`5.2`.
   - In Django `4.2`, replacing `index_together = [("title", "author")]` with `indexes = [models.Index(fields=["title", "author"], name="library_book_title_author_idx")]` causes `python manage.py makemigrations` to generate:
     - `migrations.RenameIndex(model_name="book", new_name="library_book_title_author_idx", old_fields=("title", "author"))`
   - Running `python manage.py migrate` renames the existing index cleanly inside `db.sqlite3` without dropping rows or losing data.
   - Historical `0001_initial.py` retains `AlterIndexTogether`, while running `makemigrations` on Django `4.2` records `RenameIndex` so live models no longer use `Meta.index_together` before entering Django `5.2`.

### 7.2 Verification Commands (`makemigrations --check` and `sqlmigrate`)

After generating `0002_...` on Django `4.2` and again after upgrading to Django `5.2`:
```bash
# Inspect exact SQL that will execute on db.sqlite3 before applying:
python manage.py sqlmigrate library 0002

# Apply migration:
python manage.py migrate

# Verify zero pending model changes remain:
python manage.py makemigrations --check --dry-run
```
Expected output for `makemigrations --check --dry-run`: `No changes detected` (exit code `0`).

---

## 8. Step-by-Step Agent Execution Plan

Execute these steps sequentially from inside `library_django32/`:

1. **Create Baseline Backup & Git Tag**:
   ```bash
   cp db.sqlite3 db.sqlite3.bak.32
   git init && git add -A && git commit -m "Baseline Django 3.2 LTS"
   git tag v3.2-baseline
   ```
   Expected output: Clean git commit tagged `v3.2-baseline`, `db.sqlite3.bak.32` saved.

2. **Verify Baseline on Django 3.2**:
   ```bash
   python manage.py test
   ```
   Expected output: `Ran 6 tests ... OK`.

3. **Hop 1 — Upgrade Packages to Django 4.2 LTS**:
   Update `requirements.txt` to Stage 1 (Section 3.2) and run:
   ```bash
   pip install --upgrade -r requirements.txt
   ```
   Expected output: `Successfully installed Django-4.2.x ...`.

4. **Fix Django 4.0/4.1 Breaking Changes (Required to Boot on 4.2)**:
   - Replace `config/urls.py` and `library/urls.py` (`url()` -> `path()`).
   - Remove `default_app_config` from `library/__init__.py`.
   - Add `default_auto_field = "django.db.models.AutoField"` to `library/apps.py` and `DEFAULT_AUTO_FIELD = "django.db.models.AutoField"` to `config/settings.py`.
   - In `library/models.py`: replace `ugettext_lazy` -> `gettext_lazy`, `force_text` -> `force_str`, `NullBooleanField` -> `BooleanField(null=True, ...)`, and `index_together` -> `Meta.indexes`.
   - In `library/views.py`: replace `force_text` -> `force_str`.

5. **Fix Django 4.2 Deprecations (Preparing for 5.2)**:
   - In `config/settings.py`: remove `USE_L10N = True`, replace `STATICFILES_STORAGE` / `DEFAULT_FILE_STORAGE` with `STORAGES`, update `USE_TZ = True`.
   - In `library/models.py`: replace `from django.utils.timezone import utc` and `pytz` with `datetime.timezone.utc` and `zoneinfo.ZoneInfo`.
   - In `library/tests.py`: update string formatting / f-strings if desired.

6. **Generate & Inspect Migration on Django 4.2**:
   ```bash
   python manage.py makemigrations library
   python manage.py sqlmigrate library 0002
   python manage.py migrate
   python manage.py makemigrations --check --dry-run
   ```
   Expected output: `0002_...` creates `AlterField` (`is_active`) and `RenameIndex` (`title`, `author`); `migrate` succeeds `OK`; `makemigrations --check --dry-run` exits `0` (`No changes detected`).

7. **Run Strict Deprecation Check & Tests on Django 4.2**:
   ```bash
   python -W error::DeprecationWarning manage.py check
   python -W error::PendingDeprecationWarning manage.py check
   python manage.py test
   ```
   Expected output: `System check identified no issues (0 silenced).` and `Ran 6 tests ... OK`.
   Tag this milestone:
   ```bash
   cp db.sqlite3 db.sqlite3.bak.42
   git add -A && git commit -m "Hop 1: Upgraded to Django 4.2 LTS with zero deprecation warnings"
   git tag v4.2-ready
   ```

8. **Hop 2 — Upgrade Packages to Django 5.2 LTS**:
   Verify official Django 5.2 & DRF release notes, update `requirements.txt` to Stage 2 (Section 3.2), and run:
   ```bash
   pip install --upgrade -r requirements.txt
   pip uninstall -y pytz
   ```
   Expected output: `Successfully installed Django-5.2.x djangorestframework-3.15.x` (or latest 5.2-compatible DRF).

9. **Verify Checks, Migrations, and Tests on Django 5.2**:
   ```bash
   python -W error::DeprecationWarning manage.py check
   python manage.py makemigrations --check --dry-run
   python manage.py migrate
   python manage.py test
   ```
   Expected output: `System check identified no issues (0 silenced).`, `No changes detected`, and `Ran 6 tests ... OK`.

10. **Run Live Endpoint Verification (Section 9)**:
    Start `python manage.py runserver 127.0.0.1:8000` and execute all 10 `curl` checks and the data integrity script.
    Tag final state:
    ```bash
    git add -A && git commit -m "Hop 2: Upgraded to Django 5.2 LTS"
    git tag v5.2-final
    ```

---

## 9. Verification Checklist

### 9.1 All 10 Endpoints `curl` Verification Table

Run against a clean `db.sqlite3` on both Django 3.2 and Django 5.2 (`python manage.py runserver 127.0.0.1:8000`):

| # | Endpoint | `curl` Command | Expected Status | Expected JSON |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `POST /api/books/` | `curl -s -X POST http://127.0.0.1:8000/api/books/ -H "Content-Type: application/json" -d '{"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":2,"available_copies":2,"is_active":true}'` | `201` | `{"id":1,"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":2,"available_copies":2,"is_active":true,"created_at":"<ISO-8601>"}` |
| 2 | `GET /api/books/` | `curl -s "http://127.0.0.1:8000/api/books/?author=Martin"` | `200` | `[{"id":1,"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":2,"available_copies":2,"is_active":true,"created_at":"<ISO-8601>"}]` |
| 3 | `GET /api/books/<id>/` | `curl -s http://127.0.0.1:8000/api/books/1/` | `200` | `{"id":1,"title":"Clean Code","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":2,"available_copies":2,"is_active":true,"created_at":"<ISO-8601>"}` |
| 4 | `PUT /api/books/<id>/` | `curl -s -X PUT http://127.0.0.1:8000/api/books/1/ -H "Content-Type: application/json" -d '{"title":"Clean Code 2nd","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":3,"available_copies":3,"is_active":true}'` | `200` | `{"id":1,"title":"Clean Code 2nd","author":"Robert C. Martin","isbn":"9780132350884","category":null,"total_copies":3,"available_copies":3,"is_active":true,"created_at":"<ISO-8601>"}` |
| 6 | `POST /api/members/` | `curl -s -X POST http://127.0.0.1:8000/api/members/ -H "Content-Type: application/json" -d '{"full_name":"Alice Johnson","email":"alice@example.com","phone":"9876543210"}'` | `201` | `{"id":1,"full_name":"Alice Johnson","email":"alice@example.com","phone":"9876543210","joined_at":"<ISO-8601>"}` |
| 7 | `GET /api/members/<id>/` | `curl -s http://127.0.0.1:8000/api/members/1/` | `200` | `{"id":1,"full_name":"Alice Johnson","email":"alice@example.com","phone":"9876543210","joined_at":"<ISO-8601>"}` |
| 8 | `POST /api/borrow/` | `curl -s -X POST http://127.0.0.1:8000/api/borrow/ -H "Content-Type: application/json" -d '{"book_id":1,"member_id":1}'` | `201` | `{"id":1,"book":1,"member":1,"borrowed_at":"<ISO-8601>","due_date":"<+14 days>","returned_at":null,"status":"borrowed"}` |
| 9 | `POST /api/return/<borrow_id>/` | `curl -s -X POST http://127.0.0.1:8000/api/return/1/` | `200` | `{"id":1,"book":1,"member":1,"borrowed_at":"<ISO-8601>","due_date":"<+14 days>","returned_at":"<ISO-8601>","status":"returned"}` |
| 10 | `GET /api/borrow/overdue/` | `curl -s http://127.0.0.1:8000/api/borrow/overdue/` | `200` | `[]` (or list of overdue `BorrowRecord` objects where `due_date < now` and `status == "borrowed"`) |
| 5 | `DELETE /api/books/<id>/` | `curl -s -i -X DELETE http://127.0.0.1:8000/api/books/1/` | `204` | Empty body (`""`) |

*(Note: run `#5 DELETE` last so book `id=1` exists for `#8` and `#9`.)*

### 9.2 Test & Data-Integrity Check Commands

```bash
# Unit & API tests
python manage.py test -v 2

# Validate OpenAPI / Swagger schema
python manage.py spectacular --validate --file /dev/null   # Windows PowerShell: --file NUL

# Data integrity verification against existing db.sqlite3 (run before and after upgrade)
python manage.py shell -c "
from library.models import Category, Book, Member, BorrowRecord
print('Categories:', Category.objects.count())
print('Books:', Book.objects.count(), list(Book.objects.values_list('id', 'isbn', 'is_active', 'available_copies')))
print('Members:', Member.objects.count(), list(Member.objects.values_list('id', 'email')))
print('BorrowRecords:', BorrowRecord.objects.count(), list(BorrowRecord.objects.values_list('id', 'status')))
"
```
Confirm counts and row tuples match identically between the `v3.2-baseline` `db.sqlite3` and the upgraded `v5.2-final` `db.sqlite3`.

---

## 10. Known Pitfalls

1. **Timezone-Aware vs Naive Datetime Errors (`TypeError: can't compare offset-naive and offset-aware datetimes`)**:
   - In Django `3.2` with `USE_TZ = False`, `timezone.now()` returns a **naive** local datetime, whereas `get_aware_utc_now()` returned UTC and stripped `tzinfo`.
   - After setting `USE_TZ = True` in `5.2`, `timezone.now()` returns an **aware** UTC datetime. Any code or test that constructs `datetime.now()` or `datetime(...)` without `tzinfo=datetime.timezone.utc` and compares/saves it alongside `timezone.now()` will trigger `RuntimeWarning` or `TypeError`. Always pass `normalize_datetime_for_db(...)` or `datetime(..., tzinfo=dt_timezone.utc)`.
2. **DRF Serializer Datetime Formatting Changes**:
   - Under `USE_TZ = False`, DRF serializes datetimes without a trailing `Z` (e.g. `"2026-12-03T12:00:00"`).
   - Under `USE_TZ = True` + `TIME_ZONE = "UTC"`, DRF serializes datetimes with a trailing `Z` (e.g. `"2026-12-03T12:00:00Z"`). Both are valid ISO 8601, but strict string-equality tests comparing 3.2 and 5.2 responses must parse ISO timestamps rather than comparing raw strings if `USE_TZ` was changed to `True`.
3. **Removed Imports Causing Immediate `ImportError` at Startup**:
   - `django.conf.urls.url`, `ugettext_lazy`, `force_text`, and `NullBooleanField` fail immediately on Django `4.0+`; `django.utils.timezone.utc` fails immediately on Django `5.0+`. Search the entire repo (`grep -rn "url(\|ugettext\|force_text\|NullBooleanField\|timezone import utc\|pytz"`) before starting the server.
4. **Migration Conflicts & `AlterIndexTogether` Order**:
   - Never jump straight to Django `5.2` and run `makemigrations` with `Meta.index_together` still in `models.py` (raises error in `5.1+`). Complete the `index_together -> Meta.indexes` migration on Django `4.2` first so `RenameIndex` is recorded cleanly.
   - Always set `DEFAULT_AUTO_FIELD = "django.db.models.AutoField"` before running `makemigrations` on `4.2+` to prevent unwanted `AlterField` primary key migrations on existing SQLite tables.
5. **Treating Warnings as Errors During the `4.2` Hop**:
   - Django `4.2` only *warns* (`RemovedInDjango50Warning`, `RemovedInDjango51Warning`) for `USE_L10N`, `timezone.utc`, `STATICFILES_STORAGE`, `DEFAULT_FILE_STORAGE`, and `index_together`. Run `python -W error::DeprecationWarning manage.py check` and `python -W error::DeprecationWarning manage.py test` on `4.2` so zero silent deprecations survive into the `5.2` hop.

---

## 11. Rollback Plan

If any step fails, revert cleanly without losing `db.sqlite3` data:

### 11.1 Rollback from Django `5.2` to Django `4.2`
```bash
git checkout v4.2-ready
cp db.sqlite3.bak.42 db.sqlite3
pip install --force-reinstall -r requirements.txt
python manage.py test
```

### 11.2 Rollback from Django `4.2` (or `5.2`) to Django `3.2` Baseline
```bash
git checkout v3.2-baseline
cp db.sqlite3.bak.32 db.sqlite3
pip install --force-reinstall -r requirements.txt
python manage.py test
```

---

## 12. Definition of Done

The upgrade from Django 3.2 LTS to Django 5.2 LTS is complete **only when all of the following conditions are met**:

1. `requirements.txt` pins Django `5.2.x` and a Django 5.2-compatible DRF release, with `pytz` removed.
2. `python -W error::DeprecationWarning manage.py check` exits `0` with `System check identified no issues (0 silenced).`.
3. `python manage.py makemigrations --check --dry-run` exits `0` (`No changes detected`).
4. `python manage.py test` passes all tests (`OK`).
5. Zero legacy imports or settings remain (`django.conf.urls.url`, `ugettext_lazy`, `force_text`, `NullBooleanField`, `default_app_config`, `USE_L10N`, `STATICFILES_STORAGE`, `DEFAULT_FILE_STORAGE`, `django.utils.timezone.utc`, `pytz`, `index_together`).
6. All 10 endpoints in Section 9.1 return identical HTTP status codes and JSON schemas to the Django 3.2 baseline, and existing `db.sqlite3` records pass the integrity check in Section 9.2.
