from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission


class GroupCreateForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ["name"]
        labels = {"name": "Nome do grupo"}
        help_texts = {
            "name": "Use um nome claro e institucional para facilitar manutenção.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs.update(
            {
                "class": "form-control",
                "maxlength": "150",
                "placeholder": "Ex.: Gestores Administrativos",
            }
        )


class GroupPermissionsForm(forms.ModelForm):
    permissions = forms.ModelMultipleChoiceField(
        queryset=Permission.objects.select_related("content_type").order_by(
            "content_type__app_label", "content_type__model", "codename"
        ),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Permissões",
    )

    class Meta:
        model = Group
        fields = ["name", "permissions"]
        labels = {"name": "Nome do grupo"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs.update({"class": "form-control"})


class UserGroupsForm(forms.ModelForm):
    groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Grupos institucionais",
    )

    class Meta:
        model = get_user_model()
        fields = ["groups", "is_active", "is_staff"]
        labels = {
            "is_active": "Usuário ativo",
            "is_staff": "Acesso ao admin",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["groups"].widget.attrs.update({"class": "groups-checkbox-list"})
        self.fields["is_active"].widget.attrs.update({"class": "custom-control-input"})
        self.fields["is_staff"].widget.attrs.update({"class": "custom-control-input"})
