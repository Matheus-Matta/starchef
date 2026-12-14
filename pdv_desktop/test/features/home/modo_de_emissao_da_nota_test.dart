import 'package:flutter_test/flutter_test.dart';
import 'package:starchef_pdv_desktop/features/home/presentation/modo_de_emissao_da_nota.dart';

void main() {
  group('ModoDeEmissao.doRestaurante', () {
    test('lê os três modos do cadastro do restaurante', () {
      expect(
        ModoDeEmissao.doRestaurante({'nfce_emission_mode': 'always'}),
        ModoDeEmissao.sempre,
      );
      expect(
        ModoDeEmissao.doRestaurante({'nfce_emission_mode': 'on_print'}),
        ModoDeEmissao.aoImprimir,
      );
      expect(
        ModoDeEmissao.doRestaurante({'nfce_emission_mode': 'never'}),
        ModoDeEmissao.nunca,
      );
    });

    test('servidor sem o campo continua emitindo sempre', () {
      // Backend anterior ao modo: parar de emitir ali seria venda sem nota.
      expect(ModoDeEmissao.doRestaurante({}), ModoDeEmissao.sempre);
      expect(ModoDeEmissao.doRestaurante(null), ModoDeEmissao.sempre);
    });
  });

  group('pergunta do DANFE', () {
    test('no modo ao imprimir pergunta mesmo com a chave desligada', () {
      // É a resposta que emite: sem pergunta, a venda ficaria sem nota calada.
      expect(
        ModoDeEmissao.aoImprimir.pergunta({'ask_print_danfe': false}),
        isTrue,
      );
    });

    test('no modo sempre segue a chave do restaurante', () {
      expect(ModoDeEmissao.sempre.pergunta({'ask_print_danfe': true}), isTrue);
      expect(
        ModoDeEmissao.sempre.pergunta({'ask_print_danfe': false}),
        isFalse,
      );
    });

    test('no modo nunca não pergunta', () {
      expect(ModoDeEmissao.nunca.pergunta({'ask_print_danfe': true}), isFalse);
    });
  });

  group('emitirConformeOModo', () {
    Future<int> emissoes(ModoDeEmissao modo, Future<bool>? danfe) async {
      var vezes = 0;
      await emitirConformeOModo(
        modo: modo,
        danfe: danfe,
        emitir: () async => vezes++,
      );
      return vezes;
    }

    test('sempre emite, sem esperar a pergunta', () async {
      expect(await emissoes(ModoDeEmissao.sempre, null), 1);
      expect(await emissoes(ModoDeEmissao.sempre, Future.value(false)), 1);
    });

    test('ao imprimir só emite com o sim do operador', () async {
      expect(await emissoes(ModoDeEmissao.aoImprimir, Future.value(true)), 1);
      expect(await emissoes(ModoDeEmissao.aoImprimir, Future.value(false)), 0);
      expect(await emissoes(ModoDeEmissao.aoImprimir, null), 0);
    });

    test('nunca emite sozinho, nem com o sim', () async {
      expect(await emissoes(ModoDeEmissao.nunca, Future.value(true)), 0);
    });
  });
}
