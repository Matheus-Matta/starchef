# IBS e CBS (reforma tributária) no perfil fiscal

Como o StarChef monta o grupo IBS/CBS da NFC-e/NF-e (NT 2025.002-RTC), do
cadastro do produto até o INI da ACBrLib e o JSON da Focus.

## A ideia em uma frase

O produto recebe uma **regra**, nunca um valor. A regra fica no perfil fiscal
(CST, cClassTrib, redução, diferimento). A **alíquota** vem do ano da emissão, e
o **valor** é calculado item a item na hora de emitir.

Exemplo: o perfil "Refrigerante" tem CST `000` e cClassTrib `000001`. Numa
venda de R$ 25,00 em 2026:

| Tributo | Alíquota | Valor |
| --- | --- | --- |
| CBS | 0,9% | R$ 0,23 |
| IBS estadual | 0,1% | R$ 0,03 |
| IBS municipal | 0% | R$ 0,00 |

Em 2027 a alíquota muda, o perfil continua igual e ninguém precisa recadastrar
nenhum produto.

## Calendário de 2027

| Período | CBS | IBS | O cliente paga | PIS/COFINS |
| --- | --- | --- | --- | --- |
| até 31/12/2026 | 0,9% | 0,1% estadual | o preço de sempre | iguais |
| 01/01 a 28/02/2027 | 10,4% | 0,05% estadual + 0,05% municipal | o preço de sempre (só destaque) | iguais |
| a partir de 01/03/2027 | 10,4% | 0,05% + 0,05% | preço com IBS/CBS "por fora" | acabam |

Exemplo de janeiro: prato de R$ 25,00 em `200047` com redução de 40% → CBS a
6,24% = R$ 1,56 destacados, e o cliente paga R$ 25,00.

Fontes: Resolução do Senado 61/2026 (referência de 10,5%), LC 214/2025, arts. 344
e 347 (menos 0,1 ponto, que vira o IBS), comunicado conjunto RFB/CGIBS de
24/12/2026 (cobrança só em 01/03/2027, por acordo homologado no STF e ainda
sujeito a referendo do Plenário) e NT 2025.002 v1.62.

O dia é o de **Brasília** (`ibs_cbs_vigencia.dia_da_emissao`): a emissão é gravada
em UTC, e a venda das 21h30 de 31/12 cairia no ano seguinte.

**Simples Nacional e MEI** (CRT 1, 2 e 4): em 2027 a nota sai sem o grupo, mesmo
com o flag ligado (opção `enviar_no_simples`). O Simples não é obrigado até
28/02/2027.

### Opções da loja (tudo já vem no padrão)

Tela: Configuração fiscal › Reforma tributária › **Regras e alíquotas**. O padrão
mora em `backend/apps/invoices/ibs_cbs_opcoes.py`.

| Opção | Padrão | Quando mudar |
| --- | --- | --- |
| `aliquotas` (por ano) | 2026 e 2027 oficiais | cadastrar 2028 antes de atualizar o sistema |
| `cobranca_desde` | `2027-03-01` | o governo adiar de novo |
| `apos_cobranca` | `recusar` | `sem_grupo` emite a nota sem IBS/CBS |
| `codigo_padrao` | `integral` (`000001`) | `restaurante` (`200047`, 40%) ou `exigir` (vira pendência) |
| `base_sem_tributos` | ligado | o contador pedir a base cheia |
| `taxa_servico_na_base` | ligado | a taxa é repassada aos funcionários (só sai até 15% do consumo) |
| `enviar_no_simples` | desligado | o contador pedir; o formato próprio do Simples não é montado |

`FiscalConfig.ibs_cbs_opcoes` guarda **só o que a loja mudou**. Exemplo: a loja muda
a data para junho e o banco grava `{"cobranca_desde": "2027-06-01"}`. As alíquotas
continuam vindo do sistema, então a de 2028 chega a ela na próxima versão. O campo
sincroniza com a loja.

Até 28/02/2027 a SEFAZ aceita só as alíquotas de 2026 ou de 2027; a partir de
01/03/2027, só as de 2027. Outro valor é rejeitado (1026, 1036 e 1037).

### Códigos comuns num restaurante (confirme com o contador)

| Produto | CST | cClassTrib | Redução |
| --- | --- | --- | --- |
| Prato, lanche e bebida não alcoólica **preparados na casa** | `200` | `200047` | 40 |
| Bebida alcoólica, mesmo preparada na casa | `000` | `000001` | 0 |
| Produto comprado pronto e revendido (ex.: refrigerante em lata) | `000` | `000001` | 0 |

Base: LC 214/2025, arts. 273 a 275.

### Março de 2027: o que falta

A partir de `cobranca_desde`, com `apos_cobranca` em `recusar`, a nota das lojas em regime normal
com o flag ligado é **recusada**, com a mensagem dizendo por quê (a venda fica
paga e a nota, em erro para reenviar). É de propósito: com o preço cheio no
`vProd`, ela declararia imposto a mais. Falta:

1. tirar o IBS/CBS do preço de cardápio: `vProd` sem os tributos, `vItem` e
   `vNFTot` com eles, e pagamento e troco conferidos contra o `vNFTot`;
2. parar de enviar PIS/COFINS;
3. definir com o contador se o IBS/CBS entra na base do ICMS do estado (os
   estados divergem) e se a taxa de serviço sai da base (art. 274: gorjeta
   repassada ao empregado, até 15%). É a opção `taxa_servico_na_base`;
4. Simples: `cAtivSN` e `gTribSN` com a alíquota efetiva do DAS (NT 2026.005);
5. ACBrLib nova: a atual (1.5.0.488) conhece `vItem` e `vNFTot`, mas não os
   campos das NT 2026.005, 2026.008 e 2026.012.

## Onde cada coisa mora

| O quê | Onde |
| --- | --- |
| Campos (perfil e item da nota) | `backend/apps/invoices/models_ibs_cbs.py` (mixin `IbsCbsCampos`) |
| Regra, validação e cálculo | `backend/apps/invoices/ibs_cbs.py` |
| Alíquotas por ano | `ibs_cbs.ALIQUOTAS` |
| Datas, regime e base de cálculo | `backend/apps/invoices/ibs_cbs_vigencia.py` |
| Item no documento neutro (chaves da Focus) | `documento.py`, `_build_item` |
| Tradução para o INI da ACBrLib | `backend/apps/invoices/acbrlib/ini_ibs_cbs.py` |
| Liga/desliga por loja | `FiscalConfig.ibs_cbs_enabled` (tela: Configuração fiscal › Reforma tributária) |
| Cadastro no painel | Financeiro › Perfis fiscais, seção "IBS / CBS" |

## Campos do perfil

| Campo | Obrigatório | Observação |
| --- | --- | --- |
| `ibs_cbs_cst` | quando a loja liga o grupo | um CST só para IBS e CBS |
| `ibs_cbs_cclass_trib` | junto com o CST | 6 dígitos e começa pelo CST (`200003` é do CST `200`) |
| `ibs_cbs_reducao` | só nos CST 200 e 515 | `pRedAliq` em %; 60 = paga 40% da alíquota |
| `ibs_cbs_diferimento` | só nos CST 510 e 515 | `pDif` em % |

Os CST aceitos são `000`, `200`, `410`, `510` e `515`. O `410` (imunidade e
não incidência) leva só o CST e o cClassTrib, sem valores. Os outros CST (550,
620, 800 em diante) exigem grupos que a venda de restaurante não tem, como
tributação regular, monofásica e transferência de crédito. O cadastro recusa
esses CST para a nota não sair pela metade.

**Não confunda com PIS/COFINS.** CST `06` de PIS/COFINS (alíquota zero) não
vira CST zero de IBS/CBS: são tabelas diferentes. Os campos de ICMS, PIS e
COFINS continuam no perfil durante a transição.

## Planilha de importação e exportação

A planilha de Perfis fiscais (botões Exportar/Importar da lista) sai dos campos
do formulário, então as quatro colunas de IBS/CBS vêm nela. Ela aceita o nome
técnico ou o rótulo da coluna:

| Coluna (rótulo) | Nome técnico | Exemplo |
| --- | --- | --- |
| CST do IBS/CBS | `ibs_cbs_cst` | `000` |
| Classificacao tributaria (cClassTrib) | `ibs_cbs_cclass_trib` | `000001` |
| Reducao de aliquota (%) | `ibs_cbs_reducao` | `60` |
| Diferimento (%) | `ibs_cbs_diferimento` | `0` |

O caminho comum é exportar, preencher no Excel e importar de volta. O perfil é
reconhecido pelo nome: o que já existe é atualizado e o que não existe é
criado. O Excel apaga o zero à esquerda (`000` vira `0`, `000001` vira `1`), e
o servidor completa de volta (`ibs_cbs.completar_zeros`). Uma regra impossível
continua recusada e aparece no resultado com o número da linha.

## Liberação: o flag da loja

`FiscalConfig.ibs_cbs_enabled` começa **desligado**. Com ele desligado, o perfil
pode estar preenchido e a nota sai exatamente como antes. O roteiro:

1. Preencher CST e cClassTrib nos perfis, conferidos com o contador.
2. Ligar o flag numa loja em **Homologação** e emitir uma venda.
3. Conferir a nota autorizada (grupo `IBSCBS` em cada item, `IBSCBSTot` no
   total) e só então passar a loja para Produção.

Com o flag ligado, um produto sem CST/cClassTrib leva o `codigo_padrao` da loja. Só
com a opção em `exigir` ele vira pendência do cadastro
(`fiscal_payload["fiscal_profile_issues"]`). A pendência só **bloqueia** a nota
se `strict_fiscal_profile` estiver ligado, a mesma regra do NCM e do CST do ICMS.

## Cálculo

- Base (`vBC`) = valor do item − desconto rateado + outras despesas rateadas. A
  partir de 2027, menos o ICMS, o PIS e a COFINS destacados no item (LC 214/2025,
  art. 12, § 2º, V).
- Alíquota efetiva = alíquota × (100 − redução) / 100, com 4 casas.
- Valor = base × alíquota efetiva, arredondado no item.
- Diferido = valor × diferimento / 100. Na nota sai o valor menos o diferido.
- Total da nota = **soma dos valores já arredondados** de cada item, nunca o
  percentual aplicado ao total.

**Ano sem alíquota cadastrada recusa a nota**, com uma mensagem que aponta a tela
(`ibs_cbs.ALIQUOTAS` é o padrão do sistema). É de propósito: inventar uma alíquota daria uma nota aceita
e errada. Cadastrar o ano seguinte é tarefa de dezembro, e só afeta as lojas
com o flag ligado.

## ACBrLib: o INI

Nomes conferidos no `ACBrNFe.IniReader.pas` (frones/ACBr). Os grupos são seções
**soltas**, numeradas pelo item, e não aninhadas:

```ini
[IBSCBS001]
CST=000
cClassTrib=000001

[gIBSCBS001]
vBC=25.00
vIBS=0.03

[gIBSUF001]
pIBSUF=0.1000
vIBSUF=0.03

[gIBSMun001]
pIBSMun=0.0000
vIBSMun=0.00

[gCBS001]
pCBS=0.9000
vCBS=0.23

[IBSCBSTot]
vBCIBSCBS=25.00

[gIBS]
vIBS=0.03
vCredPres=0.00
vCredPresCondSus=0.00

[gIBSUFTot]
vDif=0.00
vDevTrib=0.00
vIBSUF=0.03

[gIBSMunTot]
vDif=0.00
vDevTrib=0.00
vIBSMun=0.00

[gCBSTot]
vDif=0.00
vDevTrib=0.00
vCBS=0.23
vCredPres=0.00
vCredPresCondSus=0.00
```

Armadilhas do leitor da ACBr:

- `gIBSUF`/`gIBSMun`/`gCBS` só são lidos se `gIBSCBS` existir. Sem ela, os
  valores somem sem erro;
- redução (`pRedAliq`, `pAliqEfet`) e diferimento (`pDif`, `vDif`) são
  **chaves** dentro de `gIBSUF`/`gIBSMun`/`gCBS`, não seções próprias;
- nos totais, `vDif` e `vDevTrib` são obrigatórios mesmo zerados.

## Focus NFe

O documento neutro já usa as chaves da Focus: `ibs_cbs_situacao_tributaria`,
`ibs_cbs_classificacao_tributaria`, `ibs_cbs_base_calculo`,
`ibs_uf_aliquota`/`ibs_uf_valor`, `ibs_mun_aliquota`/`ibs_mun_valor`,
`cbs_aliquota`/`cbs_valor` e, quando houver,
`*_percentual_reducao_aliquota`, `*_aliquota_efetiva`,
`*_percentual_diferimento` e `*_valor_diferido`. A Focus calcula os totais.
Os nomes vieram do guia "IBS e CBS" da Focus. A homologação é que confirma.

## Fora do escopo (por enquanto)

- **Crédito presumido** e **tributação regular** (CST 550): não aparecem na
  venda ao consumidor de restaurante. Entram como campos novos do mixin quando
  houver um caso real, com o código validado pelo contador.
- `vNFTot` (total da nota com IBS/CBS "por fora"): ver "Março de 2027".

## Sincronização

Os campos novos entram no payload sem configuração extra (`FiscalProfile`,
`FiscalConfig` e `InvoiceItem` já sincronizam). O teste
`test_regra_e_flag_viajam_para_a_loja` (em
`backend/apps/invoices/tests/test_ibs_cbs.py`) trava isso.
