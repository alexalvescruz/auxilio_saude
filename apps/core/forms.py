from django import forms

from .models import ParametroSistema


class ParametroSistemaForm(forms.ModelForm):
    class Meta:
        model = ParametroSistema
        fields = [
            "timeout_inatividade_minutos",
            "listagens_linhas_por_pagina",
            "mensagens_auto_fechamento_segundos",
            "usuarios_historico_alteracoes_senha_limite",
            "usuarios_sgp_sync_horario_execucao_diaria",
        ]
        widgets = {
            "timeout_inatividade_minutos": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": 1,
                    "max": 480,
                    "step": 1,
                    "placeholder": "Ex.: 30",
                }
            ),
            "listagens_linhas_por_pagina": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": 1,
                    "max": 100,
                    "step": 1,
                    "placeholder": "Ex.: 5",
                }
            ),
            "mensagens_auto_fechamento_segundos": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": 1,
                    "max": 300,
                    "step": 1,
                    "placeholder": "Ex.: 15",
                }
            ),
            "usuarios_historico_alteracoes_senha_limite": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": 1,
                    "max": 50,
                    "step": 1,
                    "placeholder": "Ex.: 3",
                }
            ),
            "usuarios_sgp_sync_horario_execucao_diaria": forms.TimeInput(
                attrs={
                    "class": "form-control",
                    "step": 60,
                },
                format="%H:%M",
            ),
        }
