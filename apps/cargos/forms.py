from django import forms

from .models import Cargo


class CargoForm(forms.ModelForm):
    class Meta:
        model = Cargo
        fields = ["descricao", "codigo_integracao", "cargo_pai", "is_comissionado", "is_comando", "ativo"]
        labels = {
            "descricao": "Descrição do cargo",
            "codigo_integracao": "Código de integração",
            "cargo_pai": "Cargo pai",
            "is_comissionado": "Cargo em comissão",
            "is_comando": "Cargo de comando",
            "ativo": "Cargo ativo",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["descricao"].required = True
        self.fields["descricao"].widget.attrs.update({"class": "form-control"})
        self.fields["codigo_integracao"].widget.attrs.update({"class": "form-control"})
        self.fields["cargo_pai"].queryset = Cargo.objects.filter(ativo=True).order_by("descricao")
        if self.instance and self.instance.pk:
            self.fields["cargo_pai"].queryset = self.fields["cargo_pai"].queryset.exclude(pk=self.instance.pk)
        self.fields["cargo_pai"].required = False
        self.fields["cargo_pai"].widget.attrs.update({"class": "custom-select"})
        self.fields["cargo_pai"].empty_label = "Sem cargo pai"
        self.fields["is_comissionado"].widget.attrs.update({"class": "custom-control-input"})
        self.fields["is_comando"].widget.attrs.update({"class": "custom-control-input"})
        self.fields["ativo"].widget.attrs.update({"class": "custom-control-input"})
        self.fields["descricao"].error_messages["required"] = "Informe a descrição do cargo."

    def clean_descricao(self):
        descricao = self.cleaned_data.get("descricao", "")
        return " ".join(descricao.split()).upper()

    def clean(self):
        cleaned_data = super().clean()
        cargo_pai = cleaned_data.get("cargo_pai")
        is_comando = cleaned_data.get("is_comando")

        if is_comando and not cleaned_data.get("is_comissionado"):
            self.add_error("is_comando", "Cargo de comando deve ser também cargo em comissão.")

        atual = cargo_pai
        visitados = set()
        while atual and atual.pk and atual.pk not in visitados:
            if self.instance and self.instance.pk and atual.pk == self.instance.pk:
                self.add_error("cargo_pai", "O cargo pai não pode gerar hierarquia circular.")
                break
            visitados.add(atual.pk)
            atual = atual.cargo_pai

        return cleaned_data
