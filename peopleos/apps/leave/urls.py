from django.urls import path

from peopleos.apps.leave import views

urlpatterns = [
    path("", views.MyLeaveListView.as_view(), name="leave.MyLeaveListView"),
    path("ask/", views.LeaveRequestCreateView.as_view(), name="leave.LeaveRequestCreateView"),
    path("to-decide/", views.LeaveApprovalListView.as_view(), name="leave.LeaveApprovalListView"),
    path("<uuid:pk>/approve/", views.ApproveLeaveView.as_view(), name="leave.ApproveLeaveView"),
    path("<uuid:pk>/refuse/", views.RefuseLeaveView.as_view(), name="leave.RefuseLeaveView"),
    path("<uuid:pk>/cancel/", views.CancelLeaveView.as_view(), name="leave.CancelLeaveView"),
]
