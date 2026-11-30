/**
 * Medidas da etiqueta de gôndola (nome em cima; código de barras à esquerda e
 * preço à direita), calculadas a partir do tamanho da etiqueta.
 *
 * Calculadas, e não tabeladas por modelo, porque a etiqueta pode ser
 * "Personalizada": qualquer largura × altura precisa sair proporcional, sem o
 * preço vazar da borda nem o código de barras ficar baixo demais para o leitor.
 */
/** "1,99" — o valor sem o "R$", que a etiqueta imprime em outro tamanho. */
export function valorSemMoeda(valor) {
  return Number(valor).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const limitar = (valor, min, max) => Math.min(max, Math.max(min, valor));
const mm = (valor) => `${valor.toFixed(2)}mm`;

export function medidasDaGondola(modelo, dados, opcoes = {}) {
  const { w, h } = modelo.etiqueta;
  const pad = limitar(h * 0.07, 1, 2.5);
  const larguraUtil = w - 2 * pad;
  const alturaUtil = h - 2 * pad;

  // Nome: uma linha na tira baixa, duas quando há altura para isso. Nome
  // comprido encolhe a fonte até caber (0,68 = largura média de uma maiúscula
  // em negrito) antes de ser cortado com "…"; o piso de 1,8 mm é o legível.
  const linhasNome = alturaUtil >= 30 ? 2 : 1;
  const fonteCheia = limitar(alturaUtil * 0.14, 1.8, 3.8);
  const porLargura = (larguraUtil * linhasNome) / (Math.max(1, (dados.nome || "").length) * 0.68);
  const fonteNome = limitar(Math.min(fonteCheia, porLargura), 1.8, 3.8);
  // A altura reservada ao nome usa a fonte cheia: o código e o preço não mudam
  // de lugar de um produto para outro na mesma tira.
  const alturaCorpo = alturaUtil - fonteCheia * 1.15 * linhasNome - 0.6;
  const fontePequena = Math.max(1.5, fonteCheia * 0.7);

  // Código de barras: pouco menos da metade da largura, a altura que sobrar.
  const comCodigo = opcoes.mostrarCodigo && dados.codigoInterno;
  const barrasW = larguraUtil * 0.46;
  const barrasH = Math.max(4, alturaCorpo - (comCodigo ? fontePequena * 1.1 : 0));
  const textoCodigo = limitar(alturaCorpo * 0.18, 1.6, 2.6);

  // Preço: o maior que couber na largura que sobra E na altura do corpo.
  // 0,6 é a largura média de um algarismo em negrito em relação ao corpo da
  // fonte; o "+1" é o "R$" pequeno na frente.
  const texto = dados.preco == null ? "0,00" : valorSemMoeda(dados.preco);
  const caracteres = texto.length + (dados.porKg ? 2.2 : 0);
  const larguraPreco = larguraUtil - barrasW - 1.5;
  const fontePreco = Math.min(
    larguraPreco / (caracteres * 0.6 + 1),
    alturaCorpo * (dados.precoDe != null ? 0.68 : 0.85),
  );

  return {
    barrasW,
    barrasH,
    textoCodigo,
    estilo: [
      `--pad:${mm(pad)}`,
      `--fn:${mm(fonteNome)}`,
      `--ln:${linhasNome}`,
      `--fp:${mm(fontePreco)}`,
      `--fs:${mm(fontePequena)}`,
      `--fc:${mm(textoCodigo * 0.8)}`,
      `--bw:${mm(barrasW)}`,
    ].join(";"),
  };
}
