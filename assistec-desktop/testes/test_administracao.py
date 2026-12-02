"""O sistema de administração: cadastro, assinatura, licença e cobrança.

O teste que mais importa está em :class:`TestDaAdministracaoAteALoja`: ele
percorre o caminho inteiro — cadastrar a loja, emitir a licença, aplicá-la no
banco da loja e conferir que o sistema dela volta a gravar. É esse percurso que
o negócio vende, e é ele que não pode quebrar.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from assistec import assinatura_da_loja, ed25519
from assistec import banco as banco_da_loja
from assistec import licenca as regras
from assistec.repositorio import Repositorio as RepositorioDaLoja
from assistec_admin import banco, chaves, emissor, faturamento
from assistec_admin.dominio import (
    Assinatura,
    Cliente,
    Cobranca,
    EmpresaFocus,
    Instalacao,
    Periodicidade,
    SituacaoCliente,
    SituacaoCobranca,
    Versao,
)
from assistec_admin.repositorio import Repositorio

HOJE = date(2026, 8, 31)


class BaseAdmin(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        self.pasta = Path(tempfile.mkdtemp())
        self.semente = chaves.carregar(self.pasta)
        self.publica = ed25519.chave_publica(self.semente).hex()

        # O sistema da loja confere contra a chave publicada no executável. O
        # teste assina com uma chave própria, então troca a publicada pela dela
        # enquanto roda — e devolve depois, senão contaminaria a suíte.
        self._publicada = regras.CHAVE_PUBLICA
        regras.CHAVE_PUBLICA = self.publica

    def tearDown(self) -> None:
        regras.CHAVE_PUBLICA = self._publicada
        self.conexao.close()

    def loja(self, nome: str = "Assistência do Marcos", **campos) -> Cliente:
        padrao = {
            "nome": nome,
            "cidade": "Recife",
            "estado": "PE",
            "situacao": SituacaoCliente.ATIVO,
            "documento": "12345678000199",
        }
        padrao.update(campos)
        return self.repo.salvar_cliente(Cliente(**padrao))

    def contrato(self, cliente: Cliente, **campos) -> Assinatura:
        padrao = {"cliente_id": cliente.id, "valor": 19900, "inicio": date(2026, 6, 10)}
        padrao.update(campos)
        return self.repo.salvar_assinatura(Assinatura(**padrao))


class TestCadastroDeLojas(BaseAdmin):
    def test_o_codigo_nasce_sozinho_e_nao_se_repete(self) -> None:
        codigos = {self.loja(f"Loja {n}").codigo for n in range(20)}
        self.assertEqual(len(codigos), 20)
        self.assertTrue(all(codigos))

    def test_renomear_nao_troca_o_codigo(self) -> None:
        """O código vai dentro da licença: mudar invalidaria o que está instalado."""
        cliente = self.loja()
        codigo = cliente.codigo

        cliente.nome = "Outro nome"
        self.repo.salvar_cliente(cliente)

        self.assertEqual(self.repo.obter_cliente(cliente.id).codigo, codigo)

    def test_busca_por_nome_cidade_e_codigo(self) -> None:
        alvo = self.loja("TecFix Celulares", cidade="Olinda")
        self.loja("Mundo do Celular", cidade="Caruaru")

        for termo in ("TecFix", "Olinda", alvo.codigo):
            with self.subTest(termo=termo):
                achados = self.repo.listar_clientes(termo)
                self.assertEqual([c.id for c in achados], [alvo.id])

    def test_filtro_por_situacao(self) -> None:
        self.loja("Ativa")
        self.loja("Em conversa", situacao=SituacaoCliente.PROSPECTO)

        ativas = self.repo.listar_clientes(situacao=SituacaoCliente.ATIVO)
        self.assertEqual([c.nome for c in ativas], ["Ativa"])

    def test_apagar_leva_junto_o_que_depende(self) -> None:
        cliente = self.loja()
        assinatura = self.contrato(cliente)
        emissor.emitir_para(self.repo, cliente, assinatura, self.semente, hoje=HOJE)
        self.repo.salvar_cobranca(
            Cobranca(cliente_id=cliente.id, competencia="2026-08", valor=19900)
        )

        self.repo.apagar_cliente(cliente.id)

        self.assertIsNone(self.repo.assinatura_do_cliente(cliente.id))
        self.assertEqual(self.repo.listar_licencas(cliente.id), [])
        self.assertEqual(self.repo.listar_cobrancas(cliente.id), [])


class TestAssinatura(BaseAdmin):
    def test_uma_assinatura_por_loja(self) -> None:
        """Duas abririam a pergunta de qual delas manda na licença."""
        cliente = self.loja()
        self.contrato(cliente, valor=19900)
        self.contrato(cliente, valor=29900)

        self.assertEqual(self.repo.assinatura_do_cliente(cliente.id).valor, 29900)

    def test_valor_mensal_de_contrato_anual(self) -> None:
        assinatura = Assinatura(valor=120000, periodicidade=Periodicidade.ANUAL)
        self.assertEqual(assinatura.valor_mensal, 10000)

    def test_o_valor_e_do_periodo_inteiro(self) -> None:
        trimestral = Assinatura(valor=60000, periodicidade=Periodicidade.TRIMESTRAL)
        self.assertEqual(trimestral.valor_mensal, 20000)


class TestEmissaoDeLicenca(BaseAdmin):
    def test_a_licenca_emitida_confere_com_a_chave_publica(self) -> None:
        cliente = self.loja()
        emitida = emissor.emitir_para(
            self.repo, cliente, self.contrato(cliente), self.semente, hoje=HOJE
        )
        lida = regras.ler(emitida.texto, self.publica)

        self.assertEqual(lida.loja, cliente.codigo)
        self.assertEqual(lida.nome, cliente.rotulo)

    def test_o_periodo_mensal_termina_na_vespera(self) -> None:
        """Pagando dia 10, vale até o dia 9 do mês seguinte — sem dia de brinde."""
        assinatura = Assinatura(periodicidade=Periodicidade.MENSAL)
        self.assertEqual(emissor.fim_do_periodo(assinatura, date(2026, 8, 10)), date(2026, 9, 9))

    def test_renovar_continua_de_onde_a_anterior_parou(self) -> None:
        """Sem isso, quem paga com atraso ganha dias de graça todo mês."""
        cliente = self.loja()
        assinatura = self.contrato(cliente)

        primeira = emissor.emitir_para(
            self.repo, cliente, assinatura, self.semente, vale_ate=date(2026, 9, 9), hoje=HOJE
        )
        segunda = emissor.emitir_para(
            self.repo, cliente, assinatura, self.semente, hoje=date(2026, 9, 12)
        )

        self.assertEqual(primeira.vale_ate, date(2026, 9, 9))
        self.assertEqual(segunda.vale_ate, date(2026, 10, 9))

    def test_apos_um_hiato_longo_recomeca_de_hoje(self) -> None:
        """Cobrar retroativo por meses em que ninguém usou não interessa a ninguém."""
        cliente = self.loja()
        assinatura = self.contrato(cliente)

        emissor.emitir_para(
            self.repo, cliente, assinatura, self.semente, vale_ate=date(2026, 3, 1), hoje=HOJE
        )
        nova = emissor.emitir_para(self.repo, cliente, assinatura, self.semente, hoje=HOJE)

        self.assertEqual(nova.vale_ate, emissor.fim_do_periodo(assinatura, HOJE))

    def test_a_avaliacao_conta_de_hoje(self) -> None:
        cliente = self.loja()
        emitida = emissor.emitir_avaliacao(
            self.repo, cliente, self.contrato(cliente), self.semente, dias=30, hoje=HOJE
        )
        self.assertEqual(emitida.vale_ate, HOJE + timedelta(days=30))

    def test_o_texto_fica_guardado_para_reenviar(self) -> None:
        """Reenviar o mesmo é melhor do que espalhar uma segunda licença válida."""
        cliente = self.loja()
        emitida = emissor.emitir_para(
            self.repo, cliente, self.contrato(cliente), self.semente, hoje=HOJE
        )
        guardada = self.repo.listar_licencas(cliente.id)[0]
        self.assertEqual(guardada.texto, emitida.texto)

    def test_a_vigente_e_a_ultima_nao_revogada(self) -> None:
        cliente = self.loja()
        assinatura = self.contrato(cliente)

        antiga = emissor.emitir_para(
            self.repo, cliente, assinatura, self.semente, vale_ate=date(2026, 9, 9), hoje=HOJE
        )
        nova = emissor.emitir_para(self.repo, cliente, assinatura, self.semente, hoje=HOJE)

        self.assertEqual(self.repo.licenca_vigente(cliente.id).id, nova.id)

        self.repo.revogar_licenca(nova.id)
        self.assertEqual(self.repo.licenca_vigente(cliente.id).id, antiga.id)

    def test_somar_meses_encolhe_o_dia_que_nao_existe(self) -> None:
        self.assertEqual(emissor.somar_meses(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(emissor.somar_meses(date(2026, 12, 15), 1), date(2027, 1, 15))


class TestFaturamento(BaseAdmin):
    def test_gera_uma_parcela_por_loja_ativa(self) -> None:
        self.contrato(self.loja("Uma"))
        self.contrato(self.loja("Outra"), valor=29900)
        self.contrato(self.loja("Em conversa", situacao=SituacaoCliente.PROSPECTO))

        criadas = faturamento.gerar_do_mes(self.repo, HOJE)
        self.assertEqual(len(criadas), 2)
        self.assertEqual(sum(c.valor for c in criadas), 19900 + 29900)

    def test_gerar_duas_vezes_nao_cobra_duas(self) -> None:
        self.contrato(self.loja())

        faturamento.gerar_do_mes(self.repo, HOJE)
        self.assertEqual(faturamento.gerar_do_mes(self.repo, HOJE), [])
        self.assertEqual(len(self.repo.listar_cobrancas()), 1)

    def test_contrato_anual_so_cobra_no_mes_do_aniversario(self) -> None:
        cliente = self.loja()
        self.contrato(
            cliente,
            valor=120000,
            periodicidade=Periodicidade.ANUAL,
            inicio=date(2026, 6, 10),
        )

        self.assertEqual(faturamento.gerar_do_mes(self.repo, date(2026, 8, 31)), [])
        self.assertEqual(len(faturamento.gerar_do_mes(self.repo, date(2027, 6, 5))), 1)

    def test_vencimento_no_dia_31_cai_no_fim_de_fevereiro(self) -> None:
        assinatura = Assinatura(dia_vencimento=31)
        self.assertEqual(faturamento.vencimento_em(assinatura, "2026-02"), date(2026, 2, 28))

    def test_marcar_paga_e_reabrir(self) -> None:
        cliente = self.loja()
        self.contrato(cliente)
        cobranca = faturamento.gerar_do_mes(self.repo, HOJE)[0]

        faturamento.marcar_paga(self.repo, cobranca, HOJE, "Pix")
        guardada = self.repo.listar_cobrancas(cliente.id)[0]
        self.assertTrue(guardada.paga)
        self.assertEqual(guardada.forma, "Pix")

        faturamento.reabrir(self.repo, guardada)
        self.assertEqual(
            self.repo.listar_cobrancas(cliente.id)[0].situacao, SituacaoCobranca.ABERTA
        )

    def test_atraso_conta_do_vencimento(self) -> None:
        cobranca = Cobranca(vencimento=date(2026, 8, 10))
        self.assertTrue(cobranca.vencida(HOJE))
        self.assertEqual(cobranca.dias_de_atraso(HOJE), 21)

    def test_parcela_paga_nunca_esta_vencida(self) -> None:
        cobranca = Cobranca(
            vencimento=date(2026, 1, 1), situacao=SituacaoCobranca.PAGA, pago_em=HOJE
        )
        self.assertFalse(cobranca.vencida(HOJE))

    def test_o_resumo_soma_o_recorrente_dos_ativos(self) -> None:
        self.contrato(self.loja("Uma"), valor=19900)
        self.contrato(self.loja("Outra"), valor=120000, periodicidade=Periodicidade.ANUAL)
        self.contrato(self.loja("Fora", situacao=SituacaoCliente.CANCELADO), valor=99900)

        quadro = faturamento.resumo(self.repo, HOJE)
        self.assertEqual(quadro.clientes_ativos, 2)
        self.assertEqual(quadro.recorrente, 19900 + 10000)


class TestFocusEInstalacoes(BaseAdmin):
    def test_guarda_e_atualiza_a_empresa(self) -> None:
        cliente = self.loja()
        self.repo.salvar_empresa_focus(
            EmpresaFocus(
                cliente_id=cliente.id,
                empresa_id="123",
                cnpj="12345678000199",
                token_producao="abc",
            )
        )
        self.repo.salvar_empresa_focus(
            EmpresaFocus(cliente_id=cliente.id, empresa_id="123", token_producao="def")
        )

        guardada = self.repo.empresa_focus_do_cliente(cliente.id)
        self.assertEqual(guardada.token_producao, "def")
        self.assertEqual(len(self.repo.listar_empresas_focus()), 1)

    def test_avisa_certificado_vencendo(self) -> None:
        vencendo = EmpresaFocus(certificado_ate=date.today() + timedelta(days=10))
        vencido = EmpresaFocus(certificado_ate=date.today() - timedelta(days=1))
        tranquilo = EmpresaFocus(certificado_ate=date.today() + timedelta(days=200))

        self.assertTrue(vencendo.certificado_vencendo)
        self.assertTrue(vencido.certificado_vencido)
        self.assertFalse(tranquilo.certificado_vencendo)

    def test_registrar_a_mesma_maquina_nao_duplica(self) -> None:
        cliente = self.loja()
        for versao in ("1.0.0", "1.1.0"):
            self.repo.registrar_instalacao(
                Instalacao(cliente_id=cliente.id, impressao="abc", versao=versao)
            )

        instalacoes = self.repo.listar_instalacoes(cliente.id)
        self.assertEqual(len(instalacoes), 1)
        self.assertEqual(instalacoes[0].versao, "1.1.0")

    def test_versoes_por_numero(self) -> None:
        self.repo.salvar_versao(Versao(numero="1.0.0", notas="primeira"))
        self.repo.salvar_versao(Versao(numero="1.0.0", notas="corrigida"))

        versoes = self.repo.listar_versoes()
        self.assertEqual(len(versoes), 1)
        self.assertEqual(versoes[0].notas, "corrigida")


class TestChaveDoEmissor(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())

    def test_a_chave_nasce_na_primeira_vez_e_nao_muda(self) -> None:
        primeira = chaves.carregar(self.pasta)
        self.assertEqual(chaves.carregar(self.pasta), primeira)

    def test_exportar_e_importar_devolvem_a_mesma_chave(self) -> None:
        original = chaves.carregar(self.pasta)
        copia = self.pasta / "copia.chave"
        chaves.exportar(copia, self.pasta)

        outra_pasta = Path(tempfile.mkdtemp())
        chaves.importar(copia, outra_pasta)
        self.assertEqual(chaves.carregar(outra_pasta), original)

    def test_arquivo_estranho_e_recusado(self) -> None:
        ruim = self.pasta / "qualquer.txt"
        ruim.write_text("isto não é uma chave", encoding="utf-8")

        with self.assertRaises(chaves.ErroDaChave):
            chaves.importar(ruim, self.pasta)

    def test_chave_de_tamanho_errado_e_recusada(self) -> None:
        curta = self.pasta / "curta.chave"
        curta.write_text("aabbcc", encoding="utf-8")

        with self.assertRaises(chaves.ErroDaChave):
            chaves.importar(curta, self.pasta)


class TestDaAdministracaoAteALoja(BaseAdmin):
    """O caminho inteiro: emitir aqui, aplicar lá, e a loja voltar a gravar."""

    def setUp(self) -> None:
        super().setUp()
        self.conexao_da_loja = banco_da_loja.conectar(":memory:")
        self.loja_repo = RepositorioDaLoja(self.conexao_da_loja)

    def tearDown(self) -> None:
        self.conexao_da_loja.close()
        super().tearDown()

    def _emitir(self, **campos) -> str:
        cliente = self.loja()
        assinatura = self.contrato(cliente)
        return emissor.emitir_para(
            self.repo, cliente, assinatura, self.semente, hoje=HOJE, **campos
        ).texto

    def test_a_licenca_emitida_e_aceita_pelo_sistema_da_loja(self) -> None:
        texto = self._emitir()
        estado = regras.avaliar(texto, None, HOJE, chave_publica=self.publica)

        self.assertEqual(estado.situacao, regras.Situacao.ATIVA)
        self.assertTrue(estado.pode_gravar)

    def test_sem_licenca_a_loja_roda_em_avaliacao(self) -> None:
        estado = assinatura_da_loja.situacao(self.loja_repo, HOJE)
        self.assertEqual(estado.situacao, regras.Situacao.AVALIACAO)
        self.assertTrue(estado.pode_gravar)

    def test_o_primeiro_uso_e_gravado_uma_vez_so(self) -> None:
        """Recalcular deixaria a avaliação renovável para sempre."""
        primeiro = assinatura_da_loja.registrar_primeiro_uso(self.loja_repo, HOJE)
        depois = assinatura_da_loja.registrar_primeiro_uso(
            self.loja_repo, HOJE + timedelta(days=90)
        )
        self.assertEqual(primeiro, depois)

    def test_a_trava_de_escrita_impede_gravar_e_libera_ler(self) -> None:
        self.loja_repo.gravar_config("teste", "antes")

        banco_da_loja.somente_leitura(self.conexao_da_loja, True)
        with self.assertRaises(sqlite3.DatabaseError):
            self.loja_repo.gravar_config("teste", "depois")

        # Ler continua valendo: é o que garante consulta, impressão e cópia.
        self.assertEqual(self.loja_repo.ler_config("teste"), "antes")

        banco_da_loja.somente_leitura(self.conexao_da_loja, False)
        self.loja_repo.gravar_config("teste", "depois")
        self.assertEqual(self.loja_repo.ler_config("teste"), "depois")

    def test_licenca_vencida_deixa_o_sistema_so_de_leitura(self) -> None:
        texto = self._emitir(vale_ate=HOJE - timedelta(days=60))
        assinatura_da_loja.guardar(self.loja_repo, texto, HOJE)

        estado = assinatura_da_loja.situacao(self.loja_repo, HOJE)
        self.assertEqual(estado.situacao, regras.Situacao.VENCIDA)
        self.assertFalse(estado.pode_gravar)

    def test_licenca_de_outra_maquina_e_recusada_sem_gravar(self) -> None:
        texto = self._emitir(maquinas=["impressao-de-outro-computador"])

        with self.assertRaises(regras.ErroDeLicenca):
            assinatura_da_loja.guardar(self.loja_repo, texto)

        # Nada foi guardado: a loja continua na avaliação, e não inválida.
        self.assertEqual(assinatura_da_loja.texto_da_licenca(self.loja_repo), "")

    def test_licenca_adulterada_e_recusada(self) -> None:
        texto = self._emitir()
        cabeca, corpo, assinado = texto.split(".")
        alvo = corpo[5]
        trocado = corpo.replace(alvo, "A" if alvo != "A" else "B", 1)
        adulterado = f"{cabeca}.{trocado}.{assinado}"

        with self.assertRaises(regras.ErroDeLicenca):
            assinatura_da_loja.guardar(self.loja_repo, adulterado)

    def test_aplicar_a_licenca_destrava_o_banco(self) -> None:
        """O percurso real: loja travada, licença colada, sistema de volta."""
        vencida = self._emitir(vale_ate=HOJE - timedelta(days=60))
        assinatura_da_loja.guardar(self.loja_repo, vencida, HOJE)
        banco_da_loja.somente_leitura(self.conexao_da_loja, True)

        with self.assertRaises(sqlite3.DatabaseError):
            self.loja_repo.gravar_config("qualquer", "coisa")

        # A tela desliga a trava só para guardar a licença nova.
        banco_da_loja.somente_leitura(self.conexao_da_loja, False)
        nova = self._emitir(vale_ate=HOJE + timedelta(days=30))
        estado = assinatura_da_loja.guardar(self.loja_repo, nova, HOJE)

        self.assertTrue(estado.pode_gravar)
        banco_da_loja.somente_leitura(self.conexao_da_loja, not estado.pode_gravar)
        self.loja_repo.gravar_config("qualquer", "coisa")
        self.assertEqual(self.loja_repo.ler_config("qualquer"), "coisa")

    def test_o_plano_basico_fecha_notas_e_contratos(self) -> None:
        cliente = self.loja()
        assinatura = self.contrato(cliente, plano=regras.Plano.BASICO)
        texto = emissor.emitir_para(self.repo, cliente, assinatura, self.semente, hoje=HOJE).texto

        assinatura_da_loja.guardar(self.loja_repo, texto)
        estado = assinatura_da_loja.situacao(self.loja_repo, HOJE)

        self.assertFalse(estado.tem(regras.Recurso.NOTAS))
        self.assertTrue(estado.tem(regras.Recurso.ORCAMENTOS))


class TestChavePublicaPublicada(unittest.TestCase):
    def test_a_chave_publicada_e_vazia_ou_valida(self) -> None:
        """Vazia o programa é livre; preenchida tem de ser uma chave de verdade.

        O que não pode existir é o meio-termo: uma chave truncada ou com um
        caractere trocado recusaria toda licença legítima, e a loja ficaria
        em somente leitura sem ninguém entender por quê. O engano é fácil —
        basta colar a chave pela metade da tela de Configurações.
        """
        chave = regras.CHAVE_PUBLICA.strip()
        if not chave:
            return

        try:
            bytes_da_chave = bytes.fromhex(chave)
        except ValueError:
            self.fail(f"CHAVE_PUBLICA não é hexadecimal: {chave[:16]}…")

        self.assertEqual(
            len(bytes_da_chave),
            ed25519.TAMANHO_CHAVE,
            f"CHAVE_PUBLICA tem {len(bytes_da_chave)} bytes; o esperado são "
            f"{ed25519.TAMANHO_CHAVE}",
        )

    def test_sem_chave_publicada_o_sistema_abre_livre(self) -> None:
        """Garantia do código aberto: sem emissor, nada expira."""
        if regras.CHAVE_PUBLICA.strip():
            self.skipTest("este executável foi publicado com chave de emissor")

        estado = regras.avaliar("", None, HOJE)
        self.assertEqual(estado.situacao, regras.Situacao.LIVRE)
        self.assertTrue(estado.pode_gravar)


if __name__ == "__main__":
    unittest.main()
