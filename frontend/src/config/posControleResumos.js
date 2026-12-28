/**
 * Os textos curtos que a integração POS Controle mostra nos avisos dos botões
 * (Testar conexão, Sincronizar, Testar V3New) e a regra de quando os botões
 * que falam com a POS aparecem. Ver `posControleResource.js`.
 */
/** `[{"Qualquer": {"XxxID": "1", "Name": "Ativo"}}]` -> `1=Ativo, ...`. */
export function resumirTabela(linhas) {
  return (Array.isArray(linhas) ? linhas : [])
    .map((linha) => Object.values(linha || {})[0] || {})
    .map((dados) => {
      const id = Object.entries(dados).find(([chave]) => /ID$/i.test(chave))?.[1];
      return id ? `${id}=${dados.Name ?? dados.ShortName ?? "?"}` : null;
    })
    .filter(Boolean)
    .join(", ");
}

const NOMES_DAS_TABELAS = {
  status: "Status",
  tipos_de_produto: "Tipos de produto",
  unidades: "Unidades",
  formas_de_pagamento: "Formas de pagamento",
};

export function resumirTabelas(tabelas) {
  return Object.entries(NOMES_DAS_TABELAS)
    .map(([chave, nome]) => `${nome}: ${resumirTabela(tabelas?.[chave]) || "-"}`)
    .join(" · ");
}

/** Com usuário, senha e chave a POS aceita a conexão: o botão já pode aparecer. */
export function integracaoConfigurada(row) {
  return Boolean(row?.usuario && row?.senha_configurada && row?.chave_configurada);
}

/** `{"/poscardapio/lstPedidos": "3 registro(s)", ...}` -> uma linha por endpoint. */
export function resumirV3New(data) {
  return Object.entries(data || {}).map(([caminho, resumo]) => `${caminho}: ${resumo}`).join(" · ");
}

export function resumirSincronizacao(data) {
  const existentes = data?.ja_existiam ? ` ${data.ja_existiam} já existia(m) na POS e foi(ram) atualizado(s).` : "";
  return `${data?.produtos ?? 0} produto(s) e ${data?.grupos ?? 0} grupo(s) enviados.${existentes}`;
}
