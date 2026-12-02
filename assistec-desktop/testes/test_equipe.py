"""Cadastro da equipe, comissão por aparelho, extrato e saldo."""

from __future__ import annotations

import sqlite3
import unittest
from datetime import date, timedelta

from PySide6.QtCore import Qt

from assistec import banco
from assistec.dominio import (
    Aparelho,
    Cliente,
    ItemVenda,
    OrdemServico,
    PagamentoComissao,
    Papel,
    Pessoa,
    Produto,
    Status,
    TipoProduto,
)
from assistec.repositorio import Repositorio
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface


def escolher_funcao(dialogo, *, tecnico: bool, vendedor: bool) -> None:
    """Escolhe a função como o operador escolhe: pela lista, não por dentro."""
    chave = "AMBOS" if tecnico and vendedor else ("TECNICO" if tecnico else "VENDEDOR")
    indice = dialogo.funcao.findData(chave)
    assert indice >= 0, chave
    dialogo.funcao.setCurrentIndex(indice)


class BaseEquipe(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.cliente = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
        self.celular = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, tipo="Celular", marca="Samsung", modelo="A54")
        )
        self.notebook = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, tipo="Notebook", marca="Dell", modelo="I15")
        )
        self.produto = self.repo.salvar_produto(
            Produto(
                codigo="CAP",
                nome="Capa",
                tipo=TipoProduto.ACESSORIO,
                quantidade=20,
                custo=1000,
                preco=10000,
            )
        )

        self.rafael = self.repo.salvar_pessoa(
            Pessoa(
                nome="Rafael",
                tecnico=True,
                vendedor=True,
                comissao_servico=10.0,
                comissao_venda=2.0,
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()

    def _entregar(self, aparelho: int, mao_de_obra: int, tecnico: str = "Rafael") -> int:
        ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=aparelho,
                defeito="x",
                tecnico=tecnico,
                valor_servico=mao_de_obra,
            )
        )
        self.repo.mudar_status(ordem, Status.ENTREGUE, tecnico)
        return ordem

    def _vender(self, total_unidades: int, vendedor: str = "Rafael") -> int:
        venda = self.repo.abrir_venda(vendedor=vendedor, cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.produto, quantidade=total_unidades)
        )
        self.repo.concluir_venda(venda)
        return venda


class TestCadastroDaEquipe(BaseEquipe):
    def test_uma_pessoa_pode_ser_as_duas_coisas(self) -> None:
        pessoa = self.repo.obter_pessoa(self.rafael)

        self.assertTrue(pessoa.tecnico)
        self.assertTrue(pessoa.vendedor)
        self.assertEqual(pessoa.descricao_dos_papeis, "Técnico e Vendedor")

    def test_o_nome_e_unico(self) -> None:
        """Duas pessoas com o mesmo nome tornariam o histórico ambíguo."""
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.salvar_pessoa(Pessoa(nome="Rafael", tecnico=True))

    def test_pessoa_sem_nome_e_recusada(self) -> None:
        with self.assertRaises(ValueError):
            self.repo.salvar_pessoa(Pessoa(nome="   ", tecnico=True))

    def test_o_apelido_e_o_nome_curto_das_listas(self) -> None:
        pessoa = self.repo.obter_pessoa(self.rafael)
        self.assertEqual(pessoa.tratamento, "Rafael")

        pessoa.apelido = "Rafa"
        self.repo.salvar_pessoa(pessoa)
        self.assertEqual(self.repo.obter_pessoa(self.rafael).tratamento, "Rafa")

    def test_renomear_arrasta_o_historico(self) -> None:
        """Sem isso, a ordem apontaria para alguém que não existe mais."""
        self._entregar(self.celular, 20000)
        self._vender(1)

        pessoa = self.repo.obter_pessoa(self.rafael)
        pessoa.nome = "Rafael Souza"
        self.repo.salvar_pessoa(pessoa)

        self.assertEqual([o.tecnico for o in self.repo.listar_ordens()], ["Rafael Souza"])
        self.assertEqual([v.vendedor for v in self.repo.listar_vendas()], ["Rafael Souza"])
        self.assertEqual(self.repo.historico_de_bancada(self.rafael)["entregues"], 1)

    def test_desligar_tira_das_listas_e_mantem_o_cadastro(self) -> None:
        pessoa = self.repo.obter_pessoa(self.rafael)
        pessoa.desligado_em = date.today()
        self.repo.salvar_pessoa(pessoa)

        self.assertFalse(self.repo.obter_pessoa(self.rafael).ativo)
        self.assertEqual(self.repo.nomes_por_papel(Papel.TECNICO), [])
        self.assertEqual(len(self.repo.listar_pessoas()), 1)

    def test_o_filtro_separa_tecnico_de_vendedor(self) -> None:
        self.repo.salvar_pessoa(Pessoa(nome="Bia", vendedor=True))
        self.repo.salvar_pessoa(Pessoa(nome="Marina", tecnico=True))

        tecnicos = {p.nome for p in self.repo.listar_pessoas(papel=Papel.TECNICO)}
        vendedores = {p.nome for p in self.repo.listar_pessoas(papel=Papel.VENDEDOR)}

        self.assertEqual(tecnicos, {"Rafael", "Marina"})
        self.assertEqual(vendedores, {"Rafael", "Bia"})

    def test_a_busca_alcanca_apelido_e_telefone(self) -> None:
        self.repo.salvar_pessoa(
            Pessoa(nome="Beatriz", apelido="Bia", vendedor=True, telefone="11966003344")
        )

        self.assertEqual(len(self.repo.listar_pessoas("Bia")), 1)
        self.assertEqual(len(self.repo.listar_pessoas("11966003344")), 1)

    def test_o_tempo_de_casa_conta_da_admissao(self) -> None:
        pessoa = self.repo.obter_pessoa(self.rafael)
        pessoa.admitido_em = date.today() - timedelta(days=365)
        self.repo.salvar_pessoa(pessoa)

        self.assertEqual(self.repo.obter_pessoa(self.rafael).tempo_de_casa, 365)

    def test_pessoa_com_movimento_e_detectada(self) -> None:
        self._entregar(self.celular, 10000)
        self._vender(1)

        self.assertEqual(self.repo.pessoa_tem_movimento(self.rafael), 2)


class TestComissaoPorAparelho(BaseEquipe):
    def test_sem_regra_vale_o_percentual_padrao(self) -> None:
        pessoa = self.repo.obter_pessoa(self.rafael)
        self.assertEqual(self.repo.percentual_do_servico(pessoa, "Celular"), 10.0)

    def test_a_regra_do_tipo_manda_sobre_o_padrao(self) -> None:
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 15.0)
        pessoa = self.repo.obter_pessoa(self.rafael)

        self.assertEqual(self.repo.percentual_do_servico(pessoa, "Notebook"), 15.0)
        self.assertEqual(self.repo.percentual_do_servico(pessoa, "Celular"), 10.0)

    def test_percentual_zero_apaga_a_regra(self) -> None:
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 15.0)
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 0)

        self.assertEqual(self.repo.listar_comissoes_por_tipo(self.rafael), [])

    def test_definir_de_novo_atualiza_em_vez_de_duplicar(self) -> None:
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 15.0)
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 18.0)

        regras = self.repo.listar_comissoes_por_tipo(self.rafael)
        self.assertEqual(len(regras), 1)
        self.assertEqual(regras[0].percentual, 18.0)

    def test_o_extrato_usa_a_regra_do_aparelho(self) -> None:
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 20.0)
        self._entregar(self.celular, 10000)  # 10% = 1000
        self._entregar(self.notebook, 10000)  # 20% = 2000

        hoje = date.today()
        extrato = self.repo.extrato_de_comissao(self.rafael, hoje, hoje)
        valores = {linha["detalhe"]: linha["valor"] for linha in extrato}

        self.assertEqual(valores["Celular"], 1000)
        self.assertEqual(valores["Notebook"], 2000)

    def test_a_regra_some_junto_com_a_pessoa(self) -> None:
        self.repo.definir_comissao_por_tipo(self.rafael, "Notebook", 15.0)
        self.repo.remover_pessoa(self.rafael)

        self.assertEqual(self.repo.listar_comissoes_por_tipo(self.rafael), [])


class TestExtratoDeComissao(BaseEquipe):
    def test_a_comissao_do_tecnico_e_sobre_a_mao_de_obra(self) -> None:
        """A peça é custo da loja, não trabalho dele."""
        from assistec.dominio import ItemOS

        ordem = self._entregar(self.celular, 20000)
        self.repo.adicionar_item(
            ItemOS(ordem_id=ordem, descricao="Tela", quantidade=1, valor_unitario=80000)
        )

        hoje = date.today()
        linha = self.repo.extrato_de_comissao(self.rafael, hoje, hoje)[0]

        self.assertEqual(linha["base"], 20000)
        self.assertEqual(linha["valor"], 2000)

    def test_a_comissao_do_vendedor_e_sobre_o_total_da_venda(self) -> None:
        self._vender(3)  # 3 x R$ 100 = R$ 300

        hoje = date.today()
        linha = self.repo.extrato_de_comissao(self.rafael, hoje, hoje)[0]

        self.assertEqual(linha["base"], 30000)
        self.assertEqual(linha["valor"], 600)

    def test_ordem_nao_entregue_nao_gera_comissao(self) -> None:
        self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.celular,
                defeito="x",
                tecnico="Rafael",
                valor_servico=50000,
            )
        )

        hoje = date.today()
        self.assertEqual(self.repo.extrato_de_comissao(self.rafael, hoje, hoje), [])

    def test_venda_de_outro_vendedor_nao_entra(self) -> None:
        self.repo.salvar_pessoa(Pessoa(nome="Bia", vendedor=True, comissao_venda=3.0))
        self._vender(1, vendedor="Bia")

        hoje = date.today()
        self.assertEqual(self.repo.extrato_de_comissao(self.rafael, hoje, hoje), [])

    def test_sem_percentual_nao_ha_linha(self) -> None:
        sem = self.repo.salvar_pessoa(Pessoa(nome="Zé", tecnico=True, vendedor=True))
        self._entregar(self.celular, 20000, tecnico="Zé")

        hoje = date.today()
        self.assertEqual(self.repo.extrato_de_comissao(sem, hoje, hoje), [])

    def test_o_periodo_limita_o_extrato(self) -> None:
        ordem = self._entregar(self.celular, 20000)
        antigo = (date.today() - timedelta(days=60)).isoformat()
        with self.repo.conexao:
            self.repo.conexao.execute("UPDATE ordens SET entregue_em=? WHERE id=?", (antigo, ordem))

        hoje = date.today()
        self.assertEqual(self.repo.extrato_de_comissao(self.rafael, hoje, hoje), [])
        self.assertEqual(len(self.repo.extrato_de_comissao(self.rafael, date(2000, 1, 1), hoje)), 1)

    def test_o_extrato_junta_servico_e_venda(self) -> None:
        self._entregar(self.celular, 20000)
        self._vender(2)

        hoje = date.today()
        tipos = {linha["tipo"] for linha in self.repo.extrato_de_comissao(self.rafael, hoje, hoje)}
        self.assertEqual(tipos, {"servico", "venda"})

    def test_o_extrato_vem_do_mais_recente(self) -> None:
        self._entregar(self.celular, 10000)
        self._vender(1)

        hoje = date.today()
        datas = [linha["em"] for linha in self.repo.extrato_de_comissao(self.rafael, hoje, hoje)]
        self.assertEqual(datas, sorted(datas, reverse=True))


class TestSaldoDeComissao(BaseEquipe):
    def test_o_saldo_e_o_acumulado_menos_o_pago(self) -> None:
        self._entregar(self.celular, 100000)  # 10% = 10000

        saldo = self.repo.saldo_de_comissao(self.rafael)
        self.assertEqual(saldo, {"acumulado": 10000, "pago": 0, "saldo": 10000})

        self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(pessoa_id=self.rafael, valor=4000, forma="PIX")
        )
        self.assertEqual(self.repo.saldo_de_comissao(self.rafael)["saldo"], 6000)

    def test_pagar_a_mais_vira_adiantamento(self) -> None:
        self._entregar(self.celular, 100000)
        self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(pessoa_id=self.rafael, valor=15000, forma="PIX")
        )

        self.assertEqual(self.repo.saldo_de_comissao(self.rafael)["saldo"], -5000)

    def test_estornar_devolve_ao_saldo(self) -> None:
        self._entregar(self.celular, 100000)
        pagamento = self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(pessoa_id=self.rafael, valor=4000, forma="PIX")
        )

        self.repo.remover_pagamento_de_comissao(pagamento)
        self.assertEqual(self.repo.saldo_de_comissao(self.rafael)["saldo"], 10000)

    def test_pagamento_sem_valor_e_recusado(self) -> None:
        with self.assertRaises(ValueError):
            self.repo.registrar_pagamento_de_comissao(
                PagamentoComissao(pessoa_id=self.rafael, valor=0)
            )

    def test_os_pagamentos_saem_junto_com_a_pessoa(self) -> None:
        self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(pessoa_id=self.rafael, valor=1000)
        )
        self.repo.remover_pessoa(self.rafael)

        self.assertEqual(self.repo.listar_pagamentos_de_comissao(self.rafael), [])

    def test_o_pagamento_guarda_de_quem_e(self) -> None:
        self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(pessoa_id=self.rafael, valor=1000, observacao="agosto")
        )
        pagamento = self.repo.listar_pagamentos_de_comissao(self.rafael)[0]

        self.assertEqual(pagamento.pessoa_nome, "Rafael")
        self.assertEqual(pagamento.observacao, "agosto")


class TestHistoricoDaPessoa(BaseEquipe):
    def test_a_bancada_conta_entregues_abertas_e_prazo(self) -> None:
        entregue = self._entregar(self.celular, 20000)
        with self.repo.conexao:
            self.repo.conexao.execute(
                "UPDATE ordens SET entrada_em=? WHERE id=?",
                ((date.today() - timedelta(days=4)).isoformat(), entregue),
            )
        self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.notebook,
                defeito="x",
                tecnico="Rafael",
            )
        )

        historico = self.repo.historico_de_bancada(self.rafael)
        self.assertEqual(historico["entregues"], 1)
        self.assertEqual(historico["abertas"], 1)
        self.assertEqual(historico["dias_medios"], 4.0)
        self.assertEqual(historico["mao_de_obra"], 20000)

    def test_a_bancada_separa_por_tipo_de_aparelho(self) -> None:
        self._entregar(self.celular, 10000)
        self._entregar(self.celular, 10000)
        self._entregar(self.notebook, 10000)

        por_tipo = self.repo.historico_de_bancada(self.rafael)["por_tipo"]
        self.assertEqual(por_tipo, {"Celular": 2, "Notebook": 1})

    def test_a_ordem_de_outro_tecnico_nao_entra(self) -> None:
        self.repo.salvar_pessoa(Pessoa(nome="Marina", tecnico=True))
        self._entregar(self.celular, 10000, tecnico="Marina")

        self.assertEqual(self.repo.historico_de_bancada(self.rafael)["entregues"], 0)

    def test_o_historico_de_vendas_traz_ticket_e_lucro(self) -> None:
        self._vender(2)  # 2 x R$ 100, custo R$ 10 cada
        self._vender(1)

        historico = self.repo.historico_de_vendas(self.rafael)
        self.assertEqual(historico["quantidade"], 2)
        self.assertEqual(historico["faturado"], 30000)
        self.assertEqual(historico["lucro"], 27000)
        self.assertEqual(historico["ticket_medio"], 15000)


class TestMigracaoDaEquipe(unittest.TestCase):
    def test_a_equipe_nasce_dos_nomes_que_ja_existiam(self) -> None:
        """Quem já atendia não pode sumir na virada de versão."""
        import json
        import tempfile
        from pathlib import Path

        caminho = Path(tempfile.mkdtemp()) / "antigo.db"

        # Um banco na versão anterior, com as listas nas preferências.
        antigo = banco.conectar(caminho)
        antigo.execute("DELETE FROM pessoas")
        antigo.execute(
            "INSERT OR REPLACE INTO config (chave, valor) VALUES ('loja', ?)",
            (json.dumps({"tecnicos": ["Rafael", "Marina"], "vendedores": ["Bia"]}),),
        )
        antigo.execute(
            "INSERT OR REPLACE INTO config (chave, valor) VALUES ('comissoes', ?)",
            (json.dumps({"Bia": 3.0}),),
        )
        antigo.execute("PRAGMA user_version = 7")
        antigo.commit()
        antigo.close()

        conexao = banco.conectar(caminho)
        repo = Repositorio(conexao)

        pessoas = {p.nome: p for p in repo.listar_pessoas()}
        self.assertEqual(set(pessoas), {"Rafael", "Marina", "Bia"})
        self.assertTrue(pessoas["Rafael"].tecnico)
        self.assertTrue(pessoas["Bia"].vendedor)
        self.assertEqual(pessoas["Bia"].comissao_venda, 3.0)
        conexao.close()


class TestEquipeNaTela(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("equipe")
        self.processar()
        self.tela = self.janela.equipe

    def test_a_lista_traz_a_equipe_da_demonstracao(self) -> None:
        self.assertEqual(self.tela.grade.rowCount(), len(self.repo.listar_pessoas()))

    def test_escolher_alguem_preenche_a_ficha(self) -> None:
        self.assertIsNotNone(self.tela.pessoa_atual)
        self.assertIn(self.tela.pessoa_atual.nome, self.tela.texto_pessoa.text())

    def test_a_ficha_lista_as_regras_de_comissao(self) -> None:
        rafael = self.repo.pessoa_por_nome("Rafael")
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == rafael.id
        )
        self.tela.grade.selectRow(linha)
        self.processar()

        texto = self.tela.texto_pessoa.text()
        self.assertIn("mão de obra", texto)
        self.assertIn("notebook", texto.lower())

    def test_a_aba_de_bancada_some_para_quem_nao_e_tecnico(self) -> None:
        bia = self.repo.pessoa_por_nome("Bia")
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == bia.id
        )
        self.tela.grade.selectRow(linha)
        self.processar()

        self.assertFalse(self.tela.abas.isTabVisible(1))
        self.assertTrue(self.tela.abas.isTabVisible(2))

    def test_o_filtro_reduz_a_lista(self) -> None:
        self.tela.filtro.setCurrentIndex(self.tela.filtro.findData(Papel.VENDEDOR))
        self.processar()

        self.assertEqual(
            self.tela.grade.rowCount(),
            len(self.repo.listar_pessoas(papel=Papel.VENDEDOR)),
        )

    def test_o_extrato_mostra_de_onde_vem_a_comissao(self) -> None:
        bia = self.repo.pessoa_por_nome("Bia")
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == bia.id
        )
        self.tela.grade.selectRow(linha)
        self.tela._periodo_tudo()
        self.processar()

        self.assertGreater(self.tela.grade_extrato.rowCount(), 0)
        self.assertIn("lançamento", self.tela.total_extrato.text())

    def test_cadastrar_alguem_pela_tela(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        dialogo.nome.setText("Carlos")
        escolher_funcao(dialogo, tecnico=True, vendedor=False)
        dialogo.comissao_servico.setValue(12.0)
        dialogo._ao_confirmar()

        gravado = self.repo.pessoa_por_nome("Carlos")
        self.assertIsNotNone(gravado)
        self.assertEqual(gravado.comissao_servico, 12.0)

    def test_a_funcao_nunca_fica_vazia(self) -> None:
        """Com uma escolha só, "nenhuma função" deixou de ser alcançável."""
        from assistec.ui.dialogos_equipe import FUNCOES, DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        dialogo.nome.setText("Zé")

        self.assertEqual(dialogo.funcao.count(), len(FUNCOES))
        for indice in range(dialogo.funcao.count()):
            with self.subTest(funcao=dialogo.funcao.itemText(indice)):
                dialogo.funcao.setCurrentIndex(indice)
                self.assertTrue(dialogo.e_tecnico or dialogo.e_vendedor)

        dialogo._ao_confirmar()
        gravado = self.repo.pessoa_por_nome("Zé")
        self.assertTrue(gravado.papeis)

    def test_nome_repetido_e_recusado(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        dialogo.nome.setText("Rafael")
        escolher_funcao(dialogo, tecnico=True, vendedor=False)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_a_ficha_nao_tem_mais_desligamento(self) -> None:
        """Sair da loja é acontecimento, não campo de cadastro."""
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        self.assertFalse(hasattr(dialogo, "desligado_em"))

    def test_admissao_no_futuro_e_recusada(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa
        from assistec.ui.widgets import definir_data

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        dialogo.nome.setText("Zé")
        definir_data(dialogo.admitido_em, date.today() + timedelta(days=10))

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_a_funcao_liga_a_comissao_que_faz_sentido(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))

        escolher_funcao(dialogo, tecnico=True, vendedor=False)
        self.assertTrue(dialogo.comissao_servico.isEnabled())
        self.assertFalse(dialogo.comissao_venda.isEnabled())
        self.assertTrue(dialogo.bloco_tipos.isVisible())

        escolher_funcao(dialogo, tecnico=False, vendedor=True)
        self.assertFalse(dialogo.comissao_servico.isEnabled())
        self.assertTrue(dialogo.comissao_venda.isEnabled())
        self.assertFalse(dialogo.bloco_tipos.isVisible())

        escolher_funcao(dialogo, tecnico=True, vendedor=True)
        self.assertTrue(dialogo.comissao_servico.isEnabled())
        self.assertTrue(dialogo.comissao_venda.isEnabled())

    def test_editar_alguem_abre_na_funcao_que_ela_tem(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        bia = self.repo.pessoa_por_nome("Bia")
        dialogo = self.sem_pai(DialogoPessoa(None, self.repo, bia))

        self.assertEqual(dialogo.e_tecnico, bia.tecnico)
        self.assertEqual(dialogo.e_vendedor, bia.vendedor)

    def test_regra_por_tipo_em_pessoa_nova_espera_o_salvar(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        dialogo.nome.setText("Carlos")
        escolher_funcao(dialogo, tecnico=True, vendedor=False)
        dialogo.tipo_aparelho.setCurrentIndex(dialogo.tipo_aparelho.findData("Notebook"))
        dialogo.percentual_do_tipo.setValue(15.0)
        dialogo._definir_tipo()

        self.assertEqual(dialogo.grade_tipos.rowCount(), 1)

        dialogo._ao_confirmar()
        regras = self.repo.listar_comissoes_por_tipo(dialogo.id_salvo)
        self.assertEqual(len(regras), 1)
        self.assertEqual(regras[0].tipo_aparelho, "Notebook")

    def test_pagar_comissao_baixa_o_saldo(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPagamentoDeComissao

        bia = self.repo.pessoa_por_nome("Bia")
        saldo = self.repo.saldo_de_comissao(bia.id)
        self.assertGreater(saldo["saldo"], 0)

        dialogo = self.sem_pai(DialogoPagamentoDeComissao(None, self.repo, bia, saldo))
        dialogo._ao_confirmar()

        self.assertEqual(self.repo.saldo_de_comissao(bia.id)["saldo"], 0)

    def _selecionar(self, pessoa_id: int) -> None:
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == pessoa_id
        )
        self.tela.grade.selectRow(linha)
        self.processar()

    def test_pagar_sem_saldo_apenas_avisa(self) -> None:
        marina = self.repo.pessoa_por_nome("Marina")
        self._selecionar(marina.id)

        antes = len(self.repo.listar_pagamentos_de_comissao(marina.id))
        with silenciar_avisos():
            self.tela._pagar_comissao()

        self.assertEqual(len(self.repo.listar_pagamentos_de_comissao(marina.id)), antes)

    def test_excluir_quem_tem_historico_vira_desligamento(self) -> None:
        rafael = self.repo.pessoa_por_nome("Rafael")
        self._selecionar(rafael.id)

        with silenciar_avisos():
            self.tela._excluir_pessoa()

        # Com o aviso silenciado a resposta é "sim": desliga em vez de apagar.
        self.assertIsNotNone(self.repo.obter_pessoa(rafael.id))
        self.assertFalse(self.repo.obter_pessoa(rafael.id).ativo)

    def test_desligar_e_readmitir_pela_tela(self) -> None:
        rafael = self.repo.pessoa_por_nome("Rafael")
        self._selecionar(rafael.id)

        self.assertTrue(self.tela.desligar.isVisible())
        self.assertFalse(self.tela.readmitir.isVisible())

        with silenciar_avisos():
            self.tela._desligar_pessoa()
        self.assertFalse(self.repo.obter_pessoa(rafael.id).ativo)

        self._selecionar(rafael.id)
        self.assertFalse(self.tela.desligar.isVisible())
        self.assertTrue(self.tela.readmitir.isVisible())

        with silenciar_avisos():
            self.tela._readmitir_pessoa()
        self.assertTrue(self.repo.obter_pessoa(rafael.id).ativo)

    def test_nenhum_controle_da_tela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.tela), [])


class TestEscolhasVemDoCadastro(BaseInterface):
    """As listas da OS e do balcão saem do cadastro, não de um campo de texto."""

    def test_a_os_oferece_os_tecnicos_cadastrados(self) -> None:
        from assistec.ui.nova_os import DialogoNovaOS

        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        oferecidos = {dialogo.tecnico.itemData(i) for i in range(1, dialogo.tecnico.count())}

        self.assertEqual(oferecidos, set(self.repo.nomes_por_papel(Papel.TECNICO)))

    def test_o_balcao_oferece_os_vendedores_cadastrados(self) -> None:
        self.janela.ir_para("pdv")
        self.processar()

        pdv = self.janela.pdv
        oferecidos = {pdv.vendedor.itemData(i) for i in range(1, pdv.vendedor.count())}
        self.assertEqual(oferecidos, set(self.repo.nomes_por_papel(Papel.VENDEDOR)))

    def test_quem_foi_desligado_some_das_listas(self) -> None:
        marina = self.repo.pessoa_por_nome("Marina")
        marina.desligado_em = date.today()
        self.repo.salvar_pessoa(marina)

        from assistec.ui.nova_os import DialogoNovaOS

        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        oferecidos = {dialogo.tecnico.itemData(i) for i in range(1, dialogo.tecnico.count())}
        self.assertNotIn("Marina", oferecidos)

    def test_o_aplicativo_do_tecnico_usa_o_cadastro(self) -> None:
        from assistec.servidor import api

        sessao = api.abrir_sessao(self.repo)
        self.assertEqual(sessao["tecnicos"], self.repo.nomes_por_papel(Papel.TECNICO))

    def test_o_relatorio_de_comissao_usa_o_cadastro(self) -> None:
        percentuais = self.repo.percentuais_de_comissao()

        for nome, valor in percentuais.items():
            with self.subTest(vendedor=nome):
                self.assertEqual(self.repo.pessoa_por_nome(nome).comissao_venda, valor)


if __name__ == "__main__":
    unittest.main()
