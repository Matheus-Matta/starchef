"""No lugar do Smart TEF: guarda o que recebeu e responde o estado combinado."""
from apps.poscontrole.smarttef_cliente import SmartTefErro


class SmartTefFalso:
    def __init__(self):
        self.criadas, self.impressoes, self.cancelados, self.estornos = [], [], [], []
        self.estados = {}  # identificador -> card como a consulta devolve
        self.recusar_estorno = None

    def criar_cobranca(self, **kwargs):
        identificador = f"P{len(self.criadas) + 1}"
        self.criadas.append(kwargs)
        self.estados[identificador] = {"payment_identifier": identificador, "payment_status": "PDT"}
        return {"payment_identifier": identificador, "payment_status": "PDT", "charge_id": kwargs["charge_id"]}

    def consultar_cobranca(self, identificador):
        if identificador not in self.estados:
            raise SmartTefErro("payment order not found", http=400)
        return self.estados[identificador]

    def concluir(self, identificador, **extra):
        self.estados[identificador] = {
            "payment_identifier": identificador, "payment_status": "CNC", "payment_type": "CREDIT",
            "payment_value": 25, "card_brand": "VISA", "nsu_host": "123456", "autorization_code": "A1B2",
            "acquirer": "GETNET", "serial_pos": "PB01", **extra}
        return self.estados[identificador]

    def cancelar_cobranca(self, identificador):
        self.cancelados.append(identificador)
        return {}

    def estornar_cobranca(self, identificador):
        if self.recusar_estorno:
            raise SmartTefErro(self.recusar_estorno, http=400, codigo="PIX_REFUND_NOT_SUPPORTED")
        self.estornos.append(identificador)
        return {}

    def criar_impressao(self, **kwargs):
        self.impressoes.append(kwargs)
        return {"print_identifier": f"I{len(self.impressoes)}", "print_status": "PDT"}

    def consultar_impressao(self, identificador):
        return self.estados.get(identificador, {"print_identifier": identificador, "print_status": "IMP"})
