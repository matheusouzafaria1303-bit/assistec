# AssisTec — sistema para assistência técnica e loja de celular

Aplicativo **nativo para Windows**, escrito em Python com PySide6 (Qt). Cobre os
dois lados do balcão: as **ordens de serviço** da bancada e a **venda** de
acessórios e aparelhos, com estoque, caixa, compras e financeiro no mesmo lugar.

Funciona **inteiramente sem internet**: os dados ficam em um banco SQLite no
próprio computador.

![Painel do sistema](capturas/painel.png)

## Como rodar

```bash
python -m venv .venv
.venv\Scripts\pip install -r requisitos.txt
.venv\Scripts\python executar.py
```

Na primeira abertura o sistema pergunta se você quer carregar dados de
demonstração para conhecer as telas. Apague-os em **Configurações → Apagar todos
os registros** quando for começar a usar de verdade.

## Como instalar na loja

```bash
.venv\Scripts\pip install -r requisitos-dev.txt
.venv\Scripts\python ferramentas\gerar_executavel.py
```

Isso cria três pastas:

* `dist\AssisTec` — o sistema inteiro, para o computador do escritório;
* `dist\AssisTecBalcao` — só o caixa, para o computador da frente da loja;
* `dist\AssisTecAdmin` — o sistema de quem **vende** o AssisTec, que não vai
  para loja nenhuma. Veja [Vender para várias lojas](#vender-para-várias-lojas).

Copie a pasta que interessa para cada computador e crie um atalho para o `.exe`
na área de trabalho. Não é preciso instalar Python lá. Se a loja tem um
computador só, use apenas o `dist\AssisTec` — o Balcão já é uma das telas dele.

## O que o sistema faz

O menu da esquerda é separado por assunto — **Ferramentas**, **Atendimento**,
**Estoque**, **Dinheiro**, **Gestão** e **Sistema** —, e dentro de cada grupo a
ordem segue o dia da loja. Dezenove telas numa lista corrida viravam uma parede
de nomes: quem está no balcão não procura relatório, e quem fecha o mês não
procura o PDV.

As **ferramentas abrem o menu** porque são consultadas no meio do atendimento,
com o cliente na frente — "quanto vale o meu?" não espera ninguém procurar. E
cada uma é uma tela inteira, não uma aba espremida dentro de outra.
"Balcão" fica no atendimento e "Vendas" no dinheiro de propósito: um é onde a
venda acontece, o outro é o registro dela depois de feita.

**Cada grupo abre e fecha** com um clique no título — a seta ao lado diz o
estado. Quem só atende no balcão fecha Estoque, Dinheiro e Gestão e fica com
cinco linhas na tela. O que ficou fechado continua fechado na próxima abertura,
e ir para uma tela de grupo fechado (por atalho ou por um botão de outra tela)
reabre o grupo — senão a tela trocaria sem nada no menu mostrar para onde.

| Tela | Para que serve |
| --- | --- |
| **Painel** | A bancada e o balcão de hoje: ordens abertas, em reparo, prontas, atrasadas, a receber, recebido no mês e peças que precisam de reposição. |
| **Balcão (PDV)** | Venda no caixa: leitor de código de barras, carrinho, desconto, pagamento em várias formas e cupom impresso. |
| **Ordens de serviço** | Abertura da OS, busca por número/cliente/aparelho/IMEI/defeito e filtro por etapa. |
| **Orçamentos** | A proposta antes do compromisso: de produto, de serviço ou mista. Validade, folha impressa e aprovação que vira venda ou ordem de serviço. |
| **Contratos** | Contrato de serviço, termo de garantia, garantia estendida e venda parcelada, com o texto escrito pela própria loja. |
| **Notas fiscais** | Emissão de NF-e e NFS-e pela Focus NFe, com o estado de cada nota, o XML, o DANFE e o cancelamento. |
| **Vendas** | Histórico do balcão: o que foi levado, como foi pago, lucro por venda e devolução. |
| **Tela da ordem** | Laudo, solução, peças, pagamentos, fotos, histórico e os botões da próxima etapa do atendimento. Imprime a ficha, abre o WhatsApp com a mensagem certa para a etapa e avisa quando o aparelho voltou dentro da garantia de um serviço anterior. |
| **Clientes** | Cadastro em dois níveis — simples para o balcão, completo para nota fiscal — e o perfil: quanto já gastou em serviços e em compras, o que está em aberto, ticket médio, aparelhos, serviços e pagamentos. |
| **Produtos** | Peças, acessórios, aparelhos e serviços em um cadastro só: código de barras, margem, alerta de mínimo e controle de aparelho por IMEI. |
| **Compras** | Entrada de mercadoria do fornecedor ou do cliente (aparelho na troca), com atualização de custo e lançamento em contas a pagar. |
| **Caixa** | Abertura com fundo de troco, sangria, suprimento e conferência do fechamento. |
| **Financeiro** | Entradas de serviço e de balcão, ordens com saldo em aberto, contas a pagar e resultado do período. |
| **Relatórios** | Três olhares: desempenho por técnico, vendas e comissão por vendedor, e o giro de cada produto. |
| **Equipe** | Cadastro de técnicos e vendedores, comissão por função e por tipo de aparelho, extrato, saldo a receber e histórico de bancada. |
| **Ferramentas** | Cinco telas com as contas do ramo: quanto vale o usado do cliente, simulador de troca, taxa de cartão, conferência de IMEI, e etiquetas com catálogo. |
| **Configurações** | Dados da loja, idioma, **formas de recebimento**, termos de garantia e do cupom, cópia de segurança, importação e exportação de planilhas e aplicativo do técnico. |
| **Aplicativo do técnico** | Página aberta no celular, na rede da loja: fila da bancada, checklists, fotos pela câmera, laudo, etapas e revisão de orçamento. |

### O caminho de uma ordem

```
Em orçamento → Aguardando cliente aceitar orçamento → Aprovado
                        ↓                               ↓
                    Recusado                       Em bancada → Pronto para retirada → Entregue
                                                        ↓  ↑
                                                 Aguardando peça
```

Da bancada, o técnico pode **reenviar o orçamento**: quando abre o aparelho e
descobre mais serviço, ajusta o valor e a ordem volta para o cliente aprovar,
sem perder nada do que já foi registrado.

A tela da ordem mostra apenas os botões que fazem sentido na etapa atual; qualquer
outra situação continua acessível pela lista "Outra situação". Toda passagem fica
registrada no histórico, com data, hora e responsável.

### Checklists de entrada e de bancada

Cada ordem nasce com duas listas de conferência:

* **Entrada** — preenchida no balcão, com o cliente presente: se liga, se a tela
  tem trinco, se há sinal de líquido, quais acessórios ficaram. É o que protege
  os dois lados quando alguém pergunta depois "mas já estava assim?".
* **Bancada** — preenchida pelo técnico: defeito reproduzido, limpeza feita,
  parafusos no lugar, testes de carga e de rede, aparelho limpo para entrega.

Cada item aceita **Certo**, **Problema** ou **Não se aplica**, com observação, e
guarda quem conferiu e a que horas. Os itens do modelo são o ponto de partida —
a loja pode acrescentar um item avulso a qualquer ordem.

As conferências aparecem no perfil do cliente, dentro do serviço em que foram
feitas: em **Clientes → Serviços**, os botões **Ver conferências** e **Linha do
tempo** mostram tudo que aconteteu naquele atendimento, com data e hora.

### Fotos do aparelho

A discussão no balcão é quase sempre comparativa — "como chegou?", "por que
custa isso?", "o que foi feito?". Por isso a ordem guarda fotos em três
momentos, na aba **Fotos**:

* **Entrada** — o estado em que o aparelho chegou, registrado com o cliente
  presente. É o que responde a "mas já estava assim?".
* **Orçamento** — o que justifica o preço: a peça queimada, a placa oxidada.
* **Bancada** — o que o técnico encontrou e o que fez, com uma descrição ao
  lado de cada imagem.

![Fotos do aparelho na ordem de serviço](capturas/fotos.png)

Cada foto guarda a legenda, a data, a hora e quem registrou. As imagens ficam em
uma pasta `fotos/` ao lado do banco de dados e são reduzidas para no máximo 1600
pixels: uma foto de celular de 4000 pixels entra ocupando cerca de 30 KB, então
o disco da loja não enche.

O técnico fotografa pelo celular, direto do aplicativo da bancada — o botão abre
a câmera, não a galeria.

### Relatórios

A tela tem três abas.

**Por técnico** responde quanto cada um entregou no período escolhido: o
número de ordens, o faturamento, o custo das peças, o lucro, o ticket médio e o
prazo médio da entrada até a entrega. Ao lado, a situação de agora — quantas
ordens ainda estão com ele, quantas estão atrasadas e quantos itens de checklist
faltam conferir.

As colunas de entrega olham o intervalo escolhido; as de carga atual mostram o
presente, independentemente das datas. Dois cliques em um técnico abrem a lista
de ordens dele.

**Por vendedor** faz o mesmo do lado do balcão, com a comissão do período.

**Produtos vendidos** mostra o giro: quantas unidades saíram de cada produto,
quanto renderam, quanto custaram e a margem — é o relatório que diz o que
repor e o que está parado.

![Relatório por técnico](capturas/relatorios.png)

### Orçamentos: produto, serviço e os dois juntos

Antes de qualquer compromisso vem a pergunta do cliente: "quanto fica?". A aba
**Orçamentos** responde no papel — e guarda a resposta.

![Orçamentos](capturas/orcamentos.png)

**Três tipos, uma tela.** A proposta pode ser só de produto (a lista de
acessórios que a cliente foi pensar em casa), só de serviço (o conserto que
ainda não tem peça definida) ou **mista** — que é o comum, porque quase todo
conserto leva peça. Cada linha é marcada como produto ou serviço, e a coluna
**Contém** diz de olho qual dos três a proposta é.

**Nada sai do estoque.** Orçamento não é venda: a peça continua disponível
para quem chegar antes. A baixa só acontece quando o cliente aprova.

**A peça pode nem existir ainda.** Metade dos orçamentos de assistência cita
peça que a loja não tem — "tela original, sob encomenda". A linha avulsa
resolve isso sem exigir cadastro de um produto que talvez nunca seja comprado.

**Validade que o sistema cobra.** Cada proposta vale até uma data. Passou dela
sem resposta, ela aparece como **Vencida** — em vermelho, contada num
indicador próprio. Não é um estado gravado: é uma conta feita toda vez que se
olha, porque estado que depende do calendário só fica certo se alguém rodar
uma rotina todo dia, e ninguém roda.

**Aprovou: vira documento.** O orçamento aprovado gera uma **venda no balcão**
ou uma **ordem de serviço**, e passa a apontar para ela.

* **Ordem de serviço** — os serviços viram a mão de obra da OS e os produtos
  entram como peças usadas, dando baixa no estoque. Só é oferecida quando há
  aparelho na proposta: sem ele a bancada não teria o que receber.
* **Venda no balcão** — tudo vira carrinho aberto, e o Balcão abre com ele na
  tela para receber. O serviço entra como linha sem estoque — é o caso da
  película aplicada na hora.

Daí em diante quem manda no dinheiro é o documento gerado. O orçamento fica
como registro do que foi combinado, e não muda mais: para propor outro preço,
**Duplicar** cria uma proposta nova com as mesmas linhas e preserva a
anterior.

**O recusado também fica.** É ele que dá sentido à **taxa de conversão** no
alto da tela: de cada dez propostas respondidas, quantas viraram serviço. Sem
guardar o "não", esse número seria só propaganda.

**A folha que o cliente leva** separa produtos de serviços, mostra os dois
subtotais, a validade, o prazo de entrega e a ressalva de que defeito não
previsto gera novo orçamento antes de qualquer serviço. Sai na impressora ou
em PDF, pelo mesmo diálogo do Windows.

![Orçamento impresso](capturas/orcamento_impresso.png)

### O caixa em um programa separado

A loja tem dois computadores: o do escritório, com o sistema inteiro, e o da
frente, onde alguém atende a fila. Quem está atendendo não usa relatório nem
cadastro — usa duas telas: **vender** e **cuidar da gaveta**.

Por isso são dois executáveis:

| Programa | Para quem | O que abre |
| --- | --- | --- |
| `AssisTec.exe` | O computador do escritório | As quinze telas |
| `AssisTecBalcao.exe` | O computador do caixa | Balcão e Caixa, só |

![Balcão em programa separado](capturas/balcao_exe.png)

**O banco é o mesmo.** O que é vendido no caixa aparece no sistema na hora, o
estoque é um só e o fechamento da gaveta é o mesmo. Não há sincronização,
importação nem exportação entre os dois: é o mesmo arquivo.

**A primeira pergunta do caixa é onde estão os dados.** Ele pergunta uma vez,
na primeira abertura, e guarda a resposta:

* **neste computador** — usa o banco local, para quem roda os dois programas na
  mesma máquina;
* **em outro computador da loja** — aponta para uma pasta compartilhada, que é
  o caso do caixa separado.

A escolha fica num arquivinho ao lado da pasta de dados, e não dentro do banco:
é ela que diz **qual** banco abrir, então não poderia morar lá dentro. A
variável de ambiente `ASSISTEC_DB` continua mandando mais que a tela, para quem
prefere apontar a máquina inteira de uma vez.

**Pasta errada é o pior engano possível**, e por isso a tela avisa antes: se
não houver banco na pasta escolhida, ela diz com todas as letras que seguir
adiante cria um banco vazio e o caixa abrirá sem nenhum produto da loja. Se a
pasta da rede estiver fora do ar na abertura, o caixa mostra qual caminho falhou
e esquece a escolha, para poder perguntar de novo — em vez de morrer com um
erro que ninguém no balcão saberia ler.

**Dois computadores num arquivo só.** O SQLite aguenta, mas com uma regra: o
modo WAL — que deixa ler enquanto grava — coordena os programas por memória
compartilhada, e memória compartilhada não atravessa a rede. Um banco em WAL
aberto por dois computadores corrompe.

Por isso o sistema decide o modo pelo **lugar do arquivo**: no disco da
máquina, WAL; numa pasta compartilhada, o modo antigo, que funciona pela rede.
E a decisão fica gravada dentro do próprio banco — depois que um computador o
alcançou pela rede, nem o que hospeda a pasta volta a abri-lo em WAL, porque
isso trancaria o outro para fora. As duas pontas também esperam até oito
segundos por uma gravação alheia, em vez de desistir com "database is locked".

Para instalar, copie **só a pasta `dist/AssisTecBalcao`** para o computador do
caixa. É a pasta do balcão que vai para o balcão; o resto do sistema não
precisa estar lá.

```bash
python ferramentas/gerar_executavel.py            # os dois
python ferramentas/gerar_executavel.py balcao     # só o caixa
```

### Nota fiscal

O AssisTec monta a nota; quem emite é a **Focus NFe**. Ela assina com o
certificado digital e conversa com a SEFAZ do estado ou com a prefeitura — por
isso o certificado não precisa estar instalado no computador da loja, e sim na
conta da Focus.

![Notas fiscais](capturas/notas.png)

São duas notas, porque a lei são duas:

* **NF-e** para a mercadoria — peça, acessório, aparelho. Sai de uma venda
  concluída no balcão.
* **NFS-e** para o serviço — o conserto. Sai de uma ordem entregue, e leva só
  a mão de obra: peça é mercadoria e vai na outra nota.

**O que o produto precisa carregar.** O cadastro ganhou os campos que a nota
exige: NCM, CEST, CFOP, unidade comercial, origem, situação do ICMS (CSOSN no
Simples, CST no regime normal), PIS e COFINS. Para serviço, o item da lista da
Lei Complementar 116, o código NBS e a alíquota de ISS.

Nada disso é obrigatório para salvar um produto: quem cadastra uma peça às
pressas com o cliente na frente não pode ser barrado por um NCM. O rodapé do
cadastro diz o que falta, a lista de Produtos tem a coluna **Nota** e um filtro
"só os que ainda não podem ir para uma nota" — para a loja acertar tudo de uma
vez, e não descobrir o buraco na hora em que o cliente pede a nota.

**A emissão é assíncrona.** A nota é aceita e entra na fila da SEFAZ; só depois
vira autorizada ou recusada. A tela de Notas fiscais existe para isso: ela
consulta sozinha, ao abrir, tudo que ficou processando — quem emitiu e fechou o
sistema encontra o resultado esperando. A recusa vem com o motivo da SEFAZ
escrito ("Rejeicao: NCM nao informado para o item 1"), que é o que diz o que
consertar.

**Tentar de novo é seguro.** Cada nota vai com uma referência escolhida pelo
sistema — `venda-12` é sempre a nota da venda 12 — e a Focus reconhece a
referência. Reenviar depois de uma queda de internet não emite duas notas.

**Homologação e produção.** Em Configurações → Nota fiscal ficam o token da
conta, a série e o interruptor do ambiente. Em homologação as notas servem para
testar e não têm valor fiscal; em produção cada uma é um documento de verdade,
em nome da loja, cancelável em até 24 horas — e a tela diz isso antes de cada
envio, não depois. O token fica escondido no campo e é guardado só no banco
local.

**O que ainda não faz:** carta de correção, inutilização de numeração e NFC-e
com QR Code de consumidor. A API da Focus tem os três; o sistema ainda não os
expõe.

### Contratos: o papel que o cliente assina

Quatro documentos, uma tela: **contrato de serviço**, **termo de garantia**,
**garantia estendida** e **venda parcelada**. São o mesmo documento com dados
diferentes — um texto da loja com os campos do atendimento preenchidos —, e é
por isso que moram juntos.

![Contratos](capturas/contratos.png)

**O texto é da loja.** Cada tipo tem um modelo, e o modelo é editável: a loja
escreve as próprias cláusulas e o sistema preenche o resto. Onde precisar de um
dado do atendimento, escreve-se o campo entre chaves — `{cliente}`,
`{aparelho}`, `{valor}`, `{tabela_parcelas}` — e ele é trocado na hora de
gerar. São 28 campos disponíveis, com um botão que insere o escolhido no ponto
do cursor.

![Modelo de contrato](capturas/contrato_modelo.png)

Campo escrito errado **sai no papel do jeito que foi digitado**, e a tela avisa
antes: sumir em silêncio esconderia o engano até alguém ler o contrato
impresso. O sistema também aponta o contrário — campo citado no modelo que
ficou sem dado, que sairia como espaço em branco.

**Os modelos já vêm prontos**, um de cada tipo, para a loja trabalhar no mesmo
dia. São um ponto de partida, não uma peça jurídica: ajuste as cláusulas ao que
a sua loja pratica e peça a um advogado para revisar. Modelo apagado não
volta na próxima abertura do sistema.

**O texto assinado não muda mais.** O contrato guarda o corpo já resolvido, e
não uma referência ao modelo — corrigir o modelo amanhã não pode reescrever o
que o cliente assinou hoje, porque ele tem uma via na mão. Pelo mesmo motivo,
contrato assinado não é apagado: para cancelá-lo, tira-se a assinatura antes.

**A venda parcelada faz a conta.** Entrada, número de parcelas e primeira data
viram a tabela de vencimentos que sai no papel — com os centavos que não
dividem indo para a primeira parcela, e o dia 31 virando o último dia do mês
curto. O contrato registra o combinado; **quem cobra continua sendo o crediário
da venda**, no Financeiro.

![Contrato impresso](capturas/contrato_impresso.png)

**A garantia estendida tem começo e fim.** A tela conta quantas coberturas
estão em vigor e quantas vencem nos próximos 30 dias — que é quando vale a pena
oferecer a renovação.

**O que ainda não faz:** o contrato não gera as parcelas como contas a receber
por conta própria, e não dispara aviso automático de fim de garantia. Os dois
números aparecem na tela; a cobrança e o telefonema continuam com a loja.

### Balcão: a venda de acessórios e aparelhos

A tela **Balcão** é feita para uma mão só e para o leitor de código de barras: o
cursor nasce no campo de busca, cada bipe põe o item no carrinho e o cursor
volta para lá. `F2` recebe, `Esc` limpa a busca.

![Balcão](capturas/pdv.png)

* **Bipe ou digite** — o leitor encontra pelo código de barras; digitando o nome,
  a lista sugere o que existe em estoque. Bipar o mesmo produto de novo vira
  quantidade, não uma segunda linha.
* **Estoque na hora** — o produto sai do saldo assim que entra no carrinho, e não
  no fim: enquanto está lá, ninguém vende a mesma unidade em outro atendimento.
  Retirar do carrinho ou cancelar devolve tudo.
* **Aparelho sai por IMEI** — ao vender um celular, o sistema pergunta qual
  unidade está saindo e grava o IMEI na venda e no cupom.
* **Cliente com busca** — `F3` abre a busca por nome, telefone ou documento,
  com cadastro rápido no mesmo lugar. Se o cliente tem uma OS em aberto, o
  sistema oferece ligar a venda a ela: a ordem passa a mostrar o que ele levou
  junto.
* **Recebimento dividido** — Pix mais dinheiro, cartão mais o aparelho dado na
  troca: cada forma vira uma linha e o sistema só fecha quando o total bate.
  Troco em dinheiro não é lançado como recebido, senão o caixa fecharia com
  sobra que não existe.
* **Cupom** — sai no formato da bobina de 80 mm, com os itens, as formas de
  pagamento e o texto de troca da loja. Não é documento fiscal.

![Cupom da venda](capturas/cupom.png)

### Produtos: peça, acessório, aparelho e serviço

Um cadastro só para tudo que sai da loja, com o tipo dizendo como cada um se
comporta:

| Tipo | Como funciona |
| --- | --- |
| **Peça** | Usada no reparo. Sai da OS ou da venda e baixa o saldo. |
| **Acessório** | Capinha, película, carregador. Vendido pelo balcão. |
| **Aparelho** | Celular novo ou seminovo. Pode ser controlado **unidade a unidade, pelo IMEI**. |
| **Serviço** | Aplicação de película, backup. Não tem saldo: pode ser prestado quantas vezes for preciso. |

Cada produto guarda código interno, código de barras, marca, categoria, custo,
preço e a **margem calculada sobre o preço de venda** — que é como o balcão
pensa. O preço abaixo do custo é recusado no cadastro; o desconto, se for o
caso, se dá na venda.

Produto que saiu de linha não é excluído: desmarcar **Ativo** o tira das buscas
do balcão sem apagar o histórico das vendas e ordens em que ele aparece.

### Aparelhos por IMEI

Celular não se conta por saldo — se conta um a um. A aba **Aparelhos por IMEI**
mostra cada unidade com número de série, custo daquela unidade, situação e data
de entrada. O saldo do modelo é a contagem das unidades em estoque, então nunca
diverge da prateleira.

![Aparelhos por IMEI](capturas/estoque_imei.png)

Uma unidade pode ser marcada **com defeito** (sai do estoque vendável sem sumir
do histórico) ou **devolvida ao estoque**. IMEI já vendido não é excluído: é a
prova de qual aparelho o cliente levou.

### Caixa

O caixa responde a uma pergunta só: no fim do turno, o que está na gaveta bate
com o que o sistema registrou?

![Caixa](capturas/caixa.png)

Abre com o **fundo de troco**, recebe as vendas do dia e aceita **sangria**
(dinheiro que sai — depósito, pagamento em espécie) e **suprimento** (dinheiro
que entra). Só o dinheiro vivo entra na conferência; cartão e Pix aparecem à
parte, porque não passam pela gaveta.

No fechamento o sistema mostra o esperado e pede o valor contado. Se houver
diferença, **exige uma explicação antes de fechar** — é o que permite investigar
depois. Cada turno fechado fica no histórico com o esperado, o contado e a
diferença.

### Compras e fornecedores

A entrada de mercadoria é o outro lado da venda: sem ela o estoque nunca sobe e
o custo do produto fica congelado no valor do cadastro inicial.

Cada entrada soma no estoque, **atualiza o custo do produto** para o da última
compra e, opcionalmente, lança a nota em **contas a pagar** com o vencimento
escolhido. Aparelho entra com um IMEI por unidade — a quantidade tem que bater
com o número de linhas, e um IMEI já cadastrado é recusado.

A mesma tela recebe o **aparelho usado que o cliente deixa na troca**: a origem
passa a ser o cliente, o aparelho entra no estoque com o custo combinado e não
gera conta a pagar, porque já foi pago com desconto na venda.

### Contas a pagar

Aluguel, energia, fornecedor, imposto: o que a loja deve, com vencimento,
categoria e baixa. A conta vencida aparece em vermelho na lista e conta no
painel; a baixa registra a forma e a data, e pode ser desfeita se tiver sido
lançada errado.

![Contas a pagar](capturas/contas_a_pagar.png)

### Cadastro de cliente: simples e completo

O balcão não pode virar preenchimento de formulário. Por isso o cadastro tem
dois níveis, no mesmo registro:

* **Simples** — nome e telefone. Basta para abrir uma OS ou fechar uma venda.
* **Completo** — o que a nota fiscal exige: CPF ou CNPJ, endereço destrinchado
  (CEP, rua, número, complemento, bairro, cidade, UF), e-mail. Junto vêm os
  dados que a loja usa no dia a dia: **data de nascimento**, **WhatsApp** e um
  **segundo WhatsApp** (do filho, do responsável), razão ou nome social, e
  inscrição estadual para empresa.

![Cadastro completo](capturas/cadastro_completo.png)

O nível completo fica escondido até alguém marcar a opção — e abre sozinho
quando o cliente já tem esses dados. Enquanto falta algo, a tela diz **o quê**,
tanto no cadastro quanto no perfil do cliente: "Para nota fiscal, falta: CPF ou
CNPJ, CEP". Assim o problema aparece antes, e não com o cliente no balcão.

Quem começou simples completa depois no mesmo registro — não existe
recadastrar. E editar pelo nível simples não apaga o que já estava preenchido.

### Formas de recebimento

O que aparece no balcão não é lista fixa: é cadastro da loja. Em
**Configurações → Formas de recebimento** dá para criar "Stone Débito",
"Pix Nubank" ou "Vale da loja", cada uma com:

* **taxa da maquininha**, que alimenta o cálculo do que sobra;
* **prazo para receber** — na hora, D+1, D+30;
* **passa pela gaveta**, que diz o que entra na conferência do caixa;
* **aceita parcelamento**;
* **é a prazo**, para o crediário.

A loja começa com as formas do dia a dia já cadastradas e mexe no que quiser.
Forma já usada não é excluída: ela é **desativada** — some do balcão e o
histórico continua mostrando o nome dela.

### Crediário: o que ficou para receber

Uma venda pode fechar sem estar paga. No recebimento, marcando **"fiar o que
faltar"** (só com cliente identificado), a venda conclui com saldo em aberto e
aparece em **Financeiro → Vendas a receber**, junto com as ordens de serviço.
Quando o cliente volta, o recebimento é registrado ali mesmo.

> Antes desta versão o crediário era lançado como se fosse dinheiro recebido:
> a venda ficava quitada, o caixa do dia inflava e a cobrança sumia. Agora uma
> forma marcada como "a prazo" é recusada como recebimento, com a explicação.

### Devolução

Dois caminhos, porque são duas situações:

* **Devolver um item** — o cliente levou três capas e trouxe uma. O produto
  volta ao estoque, o total da venda cai e o troco a devolver aparece. Aparelho
  com IMEI volta marcado como *devolvido*, não como novo: precisa ser conferido
  antes de voltar à vitrine.
* **Devolver a venda inteira** — tudo volta ao estoque e os recebimentos são
  estornados.

### Importar o cadastro de produtos

**Configurações → Planilhas → Importar produtos** lê o CSV de outro sistema ou
a lista de preços do fornecedor. O cabeçalho não precisa ser o nosso: o sistema
reconhece os nomes mais comuns (`SKU`, `Descrição`, `Fabricante`, `Qtde`,
`Preço de custo`…), aceita `R$ 1.234,56` e `1234.56`, e separador `;` ou `,`.

Nada é gravado direto. A prévia mostra, em três abas, o que vai entrar, o que
vai ser atualizado e o que foi recusado — com o motivo de cada recusa.

O **saldo em estoque não é sobrescrito**: quem manda nele é a movimentação, e
uma planilha desatualizada apagaria a contagem real da prateleira. Para acertar
saldo existe o ajuste de inventário.

Quem preferir começar do zero baixa a **planilha modelo** no botão ao lado.

### Equipe: quem atende e quanto recebe

Técnico e vendedor deixaram de ser nomes digitados numa preferência: são
cadastro, com ficha, regras de comissão e histórico.

![Equipe](capturas/equipe.png)

**Uma pessoa, as funções que ela tiver.** Quem conserta e também vende tem um
registro só, com as duas comissões. As marcações decidem onde a pessoa aparece:
técnico entra na lista da OS e do aplicativo da bancada, vendedor entra no
Balcão.

**Cadastro completo** — apelido (é o que aparece nas listas), CPF, telefone,
WhatsApp, e-mail, nascimento, endereço, entrada na equipe, meta mensal e
observações.

**Comissão em três níveis:**

* **sobre a mão de obra** das ordens que o técnico entrega — a peça é custo da
  loja, não trabalho dele;
* **por tipo de aparelho**, quando um dá mais trabalho que o outro: 10% no
  padrão, 14% em notebook, 12% em impressora. A regra do tipo manda sobre o
  percentual padrão;
* **sobre as vendas** que o vendedor fecha, no total de cada venda.

**Extrato antes do total.** A aba mostra linha a linha de onde veio cada
centavo — qual OS ou venda, a base sobre a qual o percentual incidiu, o
percentual aplicado e o valor. Dois cliques abrem a ordem. Ninguém precisa
aceitar o número final sem conferir.

**Saldo a receber** é o acumulado menos o que já foi pago. O acerto aceita
pagamento parcial (adiantamento) e pode ser estornado; pagar acima do saldo é
aceito e fica como adiantamento da comissão dos próximos serviços.

**Histórico de bancada** do técnico: quantas entregou, quantas estão com ele
agora, quantas atrasadas, prazo médio, mão de obra acumulada e a divisão por
tipo de aparelho — com a lista das ordens.

![Histórico de bancada](capturas/equipe_bancada.png)

**Uma escolha só para a função.** Técnico, vendedor, ou os dois — numa lista,
não em duas marcações soltas que deixavam "nenhuma função" ao alcance de um
clique distraído.

**Quem sai da loja** é desligado pelo botão da ficha, e volta pelo mesmo lugar:
some das listas de escolha e o histórico continua inteiro. Sair não é campo de
cadastro, é acontecimento — por isso não fica no formulário.

E **renomear alguém arrasta o histórico junto** —
as ordens e vendas antigas passam a apontar para o nome novo, na mesma
transação, para não sobrar documento apontando para quem não existe mais.

### Vendedores e comissão

O percentual de cada vendedor vem do cadastro em **Equipe**. O relatório
**Por vendedor** mostra quantas vendas cada um fez, o faturamento, o lucro, o
ticket médio e a comissão do período. Dois cliques em um vendedor abrem as
vendas dele.

![Relatório por vendedor](capturas/relatorios_vendedor.png)

### Ferramentas do balcão de celular

São as contas que hoje se fazem de cabeça e mudam de resposta conforme quem
atende. Aqui viram regra escrita, igual para toda a equipe.

![Ferramentas](capturas/ferramentas.png)

#### Quanto vale o usado

O balconista responde sete perguntas sobre o aparelho — tela, carcaça, bateria,
câmeras, conectividade, biometria e se já foi aberto —, informa a saúde da
bateria e o preço do modelo novo. Dali sai:

* **o grau (A, B, C ou D)**, pelo mesmo critério que o mercado usa: A é como
  novo, B tem marcas leves, C mostra uso intenso e D vale pelas peças;
* **quanto o aparelho vale de revenda**, como percentual do modelo novo;
* **quanto ainda será gasto** para deixá-lo pronto — bateria abaixo de 80% de
  saúde já entra com o custo da troca;
* **quanto oferecer ao cliente**, descontando esse gasto e a margem que a loja
  quer ter.

O grau sai das respostas, não da impressão de quem atende: um item crítico sem
funcionar derruba para D, dois itens ruins derrubam para C. E cada critério tem
peso próprio — tela quebrada custa muito mais que uma câmera com mancha.

O botão **Comprar este aparelho** fecha a avaliação: o modelo entra no catálogo
como aparelho controlado por IMEI, a unidade entra no estoque com o grau, a
saúde da bateria e o laudo em texto, e a entrada fica registrada em Compras
como vinda do cliente. Meses depois, quando alguém perguntar por que aquele
seminovo custa o que custa, o laudo está ali.

#### Simulador de troca

O cliente entrega o aparelho dele e leva um da vitrine. A tela mostra o preço de
tabela, o abatimento, quanto ele paga de diferença e quanto a loja ganha —
lembrando que o ganho vem das duas pontas: a margem da venda e a revenda do
usado que entrou.

#### Taxa de cartão

![Taxa de cartão](capturas/taxa_de_cartao.png)

Quanto sobra depois da maquininha, por forma de pagamento, e **quanto cobrar
para receber o valor cheio**. Essa última conta é a que mais se erra no balcão:
somar o percentual em cima do preço sempre resulta em menos, porque a taxa
incide sobre o total cobrado, não sobre o preço original.

#### Conferir IMEI

Confere o dígito verificador do número (o mesmo cálculo que o aparelho usa) e
diz se ele já passou pela loja. Pega o erro do dia a dia — um dígito trocado ao
copiar da etiqueta —, que transforma o cadastro em nada. A mesma conferência
vale em toda porta de entrada de IMEI: cadastro avulso, entrada de mercadoria e
avaliação de usado.

> Não consulta bloqueio na operadora: isso exige internet e acesso à base da
> Anatel, o que sai do modelo offline do sistema.

#### Etiquetas e catálogo

Gera uma folha A4 de etiquetas com nome, preço e **código de barras Code 128** —
o mesmo código que o leitor do balcão lê na hora da venda. O código é desenhado
pelo próprio sistema, sem biblioteca externa, com as barras em pixel inteiro:
largura fracionária faz o leitor errar.

![Folha de etiquetas](capturas/etiquetas.png)

O botão ao lado imprime um **catálogo de preços** para mandar ao cliente,
agrupado por categoria — com preço, sem custo e sem saldo.

### Taxa de cartão

A taxa incide sobre o total cobrado, não sobre o preço de tabela — por isso
somar o percentual em cima do preço sempre erra para menos. A ferramenta faz a
conta certa e mostra três números: quanto a maquininha fica, quanto entra na
conta e quanto cobrar para receber o valor cheio.

**As taxas são as da loja, não uma tabela de exemplo.** A lista traz as formas
de recebimento cadastradas com o percentual de cada uma; escolher uma carrega a
taxa, e **Salvar nesta forma** grava o novo percentual — que passa a valer no
balcão, no caixa e no financeiro, não só nesta conta. A tabela de fábrica só
aparece enquanto a loja não cadastrou forma nenhuma, e nela o botão de salvar
fica desligado: não há onde gravar.

O valor fixo por transação entra na simulação mas não é guardado: o sistema
trabalha com o percentual.

### Garantia

A garantia começa a contar na entrega. Quando o cliente volta com o mesmo
aparelho, a abertura da OS avisa se o serviço anterior ainda está coberto —
com o número da ordem, a data e quantos dias faltam — e a tela da ordem mostra
o mesmo aviso. É o que evita cobrar por um retrabalho que já estava pago.

### Corrigir enganos

Uma ordem aberta por engano pode ser excluída na própria tela dela: as peças
lançadas voltam para o estoque. Ordens que já receberam pagamento não são
excluídas — nesse caso o caminho é cancelar, preservando o registro do dinheiro.
A mesma proteção vale para clientes e aparelhos com histórico, e para peças já
usadas em alguma ordem.

### Listas

As colunas das listas ordenam ao clicar no cabeçalho, e os valores e datas
ordenam pelo número e pela data — não pelo texto. A fila da bancada e os
históricos mantêm a ordem própria, que é a informação que eles carregam.

## Aplicativo do técnico

O técnico não precisa voltar ao computador do balcão a cada aparelho. Em
**Configurações → Aplicativo do técnico**, ligue o servidor: o próprio
computador da loja passa a atender os celulares da oficina.

1. Marque **Manter o aplicativo do técnico no ar** e defina uma senha da oficina.
2. Clique em **Aplicar**. A tela mostra o endereço — algo como
   `http://192.168.0.10:8800`.
3. No celular, conectado ao Wi-Fi da loja, abra esse endereço e entre com a
   senha e o nome do técnico.

No celular, o técnico vê a fila da bancada (urgentes primeiro), abre a ordem com
os dados do aparelho — inclusive a senha de desbloqueio e os acessórios —,
preenche o checklist de bancada, escreve o laudo, muda a etapa, revisa o
orçamento e **fotografa o aparelho** — o botão abre a câmera do celular e a
imagem entra na ordem com a descrição que o técnico escrever. Tudo cai no
mesmo banco de dados da loja na hora.

Algumas ações continuam sendo do balcão e o aplicativo recusa: **entregar**,
**cancelar** e **recusar orçamento** envolvem dinheiro e o cliente na frente.

> **Segurança:** a ligação é interna e sem criptografia. Use apenas no Wi-Fi da
> loja, mantenha a senha da oficina cadastrada e não abra essa porta para a
> internet. Se um dia quiser hospedar fora, o mesmo servidor roda sozinho:
>
> ```bash
> python -m assistec.servidor --banco caminho/assistec.db --token senha
> ```

## Vender para várias lojas

O AssisTec é vendido para lojas diferentes, e quem vende administra tudo em um
programa separado: o **AssisTec Administração**. Ele roda na máquina de quem
vende, tem banco próprio e é o único lugar do projeto onde existe a chave que
assina as licenças.

```bash
.venv\Scripts\python executar_admin.py
```

### Este código abre livre

A constante `CHAVE_PUBLICA`, em `assistec/licenca.py`, está **vazia neste
repositório**. Sem chave de emissor não existe autoridade que licencie coisa
alguma, e o sistema abre livre: quem baixou o projeto usa tudo, sem prazo e sem
licença a informar.

É a única resposta honesta para um código aberto. Pedir licença a um fornecedor
que não existe deixaria o programa em somente leitura depois de quinze dias.

O resto desta seção descreve o licenciamento para quem **vende** o AssisTec e
gera a própria chave. Nada disso se aplica a quem só clonou o repositório.

### Como a licença funciona

O sistema da loja roda em bancada, muitas vezes sem internet confiável. Por
isso a licença não é uma consulta a servidor: é um **documento assinado**.

Quem vende emite; o sistema da loja confere sozinho, com a chave pública que
carrega embutida. Sem a chave privada não há como fabricar uma licença, e a
chave privada nunca sai do sistema de administração.

A licença é uma linha só, para caber num e-mail ou num WhatsApp:

```
AT1.<dados em base64url>.<assinatura em base64url>
```

A assinatura é **Ed25519**, escrita em Python puro seguindo a RFC 8032 e
conferida contra os vetores oficiais da própria RFC. Foi feita assim para não
acrescentar dependência binária aos executáveis — o projeto continua com uma
dependência só, o PySide6.

### O que acontece quando vence

Nada é apagado, e nada fica trancado para leitura. Passada a tolerância, o
sistema da loja entra em **somente leitura**: continua abrindo, consultando,
imprimindo ficha e cupom, gerando relatório, exportando planilha e fazendo
cópia de segurança. O que para é gravar — abrir ordem, registrar venda, mexer
no estoque e no caixa.

Trancar os dados de uma loja por causa de uma mensalidade em atraso seria, além
de hostil, um risco para ela e para quem vendeu o sistema.

A trava é feita no próprio SQLite, com o autorizador da conexão. É a única
forma de ela ser completa: desligar botões um a um sempre deixaria um caminho
de fora, e o que este sistema não pode fazer é aceitar um registro e perdê-lo
depois.

Sem licença nenhuma, a loja tem **15 dias de avaliação** contados da primeira
abertura, com tudo liberado.

### Planos

| Plano | O que abre |
| --- | --- |
| Básico | O núcleo — ordens, balcão, estoque, caixa, clientes — mais orçamentos e relatórios |
| Completo | Tudo, incluindo notas fiscais, contratos e o aplicativo do técnico |

O núcleo nunca é vendido separado: ele é o sistema.

### As telas da administração

| Tela | Para quê |
| --- | --- |
| Painel | Lojas ativas, receita recorrente, licenças vencendo, cobranças em atraso |
| Lojas | Cadastro da loja e o que ela contratou, no mesmo formulário |
| Licenças | Emitir, copiar, salvar em arquivo, revogar e ver o histórico |
| Cobranças | Gerar as parcelas do mês, marcar pagas, ver quem atrasou |
| Nota fiscal | Cadastrar a loja na Focus NFe e guardar os tokens dela |
| Versões | O que já foi publicado e onde cada loja está rodando |
| Configurações | A chave do emissor, o token da Focus e a cópia de segurança |

### Cadastrar a loja na Focus NFe

A Focus tem API de empresas, e é ela que fecha o ciclo: você preenche os dados
fiscais da loja, aponta o certificado A1, **ensaia** e cadastra. A Focus
devolve os tokens daquela empresa, e é o de produção que a loja põe em
**Configurações → Nota fiscal** no sistema dela.

O ensaio (`dry_run`) valida tudo — inclusive o certificado e a senha — sem
criar a empresa. É o que evita descobrir que a senha estava errada depois de a
empresa já existir. A API de empresas opera **só em produção**: não há
homologação para ela.

O token usado aqui é o da **conta** na Focus (o do painel), e não o de uma
empresa.

### A chave do emissor

Fica em `%LOCALAPPDATA%\AssisTecAdmin\emissor.chave` e é criada sozinha na
primeira abertura. É o único item do projeto que **não pode ser refeito**:

* perder a chave privada significa que nenhuma licença nova pode ser assinada
  para os executáveis já distribuídos — a saída seria publicar uma versão nova
  para todas as lojas ao mesmo tempo;
* trocar a chave pública em `assistec/licenca.py` invalida todas as licenças já
  entregues, porque cada executável confere contra a chave com que foi
  publicado.

Salve a cópia em **Configurações → Salvar cópia da chave** e guarde-a fora do
computador. Quem tem esse arquivo pode emitir licenças em seu nome.

Antes de gerar o executável que vai para as lojas, confira que a constante
`CHAVE_PUBLICA` em `assistec/licenca.py` é a mesma que a tela de Configurações
mostra.

### Prender a licença a um computador

Por padrão a licença **não** é presa a máquina nenhuma. É de propósito: o
estrago de travar uma loja indevidamente — num sábado, por causa de um HD
trocado — é maior que o da cópia.

Quando houver motivo, a loja lê a impressão do computador em **Licença → Este
computador** e informa; a próxima licença sai presa a ela.

## Onde ficam os dados

Os registros ficam em um arquivo e as fotos em uma pasta ao lado dele:

```
%LOCALAPPDATA%\AssisTec\assistec.db
%LOCALAPPDATA%\AssisTec\fotos\<nº da ordem>
```

Fora da pasta do programa — atualizar ou reinstalar o sistema nunca apaga os
registros da loja. O caminho aparece na barra de status e em Configurações.

Para usar o mesmo cadastro em mais de um computador, aponte todos para uma pasta
compartilhada com a variável de ambiente `ASSISTEC_DB`:

```bash
set ASSISTEC_DB=\\servidor\loja\assistec.db
```

### Atualizar sem perder nada

Atualizar é a hora em que dado se perde. O motor foi feito em torno dessa hora,
e todas as decisões apontam para o mesmo lado: **na dúvida, não trocar**.

A loja não é atualizada sozinha. Ela vê que há versão nova, lê o que mudou e
escolhe a hora — atualizar no meio do expediente fecharia o sistema com a fila
no balcão. Fica em **Configurações → Atualizações**.

#### O que protege os registros

1. **Os dados não moram na pasta do programa.** O banco, as fotos e as cópias
   ficam em `%LOCALAPPDATA%\AssisTec`. A pasta do programa é descartável, e
   trocá-la inteira não alcança registro nenhum. Há um teste que confere isso.
2. **O banco recusa abrir se for mais novo que o programa.** É o risco
   silencioso: um executável antigo abre o banco já migrado, não reconhece as
   tabelas novas e passa a gravar como se elas não existissem. Acontece de
   verdade quando a loja tem dois computadores no mesmo banco da rede e só um
   foi atualizado.
3. **Cópia antes de converter.** Além da cópia diária, o sistema guarda o banco
   no instante anterior à conversão de esquema, em
   `backups\antes-do-esquema-N.db`. Se a conversão for tentada outra vez, a
   cópia boa não é sobrescrita.
4. **O pacote é conferido antes de valer.** Assinatura Ed25519 do mesmo emissor
   que assina as licenças, mais o resumo SHA-256 do arquivo. Um `.zip` trocado
   depois de o aviso ter sido publicado não chega a ser aberto.
5. **Um `.zip` que tenta gravar fora da pasta de instalação é recusado.**
6. **A troca é reversível.** A pasta atual não é apagada: vira `.anterior` ao
   lado. Se a versão nova não abrir, ela está lá.

#### Como o aviso funciona

O anúncio é um manifesto assinado, no mesmo formato da licença:

```
AM1.<dados em base64url>.<assinatura em base64url>
```

Assinado pela mesma chave, e pelo mesmo motivo: quem publica atualização para
as lojas manda no que roda na máquina delas. Um manifesto sem assinatura válida
é ignorado, mesmo vindo do endereço certo.

A loja aponta para um endereço `https://` ou para um arquivo numa pasta da rede
— as duas formas existem porque as lojas se dividem entre elas.

#### Publicando uma versão

No AssisTec Administração, em **Versões**:

1. Gere os executáveis e compacte a pasta do alvo em um `.zip`.
2. Registre a versão (número, data, o que mudou).
3. **Gerar aviso…**, aponte o `.zip` publicado e o endereço de onde a loja vai
   baixar. O resumo é calculado do arquivo — digitá-lo à mão seria a forma mais
   fácil de anunciar um pacote e publicar outro.
4. Publique o `.zip` e o aviso. Enquanto o arquivo do aviso não for
   substituído, nenhuma loja vê a versão nova.

#### A troca, por dentro

No Windows não se sobrescreve um `.exe` em uso, então a troca é feita por um
`.cmd` que roda depois de o programa fechar. Três cuidados que só se descobrem
tentando, e que estão presos em teste:

* `tasklist`, `find` e `ping` são chamados pelo caminho completo em
  `%SystemRoot%\System32`. Numa máquina com o Git instalado — e a de um
  técnico costuma ter — o `find` do PATH é o do Unix, que faz outra coisa.
* A espera usa `ping`, e não `timeout`. O `timeout` do Windows falha na hora
  quando a entrada padrão está redirecionada, e a espera viraria um giro que
  abre dezenas de processos por segundo — desistindo antes de o programa ter
  tido chance de fechar.
* Não há `pause` em lugar nenhum, e tudo o que a troca faz vai para um `.log`
  ao lado do script. Uma janela preta esperando tecla no balcão é pior do que a
  falha que ela anuncia, e a troca roda sem ninguém olhando.

A espera tem teto de 60 segundos. Se o programa não fechar, o script desiste
sem tocar em nada.

### Cópia de segurança

O sistema guarda sozinho **uma cópia por dia**, na abertura, em
`backups/` ao lado do arquivo de dados — e mantém as dez últimas. Como a cópia é
feita ao abrir, ela preserva o estado anterior às mudanças do dia e não depende
de o programa ser fechado corretamente.

Isso protege contra engano e contra o programa fechar mal, mas **não** contra o
computador falhar: as cópias ficam no mesmo disco. Por isso, **Configurações →
Salvar cópia** grava um `.zip` com o banco **e as fotos** onde você escolher —
guarde um por semana em pendrive ou nuvem. **Restaurar cópia** aceita esse
`.zip` e também um `.db` avulso, que é o formato da cópia automática.

Configurações mostra quantas fotos existem e quanto de disco elas ocupam.

Também dá para exportar **ordens**, **entradas de caixa**, **vendas** e
**produtos** em CSV, que abre direto no Excel — útil para enviar ao contador.

> **O que este sistema não faz:** não emite NF-e nem NFC-e. A emissão fiscal
> exige certificado digital e comunicação com a SEFAZ, o que sai do modelo
> offline. O cupom da venda é um comprovante de compra, não um documento
> fiscal; para a nota, use o emissor da sua contabilidade a partir do CSV
> exportado.

### Logotipo da loja

Em **Configurações**, "Logotipo" aceita um PNG ou JPG e o coloca no alto da
barra lateral e no cabeçalho de tudo que sai impresso — ficha da OS, cupom,
orçamento e contrato. O nome da loja continua ao lado: quem lê o papel precisa
do nome escrito, e quem olha a tela reconhece a imagem.

A imagem é reduzida para no máximo 320 pixels e regravada em PNG antes de
entrar. **Ela mora no banco**, e não num arquivo ao lado: assim acompanha a
cópia de segurança sem esforço, e o caixa que abre o banco por uma pasta da
rede vê o mesmo logotipo sem precisar copiar imagem nenhuma para lá.

### Tema claro e tema escuro

Também em **Configurações**, e **vale na hora** — sem fechar o sistema.

| | |
| --- | --- |
| ![Tema claro](capturas/tema_claro.png) | ![Tema escuro](capturas/tema_escuro.png) |

As cores ficam em constantes de um módulo só, e trocar de tema reescreve essas
constantes. Como todas as telas leem a cor **na hora de desenhar** — e não a
guardam —, a troca alcança até o que já estava montado: as etiquetas de etapa,
os valores em vermelho, o verde do que está pago.

A barra lateral é escura nos dois temas. No claro ela é a cor da marca; no
escuro, um azul quase preto, porque a marca acesa ali brigaria com o resto.

### Idioma

Em **Configurações → Idioma da interface**, entre **Português (Brasil)** e
**English**. A escolha vale a partir da próxima abertura do sistema.

O que a troca muda hoje: as caixas de pergunta do Qt ("Sim/Não", "Salvar",
"Cancelar"), o calendário dos campos de data, o menu de copiar e colar, a barra
da pré-visualização de impressão, e o formato de números e datas.

Os **textos das telas seguem em português** no inglês — são cerca de 1.800
frases escritas direto no código, e traduzi-las é um trabalho à parte. A tela
avisa isso ao escolher English, para ninguém esperar o que não vai acontecer.

## Atalhos

| Tecla | Ação |
| --- | --- |
| `Ctrl+N` | Nova ordem de serviço |
| `Ctrl+F` | Buscar uma ordem |
| `F5` | Atualizar a tela |
| `F2` | Receber a venda (no Balcão) |
| `F3` | Escolher o cliente (no Balcão) |
| `Esc` | Limpar a busca (no Balcão) |
| `Ctrl+1` … `Ctrl+9` | Ir direto para as nove primeiras telas |

## Estrutura do código

```
assistec/
  dominio.py       modelo de dados, etapas da OS e cálculos
  banco.py         esquema SQLite e conexão
  repositorio.py   todas as operações de dados e as regras que envolvem
                   mais de uma tabela (baixa de estoque, histórico da OS)
  configuracao.py  dados da loja e do aplicativo do técnico
  checklist.py     modelos de conferência de entrada e de bancada
  avaliacao.py     grau do seminovo, IMEI e taxa de cartão
  importacao.py    leitura de planilha de produtos, com prévia
  fotos.py         guarda, reduz e apaga as imagens no disco
  backup.py        cópias automáticas e o pacote .zip com as fotos
  exportacao.py    geração dos arquivos CSV
  demonstracao.py  dados de exemplo
  formato.py       moeda, datas e documentos em português
  balcao.py        abertura do executável do caixa
  local.py         qual banco este computador abre
  contratos.py     campos do modelo e os textos de fábrica
  fiscal.py        o que a nota exige do produto e da loja
  nota.py          a venda vira NF-e; a ordem vira NFS-e
  focusnfe.py      a conversa com a API de quem emite
  emissao.py       emitir, acompanhar e cancelar
  atualizacao.py   procurar, baixar, conferir e trocar de versão
  ed25519.py       assinatura digital, seguindo a RFC 8032
  licenca.py       o documento assinado: ler, conferir e julgar
  maquina.py       a impressão digital deste computador
  assinatura_da_loja.py  a licença desta instalação e o que ela libera
  ui/
    janela.py      janela principal e navegação
    painel.py      painel, ordens.py, clientes.py, estoque.py,
                   financeiro.py, configuracoes.py — uma tela cada
    idioma.py      português e inglês do que o Qt escreve
    notas.py       as notas emitidas e o estado de cada uma
    balcao.py      janela do caixa e a escolha do banco
    contratos.py   documentos, modelos e vigência
    dialogos_contrato.py  geração do contrato e editor do modelo
    orcamentos.py  propostas, validade e aprovação
    dialogos_orcamento.py  a proposta e cada linha dela
    equipe.py      cadastro, extrato de comissão e histórico
    dialogos_equipe.py  ficha da pessoa e acerto de comissão
    editor_os.py   a tela da ordem de serviço
    pdv.py         o balcão de vendas
    vendas.py      histórico das vendas
    caixa.py       abertura, sangria e fechamento
    compras.py     entrada de mercadoria e fornecedores
    fotos.py       galeria das fotos da ordem
    relatorios.py  técnico, vendedor e giro dos produtos
    ferramentas.py    avaliação, troca, taxa, IMEI e etiquetas
    etiquetas.py      código de barras e catálogo impresso
    dialogos_loja.py  recebimento, compra, conta, caixa, IMEI e devolução
    dialogos_importacao.py  prévia da planilha e busca de cliente
    nova_os.py     abertura de ordem
    dialogos.py    cadastros e lançamentos
    impressao.py   ficha impressa
    checklists.py  painel de conferência usado nas duas etapas
    widgets.py     componentes visuais
    atualizacao.py cartão de atualização, dentro das Configurações
    licenca.py     situação da licença e onde informar a nova
    tema.py        paleta e folha de estilo
    icones.py      ícones desenhados em código
  servidor/
    api.py         operações que o aplicativo do técnico consome
    servico.py     servidor HTTP embutido no sistema
    web/           o aplicativo do técnico (uma página, sem dependências)

assistec_admin/    o sistema de quem vende
  dominio.py       loja, assinatura, licença emitida, cobrança, instalação
  banco.py         esquema e conexão do banco da administração
  repositorio.py   as operações de dados
  chaves.py        a chave que assina as licenças
  emissor.py       do contrato para a licença assinada
  faturamento.py   as parcelas do mês e o resumo do que entra
  focus.py         cadastro das lojas na API de empresas da Focus
  ui/              painel, lojas, licenças, cobranças, nota fiscal, versões
```

Valores em dinheiro são guardados em **centavos** (`int`), nunca em ponto
flutuante, para que somas e descontos não acumulem diferença de centavos.

## Verificações

```bash
.venv\Scripts\python -m unittest discover -s . -p "test_*.py"
.venv\Scripts\python -m ruff check assistec assistec_admin testes ferramentas
.venv\Scripts\python -m ruff format --check assistec assistec_admin testes ferramentas
```

São 981 testes. Além das regras de negócio, eles montam as janelas de verdade e
verificam que **nenhum controle é decorativo**: cada botão, caixa de seleção,
campo de busca e tabela precisa ter uma ação ligada, e as operações são
executadas de ponta a ponta — inclusive um teste que percorre uma ordem do
balcão até a entrega quitada. Parte deles confere a aparência renderizando os
campos e olhando os pixels: é assim que as setas dos campos numéricos e das
listas ficam protegidas contra sumir de novo. O servidor do aplicativo do
técnico também sobe de verdade nos testes, em uma porta livre, e responde a
pedidos HTTP reais.

A assinatura das licenças é conferida contra os **vetores oficiais da RFC
8032**: chave, mensagem e a assinatura que o algoritmo tem de produzir, byte a
byte. Criptografia escrita à mão só vale se bater com a especificação. Há ainda
um teste que percorre o caminho comercial inteiro — cadastrar a loja na
administração, emitir a licença, aplicá-la no banco da loja e conferir que o
sistema dela volta a gravar.

Para conferir as telas depois de mexer no visual:

```bash
.venv\Scripts\python ferramentas\capturar_telas.py capturas
```
