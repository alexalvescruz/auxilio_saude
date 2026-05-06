from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UsuarioPerfil

DEFAULT_GROUP_NAME = "Consulta Institucional"


@receiver(post_save, sender=get_user_model())
def ensure_usuario_perfil(sender, instance, created, **kwargs):  # noqa: ANN001
    if kwargs.get("raw"):
        return
    if created:
        UsuarioPerfil.objects.get_or_create(user=instance)
        grupo_padrao, _ = Group.objects.get_or_create(name=DEFAULT_GROUP_NAME)
        instance.groups.add(grupo_padrao)

