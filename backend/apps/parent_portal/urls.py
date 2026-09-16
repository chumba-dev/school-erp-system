from django.urls import path
from .views import (
    ParentProfileView, MyChildrenView, ParentResultsView,
    ParentTimetableView, ParentFeeStatementView, ParentPaymentInitView,
    ParentNotificationsView, ParentNotificationReadView
)

urlpatterns = [
    path('profile/', ParentProfileView.as_view(), name='parent-profile'),
    path('my-children/', MyChildrenView.as_view(), name='parent-children'),
    path('results/', ParentResultsView.as_view(), name='parent-results'),
    path('timetable/', ParentTimetableView.as_view(), name='parent-timetable'),
    path('fee-statement/', ParentFeeStatementView.as_view(), name='parent-fee-statement'),
    path('payments/stk-push/', ParentPaymentInitView.as_view(), name='parent-payment-init'),
    path('notifications/', ParentNotificationsView.as_view(), name='parent-notifications'),
    path('notifications/<int:pk>/read/', ParentNotificationReadView.as_view(), name='parent-notification-read'),
]