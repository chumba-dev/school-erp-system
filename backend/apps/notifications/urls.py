from django.urls import path

from .views import (
    NotificationListCreateView,
    NotificationMarkAllReadView,
    NotificationMarkReadView,
)

app_name = 'notifications'

urlpatterns = [
    path('', NotificationListCreateView.as_view(), name='list-create'),
    path('read-all/', NotificationMarkAllReadView.as_view(), name='mark-all-read'),
    path('<uuid:pk>/read/', NotificationMarkReadView.as_view(), name='mark-read'),
]
