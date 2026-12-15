from django.urls import reverse
from rest_framework import serializers

from accounts.serializers import PublicUserSerializer
from units.models import Unit

from .models import Category, Report, ReportMedia, ReportStatus, StatusUpdate, Tag


class CategorySerializer(serializers.ModelSerializer):
    default_unit_name = serializers.CharField(source="default_unit.name", read_only=True, default=None)

    class Meta:
        model = Category
        fields = ["id", "name", "description", "default_unit", "default_unit_name"]


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name"]


class UnitRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "name"]


class ReportMediaSerializer(serializers.ModelSerializer):
    """
    NFR-12: Dosyanın sunucudaki yolu verilmez. 'file' alanı, her istekte erişim yetkisini
    kontrol eden indirme adresidir (gizlenen / geri çekilen kaydın dosyası herkese açılmaz).
    """

    file = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    is_image = serializers.BooleanField(read_only=True)

    class Meta:
        model = ReportMedia
        fields = ["id", "file", "name", "is_image", "uploaded_at"]
        read_only_fields = ["id", "is_image", "uploaded_at"]

    def get_file(self, obj):
        url = reverse("media-download", args=[obj.pk])
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def get_name(self, obj):
        return f"ek-{obj.pk}.{obj.extension}"


class StatusUpdateSerializer(serializers.ModelSerializer):
    user = PublicUserSerializer(read_only=True)
    old_status_display = serializers.SerializerMethodField()
    new_status_display = serializers.CharField(source="get_new_status_display", read_only=True)
    unit = UnitRefSerializer(read_only=True)

    class Meta:
        model = StatusUpdate
        fields = [
            "id",
            "user",
            "old_status",
            "old_status_display",
            "new_status",
            "new_status_display",
            "unit",
            "note",
            "created_at",
        ]

    def get_old_status_display(self, obj):
        return ReportStatus(obj.old_status).label if obj.old_status else ""


class ReportListSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    assigned_unit = UnitRefSerializer(read_only=True)
    created_by = PublicUserSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    tags = TagSerializer(many=True, read_only=True)
    support_count = serializers.IntegerField(read_only=True, default=0)
    comment_count = serializers.IntegerField(read_only=True, default=0)
    board_score = serializers.FloatField(read_only=True, default=0)
    priority_score = serializers.FloatField(read_only=True, default=0)
    awaiting_assessment = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = [
            "id", "title", "description", "location", "category", "tags", "status", "status_display",
            "assigned_unit", "created_by", "support_count", "comment_count", "board_score",
            "priority_score", "awaiting_assessment", "created_at", "updated_at",
        ]

    def get_awaiting_assessment(self, obj):
        """FR-15: Kurul puanı olmayan kayıtta ortalama 0 alınır ve 'Değerlendirme bekliyor' gösterilir."""
        # Puanlar 1–5 arası olduğundan ortalamanın 0 olması hiç puan verilmediği anlamına gelir.
        return not getattr(obj, "board_score", 0)


class ReportDetailSerializer(ReportListSerializer):
    media = ReportMediaSerializer(many=True, read_only=True)
    status_updates = StatusUpdateSerializer(many=True, read_only=True)
    permissions = serializers.SerializerMethodField()
    has_supported = serializers.SerializerMethodField()

    class Meta(ReportListSerializer.Meta):
        fields = ReportListSerializer.Meta.fields + [
            "media", "status_updates", "permissions", "has_supported", "is_withdrawn", "withdrawn_at",
        ]

    def _user(self):
        request = self.context.get("request")
        return request.user if request else None

    def get_has_supported(self, obj):
        user = self._user()
        return bool(user and user.is_authenticated and obj.supports.filter(user=user).exists())

    def _report_permissions(self, obj, user):
        from .services import ALLOWED_TRANSITIONS, user_manages_report

        is_owner = bool(user and obj.created_by_id == user.pk)
        is_admin = bool(user and user.is_admin_role)
        owner_can_edit = is_owner and obj.status in ReportStatus.editable_by_owner()
        manages = bool(user and user_manages_report(user, obj))

        return {
            "can_edit": owner_can_edit or is_admin,
            "can_delete": owner_can_edit or (is_admin and not is_owner),
            "can_manage": manages and not obj.is_closed,
            "allowed_transitions": sorted(ALLOWED_TRANSITIONS[obj.status]) if manages else [],
        }

    def _assessment_permissions(self, obj, user):
        from prioritization.models import Assessment

        assessment = None
        is_member = bool(user and user.is_board_member)
        if is_member:
            assessment = (
                Assessment.objects.filter(report=obj, reviewer=user)
                .values("urgency", "impact", "note")
                .first()
            )

        return {
            "can_assess": is_member and not obj.is_closed,
            "my_assessment": assessment,
        }

    def get_permissions(self, obj):
        user = self._user()
        if not user or not user.is_authenticated or obj.is_withdrawn:
            user = None

        can_interact = bool(user and not obj.is_closed)
        return {
            **self._report_permissions(obj, user),
            "can_support": can_interact,
            "can_comment": can_interact,
            **self._assessment_permissions(obj, user),
        }


class ReportWriteSerializer(serializers.ModelSerializer):
    tags = serializers.ListField(child=serializers.CharField(max_length=50), required=False, write_only=True)

    class Meta:
        model = Report
        fields = ["title", "description", "location", "category", "tags"]

    def validate_title(self, value):
        value = value.strip()
        if len(value) < 5:
            raise serializers.ValidationError("Başlık en az 5 karakter olmalıdır.")
        return value

    def validate_description(self, value):
        # FR-04: Açıklama boş olamaz (uzunluk sınırı yok).
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Açıklama boş olamaz.")
        return value

    def validate_location(self, value):
        # FR-04: Konum boş olamaz.
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Konum boş olamaz.")
        return value

    def validate_tags(self, value):
        names = {name.strip().lower().lstrip("#") for name in value if name.strip()}
        if len(names) > 5:
            raise serializers.ValidationError("En fazla 5 etiket eklenebilir.")
        return [Tag.objects.get_or_create(name=name)[0] for name in sorted(names)]


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ReportStatus.choices)
    note = serializers.CharField(max_length=2000)


class ReassignSerializer(serializers.Serializer):
    unit = serializers.PrimaryKeyRelatedField(queryset=Unit.objects.all())
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class MediaUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def validate_file(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from .models import validate_upload

        try:
            validate_upload(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return value
