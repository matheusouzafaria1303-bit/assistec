"""Dados de exemplo para conhecer o sistema e treinar a equipe."""

from __future__ import annotations

from datetime import date, timedelta

from .dominio import (
    Aparelho,
    Cliente,
    Compra,
    ContaAPagar,
    Contrato,
    Fornecedor,
    ItemCompra,
    ItemOrcamento,
    ItemOS,
    ItemVenda,
    MovimentoCaixa,
    Orcamento,
    OrdemServico,
    OrigemCompra,
    Pagamento,
    Pessoa,
    Prioridade,
    Produto,
    SituacaoSerie,
    Status,
    StatusOrcamento,
    TipoContrato,
    TipoItemOrcamento,
    TipoMovimentoCaixa,
    TipoProduto,
)
from .repositorio import Repositorio


def _dias(quantidade: int) -> date:
    return date.today() - timedelta(days=quantidade)


def _produto(repo: Repositorio, produto: Produto) -> int:
    """Cadastra a peça, ou reaproveita a que já tem o mesmo código.

    O código é único no estoque. Sem essa checagem, carregar a demonstração uma
    segunda vez interromperia a operação no meio.
    """
    existente = next((p for p in repo.listar_produtos() if p.codigo == produto.codigo), None)
    if existente is not None:
        return existente.id
    return repo.salvar_produto(produto)


def carregar(repo: Repositorio) -> None:
    """Popula o banco com uma loja fictícia em pleno funcionamento."""
    _carregar_equipe(repo)

    ana = repo.salvar_cliente(
        Cliente(
            nome="Ana Paula Ribeiro",
            documento="12345678901",
            telefone="11987654321",
            email="ana.ribeiro@email.com",
            endereco="Rua das Acácias, 120",
            cidade="São Paulo",
        )
    )
    carlos = repo.salvar_cliente(
        Cliente(
            nome="Carlos Menezes",
            documento="98765432100",
            telefone="11991234567",
            cidade="Guarulhos",
        )
    )
    mercearia = repo.salvar_cliente(
        Cliente(
            nome="Mercearia Bom Preço",
            documento="12345678000199",
            telefone="1133445566",
            email="contato@bompreco.com.br",
            endereco="Av. Central, 890",
            cidade="São Paulo",
            observacoes="Faturamento mensal, sempre solicitar nota.",
        )
    )
    juliana = repo.salvar_cliente(
        Cliente(nome="Juliana Prado", telefone="11999887766", cidade="Osasco")
    )

    galaxy = repo.salvar_aparelho(
        Aparelho(
            cliente_id=ana,
            tipo="Celular",
            marca="Samsung",
            modelo="Galaxy S22",
            serie="356938035643809",
            cor="Preto",
            acessorios="Capa e carregador",
            senha="1234",
        )
    )
    notebook = repo.salvar_aparelho(
        Aparelho(
            cliente_id=carlos,
            tipo="Notebook",
            marca="Dell",
            modelo="Inspiron 15 3520",
            serie="DL22X8891",
            cor="Prata",
            acessorios="Fonte original",
        )
    )
    impressora = repo.salvar_aparelho(
        Aparelho(
            cliente_id=mercearia,
            tipo="Impressora",
            marca="Epson",
            modelo="L3250",
            serie="EP99120033",
        )
    )
    moto = repo.salvar_aparelho(
        Aparelho(
            cliente_id=juliana,
            tipo="Celular",
            marca="Motorola",
            modelo="Moto G54",
            serie="351234098765432",
            cor="Azul",
            acessorios="Somente o aparelho",
            senha="Padrão em Z",
        )
    )
    ipad = repo.salvar_aparelho(
        Aparelho(
            cliente_id=ana,
            tipo="Tablet",
            marca="Apple",
            modelo="iPad 9ª geração",
            serie="DMPX2LL9GH",
            cor="Cinza",
        )
    )

    tela = _produto(
        repo,
        Produto(
            codigo="TL-S22",
            nome="Tela OLED Galaxy S22",
            tipo=TipoProduto.PECA,
            marca="Samsung",
            categoria="Telas",
            quantidade=3,
            estoque_minimo=2,
            custo=42000,
            preco=78000,
            fornecedor="Distribuidora Mobile SP",
            localizacao="Gaveta A2",
        ),
    )
    _produto(
        repo,
        Produto(
            codigo="BAT-G54",
            nome="Bateria Moto G54",
            categoria="Baterias",
            quantidade=1,
            estoque_minimo=3,
            custo=7800,
            preco=16500,
            fornecedor="Distribuidora Mobile SP",
            localizacao="Gaveta B1",
        ),
    )
    ssd = _produto(
        repo,
        Produto(
            codigo="SSD-480",
            nome="SSD 480GB SATA",
            categoria="Armazenamento",
            quantidade=6,
            estoque_minimo=2,
            custo=14500,
            preco=27900,
            fornecedor="TecnoParts",
            localizacao="Prateleira 1",
        ),
    )
    memoria = _produto(
        repo,
        Produto(
            codigo="MEM-8GB",
            nome="Memória DDR4 8GB",
            categoria="Memórias",
            quantidade=4,
            estoque_minimo=2,
            custo=11000,
            preco=21000,
            fornecedor="TecnoParts",
            localizacao="Prateleira 1",
        ),
    )
    _produto(
        repo,
        Produto(
            codigo="CAB-L3250",
            nome="Cabeça de impressão Epson L3250",
            categoria="Impressoras",
            quantidade=0,
            estoque_minimo=1,
            custo=26000,
            preco=48000,
            fornecedor="Suprimentos Norte",
            localizacao="Encomenda",
        ),
    )
    conector = _produto(
        repo,
        Produto(
            codigo="CON-USBC",
            nome="Conector de carga USB-C",
            categoria="Conectores",
            quantidade=12,
            estoque_minimo=5,
            custo=1800,
            preco=6000,
            fornecedor="Distribuidora Mobile SP",
            localizacao="Gaveta C3",
        ),
    )

    # OS 1 — concluída e entregue, serve de histórico e de faturamento do mês.
    os1 = repo.criar_ordem(
        OrdemServico(
            cliente_id=ana,
            aparelho_id=galaxy,
            defeito="Tela trincada após queda, touch não responde no canto superior.",
            laudo="Display e digitalizador danificados. Placa sem sinais de oxidação.",
            solucao="Substituição do conjunto de tela.",
            tecnico="Rafael",
            entrada_em=_dias(12),
            previsao_em=_dias(9),
            valor_servico=15000,
            desconto=3000,
        )
    )
    repo.adicionar_item(
        ItemOS(
            ordem_id=os1,
            produto_id=tela,
            descricao="Tela OLED Galaxy S22",
            quantidade=1,
            valor_unitario=78000,
        )
    )
    for etapa in (Status.APROVADO, Status.EM_REPARO, Status.PRONTO, Status.ENTREGUE):
        repo.mudar_status(os1, etapa, "Rafael")

    # A entrega é carimbada com a data do dia; aqui ela é recuada para casar com
    # a história do exemplo — e para a garantia começar a contar de lá.
    with repo.conexao:
        repo.conexao.execute(
            "UPDATE ordens SET entregue_em=? WHERE id=?", (_dias(8).isoformat(), os1)
        )
    repo.registrar_pagamento(Pagamento(ordem_id=os1, valor=90000, forma="PIX", pago_em=_dias(8)))

    # OS 2 — em reparo, com entrada paga e saldo em aberto.
    os2 = repo.criar_ordem(
        OrdemServico(
            cliente_id=carlos,
            aparelho_id=notebook,
            defeito="Notebook muito lento e travando ao abrir programas.",
            laudo="HD mecânico com setores defeituosos. Memória insuficiente para o uso.",
            tecnico="Rafael",
            entrada_em=_dias(8),
            previsao_em=date.today() + timedelta(days=1),
            valor_servico=18000,
            observacoes="Cliente pediu para preservar os arquivos da área de trabalho.",
        )
    )
    repo.adicionar_item(
        ItemOS(
            ordem_id=os2,
            produto_id=ssd,
            descricao="SSD 480GB SATA",
            quantidade=1,
            valor_unitario=27900,
        )
    )
    repo.adicionar_item(
        ItemOS(
            ordem_id=os2,
            produto_id=memoria,
            descricao="Memória DDR4 8GB",
            quantidade=1,
            valor_unitario=21000,
        )
    )
    repo.mudar_status(os2, Status.APROVADO, "Rafael")
    repo.mudar_status(os2, Status.EM_REPARO, "Rafael")
    repo.registrar_pagamento(
        Pagamento(
            ordem_id=os2,
            valor=30000,
            forma="DINHEIRO",
            pago_em=_dias(6),
            observacao="Entrada para compra das peças.",
        )
    )

    # OS 3 — urgente, parada esperando peça e já atrasada.
    os3 = repo.criar_ordem(
        OrdemServico(
            cliente_id=mercearia,
            aparelho_id=impressora,
            defeito="Impressão saindo falhada mesmo após limpeza dos cabeçotes.",
            laudo="Cabeça de impressão entupida e sem recuperação pela limpeza automática.",
            prioridade=Prioridade.URGENTE,
            tecnico="Marina",
            entrada_em=_dias(6),
            previsao_em=_dias(1),
            valor_servico=12000,
            observacoes="Peça encomendada no fornecedor Suprimentos Norte.",
        )
    )
    repo.mudar_status(os3, Status.APROVADO, "Marina")
    repo.mudar_status(os3, Status.AGUARDANDO_PECA, "Marina", "Aguardando cabeça de impressão")

    # OS 4 — orçamento enviado, esperando o cliente responder.
    os4 = repo.criar_ordem(
        OrdemServico(
            cliente_id=juliana,
            aparelho_id=moto,
            defeito="Bateria descarrega em poucas horas e aparelho esquenta ao carregar.",
            tecnico="Marina",
            entrada_em=_dias(3),
            previsao_em=date.today() + timedelta(days=2),
            valor_servico=9000,
        )
    )
    repo.mudar_status(os4, Status.AGUARDANDO_APROVACAO, "Marina")

    # OS 5 — pronta, cliente ainda não veio buscar.
    os5 = repo.criar_ordem(
        OrdemServico(
            cliente_id=ana,
            aparelho_id=ipad,
            defeito="Não carrega. Cliente relata que o cabo fica solto no conector.",
            laudo="Conector de carga com pinos danificados.",
            solucao="Troca do conector de carga.",
            tecnico="Rafael",
            entrada_em=_dias(2),
            previsao_em=date.today(),
            valor_servico=11000,
        )
    )
    repo.adicionar_item(
        ItemOS(
            ordem_id=os5,
            produto_id=conector,
            descricao="Conector de carga USB-C",
            quantidade=1,
            valor_unitario=6000,
        )
    )
    repo.mudar_status(os5, Status.APROVADO, "Rafael")
    repo.mudar_status(os5, Status.EM_REPARO, "Rafael")
    repo.mudar_status(os5, Status.PRONTO, "Rafael")

    _carregar_loja(repo, ana, carlos)
    _carregar_orcamentos(repo, ana, carlos, juliana, galaxy, notebook, moto)
    _carregar_contratos(repo, ana, carlos, galaxy, notebook)


def _carregar_equipe(repo: Repositorio) -> None:
    """Quem trabalha na loja de exemplo, com as comissões de cada um."""
    if repo.listar_pessoas():
        return

    rafael = repo.salvar_pessoa(
        Pessoa(
            nome="Rafael",
            apelido="Rafa",
            tecnico=True,
            vendedor=True,
            telefone="11988001122",
            whatsapp="11988001122",
            email="rafael@tecnofix.com.br",
            nascimento=date(1990, 4, 18),
            cidade="São Paulo",
            admitido_em=_dias(900),
            comissao_servico=10.0,
            comissao_venda=2.5,
            meta_mensal=800000,
            observacoes="Especialista em placa e microssoldagem.",
        )
    )
    # Notebook dá mais trabalho que celular; a loja paga diferente.
    repo.definir_comissao_por_tipo(rafael, "Notebook", 14.0)
    repo.definir_comissao_por_tipo(rafael, "Impressora", 12.0)

    repo.salvar_pessoa(
        Pessoa(
            nome="Marina",
            tecnico=True,
            telefone="11977002233",
            email="marina@tecnofix.com.br",
            nascimento=date(1995, 11, 2),
            cidade="Guarulhos",
            admitido_em=_dias(420),
            comissao_servico=8.0,
            observacoes="Troca de tela e bateria, atendimento rápido.",
        )
    )

    repo.salvar_pessoa(
        Pessoa(
            nome="Bia",
            tecnico=False,
            vendedor=True,
            telefone="11966003344",
            whatsapp="11966003344",
            email="bia@tecnofix.com.br",
            nascimento=date(1998, 7, 25),
            cidade="São Paulo",
            admitido_em=_dias(300),
            comissao_venda=3.0,
            meta_mensal=1200000,
            observacoes="Fecha a maior parte das vendas de aparelho.",
        )
    )


def _carregar_loja(repo: Repositorio, ana: int, carlos: int) -> None:
    """O outro lado do balcão: acessórios, aparelhos, caixa e vendas."""
    fornecedor = repo.salvar_fornecedor(
        Fornecedor(
            nome="Distribuidora Mobile SP",
            documento="45678901000122",
            telefone="1133445566",
            email="vendas@mobilesp.com.br",
            observacoes="Entrega em 3 dias úteis. Pagamento em 30 dias.",
        )
    )
    repo.salvar_fornecedor(
        Fornecedor(
            nome="Acessórios Prime",
            documento="33221100000155",
            telefone="1144556677",
            observacoes="Frete grátis acima de R$ 500.",
        )
    )

    # ------------------------------------------------------------ acessórios
    capa = _produto(
        repo,
        Produto(
            codigo="CAP-S22",
            nome="Capa antichoque Galaxy S22",
            tipo=TipoProduto.ACESSORIO,
            marca="Spigen",
            categoria="Capas",
            codigo_barras="7891234500011",
            quantidade=24,
            estoque_minimo=6,
            custo=1800,
            preco=5900,
            fornecedor="Acessórios Prime",
            localizacao="Expositor 1",
            garantia_dias=90,
        ),
    )
    pelicula = _produto(
        repo,
        Produto(
            codigo="PEL-UNI",
            nome="Película de vidro 3D universal",
            tipo=TipoProduto.ACESSORIO,
            categoria="Películas",
            codigo_barras="7891234500028",
            quantidade=40,
            estoque_minimo=10,
            custo=600,
            preco=2500,
            fornecedor="Acessórios Prime",
            localizacao="Expositor 1",
        ),
    )
    carregador = _produto(
        repo,
        Produto(
            codigo="CAR-20W",
            nome="Carregador rápido 20W USB-C",
            tipo=TipoProduto.ACESSORIO,
            marca="Baseus",
            categoria="Carregadores",
            codigo_barras="7891234500035",
            quantidade=4,
            estoque_minimo=8,
            custo=2400,
            preco=6900,
            fornecedor="Acessórios Prime",
            localizacao="Balcão",
            garantia_dias=180,
        ),
    )
    fone = _produto(
        repo,
        Produto(
            codigo="FON-BT",
            nome="Fone Bluetooth TWS",
            tipo=TipoProduto.ACESSORIO,
            marca="JBL",
            categoria="Áudio",
            codigo_barras="7891234500042",
            quantidade=7,
            estoque_minimo=3,
            custo=8900,
            preco=18900,
            fornecedor="Acessórios Prime",
            localizacao="Vitrine",
            garantia_dias=365,
        ),
    )

    # -------------------------------------------------------------- serviços
    _produto(
        repo,
        Produto(
            codigo="SRV-PEL",
            nome="Aplicação de película",
            tipo=TipoProduto.SERVICO,
            categoria="Serviços de balcão",
            preco=2000,
        ),
    )
    _produto(
        repo,
        Produto(
            codigo="SRV-BKP",
            nome="Backup e transferência de dados",
            tipo=TipoProduto.SERVICO,
            categoria="Serviços de balcão",
            preco=8000,
        ),
    )

    # ------------------------------------------------- aparelhos com IMEI
    seminovo = _produto(
        repo,
        Produto(
            codigo="APR-S21",
            nome="Galaxy S21 128GB seminovo",
            tipo=TipoProduto.APARELHO,
            marca="Samsung",
            categoria="Seminovos",
            controla_serie=True,
            estoque_minimo=1,
            custo=110000,
            preco=169000,
            localizacao="Cofre",
            garantia_dias=90,
        ),
    )
    novo = _produto(
        repo,
        Produto(
            codigo="APR-A15",
            nome="Galaxy A15 128GB lacrado",
            tipo=TipoProduto.APARELHO,
            marca="Samsung",
            categoria="Aparelhos novos",
            controla_serie=True,
            estoque_minimo=2,
            custo=98000,
            preco=139900,
            fornecedor="Distribuidora Mobile SP",
            localizacao="Cofre",
            garantia_dias=365,
        ),
    )

    if not repo.listar_series(novo):
        repo.registrar_compra(
            Compra(
                origem=OrigemCompra.FORNECEDOR,
                fornecedor_id=fornecedor,
                documento="NF 45872",
                data=_dias(12),
                frete=4500,
                itens=[
                    ItemCompra(
                        produto_id=novo,
                        descricao="Galaxy A15 128GB lacrado",
                        quantidade=3,
                        custo_unitario=98000,
                        series=[
                            "351987650000105",
                            "351987650000113",
                            "351987650000121",
                        ],
                    )
                ],
            )
        )

        # O aparelho usado que o cliente entregou na troca, com o laudo da
        # avaliação — é o que sustenta o preço na vitrine semanas depois.
        repo.registrar_compra(
            Compra(
                origem=OrigemCompra.CLIENTE,
                cliente_id=carlos,
                documento="Avaliação B",
                observacao="Grau B — marcas leves. Tela: marca leve.",
                data=_dias(6),
                itens=[
                    ItemCompra(
                        produto_id=seminovo,
                        descricao="Galaxy S21 128GB seminovo",
                        quantidade=1,
                        custo_unitario=110000,
                        series=["351555000099000"],
                    )
                ],
            )
        )
        usado = repo.serie_por_numero("351555000099000")
        if usado is not None:
            with repo.conexao:
                repo.conexao.execute(
                    "UPDATE series SET grau=?, saude_bateria=?, avaliacao=? WHERE id=?",
                    (
                        "B",
                        87,
                        "\n".join(
                            (
                                "Grau B — marcas leves.",
                                "Tela: marca leve.",
                                "Acompanha caixa.",
                            )
                        ),
                        usado.id,
                    ),
                )

    # ---------------------------------------------------------- contas a pagar
    if not repo.listar_contas():
        repo.salvar_conta(
            ContaAPagar(
                descricao="Aluguel da loja",
                categoria="Aluguel",
                valor=280000,
                vencimento=date.today().replace(day=10),
            )
        )
        repo.salvar_conta(
            ContaAPagar(
                descricao="Energia elétrica",
                categoria="Energia",
                valor=48500,
                vencimento=_dias(3),
            )
        )
        repo.salvar_conta(
            ContaAPagar(
                descricao="Compra NF 45872 — Distribuidora Mobile SP",
                categoria="Mercadoria",
                fornecedor_id=fornecedor,
                valor=298500,
                vencimento=date.today() + timedelta(days=18),
            )
        )
        repo.salvar_conta(
            ContaAPagar(
                descricao="Internet e telefone",
                categoria="Internet e telefone",
                valor=19900,
                vencimento=_dias(15),
                pago_em=_dias(15),
                forma="PIX",
            )
        )

    # ------------------------------------------------------- caixa e vendas
    if repo.listar_vendas():
        return

    caixa = repo.abrir_caixa(fundo=15000, por="Bia")

    def _vender(vendedor: str, cliente_id, itens, formas, desconto: int = 0) -> None:
        venda_id = repo.abrir_venda(vendedor=vendedor, cliente_id=cliente_id)
        for produto_id, quantidade, serie_id in itens:
            repo.adicionar_item_de_venda(
                ItemVenda(
                    venda_id=venda_id,
                    produto_id=produto_id,
                    quantidade=quantidade,
                    serie_id=serie_id,
                )
            )

        venda = repo.obter_venda(venda_id)
        if desconto:
            venda.desconto = desconto
            repo.salvar_venda(venda)
            venda = repo.obter_venda(venda_id)

        restante = venda.total
        for forma, parte in formas:
            valor = restante if parte is None else parte
            repo.registrar_pagamento(
                Pagamento(venda_id=venda_id, valor=valor, forma=forma, caixa_id=caixa)
            )
            restante -= valor
        repo.concluir_venda(venda_id)

    _vender("Bia", ana, [(capa, 1, None), (pelicula, 1, None)], [("PIX", None)])
    _vender("Bia", None, [(fone, 1, None)], [("DINHEIRO", None)])
    _vender(
        "Rafael",
        None,
        [(carregador, 2, None), (pelicula, 2, None)],
        [("DEBITO", None)],
        desconto=1500,
    )

    disponivel = repo.listar_series(novo, SituacaoSerie.ESTOQUE)
    if disponivel:
        _vender(
            "Bia",
            carlos,
            [(novo, 1, disponivel[0].id), (capa, 1, None)],
            [("APARELHO_NA_TROCA", 110000), ("CREDITO", None)],
        )

    repo.registrar_movimento_de_caixa(
        MovimentoCaixa(
            caixa_id=caixa,
            tipo=TipoMovimentoCaixa.SANGRIA,
            valor=10000,
            motivo="Depósito no banco",
            por="Bia",
        )
    )


def _carregar_orcamentos(
    repo: Repositorio,
    ana: int,
    carlos: int,
    juliana: int,
    galaxy: int,
    notebook: int,
    moto: int,
) -> None:
    """Um de cada tipo, para a tela mostrar o que ela sabe fazer.

    Misto esperando resposta, produto puro entregue no balcão, serviço puro já
    vencido e um recusado — que é o que dá sentido à taxa de conversão.
    """
    catalogo = {p.codigo: p for p in repo.listar_produtos()}

    def _orcar(
        cliente: int | None,
        aparelho: int | None,
        vendedor: str,
        linhas: list[tuple[TipoItemOrcamento, str, str | None, int, int]],
        # Dias a partir de hoje — negativo para o orçamento que já venceu.
        vale_por: int,
        observacao: str = "",
        prazo: str = "",
        desconto: int = 0,
    ) -> int:
        orcamento_id = repo.criar_orcamento(
            Orcamento(
                cliente_id=cliente,
                aparelho_id=aparelho,
                vendedor=vendedor,
                desconto=desconto,
                validade_ate=date.today() + timedelta(days=vale_por),
                prazo_entrega=prazo,
                observacao=observacao,
            )
        )
        for tipo, descricao, codigo, quantidade, valor in linhas:
            produto = catalogo.get(codigo) if codigo else None
            repo.adicionar_item_de_orcamento(
                ItemOrcamento(
                    orcamento_id=orcamento_id,
                    tipo=tipo,
                    produto_id=produto.id if produto else None,
                    descricao=descricao,
                    quantidade=quantidade,
                    valor_unitario=valor,
                    custo_unitario=produto.custo if produto else 0,
                )
            )
        return orcamento_id

    # Misto: peça mais mão de obra. O caso mais comum da assistência.
    misto = _orcar(
        ana,
        galaxy,
        "Bia",
        [
            (TipoItemOrcamento.PRODUTO, "Tela original Galaxy S22 (sob encomenda)", None, 1, 68000),
            (TipoItemOrcamento.SERVICO, "Troca de tela com calibração", None, 1, 18000),
        ],
        vale_por=5,
        observacao="Tela trincada no canto inferior. Touch responde.",
        prazo="2 dias úteis após a chegada da peça",
    )
    repo.mudar_status_do_orcamento(misto, StatusOrcamento.ENVIADO)

    # Só produto: o cliente pediu preço de uma lista de acessórios.
    produtos = _orcar(
        juliana,
        None,
        "Bia",
        [
            (TipoItemOrcamento.PRODUTO, "Capa antichoque Galaxy S22", "CAP-S22", 2, 5900),
            (TipoItemOrcamento.PRODUTO, "Película de vidro 3D universal", "PEL-UNI", 2, 3500),
            (TipoItemOrcamento.PRODUTO, "Carregador turbo 33W", "CAR-33W", 1, 8900),
        ],
        vale_por=10,
        desconto=1000,
        observacao="Levar tudo junto para a família.",
    )
    repo.mudar_status_do_orcamento(produtos, StatusOrcamento.ENVIADO)

    # Só serviço, e já vencido: é o telefonema que ninguém deu.
    vencido = _orcar(
        carlos,
        notebook,
        "Rafael",
        [
            (TipoItemOrcamento.SERVICO, "Limpeza interna e troca de pasta térmica", None, 1, 12000),
            (TipoItemOrcamento.SERVICO, "Recuperação de dados do disco", None, 1, 25000),
        ],
        vale_por=-6,
        observacao="Aquecendo e desligando sozinho.",
        prazo="5 dias úteis",
    )
    repo.mudar_status_do_orcamento(vencido, StatusOrcamento.ENVIADO)

    # Recusado: sem ele a taxa de conversão seria só propaganda.
    recusado = _orcar(
        juliana,
        moto,
        "Rafael",
        [
            (TipoItemOrcamento.PRODUTO, "Placa-mãe Moto G54 (recondicionada)", None, 1, 42000),
            (TipoItemOrcamento.SERVICO, "Substituição de placa", None, 1, 15000),
        ],
        vale_por=2,
        observacao="Não liga. Sem sinal de carga.",
    )
    repo.mudar_status_do_orcamento(recusado, StatusOrcamento.RECUSADO)


def _carregar_contratos(
    repo: Repositorio, ana: int, carlos: int, galaxy: int, notebook: int
) -> None:
    """Um de cada tipo, para a tela mostrar o que ela sabe fazer."""
    from . import contratos as modelo_de_texto

    loja = {
        "nome": "TecnoFix Assistência",
        "documento": "12345678000199",
        "endereco": "Rua das Oficinas, 45 — Centro, São Paulo",
        "telefone": "1133224455",
        "cidade": "São Paulo",
    }

    def _gerar(contrato: Contrato, assinado: bool) -> int:
        modelo = repo.modelo_padrao(contrato.tipo)
        if modelo is None:
            return 0

        contrato.modelo_id = modelo.id
        contrato.titulo = modelo.nome
        contrato.corpo = modelo_de_texto.resolver(
            modelo.corpo, repo.dados_para_contrato(contrato, loja)
        )
        if assinado:
            contrato.assinado_em = _dias(3)
        return repo.criar_contrato(contrato)

    ordens = {o.numero: o for o in repo.listar_ordens()}
    entregue = next((o for o in ordens.values() if o.entregue_em), None)

    # Garantia do serviço já entregue — sai junto com o aparelho.
    if entregue is not None:
        _gerar(
            Contrato(
                tipo=TipoContrato.GARANTIA,
                cliente_id=entregue.cliente_id,
                aparelho_id=entregue.aparelho_id,
                ordem_id=entregue.id,
                valor=entregue.total,
                inicio=entregue.entregue_em,
                fim=entregue.entregue_em + timedelta(days=entregue.garantia_dias or 90),
            ),
            assinado=True,
        )

    # Garantia estendida vendida no balcão, ainda em vigor.
    venda_de_aparelho = next((v for v in repo.listar_vendas() if v.cliente_id == carlos), None)
    _gerar(
        Contrato(
            tipo=TipoContrato.GARANTIA_ESTENDIDA,
            cliente_id=carlos,
            aparelho_id=notebook,
            venda_id=venda_de_aparelho.id if venda_de_aparelho else None,
            valor=19900,
            inicio=_dias(20),
            fim=_dias(20) + timedelta(days=365),
        ),
        assinado=True,
    )

    # Venda parcelada: o combinado no papel.
    _gerar(
        Contrato(
            tipo=TipoContrato.VENDA_PARCELADA,
            cliente_id=carlos,
            aparelho_id=notebook,
            venda_id=venda_de_aparelho.id if venda_de_aparelho else None,
            valor=180000,
            entrada=60000,
            parcelas=6,
            primeiro_vencimento=date.today() + timedelta(days=15),
        ),
        assinado=True,
    )

    # Contrato de serviço à espera da assinatura do cliente.
    aberta = next((o for o in ordens.values() if o.status.aberto), None)
    _gerar(
        Contrato(
            tipo=TipoContrato.SERVICO,
            cliente_id=aberta.cliente_id if aberta else ana,
            aparelho_id=aberta.aparelho_id if aberta else galaxy,
            ordem_id=aberta.id if aberta else None,
            valor=aberta.total if aberta else 45000,
            observacao="Aguardando o cliente passar para assinar.",
        ),
        assinado=False,
    )


def limpar(repo: Repositorio) -> None:
    """Apaga todos os registros, preservando as configurações da loja."""
    with repo.conexao:
        # A ordem importa: filhos antes dos pais, senão a chave estrangeira
        # barra a exclusão.
        tabelas = (
            "historico_os",
            "pagamentos",
            "movimentos",
            "movimentos_caixa",
            "itens_os",
            "itens_orcamento",
            "itens_venda",
            "itens_compra",
            "contas_a_pagar",
            "contratos",
            "orcamentos",
            "vendas",
            "compras",
            "caixas",
            "series",
            "ordens",
            "aparelhos",
            "clientes",
            "fornecedores",
            "produtos",
            "pagamentos_comissao",
            "comissoes_por_tipo",
            "pessoas",
        )
        for tabela in tabelas:
            repo.conexao.execute(f"DELETE FROM {tabela}")

        marcadores = ",".join("?" * len(tabelas))
        repo.conexao.execute(f"DELETE FROM sqlite_sequence WHERE name IN ({marcadores})", tabelas)
