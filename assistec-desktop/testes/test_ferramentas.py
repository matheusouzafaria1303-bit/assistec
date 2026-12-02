"""Ferramentas do balcão de celular: avaliação, IMEI, taxa e etiquetas."""

from __future__ import annotations

import unittest

from PySide6.QtGui import QImage

from assistec import avaliacao as regras
from assistec.avaliacao import (
    CUSTO_DA_BATERIA,
    SAUDE_MINIMA,
    Avaliacao,
    Criterio,
    Estado,
    Grau,
    Taxa,
    explicar_imei,
    imei_valido,
)
from assistec.dominio import Produto, TipoProduto
from assistec.formato import reais
from assistec.ui import etiquetas
from assistec.ui.ferramentas import DialogoCompraDoUsado
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface, montar_aplicativo

#: Um aparelho de R$ 3.500 novo — o número redondo facilita conferir as contas.
NOVO = 350000


def perfeito(**mudancas: Estado) -> dict[Criterio, Estado]:
    respostas = dict.fromkeys(Criterio, Estado.PERFEITO)
    for nome, estado in mudancas.items():
        respostas[Criterio[nome]] = estado
    return respostas


class TestGrauDoSeminovo(unittest.TestCase):
    def test_sem_marca_alguma_e_grau_a(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito())
        self.assertIs(avaliado.grau, Grau.A)

    def test_uma_marca_leve_ja_derruba_para_b(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito(TELA=Estado.LEVE))
        self.assertIs(avaliado.grau, Grau.B)

    def test_dois_itens_ruins_viram_grau_c(self) -> None:
        avaliado = Avaliacao(
            preco_do_novo=NOVO, respostas=perfeito(TELA=Estado.RUIM, CARCACA=Estado.RUIM)
        )
        self.assertIs(avaliado.grau, Grau.C)

    def test_bateria_muito_gasta_derruba_para_c(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, saude_bateria=65, respostas=perfeito())
        self.assertIs(avaliado.grau, Grau.C)

    def test_bateria_abaixo_do_minimo_derruba_para_b(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, saude_bateria=75, respostas=perfeito())
        self.assertIs(avaliado.grau, Grau.B)

    def test_item_critico_morto_vai_para_pecas(self) -> None:
        """Sem conectividade o aparelho não é revendável como usado."""
        for nome in ("TELA", "CONECTIVIDADE", "ORIGINALIDADE"):
            with self.subTest(criterio=nome):
                avaliado = Avaliacao(
                    preco_do_novo=NOVO, respostas=perfeito(**{nome: Estado.NAO_FUNCIONA})
                )
                self.assertIs(avaliado.grau, Grau.D)

    def test_item_secundario_morto_ainda_e_vendavel(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito(CAMERA=Estado.NAO_FUNCIONA))
        self.assertIs(avaliado.grau, Grau.C)


class TestValorDoSeminovo(unittest.TestCase):
    def test_grau_a_parte_do_percentual_da_tabela(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito())
        self.assertEqual(avaliado.percentual, float(Grau.A.percentual_do_novo))
        self.assertEqual(avaliado.valor_de_revenda, NOVO * Grau.A.percentual_do_novo // 100)

    def test_caixa_nota_e_acessorios_somam(self) -> None:
        base = Avaliacao(preco_do_novo=NOVO, respostas=perfeito())
        completo = Avaliacao(
            preco_do_novo=NOVO,
            respostas=perfeito(),
            tem_caixa=True,
            tem_nota=True,
            tem_acessorios=True,
        )
        self.assertGreater(completo.percentual, base.percentual)

    def test_tela_pesa_mais_que_camera(self) -> None:
        """Tela quebrada custa muito mais que uma câmera com mancha."""
        tela = Avaliacao(preco_do_novo=NOVO, respostas=perfeito(TELA=Estado.RUIM))
        camera = Avaliacao(preco_do_novo=NOVO, respostas=perfeito(CAMERA=Estado.RUIM))
        self.assertLess(tela.percentual, camera.percentual)

    def test_bateria_gasta_entra_como_custo_de_recondicionamento(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, saude_bateria=72, respostas=perfeito())
        self.assertEqual(avaliado.custo_para_revender, CUSTO_DA_BATERIA)

    def test_bateria_boa_nao_gera_custo(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, saude_bateria=SAUDE_MINIMA, respostas=perfeito())
        self.assertEqual(avaliado.custo_para_revender, 0)

    def test_reparo_informado_soma_ao_custo(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito(), custo_de_reparo=25000)
        self.assertEqual(avaliado.custo_para_revender, 25000)

    def test_oferta_deixa_a_margem_pedida(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito())
        oferta = avaliado.valor_de_compra(margem=25)

        liquido = avaliado.valor_de_revenda - avaliado.custo_para_revender
        self.assertEqual(oferta, round(liquido * 0.75))
        # A loja compra por menos do que revende — senão não há negócio.
        self.assertLess(oferta, avaliado.valor_de_revenda)

    def test_margem_maior_reduz_a_oferta(self) -> None:
        avaliado = Avaliacao(preco_do_novo=NOVO, respostas=perfeito())
        self.assertLess(avaliado.valor_de_compra(40), avaliado.valor_de_compra(20))

    def test_aparelho_destruido_nao_gera_oferta_negativa(self) -> None:
        avaliado = Avaliacao(
            preco_do_novo=NOVO,
            saude_bateria=50,
            respostas=dict.fromkeys(Criterio, Estado.NAO_FUNCIONA),
            custo_de_reparo=500000,
        )
        self.assertGreaterEqual(avaliado.valor_de_compra(), 0)

    def test_percentual_nunca_passa_de_95(self) -> None:
        """Nem um aparelho impecável vale o preço de um lacrado."""
        avaliado = Avaliacao(
            preco_do_novo=NOVO,
            respostas=perfeito(),
            tem_caixa=True,
            tem_nota=True,
            tem_acessorios=True,
        )
        self.assertLessEqual(avaliado.percentual, 95.0)

    def test_resumo_explica_o_que_derrubou_o_valor(self) -> None:
        avaliado = Avaliacao(
            preco_do_novo=NOVO,
            saude_bateria=70,
            respostas=perfeito(TELA=Estado.LEVE),
            tem_caixa=True,
        )
        texto = " ".join(avaliado.resumo()).lower()

        self.assertIn("tela", texto)
        self.assertIn("bateria em 70%", texto)
        self.assertIn("caixa", texto)

    def test_avaliacao_incompleta_e_identificada(self) -> None:
        parcial = Avaliacao(respostas={Criterio.TELA: Estado.PERFEITO})
        self.assertFalse(parcial.respondida)
        self.assertTrue(Avaliacao(respostas=perfeito()).respondida)


class TestImei(unittest.TestCase):
    #: IMEIs reais de exemplo, com dígito verificador correto.
    VALIDOS = ("490154203237518", "356938035643809", "352099001761481")

    def test_numeros_validos_passam(self) -> None:
        for numero in self.VALIDOS:
            with self.subTest(imei=numero):
                self.assertTrue(imei_valido(numero))

    def test_um_digito_trocado_e_pego(self) -> None:
        """É o erro do dia a dia: digitar o número olhando a etiqueta."""
        for numero in self.VALIDOS:
            trocado = numero[:-1] + str((int(numero[-1]) + 1) % 10)
            with self.subTest(imei=trocado):
                self.assertFalse(imei_valido(trocado))

    def test_tamanho_errado_e_recusado(self) -> None:
        self.assertFalse(imei_valido("49015420323751"))
        self.assertFalse(imei_valido("4901542032375180"))

    def test_letra_ou_traco_e_recusado(self) -> None:
        self.assertFalse(imei_valido("49015420323751X"))
        self.assertFalse(imei_valido("490154-20323751"))
        self.assertFalse(imei_valido(""))

    def test_a_explicacao_diz_qual_e_o_problema(self) -> None:
        self.assertIn("Informe", explicar_imei(""))
        self.assertIn("apenas números", explicar_imei("49015420323751X"))
        self.assertIn("15 dígitos", explicar_imei("490154"))
        self.assertIn("dígito verificador", explicar_imei("490154203237511"))


class TestTaxaDeCartao(unittest.TestCase):
    def test_custo_e_liquido_de_uma_venda(self) -> None:
        taxa = Taxa(valor=100000, percentual=3.49)

        self.assertEqual(taxa.custo, 3490)
        self.assertEqual(taxa.liquido, 96510)

    def test_valor_fixo_soma_ao_percentual(self) -> None:
        taxa = Taxa(valor=100000, percentual=2.0, fixo=50)
        self.assertEqual(taxa.custo, 2050)

    def test_pix_nao_custa_nada(self) -> None:
        taxa = Taxa(valor=100000, percentual=0.0)
        self.assertEqual(taxa.custo, 0)
        self.assertEqual(taxa.liquido, 100000)

    def test_repassar_a_taxa_devolve_o_valor_cheio(self) -> None:
        """Somar o percentual em cima do preço erra: a taxa incide sobre o total."""
        taxa = Taxa(percentual=5.0)
        cobrar = taxa.preco_para_receber(100000)

        # Cobrando esse valor, o líquido bate com o que se queria receber.
        conferencia = Taxa(valor=cobrar, percentual=5.0)
        self.assertAlmostEqual(conferencia.liquido, 100000, delta=1)

        # E é mais do que simplesmente somar 5%.
        self.assertGreater(cobrar, 105000)

    def test_taxa_absurda_nao_quebra_a_conta(self) -> None:
        self.assertEqual(Taxa(percentual=100.0).preco_para_receber(1000), 0)


class TestCodigoDeBarras(unittest.TestCase):
    """O código precisa ser legível de verdade, não só parecer um código."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    @staticmethod
    def decodificar(imagem: QImage, y: int) -> str:
        """Lê a linha de pixels como um leitor faria e devolve o texto.

        É o teste de verdade do desenho: se as barras estiverem com a largura
        errada, o texto não volta.
        """
        largura = imagem.width()
        escuro = [imagem.pixelColor(x, y).value() < 128 for x in range(largura)]

        if True not in escuro:
            return ""

        inicio = escuro.index(True)
        fim = largura - 1 - escuro[::-1].index(True)

        # Mede a sequência de faixas claras e escuras.
        faixas: list[int] = []
        atual = escuro[inicio]
        contagem = 0
        for x in range(inicio, fim + 1):
            if escuro[x] == atual:
                contagem += 1
            else:
                faixas.append(contagem)
                atual = escuro[x]
                contagem = 1
        faixas.append(contagem)

        modulo = etiquetas.MODULO
        larguras = "".join(str(max(1, round(f / modulo))) for f in faixas)

        # Cada símbolo tem 6 faixas; o de parada, 7.
        simbolos = []
        posicao = 0
        while posicao + 6 <= len(larguras):
            pedaco = larguras[posicao : posicao + 6]
            if pedaco in etiquetas._PADROES:
                simbolos.append(etiquetas._PADROES.index(pedaco))
                posicao += 6
            elif larguras[posicao : posicao + 7] in etiquetas._PADROES:
                simbolos.append(etiquetas._PADROES.index(larguras[posicao : posicao + 7]))
                posicao += 7
            else:
                break

        # Fora o início, o dígito de verificação e a parada, o resto é o texto.
        return "".join(chr(s + 32) for s in simbolos[1:-2])

    def _desenhar(self, codigo: str) -> QImage:
        from PySide6.QtGui import QPainter

        largura = int(etiquetas.largura_do_codigo(codigo)) + 20
        imagem = QImage(largura, 40, QImage.Format.Format_RGB32)
        imagem.fill(0xFFFFFFFF)

        pintor = QPainter(imagem)
        etiquetas.desenhar_codigo(pintor, codigo, 10, 4, 32)
        pintor.end()
        return imagem

    def test_o_codigo_desenhado_e_lido_de_volta(self) -> None:
        for codigo in ("7891234500011", "CAP-S22", "123"):
            with self.subTest(codigo=codigo):
                self.assertEqual(self.decodificar(self._desenhar(codigo), 20), codigo)

    def test_a_largura_segue_o_padrao(self) -> None:
        """Code 128: 11 módulos por símbolo, 13 na parada."""
        codigo = "7891234500011"
        modulos = etiquetas.largura_do_codigo(codigo) / etiquetas.MODULO

        # início + dados + verificação = 11 módulos cada; a parada tem 13.
        self.assertEqual(round(modulos), 11 * (len(codigo) + 2) + 13)

    def test_o_digito_de_verificacao_entra_no_desenho(self) -> None:
        simbolos = etiquetas._simbolos("A")
        # 104 (início B), 33 ('A'), verificação, 106 (parada)
        self.assertEqual(simbolos[0], 104)
        self.assertEqual(simbolos[1], ord("A") - 32)
        self.assertEqual(simbolos[-1], 106)
        self.assertEqual(simbolos[2], (104 + (ord("A") - 32) * 1) % 103)


class TestFolhaDeEtiquetas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    def _produto(self, codigo: str = "CAP", barras: str = "7891234500011") -> Produto:
        return Produto(
            codigo=codigo,
            nome="Capa antichoque",
            marca="Spigen",
            codigo_barras=barras,
            preco=5900,
            tipo=TipoProduto.ACESSORIO,
        )

    def test_a_folha_sai_no_tamanho_de_uma_a4(self) -> None:
        folha = etiquetas.folha_de_etiquetas([self._produto()])

        self.assertEqual(folha.width(), etiquetas.LARGURA_FOLHA)
        self.assertEqual(folha.height(), etiquetas.ALTURA_FOLHA)

    @staticmethod
    def _tinta_na_segunda_linha(folha) -> int:
        """Quantos pixels escuros existem na fileira de baixo da folha."""
        topo = etiquetas.MARGEM + etiquetas.ALTURA_ETIQUETA + etiquetas.ESPACO
        return sum(
            1
            for y in range(topo, topo + etiquetas.ALTURA_ETIQUETA, 4)
            for x in range(etiquetas.MARGEM, etiquetas.MARGEM + etiquetas.LARGURA_ETIQUETA, 4)
            if folha.pixelColor(x, y).value() < 200
        )

    def test_copias_repetem_a_mesma_etiqueta(self) -> None:
        uma = etiquetas.folha_de_etiquetas([self._produto()])
        cinco = etiquetas.folha_de_etiquetas([self._produto()], por_produto=5)

        # Cinco cópias enchem a primeira fileira e começam a segunda; uma só
        # deixa a fileira de baixo em branco.
        self.assertEqual(self._tinta_na_segunda_linha(uma), 0)
        self.assertGreater(self._tinta_na_segunda_linha(cinco), 0)

    def test_muitas_etiquetas_esticam_a_folha(self) -> None:
        folha = etiquetas.folha_de_etiquetas([self._produto()], por_produto=40)
        self.assertGreater(folha.height(), etiquetas.ALTURA_FOLHA)

    def test_produto_sem_barras_usa_o_codigo_interno(self) -> None:
        folha = etiquetas.folha_de_etiquetas([self._produto(barras="")])

        meio = etiquetas.MARGEM + etiquetas.TOPO_DAS_BARRAS + etiquetas.ALTURA_BARRAS // 2
        lida = TestCodigoDeBarras.decodificar(folha, meio)
        self.assertEqual(lida, "CAP")

    def test_a_etiqueta_traz_o_preco_desenhado(self) -> None:
        """Sem preço na etiqueta ela não serve para a prateleira."""
        com_preco = etiquetas.folha_de_etiquetas([self._produto()])
        sem_nada = etiquetas.folha_de_etiquetas([Produto(codigo="X", nome="X", preco=0)])

        # A faixa do preço tem tinta em uma e quase nada na outra.
        faixa = range(
            etiquetas.MARGEM + 32 * etiquetas.ESCALA, etiquetas.MARGEM + 50 * etiquetas.ESCALA
        )

        def tinta(imagem):
            return sum(
                1
                for y in faixa
                for x in range(etiquetas.MARGEM, etiquetas.MARGEM + 120 * etiquetas.ESCALA)
                if imagem.pixelColor(x, y).value() < 200
            )

        self.assertGreater(tinta(com_preco), tinta(sem_nada))


class TestCatalogo(unittest.TestCase):
    def test_o_catalogo_agrupa_por_categoria_e_esconde_o_custo(self) -> None:
        produtos = [
            Produto(codigo="A", nome="Capa", categoria="Capas", custo=1000, preco=5900),
            Produto(codigo="B", nome="Película", categoria="Películas", custo=600, preco=2500),
        ]
        html = etiquetas.html_catalogo(produtos, "TecnoFix", "1133224455")

        self.assertIn("Capas", html)
        self.assertIn("Películas", html)
        self.assertIn("R$ 59,00", html)
        self.assertIn("TecnoFix", html)
        self.assertIn("1133224455", html)
        # O que a loja pagou não vai para o cliente.
        self.assertNotIn("R$ 10,00", html)
        self.assertNotIn("R$ 6,00", html)

    def test_produto_sem_categoria_cai_em_outros(self) -> None:
        html = etiquetas.html_catalogo([Produto(codigo="A", nome="Cabo", preco=2900)], "Loja")
        self.assertIn("Outros", html)


class TestFerramentasNaTela(BaseInterface):
    """A tela de ferramentas, clicada como o balconista clicaria."""

    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("ferramenta_avaliacao")
        self.processar()
        self.tela = self.janela.ferramentas

    def _avaliar(self, **campos) -> None:
        self.tela.modelo.setText(campos.get("modelo", "iPhone 13 128GB"))
        self.tela.imei_avaliado.setText(campos.get("imei", "490154203237518"))
        self.tela.preco_do_novo.setValue(campos.get("preco", 3500.0))
        self.tela.saude.setValue(campos.get("saude", 100))
        for criterio, escolha in self.tela.criterios.items():
            estado = campos.get("respostas", {}).get(criterio, Estado.PERFEITO)
            escolha.setCurrentIndex(list(Estado).index(estado))
        self.processar()

    # ------------------------------------------------- quanto vale o usado

    def test_o_grau_muda_conforme_a_conferencia(self) -> None:
        self._avaliar()
        self.assertIn("Grau A", self.tela.selo_grau.text())

        self._avaliar(respostas={Criterio.TELA: Estado.RUIM, Criterio.CARCACA: Estado.RUIM})
        self.assertIn("Grau C", self.tela.selo_grau.text())

    def test_a_oferta_aparece_em_reais(self) -> None:
        self._avaliar()
        self.assertNotEqual(self.tela.oferta.text(), "R$ 0,00")

    def test_margem_maior_reduz_a_oferta_na_tela(self) -> None:
        self._avaliar()
        self.tela.margem_desejada.setValue(20)
        self.processar()
        com_margem_menor = self.tela.oferta.text()

        self.tela.margem_desejada.setValue(50)
        self.processar()
        self.assertNotEqual(self.tela.oferta.text(), com_margem_menor)

    def test_o_laudo_lista_o_que_pesou(self) -> None:
        self._avaliar(saude=70, respostas={Criterio.TELA: Estado.LEVE})
        conteudo = self.tela.laudo.toPlainText().lower()

        self.assertIn("tela", conteudo)
        self.assertIn("bateria em 70%", conteudo)

    def test_imei_errado_avisa_enquanto_se_digita(self) -> None:
        self.tela.imei_avaliado.setText("490154203237511")
        self.processar()
        self.assertIn("verificador", self.tela.aviso_imei.text())

        self.tela.imei_avaliado.setText("490154203237518")
        self.processar()
        self.assertIn("confere", self.tela.aviso_imei.text())

    def test_imei_ja_no_sistema_e_apontado(self) -> None:
        existente = self.repo.listar_series()[0]
        self.tela.imei_avaliado.setText(existente.serie)
        self.processar()

        self.assertIn("já está no sistema", self.tela.aviso_imei.text())

    def test_comprar_exige_imei_valido(self) -> None:
        self._avaliar(imei="490154203237511")
        antes = len(self.repo.listar_series())

        with silenciar_avisos():
            self.tela._comprar_avaliado()

        self.assertEqual(len(self.repo.listar_series()), antes)

    def test_comprar_recusa_imei_repetido(self) -> None:
        existente = self.repo.listar_series()[0]
        self._avaliar(imei=existente.serie)
        antes = len(self.repo.listar_series())

        with silenciar_avisos():
            self.tela._comprar_avaliado()

        self.assertEqual(len(self.repo.listar_series()), antes)

    def test_comprar_poe_o_aparelho_no_estoque_com_o_laudo(self) -> None:
        self._avaliar(modelo="iPhone 12 64GB", saude=85, respostas={Criterio.TELA: Estado.LEVE})
        avaliado = self.tela._avaliacao_atual()

        dialogo = self.sem_pai(
            DialogoCompraDoUsado(None, self.repo, avaliado, avaliado.valor_de_compra())
        )
        dialogo._confirmar()

        gravada = self.repo.serie_por_numero("490154203237518")
        self.assertIsNotNone(gravada)
        self.assertEqual(gravada.grau, avaliado.grau.value)
        self.assertEqual(gravada.saude_bateria, 85)
        self.assertIn("Tela", gravada.avaliacao)

        # O modelo virou produto do catálogo, controlado por IMEI.
        produto = self.repo.obter_produto(gravada.produto_id)
        self.assertIs(produto.tipo, TipoProduto.APARELHO)
        self.assertTrue(produto.controla_serie)
        self.assertEqual(produto.quantidade, 1)

    def test_comprar_reaproveita_o_modelo_ja_cadastrado(self) -> None:
        existente = next(
            p for p in self.repo.listar_produtos(tipo=TipoProduto.APARELHO) if p.controla_serie
        )
        antes = len(self.repo.listar_produtos())

        self._avaliar(modelo=existente.nome, imei="356938035643809")
        avaliado = self.tela._avaliacao_atual()
        dialogo = self.sem_pai(DialogoCompraDoUsado(None, self.repo, avaliado, 100000))
        dialogo._confirmar()

        self.assertEqual(len(self.repo.listar_produtos()), antes)
        self.assertEqual(self.repo.serie_por_numero("356938035643809").produto_id, existente.id)

    # -------------------------------------------------- simulador de troca

    def _aparelho_em_estoque(self):
        return next(
            p for p in self.repo.listar_produtos(tipo=TipoProduto.APARELHO) if p.quantidade > 0
        )

    def test_a_troca_mostra_o_que_o_cliente_paga(self) -> None:
        aparelho = self._aparelho_em_estoque()
        self.tela.aparelho_da_loja.setCurrentIndex(self.tela.aparelho_da_loja.findData(aparelho.id))
        self.tela.valor_do_usado.setValue(800.0)
        self.processar()

        esperado = reais(max(0, aparelho.preco - 80000))
        self.assertEqual(self.tela.metricas_troca["paga"]._valor.text(), esperado)

    def test_usado_maior_que_o_aparelho_nao_gera_valor_negativo(self) -> None:
        aparelho = self._aparelho_em_estoque()
        self.tela.aparelho_da_loja.setCurrentIndex(self.tela.aparelho_da_loja.findData(aparelho.id))
        self.tela.valor_do_usado.setValue(99999.0)
        self.processar()

        self.assertEqual(self.tela.metricas_troca["paga"]._valor.text(), "R$ 0,00")

    def test_a_lista_da_troca_so_traz_aparelho_em_estoque(self) -> None:
        for indice in range(1, self.tela.aparelho_da_loja.count()):
            produto = self.repo.obter_produto(self.tela.aparelho_da_loja.itemData(indice))
            with self.subTest(produto=produto.nome):
                self.assertGreater(produto.quantidade, 0)

    # ------------------------------------------------------ taxa de cartão

    def test_sem_formas_cadastradas_cai_na_tabela_de_fabrica(self) -> None:
        """Loja recém-instalada consegue simular, mas não tem onde gravar."""
        for forma in self.repo.listar_formas():
            forma.ativo = False
            self.repo.salvar_forma(forma)

        self.tela._recarregar_formas_da_taxa()
        self.processar()

        self.assertEqual(self.tela.forma_da_taxa.count(), len(regras.TAXAS_PADRAO))
        self.assertFalse(self.tela.guardar_taxa.isEnabled())
        self.assertIn("exemplo", self.tela.aviso_taxa.text())

    def test_a_conta_da_taxa_bate_com_o_valor(self) -> None:
        self.tela.valor_da_venda.setValue(1000.0)
        self.tela.percentual_da_taxa.setValue(5.0)
        self.processar()

        self.assertEqual(self.tela.metricas_taxa["custo"]._valor.text(), reais(5000))
        self.assertEqual(self.tela.metricas_taxa["liquido"]._valor.text(), reais(95000))

    def test_gravar_na_tabela_de_fabrica_apenas_avisa(self) -> None:
        for forma in self.repo.listar_formas():
            forma.ativo = False
            self.repo.salvar_forma(forma)
        self.tela._recarregar_formas_da_taxa()

        with silenciar_avisos():
            self.tela._guardar_taxa()

        # Nada foi gravado: não havia forma para receber a taxa.
        self.assertEqual([f for f in self.repo.listar_formas(apenas_ativas=True)], [])

    # ------------------------------------------------------------ IMEI

    def test_a_conferencia_de_imei_responde_aos_tres_casos(self) -> None:
        self.tela.imei_conferido.setText("490154203237511")
        self.processar()
        self.assertIn("inválido", self.tela.selo_imei.text().lower())

        self.tela.imei_conferido.setText("490154203237518")
        self.processar()
        self.assertIn("válido", self.tela.selo_imei.text().lower())

        self.tela.imei_conferido.setText(self.repo.listar_series()[0].serie)
        self.processar()
        self.assertIn("cadastrado", self.tela.selo_imei.text().lower())

    def test_a_lista_de_imeis_mostra_o_estado(self) -> None:
        self.tela.atualizar()
        self.processar()

        self.assertGreater(self.tela.grade_imei.rowCount(), 0)
        estados = [
            self.tela.grade_imei.item(linha, 3).text()
            for linha in range(self.tela.grade_imei.rowCount())
        ]
        self.assertTrue(any("Grau" in texto for texto in estados))

    # -------------------------------------------------- etiquetas e catálogo

    def test_a_lista_de_etiquetas_traz_o_que_tem_codigo(self) -> None:
        self.tela.atualizar()
        self.processar()
        self.assertGreater(self.tela.grade_etiquetas.rowCount(), 0)

    def test_servico_nao_entra_na_lista_de_etiquetas(self) -> None:
        """Serviço não fica na prateleira, então não leva etiqueta."""
        nomes = [p.nome for p in self.tela._produtos_etiquetaveis()]
        servicos = [p.nome for p in self.repo.listar_produtos(tipo=TipoProduto.SERVICO)]

        self.assertTrue(servicos)
        for servico in servicos:
            self.assertNotIn(servico, nomes)

    def test_sem_selecao_a_folha_leva_a_lista_inteira(self) -> None:
        self.tela.atualizar()
        self.tela.grade_etiquetas.clearSelection()
        self.processar()

        self.assertEqual(
            len(self.tela._escolhidos_para_etiqueta()),
            len(self.tela._produtos_etiquetaveis()),
        )

    def test_com_selecao_a_folha_leva_so_os_escolhidos(self) -> None:
        self.tela.atualizar()
        self.processar()
        self.tela.grade_etiquetas.selectRow(0)

        self.assertEqual(len(self.tela._escolhidos_para_etiqueta()), 1)

    def test_o_catalogo_sai_com_os_produtos_da_loja(self) -> None:
        produtos = [p for p in self.repo.listar_produtos() if p.preco > 0]
        conteudo = etiquetas.html_catalogo(produtos, self.janela.loja.nome)

        self.assertIn(self.janela.loja.nome, conteudo)
        self.assertIn("Capa antichoque Galaxy S22", conteudo)

    # ----------------------------------------------------------- auditoria

    def test_a_taxa_vem_das_formas_da_loja(self) -> None:
        """Antes a tela usava uma tabela fixa no código e ignorava a loja."""
        formas = [f for f in self.repo.listar_formas(apenas_ativas=True) if not f.em_especie]

        oferecidas = {
            self.tela.forma_da_taxa.itemData(i) for i in range(self.tela.forma_da_taxa.count())
        }
        self.assertEqual(oferecidas, {f.codigo for f in formas})
        self.assertEqual(self.tela.grade_taxas.rowCount(), len(formas))

    def test_escolher_a_forma_traz_a_taxa_cadastrada(self) -> None:
        credito = self.repo.obter_forma("CREDITO")

        indice = self.tela.forma_da_taxa.findData("CREDITO")
        self.tela.forma_da_taxa.setCurrentIndex(indice)
        self.processar()

        self.assertEqual(self.tela.percentual_da_taxa.value(), credito.taxa)
        self.assertIn(credito.rotulo, self.tela.aviso_taxa.text())

    def test_salvar_grava_a_taxa_na_forma(self) -> None:
        """É aqui que a loja configura a taxa — e ela vale no sistema inteiro."""
        self.tela.forma_da_taxa.setCurrentIndex(self.tela.forma_da_taxa.findData("CREDITO"))
        self.processar()

        self.tela.percentual_da_taxa.setValue(4.25)
        with silenciar_avisos():
            self.tela._guardar_taxa()

        self.assertEqual(self.repo.obter_forma("CREDITO").taxa, 4.25)

    def test_salvar_a_mesma_taxa_nao_mexe_em_nada(self) -> None:
        self.tela.forma_da_taxa.setCurrentIndex(self.tela.forma_da_taxa.findData("DEBITO"))
        self.processar()

        antes = self.repo.obter_forma("DEBITO").taxa
        with silenciar_avisos():
            self.tela._guardar_taxa()

        self.assertEqual(self.repo.obter_forma("DEBITO").taxa, antes)

    def test_a_taxa_salva_muda_a_comparacao(self) -> None:
        self.tela.forma_da_taxa.setCurrentIndex(self.tela.forma_da_taxa.findData("CREDITO"))
        self.processar()
        self.tela.percentual_da_taxa.setValue(9.0)

        with silenciar_avisos():
            self.tela._guardar_taxa()
        self.processar()

        linha = next(
            i
            for i in range(self.tela.grade_taxas.rowCount())
            if "crédito" in self.tela.grade_taxas.item(i, 0).text().lower()
        )
        self.assertIn("9", self.tela.grade_taxas.item(linha, 1).text())

    def test_nenhum_controle_da_tela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.tela), [])

    def test_cada_ferramenta_e_uma_tela_do_menu(self) -> None:
        """Antes eram cinco abas dentro de uma tela; hoje são cinco telas."""
        from assistec.ui.janela import MENU

        grupo = next(telas for titulo, telas in MENU if titulo == "Ferramentas")
        self.assertEqual(
            [chave for chave, _ in grupo],
            [chave for chave, _, _ in self.tela.FERRAMENTAS],
        )
        self.assertEqual(
            [nome for _, nome in grupo],
            [nome for _, nome, _ in self.tela.FERRAMENTAS],
        )

        for chave, _, _ in self.tela.FERRAMENTAS:
            with self.subTest(ferramenta=chave):
                self.assertIn(chave, self.janela.paginas)
                self.assertIs(self.janela.paginas[chave], self.tela.telas[chave])

    def test_o_grupo_das_ferramentas_abre_o_menu(self) -> None:
        """Consultadas com o cliente na frente: não podem estar no fim."""
        from assistec.ui.janela import MENU

        self.assertEqual(MENU[0][0], "Ferramentas")


class TestImeiNosCadastros(BaseInterface):
    """A conferência do número vale em toda porta de entrada de IMEI."""

    def _aparelho(self):
        return next(
            p for p in self.repo.listar_produtos(tipo=TipoProduto.APARELHO) if p.controla_serie
        )

    def test_cadastro_avulso_recusa_imei_invalido(self) -> None:
        from assistec.ui.dialogos_loja import DialogoSerie

        dialogo = self.sem_pai(DialogoSerie(None, self.repo, self._aparelho()))
        dialogo.serie.setText("123456789012345")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_cadastro_avulso_aceita_valido_e_guarda_o_estado(self) -> None:
        from assistec.ui.dialogos_loja import DialogoSerie

        dialogo = self.sem_pai(DialogoSerie(None, self.repo, self._aparelho()))
        dialogo.serie.setText("356938035643809")
        dialogo.grau.setCurrentIndex(dialogo.grau.findData("B"))
        dialogo.saude.setValue(88)
        dialogo._ao_confirmar()

        gravada = self.repo.serie_por_numero("356938035643809")
        self.assertEqual(gravada.grau, "B")
        self.assertEqual(gravada.saude_bateria, 88)

    def test_entrada_de_compra_recusa_imei_invalido(self) -> None:
        from assistec.ui.dialogos_loja import DialogoItemDeCompra

        dialogo = self.sem_pai(DialogoItemDeCompra(None, self.repo))
        dialogo.produto.setCurrentIndex(dialogo.produto.findData(self._aparelho().id))
        dialogo.quantidade.setValue(1)
        dialogo.series.setPlainText("123456789012345")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_o_aviso_aparece_enquanto_se_digita(self) -> None:
        from assistec.ui.dialogos_loja import DialogoSerie

        dialogo = self.sem_pai(DialogoSerie(None, self.repo, self._aparelho()))

        dialogo.serie.setText("12345")
        self.assertIn("15 dígitos", dialogo.aviso.text())

        dialogo.serie.setText("490154203237518")
        self.assertIn("confere", dialogo.aviso.text())


if __name__ == "__main__":
    unittest.main()
