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
