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
