"""Ek beyaz kutu testleri: eksik dal ve satırları kapatır (NFR-05a). TC-03, TC-04, TC-05, TC-08, TC-09, TC-11."""
import tempfile
from io import StringIO
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from rest_framework import serializers

from reports import services
from reports.models import ReportMedia, ReportStatus
from reports.serializers import ReportWriteSerializer
from reports.tests import PNG, BaseReportTest


class ValidationExtraTests(BaseReportTest):
    def test_more_than_five_tags_rejected(self):
        self.client.force_authenticate(self.student)
        res = self.client.post("/api/reports/", self.payload(tags=["a1", "b2", "c3", "d4", "e5", "f6"]), format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("tags", res.data)

    def test_exactly_five_tags_accepted(self):
        self.client.force_authenticate(self.student)
        res = self.client.post("/api/reports/", self.payload(tags=["a1", "b2", "c3", "d4", "e5"]), format="json")
        self.assertEqual(res.status_code, 201, res.data)

    def test_blank_description_and_location_rejected_by_field_validators(self):
        serializer = ReportWriteSerializer()
        with self.assertRaises(serializers.ValidationError):
            serializer.validate_description("   ")
        with self.assertRaises(serializers.ValidationError):
            serializer.validate_location("   ")

    def test_blank_description_and_location_rejected_over_api(self):
        self.client.force_authenticate(self.student)
        for field in ("description", "location"):
            res = self.client.post("/api/reports/", self.payload(**{field: "   "}), format="json")
            self.assertEqual(res.status_code, 400, field)


class ListFilterExtraTests(BaseReportTest):
    def test_open_filter_true_and_false(self):
        open_report = self.create()
        closed = self.create(title="Kapanacak bildirim")
        services.change_status(closed, self.manager, ReportStatus.REJECTED, "Mükerrer")
        ids_open = {r["id"] for r in self.client.get("/api/reports/?open=true").data["results"]}
        ids_closed = {r["id"] for r in self.client.get("/api/reports/?open=false").data["results"]}
        self.assertIn(open_report.pk, ids_open)
        self.assertNotIn(closed.pk, ids_open)
        self.assertEqual(ids_closed, {closed.pk})

    def test_admin_can_edit_someone_elses_report(self):
        report = self.create()
        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/api/reports/{report.pk}/", {"title": "Yönetici düzeltti"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        report.refresh_from_db()
        self.assertEqual(report.title, "Yönetici düzeltti")


class ServiceBranchTests(BaseReportTest):
    def test_find_similar_empty_without_category_or_location(self):
        self.assertEqual(services.find_similar(None, "B Blok").count(), 0)
        self.assertEqual(services.find_similar(self.cat_it.pk, "").count(), 0)

    def test_find_similar_excludes_given_report(self):
        first = self.create()
        second = self.create(title="Başka bir Wi-Fi sorunu")
        ids = {r.pk for r in services.find_similar(self.cat_it.pk, "B Blok", exclude_id=first.pk)}
        self.assertEqual(ids, {second.pk})

    def test_user_manages_report_false_for_anonymous(self):
        report = self.create()
        self.assertFalse(services.user_manages_report(AnonymousUser(), report))

    def test_status_change_requires_note(self):
        report = self.create()
        for note in ("", "   ", None):
            with self.assertRaises(services.BusinessRuleError):
                services.change_status(report, self.manager, ReportStatus.IN_PROGRESS, note)

    def test_cannot_mark_assigned_without_unit(self):
        report = self.create(category=self.cat_free.pk)  # Birimsiz → Yeni
        with self.assertRaises(services.BusinessRuleError):
            services.change_status(report, self.admin, ReportStatus.ASSIGNED, "Atandı sayalım")

    def test_owner_cannot_edit_after_unit_started_work(self):
        report = self.create()
        services.change_status(report, self.manager, ReportStatus.IN_PROGRESS, "Başladık")
        with self.assertRaises(services.BusinessRuleError):
            services.update_report(report, self.student, title="Yeni başlık burada")

    def test_reassign_rejects_closed_report_and_same_unit(self):
        report = self.create()
        with self.assertRaises(services.BusinessRuleError):
            services.reassign(report, self.admin, self.it, "Zaten bu birimde")
        services.change_status(report, self.manager, ReportStatus.REJECTED, "Mükerrer")
        with self.assertRaises(services.BusinessRuleError):
            services.reassign(report, self.admin, self.facilities, "Kapalı kayıt")

    def test_email_preparation_error_does_not_break_status_change(self):
        report = self.create()
        with mock.patch("reports.services.notifications.notify_status_change", side_effect=RuntimeError("boom")):
            with self.assertLogs("reports.services", level="ERROR"):
                services.notify_status_change(report, ReportStatus.IN_PROGRESS, "not")  # Hata dışarı sızmaz.


class MediaExtraTests(BaseReportTest):
    def setUp(self):
        super().setUp()
        self._media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._media_dir.cleanup)
        override = override_settings(MEDIA_ROOT=self._media_dir.name)
        override.enable()
        self.addCleanup(override.disable)

    def add(self, report):
        return ReportMedia.objects.create(report=report, file=SimpleUploadedFile("a.png", PNG))

    def test_owner_deletes_own_attachment_and_file_is_removed(self):
        report = self.create()
        media = self.add(report)
        path = media.file.path
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.delete(f"/api/media/{media.pk}/").status_code, 204)
        self.assertFalse(ReportMedia.objects.filter(pk=media.pk).exists())
        import os
        self.assertFalse(os.path.exists(path))

    def test_other_user_cannot_delete_attachment(self):
        report = self.create()
        media = self.add(report)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.delete(f"/api/media/{media.pk}/").status_code, 403)
        self.assertTrue(ReportMedia.objects.filter(pk=media.pk).exists())

    def test_owner_cannot_delete_attachment_after_work_started(self):
        report = self.create()
        media = self.add(report)
        services.change_status(report, self.manager, ReportStatus.IN_PROGRESS, "Başladık")
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.delete(f"/api/media/{media.pk}/").status_code, 403)

    def test_admin_can_delete_any_attachment(self):
        report = self.create()
        media = self.add(report)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/media/{media.pk}/").status_code, 204)

    def test_missing_file_on_disk_returns_404_not_500(self):
        import os
        report = self.create()
        media = self.add(report)
        os.remove(media.file.path)
        self.client.force_authenticate(self.student)
        response = self.client.get(f"/api/media/{media.pk}/file/")
        response.close()
        self.assertEqual(response.status_code, 404)

    def test_upload_rejected_at_lock_time_returns_400(self):
        # Hızlı kontrolden sonra, kilit altında kayıt değişirse (eşzamanlı yükleme) servis reddeder; yanıt 400 olur.
        report = self.create()
        self.client.force_authenticate(self.student)
        with mock.patch("reports.views.services.add_media", side_effect=services.BusinessRuleError("Sınır doldu.")):
            res = self.client.post(
                f"/api/reports/{report.pk}/media/", {"file": SimpleUploadedFile("b.png", PNG)}, format="multipart"
            )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(report.media.count(), 0)

    def test_owner_gets_403_when_uploading_after_work_started(self):
        report = self.create()
        services.change_status(report, self.manager, ReportStatus.IN_PROGRESS, "Başladık")
        self.client.force_authenticate(self.student)
        res = self.client.post(
            f"/api/reports/{report.pk}/media/", {"file": SimpleUploadedFile("b.png", PNG)}, format="multipart"
        )
        self.assertEqual(res.status_code, 403)


class AdminDisplayTests(BaseReportTest):
    def test_inline_open_file_placeholder_and_email_error_is_truncated(self):
        from django.contrib import admin
        from reports.admin import EmailNotificationAdmin, ReportMediaInline
        from reports.models import EmailNotification

        inline = ReportMediaInline(ReportMedia, admin.site)
        self.assertEqual(inline.open_file(ReportMedia()), "-")
        notification = EmailNotification(last_error="x" * 200)
        self.assertEqual(len(EmailNotificationAdmin(EmailNotification, admin.site).short_error(notification)), 80)

    def test_email_notification_str_shows_report_recipient_and_status(self):
        from reports.models import EmailNotification

        report = self.create()
        text = str(EmailNotification(report=report, recipient="ogr@test.edu"))
        self.assertIn("ogr@test.edu", text)


class RetryCommandLoopTests(BaseReportTest):
    def test_loop_mode_survives_an_error_and_stops_on_ctrl_c(self):
        out = StringIO()
        # 1. tur hata verir (döngü durmaz), 2. turda Ctrl+C gelir.
        module = "reports.management.commands.retry_emails"
        with mock.patch(f"{module}.retry_due_emails", side_effect=[RuntimeError("kilit"), 0]), \
                mock.patch(f"{module}.time.sleep", side_effect=[None, KeyboardInterrupt()]):
            with self.assertLogs(module, level="ERROR"):
                call_command("retry_emails", "--loop", stdout=out)
        self.assertIn("Durduruldu", out.getvalue())
