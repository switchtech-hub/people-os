from django.urls import path

from peopleos.apps.leave import views

urlpatterns = [
    path("", views.MyLeaveListView.as_view(), name="leave.MyLeaveListView"),
    path("ask/", views.LeaveRequestCreateView.as_view(), name="leave.LeaveRequestCreateView"),
    path("balance/", views.MyBalanceView.as_view(), name="leave.MyBalanceView"),
    path("team/", views.TeamBalancesView.as_view(), name="leave.TeamBalancesView"),
    path("calendar/", views.TeamCalendarView.as_view(), name="leave.TeamCalendarView"),
    path("to-decide/", views.LeaveApprovalListView.as_view(), name="leave.LeaveApprovalListView"),
    path("<uuid:pk>/approve/", views.ApproveLeaveView.as_view(), name="leave.ApproveLeaveView"),
    path("<uuid:pk>/refuse/", views.RefuseLeaveView.as_view(), name="leave.RefuseLeaveView"),
    path("<uuid:pk>/cancel/", views.CancelLeaveView.as_view(), name="leave.CancelLeaveView"),
    path("delegations/", views.DelegationListView.as_view(), name="leave.DelegationListView"),
    path("delegations/new/", views.DelegationCreateView.as_view(), name="leave.DelegationCreateView"),
]
