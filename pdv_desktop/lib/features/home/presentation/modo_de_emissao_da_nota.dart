/// QUANDO a NFC-e da venda é emitida — `nfce_emission_mode` do restaurante
/// (`backend/apps/restaurants/emissao_da_nota.py`).
///
/// * [sempre]: o pagamento emite; a pergunta do DANFE, se ligada, decide só o
///   papel. Era o único jeito, e é o que vale quando o servidor não manda o
///   campo (backend anterior a ele).
/// * [aoImprimir]: o servidor NÃO emite no pagamento. O PDV pergunta
///   "Imprimir a NFC-e?" sempre, e só o "sim" emite e imprime.
/// * [nunca]: nada é emitido sozinho, nem perguntado. O botão "Emitir NFC-e"
///   do pedido continua valendo — ali é o operador pedindo.
enum ModoDeEmissao {
  sempre,
  aoImprimir,
  nunca;

  static ModoDeEmissao doRestaurante(Map<String, dynamic>? restaurante) =>
      switch ('${restaurante?['nfce_emission_mode'] ?? ''}') {
        'on_print' => aoImprimir,
        'never' => nunca,
        _ => sempre,
      };

  /// O PDV pergunta "Imprimir a NFC-e?" depois da venda?
  ///
  /// No [aoImprimir] pergunta mesmo com `ask_print_danfe` desligado: é a
  /// resposta que emite, e sem ela a venda ficaria sem nota calada.
  bool pergunta(Map<String, dynamic>? restaurante) => switch (this) {
    sempre => restaurante?['ask_print_danfe'] == true,
    aoImprimir => true,
    nunca => false,
  };
}

/// Lembrete no modal do [ModoDeEmissao.aoImprimir]: "Cancelar" ali não é só
/// não gastar papel, é a venda ficar sem NFC-e.
const avisoDeEmissaoAoImprimir = '\nA NFC-e só é emitida se imprimir.';

/// Emite a nota da venda paga conforme o [modo].
///
/// No [ModoDeEmissao.aoImprimir] espera a resposta da pergunta ([danfe]):
/// "não", modal fechado ou nenhuma impressora escolhida = nenhuma nota.
Future<void> emitirConformeOModo({
  required ModoDeEmissao modo,
  required Future<bool>? danfe,
  required Future<void> Function() emitir,
}) async {
  switch (modo) {
    case ModoDeEmissao.sempre:
      await emitir();
    case ModoDeEmissao.nunca:
      return;
    case ModoDeEmissao.aoImprimir:
      if (danfe == null || !await danfe) return;
      await emitir();
  }
}
