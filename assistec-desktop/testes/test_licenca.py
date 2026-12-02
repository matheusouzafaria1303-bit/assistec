"""A licença: o que ela libera, o que ela recusa e o que acontece ao vencer."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from assistec import ed25519, licenca


class BaseLicenca(unittest.TestCase):
    def setUp(self) -> None:
        self.semente = ed25519.gerar_semente()
        self.publica = ed25519.chave_publica(self.semente).hex()
        self.hoje = date(2026, 8, 31)

    def emitir(self, **campos) -> str:
        padrao = {
            "loja": "loja-001",
            "nome": "Assistência do Marcos",
            "documento": "12345678000199",
            "plano": licenca.Plano.COMPLETO,
            "emitida_em": self.hoje,
            "vale_ate": self.hoje + timedelta(days=30),
        }
        padrao.update(campos)
        return licenca.emitir(licenca.Licenca(**padrao), self.semente)


class TestFormato(BaseLicenca):
    def test_a_licenca_cabe_numa_linha(self) -> None:
        texto = self.emitir()
        self.assertNotIn("\n", texto)
        self.assertTrue(texto.startswith("AT1."))
        self.assertEqual(len(texto.split(".")), 3)

    def test_le_de_volta_o_que_foi_emitido(self) -> None:
        lida = licenca.ler(self.emitir(observacao="pago até dezembro"), self.publica)
        self.assertEqual(lida.loja, "loja-001")
        self.assertEqual(lida.nome, "Assistência do Marcos")
        self.assertEqual(lida.plano, licenca.Plano.COMPLETO)
        self.assertEqual(lida.vale_ate, self.hoje + timedelta(days=30))
        self.assertEqual(lida.observacao, "pago até dezembro")

    def test_assinar_duas_vezes_da_a_mesma_linha(self) -> None:
        """A serialização é fixa: sem isso, uma licença legítima poderia não
        conferir só porque o JSON saiu em outra ordem."""
        self.assertEqual(self.emitir(), self.emitir())


class TestRecusas(BaseLicenca):
    def test_recusa_conteudo_alterado(self) -> None:
        texto = self.emitir()
        cabeca, corpo, assinatura = texto.split(".")

        # Troca um caractere do corpo: a assinatura deixa de bater.
        alvo = corpo[10]
        trocado = corpo.replace(alvo, "A" if alvo != "A" else "B", 1)
        with self.assertRaises(licenca.ErroDeLicenca):
            licenca.ler(f"{cabeca}.{trocado}.{assinatura}", self.publica)

    def test_recusa_licenca_de_outro_emissor(self) -> None:
        outra = ed25519.gerar_semente()
        texto = licenca.emitir(
            licenca.Licenca("x", "Loja falsa", vale_ate=self.hoje + timedelta(days=999)),
            outra,
        )
        with self.assertRaises(licenca.ErroDeLicenca):
            licenca.ler(texto, self.publica)

    def test_recusa_formato_estranho(self) -> None:
        for texto in ("", "   ", "abc", "AT1.só-uma-parte", "AT2.aaa.bbb", "AT1.@@@.###"):
            with self.subTest(texto=texto), self.assertRaises(licenca.ErroDeLicenca):
                licenca.ler(texto, self.publica)

    def test_sem_chave_publica_nada_vale(self) -> None:
        """Um executável publicado sem a chave do emissor não pode aceitar
        licença nenhuma — aceitar seria pior que recusar."""
        with self.assertRaises(licenca.ErroDeLicenca):
            licenca.ler(self.emitir(), "")

    def test_sem_emissor_o_programa_e_livre(self) -> None:
        """Código aberto não tem fornecedor a quem pedir licença.

        Sem esta regra, quem baixasse o projeto usaria quinze dias e o sistema
        travaria em somente leitura esperando uma licença que ninguém emite.
        """
        estado = licenca.avaliar("", None, self.hoje, chave_publica="")

        self.assertEqual(estado.situacao, licenca.Situacao.LIVRE)
        self.assertTrue(estado.pode_gravar)
        for recurso in licenca.Recurso:
            self.assertTrue(estado.tem(recurso), recurso.rotulo)

    def test_sem_emissor_nao_expira(self) -> None:
        """Nem o prazo de avaliação se aplica: não há o que avaliar."""
        muito_depois = self.hoje + timedelta(days=9999)
        estado = licenca.avaliar("", self.hoje, muito_depois, chave_publica="")

        self.assertEqual(estado.situacao, licenca.Situacao.LIVRE)
        self.assertTrue(estado.pode_gravar)


class TestAvaliacao(BaseLicenca):
    def test_sem_licenca_comeca_em_avaliacao(self) -> None:
        estado = licenca.avaliar("", None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.AVALIACAO)
        self.assertTrue(estado.pode_gravar)
        self.assertEqual(estado.dias_restantes, licenca.DIAS_DE_AVALIACAO)

    def test_a_avaliacao_conta_do_primeiro_uso(self) -> None:
        inicio = self.hoje - timedelta(days=10)
        estado = licenca.avaliar("", inicio, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.dias_restantes, licenca.DIAS_DE_AVALIACAO - 10)
        self.assertTrue(estado.pode_gravar)

    def test_avaliacao_vencida_para_de_gravar(self) -> None:
        inicio = self.hoje - timedelta(days=licenca.DIAS_DE_AVALIACAO + 1)
        estado = licenca.avaliar("", inicio, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.SEM_LICENCA)
        self.assertFalse(estado.pode_gravar)

    def test_em_avaliacao_todo_recurso_abre(self) -> None:
        """Quem experimenta precisa ver o que está comprando."""
        estado = licenca.avaliar("", None, self.hoje, chave_publica=self.publica)
        for recurso in licenca.Recurso:
            self.assertTrue(estado.tem(recurso), recurso.rotulo)


class TestVencimento(BaseLicenca):
    def test_dentro_do_prazo_esta_ativa(self) -> None:
        estado = licenca.avaliar(self.emitir(), None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.ATIVA)
        self.assertEqual(estado.dias_restantes, 30)
        self.assertTrue(estado.pode_gravar)

    def test_no_ultimo_dia_ainda_esta_ativa(self) -> None:
        texto = self.emitir(vale_ate=self.hoje)
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.ATIVA)

    def test_vencida_ha_pouco_entra_na_tolerancia(self) -> None:
        texto = self.emitir(vale_ate=self.hoje - timedelta(days=3), tolerancia=7)
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.TOLERANCIA)
        self.assertTrue(estado.pode_gravar, "a tolerância existe justamente para não travar")
        self.assertEqual(estado.dias_restantes, 4)

    def test_passada_a_tolerancia_fica_somente_leitura(self) -> None:
        texto = self.emitir(vale_ate=self.hoje - timedelta(days=30), tolerancia=7)
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.VENCIDA)
        self.assertFalse(estado.pode_gravar)
        self.assertIn("consulta", estado.motivo)

    def test_tolerancia_zero_vence_no_dia_seguinte(self) -> None:
        texto = self.emitir(vale_ate=self.hoje - timedelta(days=1), tolerancia=0)
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertEqual(estado.situacao, licenca.Situacao.VENCIDA)


class TestPlanos(BaseLicenca):
    def test_o_basico_nao_abre_notas_nem_contratos(self) -> None:
        texto = self.emitir(plano=licenca.Plano.BASICO)
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertFalse(estado.tem(licenca.Recurso.NOTAS))
        self.assertFalse(estado.tem(licenca.Recurso.CONTRATOS))
        self.assertTrue(estado.tem(licenca.Recurso.ORCAMENTOS))

    def test_o_completo_abre_tudo(self) -> None:
        estado = licenca.avaliar(self.emitir(), None, self.hoje, chave_publica=self.publica)
        for recurso in licenca.Recurso:
            self.assertTrue(estado.tem(recurso), recurso.rotulo)

    def test_vencida_mantem_os_recursos_do_plano(self) -> None:
        """O que muda ao vencer é gravar, não o que a loja contratou."""
        texto = self.emitir(vale_ate=self.hoje - timedelta(days=90))
        estado = licenca.avaliar(texto, None, self.hoje, chave_publica=self.publica)
        self.assertFalse(estado.pode_gravar)
        self.assertTrue(estado.tem(licenca.Recurso.NOTAS))


class TestTravaPorMaquina(BaseLicenca):
    def test_sem_trava_qualquer_maquina_serve(self) -> None:
        estado = licenca.avaliar(
            self.emitir(), None, self.hoje, impressao="abc", chave_publica=self.publica
        )
        self.assertEqual(estado.situacao, licenca.Situacao.ATIVA)

    def test_com_trava_a_maquina_certa_passa(self) -> None:
        texto = self.emitir(maquinas=["abc", "def"])
        estado = licenca.avaliar(
            texto, None, self.hoje, impressao="def", chave_publica=self.publica
        )
        self.assertEqual(estado.situacao, licenca.Situacao.ATIVA)

    def test_com_trava_outra_maquina_e_recusada(self) -> None:
        texto = self.emitir(maquinas=["abc"])
        estado = licenca.avaliar(
            texto, None, self.hoje, impressao="zzz", chave_publica=self.publica
        )
        self.assertEqual(estado.situacao, licenca.Situacao.INVALIDA)
        self.assertFalse(estado.pode_gravar)
        self.assertIn("outro computador", estado.motivo)


class TestSituacoes(unittest.TestCase):
    def test_toda_situacao_tem_rotulo(self) -> None:
        for situacao in licenca.Situacao:
            self.assertTrue(situacao.rotulo)

    def test_so_estas_gravam(self) -> None:
        gravam = {s for s in licenca.Situacao if s.pode_gravar}
        self.assertEqual(
            gravam,
            {
                licenca.Situacao.LIVRE,
                licenca.Situacao.AVALIACAO,
                licenca.Situacao.ATIVA,
                licenca.Situacao.TOLERANCIA,
            },
        )

    def test_os_enums_nao_herdam_str(self) -> None:
        """Regra do projeto: enum que herda str volta como texto dos combos."""
        for classe in (licenca.Plano, licenca.Recurso, licenca.Situacao):
            self.assertFalse(issubclass(classe, str), classe.__name__)


if __name__ == "__main__":
    unittest.main()
