"""As escolhas de cada unidade sobre a manifestação da NF-e de entrada."""
from django.db import models

from apps.core.models import TenantModel


class InboundNFeSettings(TenantModel):
    """Uma por restaurante. Sem registro, valem os padrões daqui."""

    # Desligada de fábrica: registrar a ciência cria a obrigação de manifestar
    # depois (confirmar, desconhecer ou dizer que não se realizou).
    auto_science = models.BooleanField(default=False)
    science_alert_days = models.PositiveSmallIntegerField(default=3)
    conclusive_alert_days = models.PositiveSmallIntegerField(default=7)
    mandatory_sector = models.BooleanField(
        default=False, help_text="Distribuidor, atacadista ou posto: prazos menores do Anexo II.")

    class Meta:
        verbose_name = "Configuração da NF-e de entrada"
        verbose_name_plural = "Configurações da NF-e de entrada"
        constraints = [
            models.UniqueConstraint(fields=["account", "restaurant"], condition=models.Q(deleted_at__isnull=True),
                                    name="unique_inbound_nfe_settings_by_restaurant"),
        ]

    @classmethod
    def da_loja(cls, account, restaurant_id):
        achada = cls.all_objects.filter(
            account=account, restaurant_id=restaurant_id, deleted_at__isnull=True).first()
        return achada or cls(account=account, restaurant_id=restaurant_id)
