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
