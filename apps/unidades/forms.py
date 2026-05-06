import re

from django import forms

from .models import UnidadeAdministrativa

TELEFONE_RE = re.compile(r"^\(\d{2}\)\s\d{4,5}-\d{4}$")
RAMAL_RE = re.compile(r"^\d{1,6}$")
DATE_INPUT_FORMATS = ("%d/%m/%Y", "%Y-%m-%d")
DATE_WIDGET_ATTRS = {
    "class": "form-control datetimepicker-input js-adminlte-datepicker",
    "autocomplete": "off",
    "placeholder": "dd/mm/aaaa",
}


class UnidadeAdministrativaForm(forms.ModelForm):
    class Meta:
        model = UnidadeAdministrativa
        fields = [
            "descricao",
            "sigla",
            "grupo",
            "lotacao_data_inicial",
            "lotacao_data_final",
            "unidade_vinculada",
            "telefone",
            "ramal",
            "email_unidade",
            "codigo_integracao",
            "ativo",
        ]
        labels = {
            "descricao": "Descrição da unidade administrativa",
            "sigla": "Sigla",
            "grupo": "Grupo",
            "lotacao_data_inicial": "Data inicial da lotação (origem)",
            "lotacao_data_final": "Data final da lotação (origem)",
            "unidade_vinculada": "Unidade vinculada (superior)",
            "telefone": "Telefone",
            "ramal": "Ramal",
            "email_unidade": "E-mail da unidade",
            "codigo_integracao": "Código de integração",
            "ativo": "Unidade ativa",
        }
        widgets = {
            "lotacao_data_inicial": forms.DateInput(
                format="%d/%m/%Y",
                attrs=DATE_WIDGET_ATTRS.copy(),
            ),
            "lotacao_data_final": forms.DateInput(
                format="%d/%m/%Y",
                attrs=DATE_WIDGET_ATTRS.copy(),
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["descricao"].widget.attrs.update({"class": "form-control"})
        self.fields["sigla"].widget.attrs.update({"class": "form-control"})
        self.fields["grupo"].widget.attrs.update({"class": "custom-select"})
        self.fields["lotacao_data_inicial"].input_formats = DATE_INPUT_FORMATS
        self.fields["lotacao_data_final"].input_formats = DATE_INPUT_FORMATS
        self.fields["lotacao_data_inicial"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_lotacao_data_inicial",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["lotacao_data_final"].widget.attrs.update(
            {
                **DATE_WIDGET_ATTRS,
                "data-target": "#id_lotacao_data_final",
                "data-toggle": "datetimepicker",
            }
        )
        self.fields["unidade_vinculada"].queryset = UnidadeAdministrativa.objects.order_by("descricao")
        self.fields["unidade_vinculada"].required = True
        self.fields["unidade_vinculada"].widget.attrs.update({"class": "custom-select"})
        self.fields["telefone"].widget.attrs.update({"class": "form-control js-telefone-mask"})
        self.fields["ramal"].widget.attrs.update(
            {
                "class": "form-control",
                "inputmode": "numeric",
                "maxlength": "6",
                "placeholder": "Até 6 dígitos",
            }
        )
        self.fields["email_unidade"].widget.attrs.update(
            {
                "class": "form-control",
                "placeholder": "unidade@tjsp.jus.br",
            }
        )
        self.fields["codigo_integracao"].required = True
        self.fields["codigo_integracao"].widget.attrs.update(
            {
                "class": "form-control",
                "placeholder": "Id da Unidade no SHF",
            }
        )
        self.fields["ativo"].widget.attrs.update({"class": "custom-control-input"})
        self.fields["descricao"].error_messages["required"] = (
            "Informe a descrição da unidade administrativa."
        )
        self.fields["sigla"].error_messages["required"] = "Informe a sigla da unidade."
        self.fields["lotacao_data_inicial"].error_messages["required"] = (
            "Informe a data inicial da lotação."
        )
        self.fields["unidade_vinculada"].error_messages["required"] = (
            "Selecione a unidade vinculada."
        )
        self.fields["grupo"].error_messages["required"] = "Selecione o grupo da unidade."
        self.fields["codigo_integracao"].error_messages["required"] = (
            "Informe o código de integração da unidade."
        )

    def clean_sigla(self):
        sigla = (self.cleaned_data.get("sigla") or "").strip().upper()
        return sigla

    def clean_telefone(self):
        telefone = (self.cleaned_data.get("telefone") or "").strip()
        if not telefone:
            return telefone
        if not TELEFONE_RE.match(telefone):
            raise forms.ValidationError(
                "Telefone inválido. Use (00) 0000-0000 ou (00) 00000-0000."
            )
        return telefone

    def clean_ramal(self):
        ramal = (self.cleaned_data.get("ramal") or "").strip()
        if not ramal:
            return ramal
        if not RAMAL_RE.match(ramal):
            raise forms.ValidationError("Ramal inválido. Informe até 6 dígitos numéricos.")
        return ramal

    def clean(self):
        cleaned_data = super().clean()
        data_inicial = cleaned_data.get("lotacao_data_inicial")
        data_final = cleaned_data.get("lotacao_data_final")
        if data_inicial and data_final and data_final < data_inicial:
            self.add_error(
                "lotacao_data_final",
                "A data final da lotação não pode ser anterior à data inicial.",
            )
        return cleaned_data
