from django.urls import path

from apps.accounts import views
from apps.workspaces import sso_views

app_name = "accounts"

urlpatterns = [
    path("csrf/", views.CsrfView.as_view(), name="csrf"),
    path("config/", views.AuthConfigView.as_view(), name="config"),
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("signin/", views.SignInView.as_view(), name="signin"),
    path("signin/two-step/", views.SignInTwoStepView.as_view(), name="signin-two-step"),
    path("two-step/", views.TwoStepView.as_view(), name="two-step"),
    path("two-step/setup/", views.TwoStepSetupView.as_view(), name="two-step-setup"),
    path("two-step/enable/", views.TwoStepEnableView.as_view(), name="two-step-enable"),
    path("two-step/disable/", views.TwoStepDisableView.as_view(), name="two-step-disable"),
    path("two-step/recovery-codes/", views.RecoveryCodesView.as_view(), name="two-step-recovery"),
    path("signout/", views.SignOutView.as_view(), name="signout"),
    path("oidc/<str:provider>/start/", views.OidcStartView.as_view(), name="oidc-start"),
    path("oidc/<str:provider>/callback/", views.OidcCallbackView.as_view(), name="oidc-callback"),
    path("sso/confirm/", sso_views.SsoConfirmView.as_view(), name="sso-confirm"),
    path("sso/<slug:slug>/start/", sso_views.SsoStartView.as_view(), name="sso-start"),
    path("sso/<slug:slug>/callback/", sso_views.SsoCallbackView.as_view(), name="sso-callback"),
    path("me/", views.MeView.as_view(), name="me"),
    path("devices/", views.DevicesView.as_view(), name="devices"),
    path("devices/<int:device_id>/", views.DeviceView.as_view(), name="device"),
    path("devices/sign-out-others/", views.SignOutOthersView.as_view(), name="sign-out-others"),
    path("delete-account/", views.DeleteAccountView.as_view(), name="delete-account"),
    path("notifications/", views.NotificationSettingsView.as_view(), name="notifications"),
    path("availability/", views.AvailabilityView.as_view(), name="availability"),
    path("verify-email/", views.VerifyEmailView.as_view(), name="verify-email"),
    path(
        "verify-email/resend/", views.ResendVerificationView.as_view(), name="verify-email-resend"
    ),
    path("password-reset/", views.PasswordResetView.as_view(), name="password-reset"),
    path(
        "password-reset/confirm/",
        views.PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
]
