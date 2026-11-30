"""A série de NFC-e de cada StarChef Desktop: o StarChef distribui, ninguém digita.

Dois terminais na mesma série emitiam os mesmos números: a SEFAZ recusava o
segundo (613, "Chave de Acesso difere da existente em BD") e a venda ficava sem
nota. Agora cada instalação (o `X-Terminal-Id` do desktop) recebe uma série só
dela, diferente das da loja e da nuvem (`FiscalConfig.series`/`cloud_series`) e
das dos outros terminais da mesma loja. O desktop pede a série que já usa
(`preferida`): estando livre, fica com ela — quem já emitia não muda de série.

Vai junto do CSC (`GET /fiscal/config/{id}/desktop-csc/`), que o desktop já
busca no login: nenhuma chamada a mais.
"""
from django.db import IntegrityError, models, transaction

from apps.core.models import TenantBaseModel

#: Séries da NFC-e: 1 a 889 (as de 890 a 999 são do fisco).
MAXIMA = 889


class SerieDoTerminal(TenantBaseModel):
    restaurant = models.ForeignKey("restaurants.Restaurant", related_name="series_de_terminal", on_delete=models.CASCADE)
    installation_id = models.CharField(max_length=64)
    series = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "installation_id"], name="serie_unica_por_terminal"),
            models.UniqueConstraint(fields=["restaurant", "series"], name="terminal_unico_por_serie"),
        ]

    def __str__(self):
        return f"{self.restaurant} — terminal {self.installation_id[-6:]}: série {self.series}"


def _numero(valor):
    try:
        n = int(str(valor))
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= MAXIMA else None


def serie_para(config, installation_id, preferida=None):
    """A série deste terminal nesta loja: a que já tem, a preferida se livre, ou a primeira livre a partir da 2."""
    installation_id = str(installation_id or "").strip()[:64]
    if not installation_id:
        return None
    loja = {s for s in (config.series, config.cloud_series) if s}
    for _tentativa in range(3):  # dois terminais pegando a mesma série ao mesmo tempo: o segundo tenta a próxima
        existente = SerieDoTerminal.all_objects.filter(restaurant_id=config.restaurant_id, installation_id=installation_id).first()
        if existente:
            return existente.series
        ocupadas = loja | set(SerieDoTerminal.all_objects.filter(restaurant_id=config.restaurant_id).values_list("series", flat=True))
        desejada = _numero(preferida)
        serie = desejada if desejada and desejada not in ocupadas else next((n for n in range(2, MAXIMA + 1) if n not in ocupadas), None)
        if serie is None:
            return None
        try:
            with transaction.atomic():
                SerieDoTerminal.all_objects.create(account_id=config.account_id, restaurant_id=config.restaurant_id,
                                                   installation_id=installation_id, series=serie)
            return serie
        except IntegrityError:
            continue
    return None
