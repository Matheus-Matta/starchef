import datetime
import logging
import re
from dataclasses import dataclass
from typing import Optional
import requests
import xml.etree.ElementTree as ET
from django.utils import timezone

from apps.inbound_nfe.services.busca_do_xml import fetch_full_xml
from apps.inbound_nfe.services.ciencia_vencida import MENSAGEM as MENSAGEM_CIENCIA_VENCIDA, ciencia_vencida
from apps.inbound_nfe.services.eventos_de_manifestacao import (
    CSTAT_PRAZO_VENCIDO,
    EnvioEmAndamento,
    SemCnpj,
    buscar_xml_depois,
    mensagem_da_rejeicao,
    transmitir_evento,
)
from apps.inbound_nfe.services.tls_da_sefaz import ca_da_sefaz
from apps.inbound_nfe.services.certificate import (
    get_certificate_objects,
    get_certificate_paths,
    cleanup_temp_files,
)
from apps.inbound_nfe.services.signer import (
    sign_xml_node,
    validate_no_forbidden_prefixes,
    verify_xml_signature,
    NFE_NS,
)
from apps.inbound_nfe.services.manifestacao_final import (
    CSTAT_JA_TEM_FINAL,
    MENSAGEM as MENSAGEM_FINAL,
    ja_tem_manifestacao_final,
    tratar_ja_tem_final,
)

logger = logging.getLogger(__name__)

EVENT_CONFIG = {
    'science': {
        'code': '210210',
        'desc': 'Ciencia da Operacao',
    },
    'confirm': {
        'code': '210200',
        'desc': 'Confirmacao da Operacao',
    },
    'unknown': {
        'code': '210220',
        'desc': 'Desconhecimento da Operacao',
    },
    'not_performed': {
        'code': '210240',
        'desc': 'Operacao nao Realizada',
    },
}

WEBSERVICE_URLS = {
    'production': 'https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx',
    'homologation': 'https://hom.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx',
}


@dataclass
class ManifestationResponse:
    """Objeto estruturado com a resposta da SEFAZ para eventos de manifestação."""
    batch_cstat: str
    batch_reason: str
    event_cstat: Optional[str] = None
    event_reason: Optional[str] = None
    protocol: Optional[str] = None
    registered_at: Optional[datetime.datetime] = None
    raw_xml: str = ""
    request_xml: str = ""

    def __iter__(self):
        """Permite desempacotamento retrocompatível como: cstat, reason, dh = response."""
        cstat = self.event_cstat or self.batch_cstat
        reason = self.event_reason or self.batch_reason
        dh = self.registered_at or timezone.now()
        return iter((cstat, reason, dh))

    @property
    def is_success(self) -> bool:
        # 135: Evento registrado e vinculado
        # 136: Evento registrado, mas não vinculado
        # 573: Duplicidade de evento (já registrado)
        return self.event_cstat in ("135", "136", "573")


def build_event_xml(
    cnpj: str,
    access_key: str,
    event_type: str,
    environment: str = "production",
    reason: str = "",
    seq: int = 1,
) -> tuple[str, str]:
    """
    Constrói a estrutura XML do envEvento para manifestação do destinatário.
    Utiliza namespace padrão da NF-e sem prefixos (xmlns="http://www.portalfiscal.inf.br/nfe").
    Retorna (xml_text, reference_id).
    """
    if event_type not in EVENT_CONFIG:
        raise ValueError(f"Tipo de evento inválido: {event_type}")

    if event_type == 'not_performed' and len((reason or "").strip()) < 15:
        raise ValueError(
            "Para 'Operação Não Realizada', a justificativa deve ter no mínimo 15 caracteres."
        )

    ev_info = EVENT_CONFIG[event_type]
    tp_evento = ev_info['code']
    desc_evento = ev_info['desc']
    tp_amb = "1" if environment == "production" else "2"
    ref_id = f"ID{tp_evento}{access_key}{seq:02d}"

    # Data/hora no formato ISO com fuso horário (ex: 2026-09-02T16:00:00-03:00)
    now_str = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
    if len(now_str) > 2 and (now_str[-2:].isdigit() and now_str[-5] in ('+', '-')):
        now_str = now_str[:-2] + ":" + now_str[-2:]

    just_tag = f"<xJust>{reason.strip()}</xJust>" if event_type == 'not_performed' else ""

    xml_text = (
        f'<envEvento xmlns="{NFE_NS}" versao="1.00">'
        f'<idLote>1</idLote>'
        f'<evento versao="1.00">'
        f'<infEvento Id="{ref_id}">'
        f'<cOrgao>91</cOrgao>'
        f'<tpAmb>{tp_amb}</tpAmb>'
        f'<CNPJ>{cnpj}</CNPJ>'
        f'<chNFe>{access_key}</chNFe>'
        f'<dhEvento>{now_str}</dhEvento>'
        f'<tpEvento>{tp_evento}</tpEvento>'
        f'<nSeqEvento>{seq}</nSeqEvento>'
        f'<verEvento>1.00</verEvento>'
        f'<detEvento versao="1.00">'
        f'<descEvento>{desc_evento}</descEvento>'
        f'{just_tag}'
        f'</detEvento>'
        f'</infEvento>'
        f'</evento>'
        f'</envEvento>'
    )
    return xml_text, ref_id


def build_soap_envelope(signed_env_evento_xml: str) -> str:
    """Monta o envelope SOAP 1.2 com o envEvento assinado dentro de nfeDadosMsg."""
    return (
        f'<?xml version="1.0" encoding="utf-8"?>'
        f'<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
        f'xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">'
        f'<soap12:Body>'
        f'<nfeDadosMsg xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4">'
        f'{signed_env_evento_xml}'
        f'</nfeDadosMsg>'
        f'</soap12:Body>'
        f'</soap12:Envelope>'
    )


def manifest_nfe(
    account,
    cnpj: str,
    access_key: str,
    event_type: str,
    uf_code: str = "35",
    reason: str = "",
    environment: str = "production",
    restaurant_id=None,
    seq: int = 1,
) -> ManifestationResponse:
    """
    Executa a manifestação do destinatário oficial na SEFAZ:
    1. Monta o XML do evento (envEvento) em namespace padrão sem prefixo
    2. Assina digitalmente o nó <infEvento> via XMLDSig com certificado A1 sem prefixo ds:
    3. Valida a ausência de prefixos proibidos (Rejeição 404)
    4. Valida a assinatura localmente antes do envio (Rejeição 297)
    5. Transmite via SOAP 1.2 mTLS para o webservice NFeRecepcaoEvento4 da SEFAZ AN
    6. Analisa cStat do lote e do evento individual
    """
    clean_cnpj = re.sub(r'\D', '', cnpj or '')
    if not clean_cnpj:
        raise ValueError("CNPJ não informado para manifestação.")

    # 1. Carregar certificado e chave em memória para assinatura
    private_key, certificate, _ = get_certificate_objects(account, restaurant_id=restaurant_id)
    if not private_key or not certificate:
        raise ValueError("Chave privada ou certificado não encontrados no A1.")

    # 2. Construir XML do evento e assinar
    xml_str, ref_id = build_event_xml(
        cnpj=clean_cnpj,
        access_key=access_key,
        event_type=event_type,
        environment=environment,
        reason=reason,
        seq=seq,
    )

    # Log técnico do XML antes da assinatura
    logger.info(f"--- XML ANTES DA ASSINATURA ---\n{xml_str}")

    signed_xml_str = sign_xml_node(
        xml_str,
        target_node_tag='infEvento',
        reference_id=ref_id,
        private_key=private_key,
        certificate=certificate,
    )

    # Validar que NÃO há prefixos proibidos pela SEFAZ (ns0:, ds:, nfe:, etc.)
    validate_no_forbidden_prefixes(signed_xml_str)

    # Verificação criptográfica local obrigatória antes de qualquer chamada à SEFAZ
    verify_xml_signature(signed_xml_str)
    logger.info("Verificação local da assinatura XMLDSig: VÁLIDA (OK).")

    # Log técnico do XML assinado
    logger.info(f"--- XML DEPOIS DA ASSINATURA ---\n{signed_xml_str}")

    soap_payload = build_soap_envelope(signed_xml_str)

    # Log técnico do SOAP enviado
    logger.info(f"--- SOAP ENVIADO ---\n{soap_payload}")

    # 3. Transmissão SOAP com mTLS
    cert_paths = None
    try:
        cert_paths = get_certificate_paths(account, restaurant_id=restaurant_id)
        cert_path, key_path = cert_paths

        url = WEBSERVICE_URLS.get(environment, WEBSERVICE_URLS['production'])
        headers = {
            'Content-Type': 'application/soap+xml; charset=utf-8',
        }

        logger.info(
            f"SEFAZ RecepcaoEvento: event={event_type} ({EVENT_CONFIG[event_type]['code']}), "
            f"chNFe={access_key}, cnpj={clean_cnpj}, env={environment}"
        )

        response = requests.post(
            url,
            data=soap_payload.encode('utf-8'),
            headers=headers,
            cert=(cert_path, key_path),
            verify=ca_da_sefaz(),  # cadeia nova da Let's Encrypt: `tls_da_sefaz.py`
            timeout=30,
        )
        response.raise_for_status()

        return parse_event_response(response.text, request_xml=signed_xml_str)

    finally:
        if cert_paths:
            cleanup_temp_files(*cert_paths)


def parse_event_response(xml_text: str, request_xml: str = "") -> ManifestationResponse:
    """
    Analisa o retorno da SEFAZ para RecepcaoEvento, extraindo o status do lote
    e o status do evento individual.
    """
    try:
        root = ET.fromstring(xml_text.strip())
    except Exception:
        clean_text = xml_text.strip()
        if clean_text.startswith("<?xml"):
            clean_text = clean_text[clean_text.find("?>") + 2:].strip()
        root = ET.fromstring(clean_text)

    namespaces = {
        'soap': 'http://www.w3.org/2003/05/soap-envelope',
        'nfe': 'http://www.portalfiscal.inf.br/nfe',
    }

    # Status geral do lote (retEnvEvento)
    cstat_lote_el = root.find('.//nfe:cStat', namespaces)
    reason_lote_el = root.find('.//nfe:xMotivo', namespaces)
    batch_cstat = cstat_lote_el.text if cstat_lote_el is not None else "999"
    batch_reason = reason_lote_el.text if reason_lote_el is not None else "Erro desconhecido na resposta SEFAZ"

    # Status do evento individual (retEvento/infEvento)
    ret_inf = root.find('.//nfe:retEvento/nfe:infEvento', namespaces)
    event_cstat = None
    event_reason = None
    protocol = None
    registered_at = None

    if ret_inf is not None:
        cstat_el = ret_inf.find('nfe:cStat', namespaces)
        reason_el = ret_inf.find('nfe:xMotivo', namespaces)
        prot_el = ret_inf.find('nfe:nProt', namespaces)
        dh_el = ret_inf.find('nfe:dhRegEvento', namespaces)

        event_cstat = cstat_el.text if cstat_el is not None else None
        event_reason = reason_el.text if reason_el is not None else None
        protocol = prot_el.text if prot_el is not None else None

        if dh_el is not None and dh_el.text:
            try:
                registered_at = datetime.datetime.fromisoformat(dh_el.text)
            except Exception:
                registered_at = timezone.now()

    logger.info(
        f"SEFAZ RecepcaoEvento retorno: lote_cStat={batch_cstat}, "
        f"evento_cStat={event_cstat}, xMotivo={event_reason or batch_reason}, prot={protocol}"
    )

    return ManifestationResponse(
        batch_cstat=batch_cstat,
        batch_reason=batch_reason,
        event_cstat=event_cstat,
        event_reason=event_reason,
        protocol=protocol,
        registered_at=registered_at,
        raw_xml=xml_text,
        request_xml=request_xml,
    )


def register_science(invoice, user=None) -> tuple[bool, str]:
    """
    Ciência da Operação (210210): diz à SEFAZ que a loja soube da nota e libera
    o XML completo. Aceita uma vez, não reenvia; prazo vencido, nem tenta.
    """
    from apps.inbound_nfe.models import InboundNFe, NFeManifestation

    if not invoice or not invoice.access_key:
        return False, "Chave de acesso inválida."

    # Nota já manifestada (inclusive depois de um 655): a SEFAZ recusaria a
    # Ciência de novo. Antes da idempotência, que voltaria Confirmada para
    # "ciência registrada".
    if ja_tem_manifestacao_final(invoice):
        return True, MENSAGEM_FINAL

    aceita = NFeManifestation.all_objects.filter(
        invoice=invoice, event_code="210210", status=NFeManifestation.STATUS_ACCEPTED).first()
    if aceita:
        invoice.manifestation_status = InboundNFe.MANIFEST_SCIENCE_REGISTERED
        invoice.save(update_fields=['manifestation_status'])
        if invoice.xml_status == InboundNFe.XML_STATUS_FULL_XML_AVAILABLE:
            return True, "Ciência já registrada e XML completo já disponível."
        if fetch_full_xml(invoice):
            return True, f"Ciência já registrada anteriormente (Prot: {aceita.protocol}). XML completo obtido com sucesso!"
        return True, f"Ciência já registrada (Prot: {aceita.protocol}). Aguardando processamento do XML completo pela SEFAZ."

    if ciencia_vencida(invoice):
        return False, MENSAGEM_CIENCIA_VENCIDA

    try:
        registro, resp = transmitir_evento(invoice, 'science', user=user)
    except (EnvioEmAndamento, SemCnpj) as exc:
        return False, str(exc)
    except Exception as e:
        logger.error(f"Erro ao registrar ciência para {invoice.access_key}: {e}", exc_info=True)
        return False, f"Erro ao comunicar com a SEFAZ: {str(e)}"

    if resp.is_success:
        invoice.manifestation_status = InboundNFe.MANIFEST_SCIENCE_REGISTERED
        invoice.xml_status = InboundNFe.XML_STATUS_FULL_XML_PENDING
        invoice.save(update_fields=['manifestation_status', 'xml_status'])
        if fetch_full_xml(invoice):
            return True, f"Ciência da Operação registrada (Prot: {registro.protocol}). XML completo obtido com sucesso!"
        buscar_xml_depois(invoice)
        return True, f"Ciência da Operação registrada (Prot: {registro.protocol}). Aguardando liberação do XML pela SEFAZ."

    if resp.event_cstat == CSTAT_JA_TEM_FINAL:
        return tratar_ja_tem_final(invoice)

    if resp.event_cstat == CSTAT_PRAZO_VENCIDO:
        # Não é erro da nota: ela segue pendente, e a Confirmação ainda serve.
        invoice.manifestation_status = InboundNFe.MANIFEST_NONE
        invoice.save(update_fields=['manifestation_status'])
        return False, MENSAGEM_CIENCIA_VENCIDA

    invoice.manifestation_status = InboundNFe.MANIFEST_ERROR
    invoice.save(update_fields=['manifestation_status'])
    return False, mensagem_da_rejeicao(resp)
