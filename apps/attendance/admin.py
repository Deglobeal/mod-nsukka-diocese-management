from django.contrib import admin

from apps.attendance.models import (
    AccommodationAssignment, AccommodationUnit, AttendanceEvent,
    AttendanceEventType, AttendanceRecord, AttendanceRegistration,
    AttendanceSession, CampMovement, EventOfficerAssignment,
    RollCallCheckpoint, RollCallResponse, SpecialAttendanceAuthorization,
)


class ReadOnlyAttendanceAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (
    AccommodationAssignment, AccommodationUnit, AttendanceEvent,
    AttendanceEventType, AttendanceRecord, AttendanceRegistration,
    AttendanceSession, CampMovement, EventOfficerAssignment,
    RollCallCheckpoint, RollCallResponse, SpecialAttendanceAuthorization,
):
    admin.site.register(model, ReadOnlyAttendanceAdmin)
