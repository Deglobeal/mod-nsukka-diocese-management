from django.urls import path

from apps.attendance.views.attendance_views import (
    accommodation_assign, accommodation_unit_add, attendance_correction, attendance_decision,
    attendance_window_action,
    camp_exit, camp_return, check_out_view, dashboard, event_create,
    event_detail, event_edit, event_report, event_status, event_type_create, member_history,
    member_photo, officer_add, roll_call_action, roll_call_add, scanner,
    programme_action, registration_add, session_add, special_authorize, special_authorization_revoke,
)

app_name = "attendance"

urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("create/", event_create, name="event-create"),
    path("types/create/", event_type_create, name="event-type-create"),
    path("my-history/", member_history, name="member-history"),
    path("<int:event_id>/", event_detail, name="event-detail"),
    path("<int:event_id>/edit/", event_edit, name="event-edit"),
    path("<int:event_id>/status/<str:status>/", event_status, name="event-status"),
    path("<int:event_id>/programme/<str:action>/", programme_action, name="programme-action"),
    path("<int:event_id>/windows/<str:window>/<str:action>/", attendance_window_action, name="event-window-action"),
    path("<int:event_id>/sessions/add/", session_add, name="session-add"),
    path("<int:event_id>/registrations/add/", registration_add, name="registration-add"),
    path("<int:event_id>/members/<int:member_id>/decision/", attendance_decision, name="attendance-decision"),
    path("<int:event_id>/officers/add/", officer_add, name="officer-add"),
    path("<int:event_id>/scan/", scanner, name="event-scanner"),
    path("<int:event_id>/sessions/<int:session_id>/scan/", scanner, name="session-scanner"),
    path("<int:event_id>/sessions/<int:session_id>/windows/<str:window>/<str:action>/", attendance_window_action, name="session-window-action"),
    path("<int:event_id>/special-approval/<int:member_id>/", special_authorize, name="special-authorize"),
    path("<int:event_id>/special-approvals/<int:authorization_id>/revoke/", special_authorization_revoke, name="special-authorization-revoke"),
    path("<int:event_id>/members/<int:member_id>/photo/", member_photo, name="member-photo"),
    path("<int:event_id>/sessions/<int:session_id>/members/<int:member_id>/photo/", member_photo, name="session-member-photo"),
    path("<int:event_id>/records/<int:record_id>/check-out/", check_out_view, name="check-out"),
    path("<int:event_id>/records/<int:record_id>/correct/", attendance_correction, name="attendance-correction"),
    path("<int:event_id>/reports/nominal-roll.<str:format>/", event_report, name="event-report"),
    path("<int:event_id>/camp/units/add/", accommodation_unit_add, name="accommodation-unit-add"),
    path("<int:event_id>/camp/accommodation/assign/", accommodation_assign, name="accommodation-assign"),
    path("<int:event_id>/camp/members/<int:member_id>/movement/", camp_exit, name="camp-exit"),
    path("<int:event_id>/camp/movements/<int:movement_id>/return/", camp_return, name="camp-return"),
    path("<int:event_id>/camp/roll-calls/add/", roll_call_add, name="roll-call-add"),
    path("<int:event_id>/camp/roll-calls/<int:checkpoint_id>/<str:action>/", roll_call_action, name="roll-call-action"),
]
