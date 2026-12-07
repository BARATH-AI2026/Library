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
