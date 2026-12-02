# AssisTec

Sistema de gestão para loja de assistência técnica e venda de celular. Aplicativo
**nativo para Windows**, escrito em Python com PySide6 (Qt), que funciona
**inteiramente sem internet** — os dados ficam em um SQLite no próprio
computador da loja.

![Painel do sistema](assistec-desktop/capturas/painel.png)

## O que tem aqui

| Pasta | O que é |
| --- | --- |
| [`assistec-desktop/`](assistec-desktop/) | O sistema em si: as 20 telas da loja, o Balcão em executável separado, e o sistema de administração de quem vende. [Documentação completa](assistec-desktop/README.md). |
| [`assistec-nuvem/`](assistec-nuvem/) | Dois endereços de leitura na Vercel que entregam licenças e avisos de atualização já assinados. Não assina nada. |

## Começar

```bash
python -m venv .venv
.venv\Scripts\pip install -r assistec-desktop\requisitos.txt
.venv\Scripts\python assistec-desktop\executar.py
```

Na primeira abertura o sistema oferece dados de demonstração.

## O que o projeto cobre

Ordens de serviço com checklist de entrada e de bancada, fotos do aparelho,
orçamentos, contratos, balcão de vendas, estoque por IMEI, caixa, compras,
financeiro, comissão de equipe, relatórios, etiquetas com código de barras,
emissão de NF-e e NFS-e pela Focus NFe, aplicativo web para o técnico na
bancada, e um motor de atualização que troca a versão sem encostar nos dados.

São **983 testes**. Além das regras de negócio, eles montam as janelas de
verdade e verificam que nenhum controle é decorativo, que o tema alcança todas
as telas, que nenhuma tela passa da largura do monitor, e que a assinatura
Ed25519 bate com os vetores oficiais da RFC 8032.

```bash
.venv\Scripts\python -m unittest discover -s assistec-desktop\testes -q
```

## Licenciamento: desligado neste código

A constante `CHAVE_PUBLICA` em
[`assistec/licenca.py`](assistec-desktop/assistec/licenca.py) está vazia. Sem
chave de emissor não há autoridade que licencie nada, e o sistema abre livre —
tudo liberado, nada expira.

O código do licenciamento está aqui por inteiro, e funciona: quem for revender
gera o próprio par de chaves em Administração → Configurações e cola a metade
pública nessa constante antes de gerar o executável. A partir daí o programa
passa a exigir licença assinada por essa chave.

A metade privada fica em `%LOCALAPPDATA%\AssisTecAdmin\emissor.chave` e não
está — nem pode estar — neste repositório.

## Decisões que valem saber antes de mexer

**Dinheiro é inteiro.** Todo valor circula em centavos (`int`), nunca em ponto
flutuante. A conversão para texto acontece só na borda.

**Enum de domínio não herda `str`.** Quando herda, o Qt converte o valor
guardado nos combos para texto puro e a leitura devolve string em vez do enum.

**Tabela de cor guarda o nome, não o valor.** Constante de módulo é lida uma
vez, no arranque, e congelaria a paleta daquele instante — foi assim que as
etiquetas de cinco telas ficaram com a cor do tema claro depois de trocar para
o escuro.

**Nenhum controle é decorativo.** Botão, caixa de seleção, campo de busca e
tabela precisam ter ação ligada, e há teste que reprova o que não tiver.

## Licença

MIT. Veja [LICENSE](LICENSE).
