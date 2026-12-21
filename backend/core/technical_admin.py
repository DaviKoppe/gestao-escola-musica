from django.contrib.admin.sites import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError


def tecnico(user):
    return user.is_active and user.is_staff and user.is_superuser and not user.groups.filter(
        name__startswith='aideal:'
    ).exists()


class LoginTecnico(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not tecnico(user):
            raise ValidationError(self.error_messages['invalid_login'], params={
                'username': self.username_field.verbose_name,
            })


class SiteTecnico(AdminSite):
    login_form = LoginTecnico

    def has_permission(self, request):
        return tecnico(request.user)
