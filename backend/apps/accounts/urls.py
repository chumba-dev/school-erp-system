from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    PasswordResetRequestView, PasswordResetConfirmView, RegisterView, LoginView,
    ProfileView, PrincipalOnboardingView, StaffOnboardingView,
)

urlpatterns = [
    path('register/', RegisterView.as_view(), name='register'),
    path('onboarding/principal/', PrincipalOnboardingView.as_view(), name='principal-onboarding'),
    path('onboarding/staff/', StaffOnboardingView.as_view(), name='staff-onboarding'),
    path('login/', LoginView.as_view(), name='login'),
    path('refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    #path('logout/', LogoutView.as_view(), name='logout'),
    path('profile/', ProfileView.as_view(), name='profile'),
    path('password-reset/request/', PasswordResetRequestView.as_view(), name='password_reset_request'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
]