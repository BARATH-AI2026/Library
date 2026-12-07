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
