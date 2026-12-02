"""Testes dos checklists de entrada e bancada e do perfil do cliente."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from assistec import banco, checklist, demonstracao
from assistec.dominio import (
    Aparelho,
    Cliente,
    EstadoItem,
    OrdemServico,
    Pagamento,
    Status,
    TipoChecklist,
)
from assistec.repositorio import Repositorio


class BaseChecklist(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.cliente = self.repo.salvar_cliente(
            Cliente(nome="Cliente Teste", telefone="11999998888")
        )
        self.aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Samsung", modelo="A54")
        )
        self.ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.aparelho,
                defeito="Não liga",
                valor_servico=10000,
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()


class TestModelos(BaseChecklist):
    def test_modelos_padrao_cobrem_os_dois_momentos(self) -> None:
        padrao = checklist.modelos(self.repo)

        self.assertGreater(len(padrao[TipoChecklist.ENTRADA]), 5)
        self.assertGreater(len(padrao[TipoChecklist.BANCADA]), 5)
        self.assertIn("Aparelho liga", padrao[TipoChecklist.ENTRADA])

    def test_loja_pode_trocar_os_itens(self) -> None:
        checklist.salvar_modelos(
            self.repo,
            {
                TipoChecklist.ENTRADA: ["Só isto"],
                TipoChecklist.BANCADA: ["E isto"],
            },
        )

        salvo = checklist.modelos(self.repo)
        self.assertEqual(salvo[TipoChecklist.ENTRADA], ["Só isto"])
        self.assertEqual(salvo[TipoChecklist.BANCADA], ["E isto"])

    def test_lista_vazia_volta_para_o_padrao(self) -> None:
        # Uma loja que apaga todos os itens ficaria sem conferência nenhuma.
        checklist.salvar_modelos(self.repo, {TipoChecklist.ENTRADA: [], TipoChecklist.BANCADA: []})
        salvo = checklist.modelos(self.repo)

        self.assertEqual(salvo[TipoChecklist.ENTRADA], checklist.PADRAO_ENTRADA)

    def test_configuracao_corrompida_nao_derruba_o_sistema(self) -> None:
        self.repo.gravar_config(checklist.CHAVE, "isto não é json")
        self.assertEqual(
            checklist.modelos(self.repo)[TipoChecklist.ENTRADA], checklist.PADRAO_ENTRADA
        )


class TestCriacao(BaseChecklist):
    def test_ordem_nasce_com_os_dois_checklists(self) -> None:
        checklist.criar_para_ordem(self.repo, self.ordem)

        entrada = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)
        bancada = self.repo.listar_checklist(self.ordem, TipoChecklist.BANCADA)

        self.assertEqual(len(entrada), len(checklist.PADRAO_ENTRADA))
        self.assertEqual(len(bancada), len(checklist.PADRAO_BANCADA))
        self.assertTrue(all(i.estado is EstadoItem.PENDENTE for i in entrada))

    def test_itens_guardam_a_ordem_do_modelo(self) -> None:
        checklist.criar_para_ordem(self.repo, self.ordem)
        entrada = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)

        self.assertEqual([i.descricao for i in entrada], checklist.PADRAO_ENTRADA)

    def test_criar_de_novo_preserva_as_respostas(self) -> None:
        """Mudar o modelo depois não pode apagar o que já foi conferido."""
        checklist.criar_para_ordem(self.repo, self.ordem)
        primeiro = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[0]
        self.repo.responder_item(primeiro.id, EstadoItem.OK, por="Rafael")

        checklist.criar_para_ordem(self.repo, self.ordem)

        entrada = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)
        self.assertEqual(len(entrada), len(checklist.PADRAO_ENTRADA))
        self.assertIs(entrada[0].estado, EstadoItem.OK)


class TestRespostas(BaseChecklist):
    def setUp(self) -> None:
        super().setUp()
        checklist.criar_para_ordem(self.repo, self.ordem)
        self.itens = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)

    def test_resposta_grava_estado_autor_e_horario(self) -> None:
        self.repo.responder_item(self.itens[0].id, EstadoItem.OK, por="Marina")

        item = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[0]
        self.assertIs(item.estado, EstadoItem.OK)
        self.assertEqual(item.por, "Marina")
        self.assertIsNotNone(item.conferido_em)
        self.assertEqual(item.conferido_em.date(), date.today())

    def test_problema_guarda_a_observacao(self) -> None:
        self.repo.responder_item(
            self.itens[1].id, EstadoItem.PROBLEMA, "Trinco no canto inferior", "Rafael"
        )

        item = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[1]
        self.assertIs(item.estado, EstadoItem.PROBLEMA)
        self.assertEqual(item.observacao, "Trinco no canto inferior")

    def test_observacao_e_preservada_quando_nao_vem_junto(self) -> None:
        self.repo.responder_item(self.itens[0].id, EstadoItem.PROBLEMA, "Tela riscada")
        self.repo.responder_item(self.itens[0].id, EstadoItem.OK)  # só troca o estado

        item = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[0]
        self.assertEqual(item.observacao, "Tela riscada")

    def test_voltar_para_pendente_limpa_o_horario(self) -> None:
        self.repo.responder_item(self.itens[0].id, EstadoItem.OK, por="Rafael")
        self.repo.responder_item(self.itens[0].id, EstadoItem.PENDENTE)

        item = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[0]
        self.assertIsNone(item.conferido_em)

    def test_resumo_conta_respondidos_e_problemas(self) -> None:
        self.repo.responder_item(self.itens[0].id, EstadoItem.OK)
        self.repo.responder_item(self.itens[1].id, EstadoItem.PROBLEMA, "avaria")
        self.repo.responder_item(self.itens[2].id, EstadoItem.NAO_SE_APLICA)

        resumo = self.repo.resumo_checklist(self.ordem, TipoChecklist.ENTRADA)
        self.assertEqual(resumo["total"], len(checklist.PADRAO_ENTRADA))
        self.assertEqual(resumo["respondidos"], 3)
        self.assertEqual(resumo["problemas"], 1)

    def test_item_avulso_entra_no_fim_da_lista(self) -> None:
        novo = self.repo.adicionar_item_checklist(
            self.ordem, TipoChecklist.ENTRADA, "Capa de silicone azul"
        )

        entrada = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)
        self.assertEqual(entrada[-1].id, novo)
        self.assertEqual(entrada[-1].descricao, "Capa de silicone azul")

    def test_item_pode_ser_removido(self) -> None:
        antes = len(self.itens)
        self.repo.remover_item_checklist(self.itens[0].id)

        self.assertEqual(
            len(self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)), antes - 1
        )

    def test_checklists_das_duas_etapas_nao_se_misturam(self) -> None:
        entrada = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)
        bancada = self.repo.listar_checklist(self.ordem, TipoChecklist.BANCADA)

        self.assertTrue(all(i.tipo is TipoChecklist.ENTRADA for i in entrada))
        self.assertTrue(all(i.tipo is TipoChecklist.BANCADA for i in bancada))
        self.assertEqual(len(self.repo.listar_checklist(self.ordem)), len(entrada) + len(bancada))

    def test_checklist_some_junto_com_a_ordem(self) -> None:
        self.repo.remover_ordem(self.ordem)
        self.assertEqual(self.repo.listar_checklist(self.ordem), [])


class TestPerfilDoCliente(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        demonstracao.carregar(self.repo)

    def tearDown(self) -> None:
        self.conexao.close()

    def _cliente_com_mais_ordens(self) -> int:
        contagem: dict[int, int] = {}
        for ordem in self.repo.listar_ordens():
            contagem[ordem.cliente_id] = contagem.get(ordem.cliente_id, 0) + 1
        return max(contagem, key=contagem.get)

    def test_perfil_reune_o_historico_do_cliente(self) -> None:
        perfil = self.repo.perfil_do_cliente(self._cliente_com_mais_ordens())

        self.assertIn("cliente", perfil)
        self.assertGreaterEqual(len(perfil["ordens"]), 2)
        self.assertGreater(perfil["total_servicos"], 0)
        self.assertGreater(perfil["total_pago"], 0)
        self.assertIsNotNone(perfil["primeira_visita"])
        self.assertIsNotNone(perfil["ultima_visita"])

    def test_perfil_mostra_como_o_cliente_costuma_pagar(self) -> None:
        perfil = self.repo.perfil_do_cliente(self._cliente_com_mais_ordens())
        self.assertIn("Pix", perfil["formas_de_pagamento"])

    def test_saldo_em_aberto_bate_com_as_ordens(self) -> None:
        cliente_id = self._cliente_com_mais_ordens()
        perfil = self.repo.perfil_do_cliente(cliente_id)

        esperado = sum(
            o.saldo
            for o in self.repo.ordens_do_cliente(cliente_id)
            if o.status not in (Status.CANCELADO, Status.RECUSADO)
        )
        self.assertEqual(perfil["em_aberto"], esperado)

    def test_ordem_cancelada_nao_conta_no_total_de_servicos(self) -> None:
        cliente = self.repo.salvar_cliente(Cliente(nome="Cancelou", telefone="11900000000"))
        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Marca", modelo="Modelo")
        )
        ordem = self.repo.criar_ordem(
            OrdemServico(cliente_id=cliente, aparelho_id=aparelho, defeito="x", valor_servico=50000)
        )
        self.repo.mudar_status(ordem, Status.CANCELADO)

        perfil = self.repo.perfil_do_cliente(cliente)
        self.assertEqual(perfil["total_servicos"], 0)
        self.assertEqual(perfil["em_aberto"], 0)

    def test_cliente_inexistente_devolve_vazio(self) -> None:
        self.assertEqual(self.repo.perfil_do_cliente(99999), {})

    def test_cliente_novo_tem_perfil_zerado_sem_quebrar(self) -> None:
        cliente = self.repo.salvar_cliente(Cliente(nome="Recém-chegado", telefone="11911112222"))
        perfil = self.repo.perfil_do_cliente(cliente)

        self.assertEqual(perfil["ordens"], [])
        self.assertEqual(perfil["total_pago"], 0)
        self.assertEqual(perfil["ticket_medio"], 0)
        self.assertIsNone(perfil["primeira_visita"])


class TestLinhaDoTempo(BaseChecklist):
    def test_reune_etapas_pagamentos_e_conferencias_em_ordem(self) -> None:
        checklist.criar_para_ordem(self.repo, self.ordem)
        item = self.repo.listar_checklist(self.ordem, TipoChecklist.ENTRADA)[0]

        self.repo.mudar_status(self.ordem, Status.APROVADO, "Rafael")
        self.repo.responder_item(item.id, EstadoItem.OK, por="Rafael")
        self.repo.registrar_pagamento(Pagamento(ordem_id=self.ordem, valor=5000, forma="PIX"))

        linha = self.repo.historico_de_uma_ordem(self.ordem)
        tipos = {evento["tipo"] for evento in linha}

        self.assertEqual(tipos, {"etapa", "pagamento", "checklist"})
        # Cronológica, do mais antigo para o mais novo.
        self.assertEqual(linha, sorted(linha, key=lambda e: (e["em"], e.get("sequencia", 0))))

    def test_etapas_do_mesmo_segundo_ficam_na_ordem_em_que_ocorreram(self) -> None:
        self.repo.mudar_status(self.ordem, Status.APROVADO)
        self.repo.mudar_status(self.ordem, Status.EM_REPARO)
        self.repo.mudar_status(self.ordem, Status.PRONTO)

        etapas = [e["titulo"] for e in self.repo.historico_de_uma_ordem(self.ordem)]
        self.assertEqual(
            etapas,
            [
                Status.ORCAMENTO.rotulo,
                Status.APROVADO.rotulo,
                Status.EM_REPARO.rotulo,
                Status.PRONTO.rotulo,
            ],
        )

    def test_item_nao_conferido_fica_fora_da_linha_do_tempo(self) -> None:
        checklist.criar_para_ordem(self.repo, self.ordem)

        linha = self.repo.historico_de_uma_ordem(self.ordem)
        self.assertEqual([e for e in linha if e["tipo"] == "checklist"], [])

    def test_pagamento_aparece_com_o_valor(self) -> None:
        self.repo.registrar_pagamento(
            Pagamento(
                ordem_id=self.ordem,
                valor=7500,
                forma="DINHEIRO",
                pago_em=date.today() - timedelta(days=1),
            )
        )

        pagamento = next(
            e for e in self.repo.historico_de_uma_ordem(self.ordem) if e["tipo"] == "pagamento"
        )
        self.assertEqual(pagamento["valor"], 7500)
        self.assertIn("Dinheiro", pagamento["titulo"])


class TestEtapas(unittest.TestCase):
    def test_rotulos_seguem_o_vocabulario_da_loja(self) -> None:
        self.assertEqual(Status.ORCAMENTO.rotulo, "Em orçamento")
        self.assertEqual(Status.AGUARDANDO_APROVACAO.rotulo, "Aguardando cliente aceitar orçamento")
        self.assertEqual(Status.EM_REPARO.rotulo, "Em bancada")
        self.assertEqual(Status.PRONTO.rotulo, "Pronto para retirada")

    def test_da_bancada_da_para_reenviar_o_orcamento(self) -> None:
        from assistec.dominio import PROXIMOS_PASSOS

        destinos = [destino for destino, _ in PROXIMOS_PASSOS[Status.EM_REPARO]]
        self.assertIn(Status.AGUARDANDO_APROVACAO, destinos)


if __name__ == "__main__":
    unittest.main()
