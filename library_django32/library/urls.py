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
