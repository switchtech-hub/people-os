from django.urls import path

from peopleos.apps.pay import views

urlpatterns = [
    path("", views.PayrollRunListView.as_view(), name="pay.PayrollRunListView"),
    path("new/", views.PayrollRunCreateView.as_view(), name="pay.PayrollRunCreateView"),
    path("<uuid:pk>/", views.PayrollRunDetailView.as_view(), name="pay.PayrollRunDetailView"),
    path("<uuid:pk>/calculate/", views.CalculateRunView.as_view(), name="pay.CalculateRunView"),
    path("<uuid:pk>/review/", views.ReviewRunView.as_view(), name="pay.ReviewRunView"),
    path("<uuid:pk>/approve/", views.ApproveRunView.as_view(), name="pay.ApproveRunView"),
    path("<uuid:pk>/disburse/", views.DisburseRunView.as_view(), name="pay.DisburseRunView"),
    path("<uuid:pk>/recalculate/", views.RecalculateRunView.as_view(), name="pay.RecalculateRunView"),
    path("<uuid:pk>/export/schedule/", views.ExportScheduleView.as_view(), name="pay.ExportScheduleView"),
    path("<uuid:pk>/export/statutory/", views.ExportStatutoryView.as_view(), name="pay.ExportStatutoryView"),
    path("payslips/", views.MyPayslipsView.as_view(), name="pay.MyPayslipsView"),
    path("payslips/<uuid:pk>/", views.PayslipDetailView.as_view(), name="pay.PayslipDetailView"),
]
