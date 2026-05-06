from __future__ import annotations

import re

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.db import transaction

from apps.cargos.models import Cargo, CargoFuncionario
from apps.unidades.models import UnidadeAdministrativa, UnidadeFuncionario

from .models import UsuarioPerfil

TELEFONE_RE = re.compile(r"^\(\d{2}\)\s\d{4,5}-\d{4}$")
DATE_INPUT_FORMATS = ("%d/%m/%Y", "%Y-%m-%d")
DATE_WIDGET_ATTRS = {
    "class": "form-control datetimepicker-input js-adminlte-datepicker",
    "autocomplete": "off",
    "placeholder": "dd/mm/aaaa",
}


def _get_or_create_perfil(user):
    perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
    return perfil


def _get_cargo_atual(user):
    vinculo = CargoFuncionario.objects.select_related("cargo").filter(funcionario=user).first()
    return vinculo.cargo if vinculo else None


def _get_unidade_atual(user):
    vinculo = UnidadeFuncionario.objects.select_related("unidade").filter(funcionario=user).first()
    return vinculo.unidade if vinculo else None


def _sync_cargo(user, cargo):
    if cargo is None:
        CargoFuncionario.objects.filter(funcionario=user).delete()
        return
    CargoFuncionario.objects.update_or_create(funcionario=user, defaults={"cargo": cargo})


def _sync_unidade(user, unidade):
    if unidade is None:
        UnidadeFuncionario.objects.filter(funcionario=user).delete()
        return
    UnidadeFuncionario.objects.update_or_create(funcionario=user, defaults={"unidade": unidade})


class UsuarioAdminCreateForm(forms.ModelForm):
    email_corporativo = forms.EmailField(label="E-mail corporativo", required=True)
    foto_perfil = forms.ImageField(label="Foto de perfil", required=True)
    matricula = forms.CharField(label="Matrícula", required=True, max_length=40)
    login_ad = forms.CharField(label="Login do AD", required=True, max_length=150)
    email_pessoal = forms.EmailField(label="E-mail pessoal", required=False)
    data_nascimento = forms.DateField(
        label="Data de nascimento",
        required=True,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    data_ingresso_tjsp = forms.DateField(
        label="Data de ingresso no TJSP",
        required=True,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    data_desligamento_tjsp = forms.DateField(
        label="Data de desligamento do TJSP",
        required=False,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    endereco = forms.CharField(
        label="Endereço",
        required=True,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    telefone = forms.CharField(label="Telefone", required=False, max_length=20)
    cargo = forms.ModelChoiceField(
        label="Cargo",
        queryset=Cargo.objects.order_by("descricao"),
        required=True,
    )
    unidade = forms.ModelChoiceField(
        label="Unidade",
        queryset=UnidadeAdministrativa.objects.order_by("descricao"),
        required=True,
    )

    class Meta:
        model = get_user_model()
        fields = ("username", "first_name", "last_name")
        labels = {
            "username": "Login do sistema",
            "first_name": "Primeiro nome",
            "last_name": "Sobrenome",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Login do sistema (automático)"
        self.fields["username"].required = False
        self.fields["username"].widget.attrs.update({"class": "form-control"})
        self.fields["first_name"].widget.attrs.update({"class": "form-control"})
        self.fields["last_name"].widget.attrs.update({"class": "form-control"})
        self.fields["email_corporativo"].widget.attrs.update({"class": "form-control"})
        self.fields["matricula"].widget.attrs.update({"class": "form-control"})
        self.fields["login_ad"].widget.attrs.update({"class": "form-control"})
        self.fields["email_pessoal"].widget.attrs.update({"class": "form-control"})
        self.fields["data_nascimento"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_nascimento",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["data_ingresso_tjsp"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_ingresso_tjsp",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["data_desligamento_tjsp"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_desligamento_tjsp",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["endereco"].widget.attrs.update({"class": "form-control"})
        self.fields["foto_perfil"].widget.attrs.update(
            {"class": "form-control-file profile-photo-file-input", "accept": "image/*"}
        )
        self.fields["telefone"].widget.attrs.update({"class": "form-control js-telefone-mask"})
        self.fields["cargo"].widget.attrs.update({"class": "custom-select"})
        self.fields["unidade"].widget.attrs.update({"class": "custom-select"})
        self.fields["username"].widget.attrs.update({"readonly": "readonly"})

        required_messages = {
            "first_name": "Informe o primeiro nome.",
            "last_name": "Informe o sobrenome.",
            "email_corporativo": "Informe o e-mail corporativo.",
            "foto_perfil": "Informe a foto de perfil.",
            "matricula": "Informe a matrícula.",
            "login_ad": "Informe o Login do AD.",
            "data_nascimento": "Informe a data de nascimento.",
            "data_ingresso_tjsp": "Informe a data de ingresso no TJSP.",
            "endereco": "Informe o endereço.",
            "cargo": "Selecione o cargo.",
            "unidade": "Selecione a unidade.",
        }
        for field_name, message in required_messages.items():
            self.fields[field_name].error_messages["required"] = message
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

    def clean_telefone(self):
        telefone = self.cleaned_data.get("telefone", "").strip()
        if not telefone:
            return telefone
        if not TELEFONE_RE.match(telefone):
            raise forms.ValidationError("Telefone inválido. Use (00) 0000-0000 ou (00) 00000-0000.")
        return telefone

    def clean(self):
        cleaned_data = super().clean()
        login_ad = (cleaned_data.get("login_ad") or "").strip()
        cleaned_data["username"] = login_ad.lower()
        nascimento = cleaned_data.get("data_nascimento")
        ingresso = cleaned_data.get("data_ingresso_tjsp")
        desligamento = cleaned_data.get("data_desligamento_tjsp")
        if nascimento and ingresso and ingresso < nascimento:
            self.add_error(
                "data_ingresso_tjsp",
                "Data de ingresso não pode ser anterior à data de nascimento.",
            )
        if ingresso and desligamento and desligamento < ingresso:
            self.add_error(
                "data_desligamento_tjsp",
                "Data de desligamento não pode ser anterior à data de ingresso no TJSP.",
            )
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = (self.cleaned_data.get("login_ad") or "").strip().lower()
        user.first_name = self.cleaned_data.get("first_name", "")
        user.last_name = self.cleaned_data.get("last_name", "")
        user.email = self.cleaned_data.get("email_corporativo", "")
        user.set_password(user.username)

        if commit:
            with transaction.atomic():
                user.save()
                self._save_perfil(user)
                self._save_vinculos(user)
        return user

    def _save_perfil(self, user):
        perfil = _get_or_create_perfil(user)
        perfil.deve_trocar_senha = True
        perfil.foto_perfil = self.cleaned_data.get("foto_perfil")
        perfil.matricula = self.cleaned_data.get("matricula") or None
        perfil.login_ad = (self.cleaned_data.get("login_ad") or "").strip().lower() or None
        perfil.email_pessoal = self.cleaned_data.get("email_pessoal", "")
        perfil.data_nascimento = self.cleaned_data.get("data_nascimento")
        perfil.data_ingresso_tjsp = self.cleaned_data.get("data_ingresso_tjsp")
        perfil.data_desligamento_tjsp = self.cleaned_data.get("data_desligamento_tjsp")
        perfil.endereco = self.cleaned_data.get("endereco", "")
        perfil.telefone = self.cleaned_data.get("telefone", "")
        perfil.save()

    def _save_vinculos(self, user):
        _sync_cargo(user, self.cleaned_data.get("cargo"))
        _sync_unidade(user, self.cleaned_data.get("unidade"))


class UsuarioAdminUpdateForm(forms.ModelForm):
    email_corporativo = forms.EmailField(label="E-mail corporativo", required=True)
    foto_perfil = forms.ImageField(label="Foto de perfil", required=False)
    matricula = forms.CharField(label="Matrícula", required=True, max_length=40)
    login_ad = forms.CharField(label="Login do AD", required=True, max_length=150)
    email_pessoal = forms.EmailField(label="E-mail pessoal", required=False)
    data_nascimento = forms.DateField(
        label="Data de nascimento",
        required=True,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    data_ingresso_tjsp = forms.DateField(
        label="Data de ingresso no TJSP",
        required=True,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    data_desligamento_tjsp = forms.DateField(
        label="Data de desligamento do TJSP",
        required=False,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    endereco = forms.CharField(
        label="Endereço",
        required=True,
        widget=forms.Textarea(attrs={"rows": 1}),
    )
    telefone = forms.CharField(label="Telefone", required=False, max_length=20)
    cargo = forms.ModelChoiceField(
        label="Cargo",
        queryset=Cargo.objects.order_by("descricao"),
        required=True,
    )
    unidade = forms.ModelChoiceField(
        label="Unidade",
        queryset=UnidadeAdministrativa.objects.order_by("descricao"),
        required=True,
    )

    class Meta:
        model = get_user_model()
        fields = ("username", "first_name", "last_name")
        labels = {
            "username": "Login do sistema",
            "first_name": "Primeiro nome",
            "last_name": "Sobrenome",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perfil = _get_or_create_perfil(self.instance)
        self.fields["email_corporativo"].initial = self.instance.email
        self.fields["foto_perfil"].initial = perfil.foto_perfil
        self.fields["matricula"].initial = perfil.matricula
        self.fields["login_ad"].initial = perfil.login_ad
        self.fields["email_pessoal"].initial = perfil.email_pessoal
        self.fields["data_nascimento"].initial = perfil.data_nascimento
        self.fields["data_ingresso_tjsp"].initial = perfil.data_ingresso_tjsp
        self.fields["data_desligamento_tjsp"].initial = perfil.data_desligamento_tjsp
        self.fields["endereco"].initial = perfil.endereco
        self.fields["telefone"].initial = perfil.telefone
        self.fields["cargo"].initial = _get_cargo_atual(self.instance)
        self.fields["unidade"].initial = _get_unidade_atual(self.instance)

        self.fields["username"].required = False
        self.fields["username"].widget.attrs.update({"class": "form-control", "readonly": "readonly"})
        self.fields["first_name"].widget.attrs.update({"class": "form-control"})
        self.fields["last_name"].widget.attrs.update({"class": "form-control"})
        self.fields["email_corporativo"].widget.attrs.update({"class": "form-control"})
        self.fields["matricula"].widget.attrs.update({"class": "form-control"})
        self.fields["login_ad"].widget.attrs.update({"class": "form-control"})
        self.fields["email_pessoal"].widget.attrs.update({"class": "form-control"})
        self.fields["data_nascimento"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_nascimento",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["data_ingresso_tjsp"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_ingresso_tjsp",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["data_desligamento_tjsp"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_desligamento_tjsp",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["endereco"].widget.attrs.update({"class": "form-control", "rows": 1})
        self.fields["foto_perfil"].widget.attrs.update(
            {"class": "form-control", "accept": "image/*"}
        )
        self.fields["telefone"].widget.attrs.update({"class": "form-control js-telefone-mask"})
        self.fields["cargo"].widget.attrs.update({"class": "custom-select"})
        self.fields["unidade"].widget.attrs.update({"class": "custom-select"})

        required_messages = {
            "first_name": "Informe o primeiro nome.",
            "last_name": "Informe o sobrenome.",
            "email_corporativo": "Informe o e-mail corporativo.",
            "matricula": "Informe a matrícula.",
            "login_ad": "Informe o Login do AD.",
            "data_nascimento": "Informe a data de nascimento.",
            "data_ingresso_tjsp": "Informe a data de ingresso no TJSP.",
            "endereco": "Informe o endereço.",
            "cargo": "Selecione o cargo.",
            "unidade": "Selecione a unidade.",
        }
        for field_name, message in required_messages.items():
            self.fields[field_name].error_messages["required"] = message
        self.fields["foto_perfil"].error_messages["required"] = "Informe a foto de perfil."
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

    def clean_telefone(self):
        telefone = self.cleaned_data.get("telefone", "").strip()
        if not telefone:
            return telefone
        if not TELEFONE_RE.match(telefone):
            raise forms.ValidationError("Telefone inválido. Use (00) 0000-0000 ou (00) 00000-0000.")
        return telefone

    def clean_foto_perfil(self):
        foto_perfil = self.cleaned_data.get("foto_perfil")
        if foto_perfil:
            return foto_perfil
        if not getattr(self.instance.perfil, "foto_perfil", None):
            raise forms.ValidationError("Informe a foto de perfil.")
        return foto_perfil

    def clean(self):
        cleaned_data = super().clean()
        login_ad = (cleaned_data.get("login_ad") or "").strip()
        cleaned_data["username"] = login_ad.lower()
        nascimento = cleaned_data.get("data_nascimento")
        ingresso = cleaned_data.get("data_ingresso_tjsp")
        desligamento = cleaned_data.get("data_desligamento_tjsp")
        if nascimento and ingresso and ingresso < nascimento:
            self.add_error(
                "data_ingresso_tjsp",
                "Data de ingresso não pode ser anterior à data de nascimento.",
            )
        if ingresso and desligamento and desligamento < ingresso:
            self.add_error(
                "data_desligamento_tjsp",
                "Data de desligamento não pode ser anterior à data de ingresso no TJSP.",
            )
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = (self.cleaned_data.get("login_ad") or "").strip().lower()
        user.email = self.cleaned_data.get("email_corporativo", "")

        if commit:
            with transaction.atomic():
                user.save()
                self._save_perfil(user)
                self._save_vinculos(user)
        return user

    def _save_perfil(self, user):
        perfil = _get_or_create_perfil(user)
        foto_perfil = self.cleaned_data.get("foto_perfil")
        if foto_perfil:
            perfil.foto_perfil = foto_perfil
        perfil.matricula = self.cleaned_data.get("matricula") or None
        perfil.login_ad = (self.cleaned_data.get("login_ad") or "").strip().lower() or None
        perfil.email_pessoal = self.cleaned_data.get("email_pessoal", "")
        perfil.data_nascimento = self.cleaned_data.get("data_nascimento")
        perfil.data_ingresso_tjsp = self.cleaned_data.get("data_ingresso_tjsp")
        perfil.data_desligamento_tjsp = self.cleaned_data.get("data_desligamento_tjsp")
        perfil.endereco = self.cleaned_data.get("endereco", "")
        perfil.telefone = self.cleaned_data.get("telefone", "")
        perfil.save()

    def _save_vinculos(self, user):
        _sync_cargo(user, self.cleaned_data.get("cargo"))
        _sync_unidade(user, self.cleaned_data.get("unidade"))


class MeuPerfilForm(forms.ModelForm):
    email_corporativo = forms.EmailField(label="E-mail corporativo", required=False)
    foto_perfil = forms.ImageField(label="Foto de perfil", required=False)
    email_pessoal = forms.EmailField(label="E-mail pessoal", required=False)
    data_nascimento = forms.DateField(
        label="Data de nascimento",
        required=False,
        input_formats=DATE_INPUT_FORMATS,
        widget=forms.DateInput(format="%d/%m/%Y", attrs=DATE_WIDGET_ATTRS.copy()),
    )
    endereco = forms.CharField(
        label="Endereço",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    telefone = forms.CharField(label="Telefone", required=False, max_length=20)

    class Meta:
        model = get_user_model()
        fields = ("first_name", "last_name")
        labels = {
            "first_name": "Primeiro nome",
            "last_name": "Sobrenome",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perfil = _get_or_create_perfil(self.instance)
        self.fields["email_corporativo"].initial = self.instance.email
        self.fields["foto_perfil"].initial = perfil.foto_perfil
        self.fields["email_pessoal"].initial = perfil.email_pessoal
        self.fields["data_nascimento"].initial = perfil.data_nascimento
        self.fields["endereco"].initial = perfil.endereco
        self.fields["telefone"].initial = perfil.telefone

        self.fields["first_name"].widget.attrs.update({"class": "form-control"})
        self.fields["last_name"].widget.attrs.update({"class": "form-control"})
        self.fields["email_corporativo"].widget.attrs.update({"class": "form-control"})
        self.fields["email_pessoal"].widget.attrs.update({"class": "form-control"})
        self.fields["data_nascimento"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_data_nascimento",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["endereco"].widget.attrs.update({"class": "form-control"})
        self.fields["foto_perfil"].widget.attrs.update(
            {"class": "form-control", "accept": "image/*"}
        )
        self.fields["telefone"].widget.attrs.update({"class": "form-control js-telefone-mask"})

    def clean_telefone(self):
        telefone = self.cleaned_data.get("telefone", "").strip()
        if not telefone:
            return telefone
        if not TELEFONE_RE.match(telefone):
            raise forms.ValidationError("Telefone inválido. Use (00) 0000-0000 ou (00) 00000-0000.")
        return telefone

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data.get("email_corporativo", "")
        if commit:
            with transaction.atomic():
                user.save()
                perfil = _get_or_create_perfil(user)
                foto_perfil = self.cleaned_data.get("foto_perfil")
                if foto_perfil:
                    perfil.foto_perfil = foto_perfil
                elif foto_perfil is False:
                    if perfil.foto_perfil:
                        perfil.foto_perfil.delete(save=False)
                    perfil.foto_perfil = None
                perfil.email_pessoal = self.cleaned_data.get("email_pessoal", "")
                perfil.data_nascimento = self.cleaned_data.get("data_nascimento")
                perfil.endereco = self.cleaned_data.get("endereco", "")
                perfil.telefone = self.cleaned_data.get("telefone", "")
                perfil.save()
        return user


class PrimeiroAcessoSenhaForm(SetPasswordForm):
    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].label = "Nova senha"
        self.fields["new_password2"].label = "Confirmar nova senha"
        self.fields["new_password1"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Digite a nova senha",
            }
        )
        self.fields["new_password2"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Repita a nova senha",
            }
        )


class MinhaSenhaAlteracaoForm(PasswordChangeForm):
    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["old_password"].label = "Senha atual"
        self.fields["new_password1"].label = "Nova senha"
        self.fields["new_password2"].label = "Confirmar nova senha"
        self.fields["old_password"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "current-password",
                "placeholder": "Digite sua senha atual",
            }
        )
        self.fields["new_password1"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Digite a nova senha",
            }
        )
        self.fields["new_password2"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Repita a nova senha",
            }
        )


class UsuarioResetSenhaForm(SetPasswordForm):
    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].label = "Nova senha temporária"
        self.fields["new_password2"].label = "Confirmar nova senha temporária"
        self.fields["new_password1"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Digite a nova senha temporária",
            }
        )
        self.fields["new_password2"].widget.attrs.update(
            {
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Repita a nova senha temporária",
            }
        )


class RecuperacaoSenhaCorporativaForm(PasswordResetForm):
    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        domains = [item.strip().lower() for item in getattr(settings, "CORPORATE_EMAIL_DOMAINS", [])]
        if domains:
            email_domain = email.split("@")[-1] if "@" in email else ""
            if email_domain not in domains:
                raise forms.ValidationError("Informe um e-mail corporativo válido.")
        return email

