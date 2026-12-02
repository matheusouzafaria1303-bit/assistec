"""O motor de atualização, e as travas que protegem os dados na hora da troca.

Atualizar é quando dado se perde. Cada teste aqui corresponde a uma forma
concreta de perder — banco mais novo aberto por programa antigo, pacote trocado
no caminho, .zip que grava fora da pasta, download interrompido que parece
pronto — e prende a resposta segura para ela.
"""

from __future__ import annotations

import hashlib
import io
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from assistec import atualizacao, banco, ed25519
from assistec.repositorio import Repositorio


class BaseManifesto(unittest.TestCase):
    def setUp(self) -> None:
        self.semente = ed25519.gerar_semente()
        self.publica = ed25519.chave_publica(self.semente).hex()
        self.pasta = Path(tempfile.mkdtemp())

    def manifesto(self, **campos) -> atualizacao.Manifesto:
        padrao = {
            "versao": "1.2.0",
            "publicada_em": date(2026, 9, 1),
            "pacote": "https://exemplo.invalido/AssisTec-1.2.0.zip",
            "sha256": "a" * 64,
            "tamanho": 1024,
            "notas": "Tela de licença",
        }
        padrao.update(campos)
        return atualizacao.Manifesto(**padrao)

    def assinado(self, **campos) -> str:
        return atualizacao.assinar(self.manifesto(**campos), self.semente)


class TestComparacaoDeVersoes(unittest.TestCase):
    def test_compara_por_numero_e_nao_por_texto(self) -> None:
        """Como texto, "1.10.0" viria antes de "1.9.0" — e a loja não atualizaria."""
        self.assertTrue(atualizacao.mais_nova("1.10.0", "1.9.0"))
        self.assertFalse(atualizacao.mais_nova("1.9.0", "1.10.0"))

    def test_a_mesma_versao_nao_e_novidade(self) -> None:
        self.assertFalse(atualizacao.mais_nova("1.2.0", "1.2.0"))

    def test_tamanhos_diferentes(self) -> None:
        self.assertTrue(atualizacao.mais_nova("1.2.1", "1.2"))
        self.assertFalse(atualizacao.mais_nova("1.2", "1.2.1"))

    def test_sufixos_nao_atrapalham(self) -> None:
        self.assertTrue(atualizacao.mais_nova("2.0.0", "1.9.9-beta"))

    def test_versao_vazia_e_a_menor(self) -> None:
        self.assertTrue(atualizacao.mais_nova("0.0.1", ""))


class TestManifestoAssinado(BaseManifesto):
    def test_le_de_volta_o_que_foi_assinado(self) -> None:
        lido = atualizacao.ler(self.assinado(), self.publica)
        self.assertEqual(lido.versao, "1.2.0")
        self.assertEqual(lido.publicada_em, date(2026, 9, 1))
        self.assertEqual(lido.notas, "Tela de licença")

    def test_cabe_numa_linha(self) -> None:
        texto = self.assinado()
        self.assertNotIn("\n", texto)
        self.assertTrue(texto.startswith("AM1."))

    def test_recusa_manifesto_de_outro_emissor(self) -> None:
        """Quem publica atualização manda no que roda na máquina da loja."""
        outra = ed25519.gerar_semente()
        texto = atualizacao.assinar(self.manifesto(), outra)

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.ler(texto, self.publica)

    def test_recusa_conteudo_alterado(self) -> None:
        cabeca, corpo, assinado = self.assinado().split(".")
        alvo = corpo[8]
        trocado = corpo.replace(alvo, "A" if alvo != "A" else "B", 1)

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.ler(f"{cabeca}.{trocado}.{assinado}", self.publica)

    def test_recusa_formato_estranho(self) -> None:
        for texto in ("", "   ", "abc", "AM1.só-uma-parte", "AM2.aaa.bbb"):
            with self.subTest(texto=texto), self.assertRaises(atualizacao.ErroDeAtualizacao):
                atualizacao.ler(texto, self.publica)

    def test_sem_chave_publicada_nada_vale(self) -> None:
        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.ler(self.assinado(), "")

    def test_assinar_duas_vezes_da_a_mesma_linha(self) -> None:
        self.assertEqual(self.assinado(), self.assinado())


class TestBuscarEmPasta(BaseManifesto):
    """A loja sem internet boa pega o aviso de uma pasta compartilhada."""

    def test_le_o_aviso_de_um_arquivo(self) -> None:
        arquivo = self.pasta / "atualizacao.txt"
        arquivo.write_text(self.assinado(), encoding="utf-8")

        manifesto = atualizacao.buscar(str(arquivo), self.publica)
        self.assertEqual(manifesto.versao, "1.2.0")

    def test_origem_vazia_nao_e_erro(self) -> None:
        """Loja sem atualização configurada não vê aviso nenhum."""
        self.assertIsNone(atualizacao.buscar("", self.publica))
        self.assertIsNone(atualizacao.buscar("   ", self.publica))

    def test_arquivo_que_nao_existe_reclama(self) -> None:
        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.buscar(str(self.pasta / "nao-existe.txt"), self.publica)

    def test_ha_novidade_compara_com_a_versao_em_uso(self) -> None:
        manifesto = self.manifesto(versao="1.2.0")
        self.assertTrue(atualizacao.ha_novidade(manifesto, "1.0.0"))
        self.assertFalse(atualizacao.ha_novidade(manifesto, "1.2.0"))
        self.assertFalse(atualizacao.ha_novidade(None, "1.0.0"))


class TestBaixarEConferir(BaseManifesto):
    def _pacote(self, conteudo: bytes = b"conteudo do pacote") -> tuple[Path, str]:
        arquivo = self.pasta / "pacote-origem.zip"
        arquivo.write_bytes(conteudo)
        return arquivo, hashlib.sha256(conteudo).hexdigest()

    def test_baixa_e_confere_o_resumo(self) -> None:
        origem, resumo = self._pacote()
        manifesto = self.manifesto(pacote=str(origem), sha256=resumo)

        destino = atualizacao.baixar(manifesto, self.pasta / "baixado.zip")
        self.assertTrue(destino.is_file())
        self.assertEqual(atualizacao.resumo_do_arquivo(destino), resumo)

    def test_recusa_pacote_que_nao_confere(self) -> None:
        """Pacote trocado no caminho não chega a ser aberto."""
        origem, _ = self._pacote()
        manifesto = self.manifesto(pacote=str(origem), sha256="b" * 64)

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.baixar(manifesto, self.pasta / "baixado.zip")

    def test_nao_deixa_arquivo_pela_metade(self) -> None:
        """Um download recusado não pode parecer pacote pronto na próxima vez."""
        origem, _ = self._pacote()
        manifesto = self.manifesto(pacote=str(origem), sha256="b" * 64)
        destino = self.pasta / "baixado.zip"

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.baixar(manifesto, destino)

        self.assertFalse(destino.exists())
        self.assertFalse(destino.with_suffix(".zip.parcial").exists())

    def test_avisa_o_progresso(self) -> None:
        origem, resumo = self._pacote(b"x" * 5000)
        manifesto = self.manifesto(pacote=str(origem), sha256=resumo, tamanho=5000)

        vistos: list[int] = []
        atualizacao.baixar(
            manifesto, self.pasta / "baixado.zip", progresso=lambda feito, _: vistos.append(feito)
        )
        self.assertTrue(vistos)
        self.assertEqual(vistos[-1], 5000)


class TestExtrair(BaseManifesto):
    def _zip(self, arquivos: dict[str, bytes]) -> Path:
        alvo = self.pasta / "pacote.zip"
        with zipfile.ZipFile(alvo, "w") as arquivo:
            for nome, conteudo in arquivos.items():
                arquivo.writestr(nome, conteudo)
        return alvo

    def test_abre_o_pacote(self) -> None:
        pacote = self._zip({"AssisTec/AssisTec.exe": b"exe", "AssisTec/dado.txt": b"x"})
        pasta = atualizacao.extrair(pacote, self.pasta / "nova")

        self.assertEqual(pasta.name, "AssisTec")
        self.assertTrue((pasta / "AssisTec.exe").is_file())

    def test_aceita_pacote_sem_pasta_raiz(self) -> None:
        pacote = self._zip({"AssisTec.exe": b"exe", "dado.txt": b"x"})
        pasta = atualizacao.extrair(pacote, self.pasta / "nova")
        self.assertTrue((pasta / "AssisTec.exe").is_file())

    def test_recusa_caminho_que_escapa_da_pasta(self) -> None:
        """Sem esta trava, um pacote adulterado gravaria fora da instalação."""
        pacote = self._zip({"../../fora.txt": b"estrago"})

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.extrair(pacote, self.pasta / "nova")

    def test_recusa_arquivo_que_nao_e_zip(self) -> None:
        ruim = self.pasta / "ruim.zip"
        ruim.write_bytes(b"isto nao e um zip")

        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.extrair(ruim, self.pasta / "nova")


class TestScriptDaTroca(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())

    def _script(self) -> str:
        destino = atualizacao.montar_script(
            nome="AssisTec",
            atual=self.pasta / "AssisTec",
            nova=self.pasta / "nova" / "AssisTec",
            executavel=self.pasta / "AssisTec" / "AssisTec.exe",
            pid=4242,
            destino=self.pasta / "trocar.cmd",
        )
        return destino.read_text(encoding="cp850")

    def test_espera_o_programa_fechar(self) -> None:
        """No Windows não se sobrescreve um .exe em uso."""
        self.assertIn("4242", self._script())
        self.assertIn("tasklist", self._script())

    def test_guarda_a_versao_anterior_em_vez_de_apagar(self) -> None:
        """Se a nova não abrir, a anterior precisa estar lá para voltar."""
        script = self._script()
        self.assertIn(".anterior", script)
        self.assertIn("move", script)

    def test_devolve_a_anterior_se_a_troca_falhar(self) -> None:
        script = self._script()
        self.assertIn("devolvendo a versao anterior", script)

    def test_reabre_o_programa_no_fim(self) -> None:
        self.assertIn("AssisTec.exe", self._script())

    def test_nao_espera_tecla_em_lugar_nenhum(self) -> None:
        """Janela preta esperando tecla no balcão é pior que a falha que anuncia."""
        self.assertNotIn("pause", self._script())

    def test_chama_os_programas_do_windows_pelo_caminho_completo(self) -> None:
        """Numa máquina com Git instalado, o ``find`` do PATH é o do Unix."""
        script = self._script()
        for programa in ("tasklist.exe", "find.exe", "ping.exe"):
            with self.subTest(programa=programa):
                self.assertIn("System32" + chr(92) + programa, script)

    def test_a_espera_nao_depende_da_entrada_padrao(self) -> None:
        """O ``timeout`` falha na hora com a entrada redirecionada, e a espera
        viraria um giro que abre dezenas de processos por segundo — e desistiria
        antes de o programa ter tido chance de fechar."""
        script = self._script()
        self.assertNotIn("timeout /t", script)
        self.assertIn("ping.exe", script)

    def test_desiste_depois_de_esperar_demais(self) -> None:
        """Sem teto, o script ficaria girando para sempre num programa travado."""
        self.assertIn("nao fechou", self._script())


class TestBancoNaAtualizacao(unittest.TestCase):
    """As travas que valem mais que o motor: o que protege o banco."""

    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())
        self.caminho = self.pasta / "assistec.db"

    def _com_dados(self) -> None:
        conexao = banco.conectar(self.caminho)
        Repositorio(conexao)
        conexao.execute("INSERT INTO clientes (nome) VALUES ('Dona Maria')")
        conexao.commit()
        conexao.close()

    def _forjar_versao(self, versao: int) -> None:
        conexao = sqlite3.connect(str(self.caminho))
        conexao.execute(f"PRAGMA user_version = {versao}")
        conexao.commit()
        conexao.close()

    def test_recusa_banco_de_uma_versao_mais_nova(self) -> None:
        """O engano mais caro: exe antigo abre banco migrado e grava às cegas."""
        self._com_dados()
        self._forjar_versao(banco.VERSAO_ESQUEMA + 1)

        with self.assertRaises(banco.BancoMaisNovo) as caso:
            banco.conectar(self.caminho)

        self.assertEqual(caso.exception.do_banco, banco.VERSAO_ESQUEMA + 1)
        self.assertIn("Atualize", str(caso.exception))

    def test_o_banco_da_versao_atual_abre_normal(self) -> None:
        self._com_dados()
        conexao = banco.conectar(self.caminho)
        self.assertEqual(conexao.execute("SELECT COUNT(*) FROM clientes").fetchone()[0], 1)
        conexao.close()

    def test_guarda_uma_copia_antes_de_converter(self) -> None:
        """A cópia diária é do dia; esta é do instante anterior à conversão."""
        self._com_dados()
        self._forjar_versao(banco.VERSAO_ESQUEMA - 1)

        conexao = banco.conectar(self.caminho)
        conexao.close()

        copia = self.pasta / "backups" / f"antes-do-esquema-{banco.VERSAO_ESQUEMA}.db"
        self.assertTrue(copia.is_file(), "não guardou a cópia antes de migrar")

        guardada = sqlite3.connect(str(copia))
        self.assertEqual(guardada.execute("SELECT COUNT(*) FROM clientes").fetchone()[0], 1)
        guardada.close()

    def test_a_copia_boa_nao_e_sobrescrita_numa_segunda_tentativa(self) -> None:
        """Uma conversão que falhou no meio não pode apagar o estado original."""
        self._com_dados()
        self._forjar_versao(banco.VERSAO_ESQUEMA - 1)
        banco.conectar(self.caminho).close()

        copia = self.pasta / "backups" / f"antes-do-esquema-{banco.VERSAO_ESQUEMA}.db"
        antes = copia.read_bytes()

        self._forjar_versao(banco.VERSAO_ESQUEMA - 1)
        banco.conectar(self.caminho).close()

        self.assertEqual(copia.read_bytes(), antes)

    def test_banco_novo_em_folha_nao_gera_copia(self) -> None:
        """Não há o que salvar num banco que ainda não tem nada."""
        banco.conectar(self.caminho).close()
        self.assertFalse((self.pasta / "backups").exists())

    def test_banco_em_memoria_nao_tenta_copiar(self) -> None:
        conexao = banco.conectar(":memory:")
        self.assertIsNotNone(conexao)
        conexao.close()


class TestDadosForaDaPastaDoPrograma(unittest.TestCase):
    """O que de fato protege a loja: trocar a pasta não alcança os registros."""

    def test_o_banco_nao_mora_na_pasta_do_programa(self) -> None:
        instalada = atualizacao.pasta_instalada().resolve()
        dados = banco.caminho_padrao().resolve().parent
        self.assertFalse(
            str(dados).startswith(str(instalada)),
            f"o banco está dentro da pasta do programa ({dados})",
        )


class TestATrocaDeVerdade(unittest.TestCase):
    """O script roda mesmo, num par de pastas de mentira.

    É a parte que só se prova executando: um erro de aspas ou de ordem nos
    comandos só apareceria na primeira loja que atualizasse — com o programa
    já fechado, e sem ninguém para ver o que aconteceu.

    A troca roda **uma vez** para a classe inteira, e os testes olham o que ela
    deixou. Rodar em cada teste abria uma janela de console por execução na
    máquina de quem roda a suíte, e numa máquina apertada isso termina em
    "não há recursos de memória suficientes".
    """

    pasta: Path
    atual: Path
    nova: Path
    log: Path

    @classmethod
    def setUpClass(cls) -> None:
        if sys.platform != "win32":
            raise unittest.SkipTest("a troca é feita por um .cmd do Windows")

        cls.pasta = Path(tempfile.mkdtemp())
        cls.atual, cls.nova = _montar_pastas(cls.pasta)
        # PID que não existe: o script não fica esperando ninguém.
        cls.log = _rodar_troca(cls.pasta, cls.atual, cls.nova, pid=999_999)

    def test_troca_as_pastas(self) -> None:
        self.assertEqual((self.atual / "marca.txt").read_text(encoding="utf-8"), "versao nova")

    def test_guarda_a_versao_anterior(self) -> None:
        """Se a nova não abrir, a anterior precisa estar lá para voltar."""
        anterior = Path(str(self.atual) + ".anterior")
        self.assertTrue(anterior.is_dir(), "a versão anterior não foi guardada")
        self.assertEqual((anterior / "marca.txt").read_text(encoding="utf-8"), "versao antiga")

    def test_nada_se_perde_no_caminho(self) -> None:
        """Somando as duas pastas, os dois estados continuam existindo."""
        sobreviveram = {
            (self.atual / "marca.txt").read_text(encoding="utf-8"),
            (Path(str(self.atual) + ".anterior") / "marca.txt").read_text(encoding="utf-8"),
        }
        self.assertEqual(sobreviveram, {"versao antiga", "versao nova"})

    def test_registra_o_que_fez_em_log(self) -> None:
        """A troca roda com o programa fechado; o log é o único relato dela."""
        self.assertIn("pronto", self.log.read_text(encoding="cp850", errors="replace"))


class TestATrocaDesiste(unittest.TestCase):
    """Melhor não atualizar do que trocar a pasta com o sistema aberto.

    Esta execução para antes de reabrir o programa, então não abre janela
    nenhuma — por isso fica separada da troca que vai até o fim.
    """

    @classmethod
    def setUpClass(cls) -> None:
        if sys.platform != "win32":
            raise unittest.SkipTest("a troca é feita por um .cmd do Windows")

        cls.pasta = Path(tempfile.mkdtemp())
        cls.atual, cls.nova = _montar_pastas(cls.pasta)
        # O PID deste próprio processo: ele não vai fechar, e o script desiste.
        cls.log = _rodar_troca(cls.pasta, cls.atual, cls.nova, pid=os.getpid())

    def test_avisa_que_desistiu(self) -> None:
        self.assertIn("nao fechou", self.log.read_text(encoding="cp850", errors="replace"))

    def test_nao_encostou_na_pasta(self) -> None:
        self.assertEqual(
            (self.atual / "marca.txt").read_text(encoding="utf-8"),
            "versao antiga",
            "trocou a pasta com o programa ainda aberto",
        )


def _montar_pastas(pasta: Path) -> tuple[Path, Path]:
    """Um par de pastas de mentira: a instalada e a que vai entrar no lugar."""
    atual = pasta / "AssisTec"
    atual.mkdir()
    (atual / "marca.txt").write_text("versao antiga", encoding="utf-8")

    nova = pasta / "nova" / "AssisTec"
    nova.mkdir(parents=True)
    (nova / "marca.txt").write_text("versao nova", encoding="utf-8")

    # Um "executável" que abre e fecha na hora: o script termina reabrindo o
    # programa, e apontar para nada deixaria uma janela de erro na tela.
    (nova / "AssisTec.cmd").write_text("@exit /b 0\r\n", encoding="ascii")

    return atual, nova


def _rodar_troca(pasta: Path, atual: Path, nova: Path, pid: int) -> Path:
    """Roda o script e devolve o log que ele deixou.

    Nada de canos: o script termina com um ``start``, e o processo que ele abre
    herdaria os canos do teste — que então esperaria para sempre por um fim de
    arquivo que não vem. Foi assim que este teste travou da primeira vez, e é
    por isso que o script escreve num log em vez de contar com quem ouve.
    """
    script = atualizacao.montar_script(
        nome="AssisTec",
        atual=atual,
        nova=nova,
        executavel=atual / "AssisTec.cmd",
        pid=pid,
        destino=pasta / "trocar.cmd",
        espera=5,
    )
    subprocess.run(
        ["cmd", "/c", str(script)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=90,
        check=False,
    )
    return script.with_suffix(".log")


class TestDaAdministracaoAteALoja(unittest.TestCase):
    """O percurso inteiro: o vendedor publica, a loja acha, confere e prepara."""

    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())
        self.semente = ed25519.gerar_semente()
        self.publica = ed25519.chave_publica(self.semente).hex()

    def test_publicar_e_atualizar(self) -> None:
        pacote = self.pasta / "AssisTec-1.2.0.zip"
        with zipfile.ZipFile(pacote, "w") as arquivo:
            arquivo.writestr("AssisTec/AssisTec.exe", b"programa novo")

        manifesto = atualizacao.Manifesto(
            versao="1.2.0",
            publicada_em=date(2026, 9, 1),
            pacote=str(pacote),
            sha256=atualizacao.resumo_do_arquivo(pacote),
            tamanho=pacote.stat().st_size,
            notas="Motor de atualização",
        )

        aviso = self.pasta / "atualizacao.txt"
        aviso.write_text(atualizacao.assinar(manifesto, self.semente), encoding="utf-8")

        lido = atualizacao.buscar(str(aviso), self.publica)
        self.assertTrue(atualizacao.ha_novidade(lido, "1.0.0"))

        baixado = atualizacao.baixar(lido, self.pasta / "baixado.zip")
        nova = atualizacao.extrair(baixado, self.pasta / "nova")
        self.assertTrue((nova / "AssisTec.exe").is_file())

    def test_um_pacote_trocado_no_caminho_nao_e_aberto(self) -> None:
        """O aviso anuncia um resumo; o arquivo publicado é outro."""
        pacote = self.pasta / "pacote.zip"
        with zipfile.ZipFile(pacote, "w") as arquivo:
            arquivo.writestr("AssisTec/AssisTec.exe", b"programa legitimo")
        resumo = atualizacao.resumo_do_arquivo(pacote)

        manifesto = atualizacao.Manifesto(
            versao="1.2.0", pacote=str(pacote), sha256=resumo, tamanho=pacote.stat().st_size
        )
        texto = atualizacao.assinar(manifesto, self.semente)

        # Alguém troca o arquivo depois de o aviso ter sido publicado.
        with zipfile.ZipFile(pacote, "w") as arquivo:
            arquivo.writestr("AssisTec/AssisTec.exe", b"programa adulterado")

        lido = atualizacao.ler(texto, self.publica)
        with self.assertRaises(atualizacao.ErroDeAtualizacao):
            atualizacao.baixar(lido, self.pasta / "baixado.zip")


class TestChaveLidaNaHora(unittest.TestCase):
    """A chave pública não pode ser copiada para dentro do motor na importação.

    É o mesmo engano das tabelas de cor das telas: uma constante trazida com
    ``from ... import`` congela o valor do arranque. Aqui isso significaria que
    trocar a chave publicada não teria efeito nenhum sobre a conferência dos
    avisos — e a loja continuaria aceitando o emissor antigo.
    """

    def test_trocar_a_chave_publicada_muda_a_conferencia(self) -> None:
        from assistec import licenca as regras

        semente = ed25519.gerar_semente()
        texto = atualizacao.assinar(atualizacao.Manifesto(versao="1.2.0", pacote="x"), semente)

        antiga = regras.CHAVE_PUBLICA
        try:
            regras.CHAVE_PUBLICA = ed25519.chave_publica(ed25519.gerar_semente()).hex()
            with self.assertRaises(atualizacao.ErroDeAtualizacao):
                atualizacao.ler(texto)

            regras.CHAVE_PUBLICA = ed25519.chave_publica(semente).hex()
            self.assertEqual(atualizacao.ler(texto).versao, "1.2.0")
        finally:
            regras.CHAVE_PUBLICA = antiga


class TestVersaoPublicada(unittest.TestCase):
    def test_a_versao_do_pacote_bate_com_a_do_projeto(self) -> None:
        """Duas fontes de versão que discordam fazem a loja atualizar à toa."""
        import assistec

        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        for linha in io.StringIO(pyproject.read_text(encoding="utf-8")):
            if linha.startswith("version"):
                declarada = linha.split("=", 1)[1].strip().strip('"')
                self.assertEqual(declarada, assistec.__version__)
                return
        self.fail("pyproject.toml sem versão")


if __name__ == "__main__":
    unittest.main()
