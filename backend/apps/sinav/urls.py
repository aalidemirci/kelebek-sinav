"""sinav URL'leri — DRF router (kebab-case, çoğul kaynak)."""

from __future__ import annotations

from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.sinav.views import (
    BookletRunViewSet,
    ExamAttendanceRecordViewSet,
    ExamRoomGroupViewSet,
    ExamRoomViewSet,
    ExamSessionCourseViewSet,
    ExamSessionViewSet,
    PlacementRuleViewSet,
    ProctorAssignmentViewSet,
    ProctorExemptionViewSet,
)
from apps.sinav.views_calendar import (
    ExamCalendarEntryViewSet,
    ExamCalendarViewSet,
    ExamTrackItemViewSet,
)
from apps.sinav.views_dashboard import DashboardView
from apps.sinav.views_exemption import ExamExemptionViewSet
from apps.sinav.views_individual import IepStudentViewSet, IndividualQuestionViewSet
from apps.sinav.views_makeup import MakeupViewSet
from apps.sinav.views_makeup_plan import MakeupPlanItemViewSet, MakeupPlanViewSet

router = DefaultRouter()
router.register("exam-rooms", ExamRoomViewSet, basename="exam-room")
router.register("exam-room-groups", ExamRoomGroupViewSet, basename="exam-room-group")
router.register("exam-sessions", ExamSessionViewSet, basename="exam-session")
router.register("exam-session-courses", ExamSessionCourseViewSet, basename="exam-session-course")
router.register("booklet-runs", BookletRunViewSet, basename="booklet-run")
router.register("exam-calendars", ExamCalendarViewSet, basename="exam-calendar")
router.register("exam-calendar-entries", ExamCalendarEntryViewSet, basename="exam-calendar-entry")
router.register("exam-track-items", ExamTrackItemViewSet, basename="exam-track-item")
router.register("placement-rules", PlacementRuleViewSet, basename="placement-rule")
router.register("proctor-assignments", ProctorAssignmentViewSet, basename="proctor-assignment")
router.register("proctor-exemptions", ProctorExemptionViewSet, basename="proctor-exemption")
router.register(
    "exam-attendance-records", ExamAttendanceRecordViewSet, basename="exam-attendance-record"
)
router.register("iep-students", IepStudentViewSet, basename="iep-student")
router.register("individual-questions", IndividualQuestionViewSet, basename="individual-question")
router.register("exam-exemptions", ExamExemptionViewSet, basename="exam-exemption")
router.register("makeup", MakeupViewSet, basename="makeup")
router.register("makeup-plans", MakeupPlanViewSet, basename="makeup-plan")
router.register("makeup-plan-items", MakeupPlanItemViewSet, basename="makeup-plan-item")

urlpatterns = [path("dashboard/", DashboardView.as_view(), name="dashboard"), *router.urls]
