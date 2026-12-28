"""O XML importado à mão: o que entra, o que é recusado e o que não reabre."""
import io
import zipfile
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.tenant import tenant_context
from apps.inbound_nfe.models import DFeDistributionDocument, InboundNFe, InboundNFeItem
from apps.inbound_nfe.services.assinatura_da_nota import AssinaturaInvalida
from apps.inbound_nfe.services.importer import import_uploaded_files, process_uploaded_xml
from apps.inbound_nfe.services.receiving import receive_invoice
from apps.inbound_nfe.services.validacao_do_xml import XmlRecusado, chave_valida
from apps.inbound_nfe.tasks import _process_single_document
from apps.inbound_nfe.tests.notas_de_teste import LOJA, chave, nota
from apps.menu.models import Product, ProductUnitConversion
from apps.restaurants.models import Restaurant
from apps.stock.models import StockLocation, StockMovement

pytestmark = pytest.mark.django_db


@pytest.fixture
def loja(account, restaurant):
    Restaurant.all_objects.filter(pk=restaurant.pk).update(cnpj=LOJA)
    restaurant.refresh_from_db()
    with tenant_context(account):
        yield restaurant


def importar(loja, xml):
    process_uploaded_xml(xml, account=loja.account, restaurant=loja)
    return InboundNFe.all_objects.get(account=loja.account, access_key=chave())


def _receber(nota_fiscal, loja, user):
    produto = Product.objects.create(account=loja.account, restaurant=loja, name="Bacon", stock_unit="KG", sale_price=0)
    InboundNFeItem.all_objects.filter(invoice=nota_fiscal).update(product=produto, conversion_factor=10)
    local = StockLocation.objects.create(account=loja.account, restaurant=loja, name="Estoque")
    receive_invoice(invoice=nota_fiscal, received_by=user, location=local, items_payload=[])
    nota_fiscal.refresh_from_db()
    return produto


def test_nota_assinada_e_autorizada_entra_pronta_para_a_conferencia(loja):
    recebida = importar(loja, nota())
    assert recebida.xml_status == InboundNFe.XML_STATUS_FULL_XML_AVAILABLE
    assert recebida.xml_source == InboundNFe.XML_SOURCE_MANUAL
    assert (recebida.fiscal_status, recebida.xml_warnings) == (InboundNFe.FISCAL_AUTHORIZED, [])
    assert recebida.manifestation_status == InboundNFe.MANIFEST_NONE  # importar não manifesta


def test_prefixo_declarado_e_nao_usado_nao_invalida_a_assinatura(loja):
    """`<NFe xmlns:xsi=...>` é comum; a C14N 2.0 do Python o descarta e a nota
    legítima parecia adulterada."""
    assert importar(loja, nota(xsi=True)).fiscal_status == InboundNFe.FISCAL_AUTHORIZED


def test_prefixo_declarado_no_envelope_tambem_nao(loja):
    """O `nfeProc` é montado depois da assinatura."""
    xml = nota().replace("<nfeProc ", '<nfeProc xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" ', 1)
    assert importar(loja, xml).fiscal_status == InboundNFe.FISCAL_AUTHORIZED


def test_xml_editado_depois_de_assinado_e_recusado(loja):
    with pytest.raises(AssinaturaInvalida, match="alterado"):
        importar(loja, nota().replace("<qCom>2<", "<qCom>9<"))


@pytest.mark.parametrize(("xml", "motivo"), [
    (nota(destinatario="11222333000181"), "não é o desta loja"),
    (nota(modelo="65"), "modelo 55"),
    (nota(ambiente="2"), "HOMOLOGAÇÃO"),
    (nota().replace(chave(), chave()[:43] + str((int(chave()[43]) + 1) % 10)), "chave de acesso"),
    (nota().replace("<nNF>137015<", "<nNF>99<"), "número diferente"),
    (nota().replace("<cStat>100<", "<cStat>302<"), "não autorizou"),
])
def test_arquivo_que_nao_vale_para_a_loja_e_recusado(loja, xml, motivo):
    with pytest.raises(XmlRecusado, match=motivo):
        importar(loja, xml)
    assert not InboundNFe.all_objects.filter(account=loja.account).exists()


def test_sem_protocolo_entra_mas_nao_da_entrada_ate_a_sefaz_confirmar(loja, manager_user):
    recebida = importar(loja, nota(protocolo=False))
    assert recebida.fiscal_status == InboundNFe.FISCAL_UNKNOWN and recebida.xml_warnings
    with pytest.raises(ValueError, match="Verificar Situação"):
        _receber(recebida, loja, manager_user)
    # O arquivo completo, chegando depois, resolve.
    assert importar(loja, nota()).fiscal_status == InboundNFe.FISCAL_AUTHORIZED


def test_resumo_da_sefaz_e_completado_pelo_arquivo_sem_duplicar(loja):
    InboundNFe.all_objects.create(
        account=loja.account, restaurant=loja, access_key=chave(), status=InboundNFe.STATUS_SUMMARY,
        manifestation_status=InboundNFe.MANIFEST_ERROR)
    completada = importar(loja, nota())
    assert completada.status == InboundNFe.STATUS_PENDING_MAPPING
    assert completada.items.count() == 1


@pytest.mark.parametrize("de_onde", ["arquivo", "sefaz"])
def test_o_mesmo_xml_nao_reabre_nota_ja_recebida(loja, manager_user, de_onde):
    """Importar, dar entrada e depois confirmar: a SEFAZ manda o XML de novo.
    A nota voltava para "pronta para entrada" e o estoque entrava em dobro."""
    recebida = importar(loja, nota())
    produto = _receber(recebida, loja, manager_user)

    if de_onde == "arquivo":
        importar(loja, nota())
    else:
        _process_single_document(DFeDistributionDocument.all_objects.create(
            account=loja.account, restaurant=loja, nsu="000000000000077", xml=nota(),
            schema="procNFe_v4.00.xsd", document_type=DFeDistributionDocument.DOC_PROC_NFE))

    recebida.refresh_from_db()
    assert recebida.status == InboundNFe.STATUS_RECEIVED
    with pytest.raises(ValueError, match="já foi recebida"):
        receive_invoice(invoice=recebida, received_by=manager_user,
                        location=StockLocation.all_objects.get(account=loja.account, name="Estoque"), items_payload=[])
    movimentos = StockMovement.all_objects.filter(product=produto).values_list("quantity", flat=True)
    assert list(movimentos) == [Decimal("20")]


def test_duas_notas_importadas_a_mao_na_mesma_conta(loja):
    """O documento bruto levava o NSU fixo "MANUAL", único por conta: a segunda
    nota importada era recusada pelo banco."""
    for numero in (1, 2):
        process_uploaded_xml(nota(numero=numero), account=loja.account, restaurant=loja)
    assert InboundNFe.all_objects.filter(account=loja.account).count() == 2


def test_sem_unidade_escolhida_vai_para_a_do_cnpj_destinatario(loja):
    outra = Restaurant.objects.create(account=loja.account, trade_name="Filial", legal_name="F", cnpj="11222333000181")
    process_uploaded_xml(nota(destinatario="11222333000181"), account=loja.account)
    assert InboundNFe.all_objects.get(access_key=chave()).restaurant == outra


def test_unidade_nova_do_mesmo_produto_nao_usa_o_fator_antigo(loja):
    """O código vendido ontem em KG (fator 1) e hoje em CX entrava com 2 KG no
    lugar de 20."""
    from apps.inbound_nfe.models import SupplierItemMapping
    from apps.inbound_nfe.tests.notas_de_teste import EMITENTE

    produto = Product.objects.create(account=loja.account, restaurant=loja, name="X", stock_unit="KG", sale_price=0)
    SupplierItemMapping.save_mapping(
        loja.account, EMITENTE, "BACON", "", {"restaurant": loja, "product": produto, "conversion_factor": 1})
    regra = {"account": loja.account, "restaurant": loja, "product": produto, "target_unit": "KG",
             "supplier_cnpj": EMITENTE, "supplier_product_code": "BACON"}
    ProductUnitConversion.objects.create(source_unit="KG", factor=1, **regra)
    assert importar(loja, nota()).items.get().product is None

    ProductUnitConversion.objects.create(source_unit="CX", factor=10, **regra)
    process_uploaded_xml(nota(numero=2), account=loja.account, restaurant=loja)
    item = InboundNFeItem.all_objects.get(invoice__access_key=chave(2))
    assert (item.product, item.conversion_factor) == (produto, 10)


def test_zip_que_abre_grande_demais_e_recusado(loja, monkeypatch):
    monkeypatch.setattr("apps.inbound_nfe.services.limites_do_zip.MAX_POR_NOTA", 1000)
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomba.xml", "0" * 5000)
    resultado = import_uploaded_files([SimpleUploadedFile("n.zip", pacote.getvalue())], loja.account, loja)
    assert resultado["total_processed"] == 0 and "grandes demais" in resultado["errors"][0]["error"]


def test_digito_verificador_da_chave():
    assert chave_valida(chave()) and not chave_valida("1" * 44) and not chave_valida("123")
