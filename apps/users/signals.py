from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile_for_new_user(sender, instance, created, **kwargs):
    if not created:
        return
    default_role = (
        Profile.Role.ADMIN if instance.is_superuser else Profile.Role.VIEWER
    )
    Profile.objects.get_or_create(
        user=instance,
        defaults={"role": default_role},
    )