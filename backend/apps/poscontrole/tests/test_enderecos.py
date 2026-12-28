"""O endereço da API é digitado pelo cliente, e quem chama é o servidor."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.poscontrole.serializers import IntegracaoSerializer


@pytest.mark.parametrize("url", [
    "http://redis:6379/v2", "https://169.254.169.254/latest", "https://localhost:8000/v2",
    "https://poscontrole.com.br.exemplo.com/v2", "http://api.poscontrole.com.br/v2New",
    "https://api.poscontrole.com.br@10.0.0.1/v2"])
def test_endereco_de_fora_e_recusado(url):
    """Sem isso, o cadastro de uma conta fazia o servidor chamar a rede interna e mostrava a resposta na tela."""
    with pytest.raises(ValidationError):
        IntegracaoSerializer().validate_url_base(url)


def test_enderecos_oficiais_passam():
    serializador = IntegracaoSerializer()
    assert serializador.validate_url_base("https://api.poscontrole.com.br/v2New")
    assert serializador.validate_smarttef_url("https://api.smarttef.mobi")
