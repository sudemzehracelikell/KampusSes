"""Ek beyaz kutu testleri (TC-10): kurul puanını okuma ve kapalı bildirimin puanlanamaması."""
from accounts.models import Role, User
from reports import services
from reports.models import ReportStatus
from reports.tests import BaseReportTest


class AssessmentExtraTests(BaseReportTest):
    def setUp(self):
        super().setUp()
        self.board = User.objects.create_user(
            username="kurul", email="kurul@test.edu", password="x", role=Role.BOARD_MEMBER
        )

    def test_get_returns_204_until_member_scores_then_own_score(self):
        report = self.create()
        self.client.force_authenticate(self.board)
        url = f"/api/reports/{report.pk}/assessment/"
        self.assertEqual(self.client.get(url).status_code, 204)
        self.assertEqual(self.client.put(url, {"urgency": 4, "impact": 5}, format="json").status_code, 201)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.data["urgency"], res.data["impact"]), (4, 5))

    def test_closed_report_cannot_be_scored(self):
        report = self.create()
        services.change_status(report, self.manager, ReportStatus.REJECTED, "Mükerrer")
        self.client.force_authenticate(self.board)
        res = self.client.put(f"/api/reports/{report.pk}/assessment/", {"urgency": 3, "impact": 3}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_score_range_is_enforced(self):
        report = self.create()
        self.client.force_authenticate(self.board)
        url = f"/api/reports/{report.pk}/assessment/"
        for bad in ({"urgency": 0, "impact": 3}, {"urgency": 3, "impact": 6}):
            self.assertEqual(self.client.put(url, bad, format="json").status_code, 400)
