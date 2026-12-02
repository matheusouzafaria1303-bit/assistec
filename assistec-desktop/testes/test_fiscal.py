"""Nota fiscal: o que o produto precisa, o que vai no JSON e o que a Focus diz.

Nenhum teste aqui toca a internet. O transporte HTTP é trocado por um dublê,
o que permite exercitar a emissão inteira — inclusive a recusa da SEFAZ — sem
emitir documento nenhum.
"""

from __future__ import annotations

import json
import unittest
import urllib.error
from datetime import date

from assistec import banco, configuracao, fiscal, focusnfe, nota
from assistec.configuracao import ConfigFocus, ConfigLoja
from assistec.dominio import (
    Aparelho,
    Cliente,
    ItemVenda,
    NotaFiscal,
    OrdemServico,
    Produto,
    Status,
    TipoNota,
    TipoProduto,
)
from assistec.emissao import Emissor, endereco_do_arquivo
from assistec.repositorio import Repositorio
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface

#: Nunca um token de verdade: teste não emite nota de ninguém.
TOKEN_DE_MENTIRA = "token-de-teste"


# ------------------------------------------------------- dublê de transporte


class RespostaFalsa:
    def __init__(self, corpo: dict) -> None:
        self._corpo = json.dumps(corpo).encode("utf-8")

    def read(self) -> bytes:
        return self._corpo

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        return False


class FocusDeMentira:
    """Responde como a Focus, e guarda o que recebeu.

    Guardar o pedido é o que permite conferir o JSON que sairia — o teste vê
    exatamente o que a SEFAZ veria.
    """

    def __init__(self, respostas: list[dict] | None = None) -> None:
        self.respostas = respostas or []
        self.chamadas: list[tuple[str, str, dict]] = []

    def __call__(self, pedido, timeout=None):
        corpo = json.loads(pedido.data.decode("utf-8")) if pedido.data else {}
        self.chamadas.append((pedido.method, pedido.full_url, corpo))

        resposta = self.respostas.pop(0) if self.respostas else {"status": focusnfe.PROCESSANDO}

        if isinstance(resposta, Exception):
            raise resposta
        return RespostaFalsa(resposta)

    @property
    def ultimo_json(self) -> dict:
        return self.chamadas[-1][2]


def erro_http(codigo: int, corpo: dict) -> urllib.error.HTTPError:
    import io as fluxo

    return urllib.error.HTTPError(
        "https://x", codigo, "erro", {}, fluxo.BytesIO(json.dumps(corpo).encode())
    )


# ------------------------------------------------------------ o que exige


class TestExigenciasDaNota(unittest.TestCase):
    def test_ncm_precisa_de_oito_digitos(self) -> None:
        self.assertTrue(fiscal.ncm_valido("85177000"))
        self.assertTrue(fiscal.ncm_valido("8517.70.00"))
        self.assertFalse(fiscal.ncm_valido("8517"))
        self.assertFalse(fiscal.ncm_valido(""))

    def test_cest_e_cfop(self) -> None:
        self.assertTrue(fiscal.cest_valido("2106400"))
        self.assertFalse(fiscal.cest_valido("21064"))
        self.assertTrue(fiscal.cfop_valido("5102"))
        self.assertFalse(fiscal.cfop_valido("51022"))

    def test_produto_sem_codigo_de_barras_sai_como_sem_gtin(self) -> None:
        """Campo vazio faz a SEFAZ recusar; a palavra é literal e obrigatória."""
        self.assertEqual(fiscal.gtin_para_nota(""), "SEM GTIN")
        self.assertEqual(fiscal.gtin_para_nota("123"), "SEM GTIN")
        self.assertEqual(fiscal.gtin_para_nota("7891234500011"), "7891234500011")

    def test_simples_usa_csosn_e_regime_normal_usa_cst(self) -> None:
        self.assertTrue(fiscal.usa_csosn("1"))
        self.assertTrue(fiscal.usa_csosn("2"))
        self.assertFalse(fiscal.usa_csosn("3"))

    def test_mercadoria_lista_o_que_falta(self) -> None:
        produto = Produto(nome="Tela", tipo=TipoProduto.PECA)
        faltas = fiscal.pendencias_do_produto(produto)

        self.assertIn(fiscal.FALTA_NCM, faltas)
        self.assertIn(fiscal.FALTA_ORIGEM, faltas)
        self.assertIn(fiscal.FALTA_SITUACAO_ICMS, faltas)
        self.assertFalse(fiscal.pronto_para_nota(produto))

    def test_mercadoria_completa_esta_pronta(self) -> None:
        produto = Produto(
            nome="Tela",
            tipo=TipoProduto.PECA,
            ncm="85177000",
            unidade="UN",
            origem="0",
            cfop="5102",
            csosn="102",
            cst_pis="49",
            cst_cofins="49",
        )
        self.assertEqual(fiscal.pendencias_do_produto(produto), [])
        self.assertTrue(fiscal.pronto_para_nota(produto))

    def test_no_regime_normal_o_csosn_nao_basta(self) -> None:
        """CSOSN e CST respondem à mesma pergunta em regimes diferentes."""
        produto = Produto(
            nome="Tela",
            tipo=TipoProduto.PECA,
            ncm="85177000",
            unidade="UN",
            origem="0",
            cfop="5102",
            csosn="102",
            cst_pis="49",
            cst_cofins="49",
        )
        self.assertIn(fiscal.FALTA_SITUACAO_ICMS, fiscal.pendencias_do_produto(produto, "3"))

        produto.cst_icms = "00"
        self.assertEqual(fiscal.pendencias_do_produto(produto, "3"), [])

    def test_servico_pede_a_lista_da_lc116_e_nada_de_ncm(self) -> None:
        servico = Produto(nome="Troca de tela", tipo=TipoProduto.SERVICO)
        self.assertEqual(fiscal.pendencias_do_produto(servico), [fiscal.FALTA_SERVICO])

        servico.codigo_servico = "14.01"
        self.assertEqual(fiscal.pendencias_do_produto(servico), [])

    def test_a_loja_tambem_tem_exigencias(self) -> None:
        vazia = ConfigLoja()
        self.assertIn("CNPJ ou CPF da loja", fiscal.pendencias_da_loja(vazia))

        completa = ConfigLoja(
            documento="12345678000199",
            endereco="Rua das Oficinas, 45",
            inscricao_estadual="ISENTO",
            regime="1",
            municipio="São Paulo",
            codigo_municipio="3550308",
            uf="SP",
        )
        self.assertEqual(fiscal.pendencias_da_loja(completa), [])


# ----------------------------------------------------------- o que é enviado


class BaseFiscal(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.loja = ConfigLoja(
            nome="TecnoFix",
            documento="12345678000199",
            endereco="Rua das Oficinas, 45",
            inscricao_estadual="123456789",
            inscricao_municipal="98765",
            regime="1",
            municipio="São Paulo",
            codigo_municipio="3550308",
            uf="SP",
        )
        configuracao.salvar(self.repo, self.loja)

        self.cliente = self.repo.salvar_cliente(
            Cliente(
                nome="Ana Paula",
                documento="12345678901",
                telefone="11999998888",
                endereco="Rua A",
                numero="10",
                bairro="Centro",
                cidade="São Paulo",
                estado="SP",
                cep="01001000",
            )
        )
        self.produto = self.repo.salvar_produto(
            Produto(
                codigo="TELA-A54",
                nome="Tela A54",
                tipo=TipoProduto.PECA,
                preco=45000,
                custo=28000,
                quantidade=10,
                codigo_barras="7891234500011",
                ncm="85177000",
                unidade="UN",
                origem="0",
                cfop="5102",
                csosn="102",
                cst_pis="49",
                cst_cofins="49",
                aliquota_icms=18.0,
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()

    def venda_pronta(self):
        venda_id = self.repo.abrir_venda(vendedor="Bia", cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda_id, produto_id=self.produto, quantidade=2)
        )
        self.repo.concluir_venda(venda_id)
        return self.repo.obter_venda(venda_id)

    def ordem_entregue(self):
        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, tipo="Celular", marca="Samsung", modelo="A54")
        )
        ordem_id = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=aparelho,
                defeito="Tela trincada",
                solucao="Tela substituída",
                valor_servico=15000,
                status=Status.PRONTO,
            )
        )
        self.repo.mudar_status(ordem_id, Status.ENTREGUE, "Rafael")
        return self.repo.obter_ordem(ordem_id)


class TestJsonDaNota(BaseFiscal):
    def test_a_venda_vira_nfe_com_o_que_a_sefaz_pede(self) -> None:
        documento = nota.json_da_venda(self.repo, self.venda_pronta(), self.loja)

        self.assertEqual(documento["tipo_documento"], 1)
        self.assertEqual(documento["cnpj_emitente"], "12345678000199")
        self.assertEqual(documento["cpf_destinatario"], "12345678901")
        self.assertEqual(documento["uf_destinatario"], "SP")

        item = documento["items"][0]
        self.assertEqual(item["numero_item"], 1)
        self.assertEqual(item["codigo_ncm"], "85177000")
        self.assertEqual(item["cfop"], "5102")
        self.assertEqual(item["unidade_comercial"], "UN")
        self.assertEqual(item["quantidade_comercial"], 2)
        self.assertEqual(item["valor_unitario_comercial"], 450.0)
        self.assertEqual(item["valor_bruto"], 900.0)
        self.assertEqual(item["icms_situacao_tributaria"], "102")
        self.assertEqual(item["icms_origem"], "0")
        self.assertEqual(item["codigo_barras_comercial"], "7891234500011")
        # Sem isto a nota fecharia com total zerado.
        self.assertEqual(item["inclui_no_total"], 1)

    def test_os_valores_vao_em_reais_e_o_sistema_guarda_centavos(self) -> None:
        venda = self.venda_pronta()
        documento = nota.json_da_venda(self.repo, venda, self.loja)

        self.assertEqual(venda.total, 90000)
        self.assertEqual(documento["items"][0]["valor_bruto"], 900.0)

    def test_a_ordem_vira_nfse_so_com_a_mao_de_obra(self) -> None:
        """Peça é mercadoria e vai em NF-e; misturar as duas a prefeitura devolve."""
        documento = nota.json_da_ordem(self.repo, self.ordem_entregue(), self.loja)

        self.assertEqual(documento["prestador"]["cnpj"], "12345678000199")
        self.assertEqual(documento["prestador"]["inscricao_municipal"], "98765")
        self.assertEqual(documento["tomador"]["cpf"], "12345678901")
        self.assertEqual(documento["servico"]["valor_servicos"], 150.0)
        self.assertEqual(documento["servico"]["codigo_municipio"], "3550308")
        self.assertEqual(documento["servico"]["item_lista_servico"], fiscal.SERVICO_PADRAO)
        self.assertTrue(documento["optante_simples_nacional"])
        self.assertIn("Tela substituída", documento["servico"]["discriminacao"])

    def test_o_codigo_do_servico_cadastrado_manda_no_da_nota(self) -> None:
        self.repo.salvar_produto(
            Produto(
                codigo="MAO",
                nome="Mão de obra",
                tipo=TipoProduto.SERVICO,
                codigo_servico="14.02",
                aliquota_iss=3.0,
            )
        )
        documento = nota.json_da_ordem(self.repo, self.ordem_entregue(), self.loja)

        self.assertEqual(documento["servico"]["item_lista_servico"], "14.02")
        self.assertEqual(documento["servico"]["aliquota"], 3.0)

    def test_a_referencia_e_estavel(self) -> None:
        """É ela que impede a nota duplicada depois de uma queda de internet."""
        venda = self.venda_pronta()
        self.assertEqual(nota.referencia_da_venda(venda), f"venda-{venda.id}")
        self.assertEqual(nota.referencia_da_venda(venda), nota.referencia_da_venda(venda))

    def test_a_conferencia_aponta_o_produto_incompleto(self) -> None:
        incompleto = self.repo.obter_produto(self.produto)
        incompleto.ncm = ""
        self.repo.salvar_produto(incompleto)

        faltas = nota.pendencias_da_venda(self.repo, self.venda_pronta(), self.loja)
        self.assertTrue(any("Tela A54" in f and "NCM" in f for f in faltas))


# --------------------------------------------------------------- a conversa


class TestConversaComAFocus(unittest.TestCase):
    def test_o_token_vai_como_usuario_e_a_senha_fica_vazia(self) -> None:
        cliente = focusnfe.Cliente(focusnfe.Credenciais("abc123"))
        # "abc123:" em base64 — os dois pontos ficam, com nada depois.
        self.assertEqual(cliente._autorizacao(), "Basic YWJjMTIzOg==")

    def test_homologacao_e_producao_sao_endereços_diferentes(self) -> None:
        self.assertIn("homologacao", focusnfe.Credenciais("x").base)
        self.assertNotIn("homologacao", focusnfe.Credenciais("x", producao=True).base)

    def test_sem_token_nem_tenta_sair_da_maquina(self) -> None:
        transporte = FocusDeMentira()
        cliente = focusnfe.Cliente(focusnfe.Credenciais(""), abrir=transporte)

        with self.assertRaises(focusnfe.ErroDaFocus):
            cliente.consultar_nfe("venda-1")
        self.assertEqual(transporte.chamadas, [])

    def test_a_recusa_da_sefaz_chega_com_o_motivo(self) -> None:
        """ "Erro 422" não ajuda ninguém; o texto da SEFAZ diz o que consertar."""
        transporte = FocusDeMentira(
            [erro_http(422, {"codigo": "nfe_nao_autorizada", "mensagem": "NCM inválido"})]
        )
        cliente = focusnfe.Cliente(focusnfe.Credenciais(TOKEN_DE_MENTIRA), abrir=transporte)

        with self.assertRaises(focusnfe.ErroDaFocus) as capturado:
            cliente.emitir_nfe("venda-1", {})

        self.assertIn("NCM inválido", str(capturado.exception))
        self.assertEqual(capturado.exception.codigo, "nfe_nao_autorizada")

    def test_internet_fora_diz_que_a_nota_nao_saiu(self) -> None:
        transporte = FocusDeMentira([urllib.error.URLError("sem rede")])
        cliente = focusnfe.Cliente(focusnfe.Credenciais(TOKEN_DE_MENTIRA), abrir=transporte)

        with self.assertRaises(focusnfe.ErroDaFocus) as capturado:
            cliente.emitir_nfe("venda-1", {})
        self.assertIn("não foi emitida", str(capturado.exception))

    def test_justificativa_curta_e_recusada_antes_de_sair(self) -> None:
        transporte = FocusDeMentira()
        cliente = focusnfe.Cliente(focusnfe.Credenciais(TOKEN_DE_MENTIRA), abrir=transporte)

        with self.assertRaises(focusnfe.ErroDaFocus):
            cliente.cancelar_nfe("venda-1", "errei")
        self.assertEqual(transporte.chamadas, [])


# ---------------------------------------------------------------- o ciclo


class TestCicloDaEmissao(BaseFiscal):
    def emissor(self, respostas=None, producao=False):
        self.transporte = FocusDeMentira(respostas)
        credenciais = ConfigFocus(token=TOKEN_DE_MENTIRA, producao=producao)
        cliente = focusnfe.Cliente(
            focusnfe.Credenciais(credenciais.token, producao), abrir=self.transporte
        )
        return Emissor(self.repo, self.loja, credenciais, cliente)

    def test_emitir_grava_a_nota_como_processando(self) -> None:
        venda = self.venda_pronta()
        registro = self.emissor().emitir_venda(venda)

        self.assertTrue(registro.processando)
        self.assertEqual(registro.referencia, f"venda-{venda.id}")
        self.assertEqual(self.repo.nota_da_venda(venda.id).status, focusnfe.PROCESSANDO)

    def test_consultar_traz_numero_chave_e_arquivos(self) -> None:
        venda = self.venda_pronta()
        emissor = self.emissor(
            [
                {"status": focusnfe.PROCESSANDO},
                {
                    "status": focusnfe.AUTORIZADO,
                    "numero": "42",
                    "serie": "1",
                    "chave_nfe": "3" * 44,
                    "caminho_xml_nota_fiscal": "/arquivos/nota.xml",
                    "caminho_danfe": "/arquivos/danfe.pdf",
                    "mensagem_sefaz": "Autorizado o uso da NF-e",
                },
            ]
        )

        registro = emissor.emitir_venda(venda)
        registro = emissor.atualizar(registro)

        self.assertTrue(registro.autorizada)
        self.assertEqual(registro.numero, "42")
        self.assertEqual(registro.chave, "3" * 44)
        self.assertEqual(registro.identificacao, "NF-e 42")
        self.assertIn("Autorizado", registro.mensagem)

    def test_a_consulta_nao_apaga_o_que_ja_se_sabia(self) -> None:
        """A consulta simples devolve menos campos que a emissão."""
        venda = self.venda_pronta()
        emissor = self.emissor(
            [
                {"status": focusnfe.AUTORIZADO, "numero": "42", "chave_nfe": "3" * 44},
                {"status": focusnfe.AUTORIZADO},
            ]
        )

        registro = emissor.emitir_venda(venda)
        registro = emissor.atualizar(registro)

        self.assertEqual(registro.numero, "42")
        self.assertEqual(registro.chave, "3" * 44)

    def test_reenviar_a_mesma_venda_nao_duplica_o_registro(self) -> None:
        venda = self.venda_pronta()
        emissor = self.emissor([{"status": focusnfe.ERRO}, {"status": focusnfe.AUTORIZADO}])

        emissor.emitir_venda(venda)
        emissor.emitir_venda(venda)

        self.assertEqual(len(self.repo.listar_notas()), 1)
        self.assertTrue(self.repo.nota_da_venda(venda.id).autorizada)

    def test_a_recusa_fica_gravada_com_o_motivo(self) -> None:
        venda = self.venda_pronta()
        emissor = self.emissor(
            [{"status": focusnfe.ERRO, "mensagem": "Rejeicao: NCM nao informado"}]
        )

        registro = emissor.emitir_venda(venda)
        self.assertTrue(registro.recusada)
        self.assertIn("NCM", registro.mensagem)

    def test_cancelar_marca_a_data(self) -> None:
        venda = self.venda_pronta()
        emissor = self.emissor(
            [
                {"status": focusnfe.AUTORIZADO, "numero": "42"},
                {"status": focusnfe.CANCELADO, "mensagem": "Cancelamento homologado"},
            ]
        )

        registro = emissor.emitir_venda(venda)
        registro = emissor.cancelar(registro, "Cliente desistiu da compra hoje")

        self.assertTrue(registro.cancelada)
        self.assertEqual(registro.cancelada_em, date.today())
        self.assertEqual(self.transporte.chamadas[-1][0], "DELETE")

    def test_atualizar_pendentes_nao_derruba_a_tela_sem_internet(self) -> None:
        venda = self.venda_pronta()
        emissor = self.emissor([{"status": focusnfe.PROCESSANDO}])
        emissor.emitir_venda(venda)

        emissor.cliente._abrir = FocusDeMentira([urllib.error.URLError("sem rede")])
        self.assertEqual(emissor.atualizar_pendentes(), [])
        self.assertTrue(self.repo.nota_da_venda(venda.id).processando)

    def test_a_nota_de_homologacao_nao_se_passa_por_verdadeira(self) -> None:
        venda = self.venda_pronta()
        registro = self.emissor().emitir_venda(venda)
        self.assertFalse(registro.de_verdade)

        outra = self.emissor(producao=True).emitir_ordem(self.ordem_entregue())
        self.assertTrue(outra.de_verdade)

    def test_o_arquivo_vem_do_mesmo_servidor_da_emissao(self) -> None:
        """DANFE de produção baixado pelo endereço de homologação dá em branco."""
        self.assertIn(
            "homologacao",
            endereco_do_arquivo("/arquivos/danfe.pdf", ConfigFocus(token="x")),
        )
        self.assertNotIn(
            "homologacao",
            endereco_do_arquivo("/arquivos/danfe.pdf", ConfigFocus(token="x", producao=True)),
        )
        # Endereço completo passa direto.
        self.assertEqual(
            endereco_do_arquivo("https://x/y.pdf", ConfigFocus(token="x")), "https://x/y.pdf"
        )


# ----------------------------------------------------------------- na tela


class TestNotasNaTela(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("notas")
        self.processar()
        self.tela = self.janela.notas

    def _nota(self, **campos) -> NotaFiscal:
        registro = NotaFiscal(
            referencia=campos.pop("referencia", "venda-1"),
            tipo=campos.pop("tipo", TipoNota.NFE),
            status=campos.pop("status", focusnfe.AUTORIZADO),
            valor=campos.pop("valor", 15000),
            **campos,
        )
        self.repo.salvar_nota(registro)
        return self.repo.nota_por_referencia(registro.referencia)

    def test_sem_token_a_tela_avisa_em_vez_de_falhar(self) -> None:
        self.tela.atualizar()
        self.processar()
        self.assertIn("token", self.tela.aviso.text())

    def test_a_lista_mostra_as_notas(self) -> None:
        self._nota(numero="10")
        self._nota(referencia="ordem-1", tipo=TipoNota.NFSE, numero="11")

        self.tela._periodo_tudo()
        self.processar()
        self.assertEqual(self.tela.grade.rowCount(), 2)

    def test_o_filtro_separa_as_recusadas(self) -> None:
        self._nota(numero="10")
        self._nota(referencia="venda-2", status=focusnfe.ERRO, numero="")

        self.tela._periodo_tudo()
        self.tela.filtro.setCurrentIndex(self.tela.filtro.findData(focusnfe.ERRO))
        self.processar()

        self.assertEqual(self.tela.grade.rowCount(), 1)

    def test_os_botoes_seguem_o_estado_da_nota(self) -> None:
        self._nota(numero="10", caminho_pdf="/danfe.pdf")
        self.tela._periodo_tudo()
        self.processar()

        # Autorizada: dá para cancelar, não faz sentido reenviar.
        self.assertTrue(self.tela.cancelar.isEnabled())
        self.assertFalse(self.tela.reenviar.isEnabled())
        self.assertTrue(self.tela.abrir_pdf.isEnabled())
        self.assertFalse(self.tela.abrir_xml.isEnabled())

    def test_cancelar_o_que_nao_esta_autorizado_apenas_avisa(self) -> None:
        self._nota(status=focusnfe.PROCESSANDO)
        self.tela._periodo_tudo()
        self.processar()

        with silenciar_avisos():
            self.tela._cancelar()

        self.assertTrue(self.repo.nota_por_referencia("venda-1").processando)

    def test_emitir_sem_token_manda_para_configuracoes(self) -> None:
        destinos: list[str] = []
        self.tela.ir_para.connect(destinos.append)

        with silenciar_avisos():
            self.tela._emitir()

        self.assertEqual(destinos, ["config"])

    def test_nenhum_controle_da_tela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.tela), [])

    def test_a_tela_de_notas_esta_no_menu(self) -> None:
        from assistec.ui.janela import MENU

        grupo = next(telas for titulo, telas in MENU if titulo == "Dinheiro")
        self.assertIn("notas", [chave for chave, _ in grupo])


class TestCadastroFiscalNaTela(BaseInterface):
    def test_o_cadastro_do_produto_diz_o_que_falta(self) -> None:
        from assistec.ui.dialogos import DialogoProduto

        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        self.assertIn("Falta para emitir nota", dialogo.aviso_fiscal.text())

        dialogo.ncm.setText("85177000")
        dialogo.unidade.setCurrentIndex(dialogo.unidade.findData("UN"))
        dialogo.origem.setCurrentIndex(dialogo.origem.findData("0"))
        dialogo.cfop.setCurrentIndex(dialogo.cfop.findData("5102"))
        dialogo.csosn.setCurrentIndex(dialogo.csosn.findData("102"))
        dialogo.cst_pis.setCurrentIndex(dialogo.cst_pis.findData("49"))
        dialogo.cst_cofins.setCurrentIndex(dialogo.cst_cofins.findData("49"))
        self.processar()

        self.assertIn("Pronto para entrar numa nota", dialogo.aviso_fiscal.text())

    def test_os_campos_fiscais_sao_gravados(self) -> None:
        from assistec.ui.dialogos import DialogoProduto

        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.codigo.setText("PECA-NOVA")
        dialogo.nome.setText("Peça nova")
        dialogo.preco.setValue(100.0)
        dialogo.ncm.setText("85177000")
        dialogo.unidade.setCurrentIndex(dialogo.unidade.findData("PC"))
        dialogo.origem.setCurrentIndex(dialogo.origem.findData("1"))
        dialogo._ao_confirmar()

        salvo = self.repo.produto_por_codigo("PECA-NOVA")
        self.assertEqual(salvo.ncm, "85177000")
        self.assertEqual(salvo.unidade, "PC")
        self.assertEqual(salvo.origem, "1")

    def test_o_servico_nao_pede_ncm(self) -> None:
        from assistec.ui.dialogos import DialogoProduto

        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.tipo.setCurrentIndex(list(TipoProduto).index(TipoProduto.SERVICO))
        self.processar()

        self.assertFalse(dialogo.campos_de_mercadoria.isVisible())
        self.assertTrue(dialogo.campos_de_servico.isVisible())
        self.assertIn("Código do serviço", dialogo.aviso_fiscal.text())

    def test_a_lista_de_produtos_separa_quem_ja_pode_faturar(self) -> None:
        self.janela.ir_para("estoque")
        self.processar()
        tela = self.janela.estoque

        total = tela.grade.rowCount()
        tela.so_sem_fiscal.setChecked(True)
        self.processar()

        # Na demonstração ninguém tem dados fiscais ainda.
        self.assertEqual(tela.grade.rowCount(), total)

    def test_o_token_nao_aparece_na_tela(self) -> None:
        """Credencial não fica exposta a quem passa atrás do balcão."""
        from PySide6.QtWidgets import QLineEdit

        self.janela.ir_para("config")
        self.processar()

        self.assertEqual(self.janela.config.token_focus.echoMode(), QLineEdit.EchoMode.Password)
        self.janela.config.mostrar_token.setChecked(True)
        self.processar()
        self.assertEqual(self.janela.config.token_focus.echoMode(), QLineEdit.EchoMode.Normal)

    def test_salvar_guarda_o_ambiente_e_o_token(self) -> None:
        self.janela.ir_para("config")
        self.processar()
        tela = self.janela.config

        tela.token_focus.setText(TOKEN_DE_MENTIRA)
        tela.producao.setChecked(True)
        tela.inscricao_estadual.setText("ISENTO")
        tela.municipio.setText("São Paulo")
        tela.codigo_municipio.setText("3550308")
        tela.uf.setCurrentIndex(tela.uf.findData("SP"))

        with silenciar_avisos():
            tela._salvar_fiscal()

        guardado = configuracao.carregar_focus(self.repo)
        self.assertEqual(guardado.token, TOKEN_DE_MENTIRA)
        self.assertTrue(guardado.producao)
        self.assertEqual(configuracao.carregar(self.repo).codigo_municipio, "3550308")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
