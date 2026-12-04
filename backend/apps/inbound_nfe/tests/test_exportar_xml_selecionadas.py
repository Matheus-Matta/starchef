import datetime
import io
import zipfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Account
from apps.inbound_nfe.models import InboundNFe
from apps.restaurants.models import Restaurant

User = get_user_model()


class ExportarXmlDasNotasSelecionadasTestCase(TestCase):
    def setUp(self):
        self.account = Account.objects.create(
            name="Conta Exportar", slug="conta-exportar", document="12345678000199",
        )
        self.restaurant = Restaurant.objects.create(
            account=self.account,
            trade_name="Restaurante Exportar",
            legal_name="Restaurante Exportar LTDA",
            cnpj="12345678000199",
        )
        user = User.objects.create_superuser(
            username="exportador", email="exportador@starchef.app", password="x",
        )
        self.client = APIClient(HTTP_X_ACCOUNT_ID=str(self.account.id))
        access = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def _nota(self, chave, numero):
        return InboundNFe.objects.create(
            account=self.account,
            restaurant=self.restaurant,
            access_key=chave,
            number=numero,
            series="1",
            supplier_name="Fornecedor",
            supplier_cnpj="98765432000188",
            issue_date=datetime.date.today(),
            total_invoice=Decimal("10.00"),
            total_products=Decimal("10.00"),
            full_xml=f"<nfeProc><chave>{chave}</chave></nfeProc>",
        )

    def test_duas_notas_marcadas_no_checkbox_baixam_um_zip_com_os_dois_xml(self):
        """Marcar 2+ notas e exportar dava 500: `restaurant_id` só existia no
        ramo do "exportar tudo" e o manifest do ZIP o lia mesmo assim."""
        a = self._nota("35260812345678000199550010000000011000000011", "1")
        b = self._nota("35260812345678000199550010000000021000000022", "2")

        resp = self.client.post(
            "/api/v1/inbound-nfe/export-xml/", {"ids": [str(a.id), str(b.id)]}, format="json",
        )

        self.assertEqual(resp.status_code, 200, resp.content[:300])
        self.assertEqual(resp["Content-Type"], "application/zip")
        nomes = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
        self.assertIn(f"{a.access_key}.xml", nomes)
        self.assertIn(f"{b.access_key}.xml", nomes)
        self.assertIn("manifest.json", nomes)
