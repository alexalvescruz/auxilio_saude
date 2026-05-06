from __future__ import annotations

from django import forms
from django.utils import timezone


class UsuariosSGPSyncUploadForm(forms.Form):
    referencia_data = forms.DateField(
        label="Data de referência",
        required=True,
        initial=timezone.localdate,
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"class": "form-control", "type": "date"},
        ),
        input_formats=["%Y-%m-%d", "%d/%m/%Y"],
    )
    arquivo = forms.FileField(
        label="Arquivo do relatório Puma",
        required=True,
        widget=forms.ClearableFileInput(attrs={"class": "form-control-file", "accept": ".xls,.xlsx"}),
        help_text="Envie o Excel exportado do Projeto Puma no formato .xls ou .xlsx.",
    )

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        nome = (getattr(arquivo, "name", "") or "").lower()
        if not nome.endswith((".xls", ".xlsx")):
            raise forms.ValidationError("Envie um arquivo Excel no formato .xls ou .xlsx.")
        return arquivo
