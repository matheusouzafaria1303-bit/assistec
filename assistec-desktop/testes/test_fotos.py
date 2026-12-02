"""Testes das fotos do aparelho, do relatório por técnico e da cópia com fotos."""

from __future__ import annotations

import base64
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtGui import QColor, QImage

from assistec import backup, banco, demonstracao, fotos
from assistec.dominio import Aparelho, Cliente, Foto, MomentoFoto, OrdemServico, Status
from assistec.repositorio import Repositorio
from assistec.servidor import api
from testes.test_interface import montar_aplicativo


def imagem_de_teste(destino: Path, largura: int = 800, altura: int = 600) -> Path:
    """Gera um arquivo de imagem de verdade, para exercitar a redução."""
    imagem = QImage(largura, altura, QImage.Format.Format_RGB32)
    imagem.fill(QColor("#3366aa"))
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagem.save(str(destino), "JPEG", 95)
    return destino


class BaseFotos(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # A redução usa o Qt para abrir e gravar a imagem.
        cls.aplicativo = montar_aplicativo()

    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())
        self.caminho = self.pasta / "loja.db"
        self.conexao = banco.conectar(self.caminho)
        self.repo = Repositorio(self.conexao)

        cliente = self.repo.salvar_cliente(Cliente(nome="Cliente", telefone="11900000000"))
        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Samsung", modelo="A54")
        )
        self.ordem = self.repo.criar_ordem(
            OrdemServico(cliente_id=cliente, aparelho_id=aparelho, defeito="Não liga")
        )

    def tearDown(self) -> None:
        self.conexao.close()


class TestArmazenamento(BaseFotos):
    def test_foto_e_copiada_para_a_pasta_da_ordem(self) -> None:
        origem = imagem_de_teste(self.pasta / "entrada.jpg")
        relativo = fotos.guardar(self.caminho, self.ordem, origem)

        self.assertIsNotNone(relativo)
        self.assertTrue(relativo.startswith(f"{self.ordem}/"))
        self.assertTrue(fotos.caminho_da_foto(self.caminho, relativo).is_file())

    def test_foto_grande_e_reduzida(self) -> None:
        """Foto de celular tem 4000 pixels; guardar assim encheria o disco."""
        origem = imagem_de_teste(self.pasta / "grande.jpg", 4000, 3000)
        relativo = fotos.guardar(self.caminho, self.ordem, origem)

        guardada = QImage(str(fotos.caminho_da_foto(self.caminho, relativo)))
        self.assertLessEqual(max(guardada.width(), guardada.height()), fotos.LADO_MAXIMO)
        # A proporção original é mantida.
        self.assertAlmostEqual(guardada.width() / guardada.height(), 4 / 3, places=2)

    def test_foto_pequena_nao_e_esticada(self) -> None:
        origem = imagem_de_teste(self.pasta / "pequena.jpg", 400, 300)
        relativo = fotos.guardar(self.caminho, self.ordem, origem)

        guardada = QImage(str(fotos.caminho_da_foto(self.caminho, relativo)))
        self.assertEqual((guardada.width(), guardada.height()), (400, 300))

    def test_arquivo_que_nao_e_imagem_e_recusado(self) -> None:
        texto = self.pasta / "nota.txt"
        texto.write_text("isto não é uma foto", encoding="utf-8")

        self.assertIsNone(fotos.guardar(self.caminho, self.ordem, texto))

    def test_arquivo_inexistente_e_recusado(self) -> None:
        self.assertIsNone(fotos.guardar(self.caminho, self.ordem, self.pasta / "nada.jpg"))

    def test_foto_vinda_do_celular_em_bytes(self) -> None:
        origem = imagem_de_teste(self.pasta / "celular.jpg")
        relativo = fotos.guardar_bytes(self.caminho, self.ordem, origem.read_bytes())

        self.assertIsNotNone(relativo)
        self.assertTrue(fotos.caminho_da_foto(self.caminho, relativo).is_file())

    def test_apagar_remove_o_arquivo_e_a_pasta_vazia(self) -> None:
        origem = imagem_de_teste(self.pasta / "sair.jpg")
        relativo = fotos.guardar(self.caminho, self.ordem, origem)

        fotos.apagar(self.caminho, relativo)

        self.assertFalse(fotos.caminho_da_foto(self.caminho, relativo).exists())
        self.assertFalse(fotos.pasta_da_ordem(self.caminho, self.ordem).exists())

    def test_espaco_usado_soma_os_arquivos(self) -> None:
        for nome in ("a.jpg", "b.jpg"):
            fotos.guardar(self.caminho, self.ordem, imagem_de_teste(self.pasta / nome))

        quantidade, bytes_usados = fotos.espaco_usado(self.caminho)
        self.assertEqual(quantidade, 2)
        self.assertGreater(bytes_usados, 0)


class TestRegistro(BaseFotos):
    def _registrar(self, momento: MomentoFoto, descricao: str = "") -> int:
        relativo = fotos.guardar(
            self.caminho, self.ordem, imagem_de_teste(self.pasta / f"{momento.value}.jpg")
        )
        return self.repo.registrar_foto(
            Foto(
                ordem_id=self.ordem,
                momento=momento,
                arquivo=relativo,
                descricao=descricao,
                por="Rafael",
            )
        )

    def test_foto_guarda_momento_autor_e_horario(self) -> None:
        self._registrar(MomentoFoto.ENTRADA, "Trinco no canto")

        foto = self.repo.listar_fotos(self.ordem)[0]
        self.assertIs(foto.momento, MomentoFoto.ENTRADA)
        self.assertEqual(foto.descricao, "Trinco no canto")
        self.assertEqual(foto.por, "Rafael")
        self.assertEqual(foto.criado_em.date(), date.today())

    def test_os_tres_momentos_convivem_e_sao_separaveis(self) -> None:
        for momento in MomentoFoto:
            self._registrar(momento)

        self.assertEqual(len(self.repo.listar_fotos(self.ordem)), 3)
        for momento in MomentoFoto:
            with self.subTest(momento=momento):
                self.assertEqual(len(self.repo.listar_fotos(self.ordem, momento)), 1)

    def test_contagem_por_momento(self) -> None:
        self._registrar(MomentoFoto.ENTRADA)
        self._registrar(MomentoFoto.BANCADA)

        contagem = self.repo.contar_fotos(self.ordem)
        self.assertEqual(contagem["ENTRADA"], 1)
        self.assertEqual(contagem["BANCADA"], 1)
        self.assertEqual(contagem["ORCAMENTO"], 0)
        self.assertEqual(contagem["total"], 2)

    def test_descricao_pode_ser_escrita_depois(self) -> None:
        foto_id = self._registrar(MomentoFoto.BANCADA)
        self.repo.descrever_foto(foto_id, "Placa com oxidação no conector")

        self.assertEqual(self.repo.obter_foto(foto_id).descricao, "Placa com oxidação no conector")

    def test_registro_some_junto_com_a_ordem(self) -> None:
        self._registrar(MomentoFoto.ENTRADA)
        self.repo.remover_ordem(self.ordem)

        self.assertEqual(self.repo.listar_fotos(self.ordem), [])


class TestFotosPelaApi(BaseFotos):
    def _base64_de_uma_foto(self) -> str:
        origem = imagem_de_teste(self.pasta / "api.jpg")
        return base64.b64encode(origem.read_bytes()).decode("ascii")

    def test_tecnico_envia_foto_da_bancada(self) -> None:
        dados = api.registrar_foto(
            self.repo,
            self.caminho,
            self.ordem,
            {
                "momento": "BANCADA",
                "imagem": self._base64_de_uma_foto(),
                "descricao": "Parafuso espanado",
                "tecnico": "Rafael",
            },
        )

        self.assertEqual(len(dados["fotos_da_ordem"]), 1)
        foto = dados["fotos_da_ordem"][0]
        self.assertEqual(foto["momento"], "BANCADA")
        self.assertEqual(foto["descricao"], "Parafuso espanado")
        self.assertEqual(foto["por"], "Rafael")
        self.assertTrue(foto["url"].startswith("/api/fotos/"))

    def test_aceita_o_prefixo_que_o_navegador_manda(self) -> None:
        conteudo = "data:image/jpeg;base64," + self._base64_de_uma_foto()
        dados = api.registrar_foto(
            self.repo, self.caminho, self.ordem, {"momento": "ENTRADA", "imagem": conteudo}
        )

        self.assertEqual(len(dados["fotos_da_ordem"]), 1)

    def test_foto_vazia_e_recusada(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.registrar_foto(self.repo, self.caminho, self.ordem, {"imagem": ""})

    def test_conteudo_corrompido_e_recusado(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.registrar_foto(
                self.repo, self.caminho, self.ordem, {"imagem": "isto não é base64!!"}
            )

    def test_momento_desconhecido_e_recusado(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.registrar_foto(
                self.repo,
                self.caminho,
                self.ordem,
                {"momento": "DEPOIS_DO_ALMOCO", "imagem": self._base64_de_uma_foto()},
            )

    def test_ordem_inexistente_e_recusada(self) -> None:
        with self.assertRaises(api.ErroDaApi) as caso:
            api.registrar_foto(
                self.repo, self.caminho, 99999, {"imagem": self._base64_de_uma_foto()}
            )
        self.assertEqual(caso.exception.codigo, 404)

    def test_remover_apaga_registro_e_arquivo(self) -> None:
        dados = api.registrar_foto(
            self.repo, self.caminho, self.ordem, {"imagem": self._base64_de_uma_foto()}
        )
        foto_id = dados["fotos_da_ordem"][0]["id"]
        arquivo = fotos.caminho_da_foto(self.caminho, self.repo.obter_foto(foto_id).arquivo)

        api.remover_foto(self.repo, self.caminho, foto_id)

        self.assertIsNone(self.repo.obter_foto(foto_id))
        self.assertFalse(arquivo.exists())

    def test_descrever_pelo_aplicativo(self) -> None:
        dados = api.registrar_foto(
            self.repo, self.caminho, self.ordem, {"imagem": self._base64_de_uma_foto()}
        )
        foto_id = dados["fotos_da_ordem"][0]["id"]

        resposta = api.descrever_foto(self.repo, foto_id, {"descricao": "Vista de cima"})
        self.assertEqual(resposta["foto"]["descricao"], "Vista de cima")

    def test_resumo_da_ordem_conta_as_fotos(self) -> None:
        api.registrar_foto(
            self.repo, self.caminho, self.ordem, {"imagem": self._base64_de_uma_foto()}
        )
        lista = api.listar_ordens(self.repo, "abertas")["ordens"]

        self.assertEqual(lista[0]["fotos"], 1)


class TestRelatorioPorTecnico(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.cliente = self.repo.salvar_cliente(Cliente(nome="Cliente", telefone="11900000000"))
        self.aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Marca", modelo="Modelo")
        )

    def tearDown(self) -> None:
        self.conexao.close()

    def _entregar(self, tecnico: str, valor: int, dias_de_servico: int = 3) -> int:
        entrada = date.today() - timedelta(days=dias_de_servico)
        ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.aparelho,
                defeito="x",
                tecnico=tecnico,
                entrada_em=entrada,
                valor_servico=valor,
            )
        )
        self.repo.mudar_status(ordem, Status.ENTREGUE, tecnico)
        return ordem

    def _linha(self, relatorio: list[dict], tecnico: str) -> dict:
        return next(t for t in relatorio if t["tecnico"] == tecnico)

    def test_soma_entregas_e_faturamento_de_cada_um(self) -> None:
        self._entregar("Rafael", 10000)
        self._entregar("Rafael", 20000)
        self._entregar("Marina", 5000)

        hoje = date.today()
        relatorio = self.repo.desempenho_por_tecnico(hoje, hoje)

        rafael = self._linha(relatorio, "Rafael")
        self.assertEqual(rafael["entregues"], 2)
        self.assertEqual(rafael["faturado"], 30000)
        self.assertEqual(rafael["ticket_medio"], 15000)
        self.assertEqual(self._linha(relatorio, "Marina")["entregues"], 1)

    def test_prazo_medio_conta_da_entrada_ate_a_entrega(self) -> None:
        self._entregar("Rafael", 10000, dias_de_servico=2)
        self._entregar("Rafael", 10000, dias_de_servico=6)

        hoje = date.today()
        self.assertEqual(
            self._linha(self.repo.desempenho_por_tecnico(hoje, hoje), "Rafael")["dias_medios"], 4.0
        )

    def test_lucro_desconta_o_custo_das_produtos(self) -> None:
        from assistec.dominio import ItemOS, Produto

        produto = self.repo.salvar_produto(
            Produto(codigo="P1", nome="Tela", quantidade=5, custo=4000, preco=9000)
        )
        ordem = self._entregar("Rafael", 10000)
        self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem,
                produto_id=produto,
                descricao="Tela",
                quantidade=1,
                valor_unitario=9000,
            )
        )

        hoje = date.today()
        rafael = self._linha(self.repo.desempenho_por_tecnico(hoje, hoje), "Rafael")

        self.assertEqual(rafael["faturado"], 19000)
        self.assertEqual(rafael["custo_produtos"], 4000)
        self.assertEqual(rafael["lucro"], 15000)

    def test_entrega_fora_do_periodo_nao_conta(self) -> None:
        ordem = self._entregar("Rafael", 10000)
        antigo = (date.today() - timedelta(days=60)).isoformat()
        with self.repo.conexao:
            self.repo.conexao.execute("UPDATE ordens SET entregue_em=? WHERE id=?", (antigo, ordem))

        hoje = date.today()
        relatorio = self.repo.desempenho_por_tecnico(hoje, hoje)

        # Sem entrega no período e sem ordem aberta, o técnico não ocupa linha.
        self.assertNotIn("Rafael", [t["tecnico"] for t in relatorio])

    def test_ordens_abertas_aparecem_como_carga_atual(self) -> None:
        self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.aparelho,
                defeito="x",
                tecnico="Marina",
                previsao_em=date.today() - timedelta(days=2),
            )
        )

        hoje = date.today()
        marina = self._linha(self.repo.desempenho_por_tecnico(hoje, hoje), "Marina")

        self.assertEqual(marina["abertas"], 1)
        self.assertEqual(marina["atrasadas"], 1)

    def test_ordem_sem_tecnico_aparece_separada(self) -> None:
        self._entregar("", 8000)

        hoje = date.today()
        relatorio = self.repo.desempenho_por_tecnico(hoje, hoje)
        sem_dono = self._linha(relatorio, "Sem técnico definido")

        self.assertEqual(sem_dono["entregues"], 1)

    def test_conferencias_pendentes_aparecem_no_relatorio(self) -> None:
        from assistec import checklist

        ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.aparelho,
                defeito="x",
                tecnico="Rafael",
            )
        )
        checklist.criar_para_ordem(self.repo, ordem)

        hoje = date.today()
        rafael = self._linha(self.repo.desempenho_por_tecnico(hoje, hoje), "Rafael")

        esperado = len(checklist.PADRAO_ENTRADA) + len(checklist.PADRAO_BANCADA)
        self.assertEqual(rafael["conferencias_pendentes"], esperado)


class TestCopiaComFotos(BaseFotos):
    def test_pacote_leva_banco_e_fotos(self) -> None:
        fotos.guardar(self.caminho, self.ordem, imagem_de_teste(self.pasta / "1.jpg"))
        fotos.guardar(self.caminho, self.ordem, imagem_de_teste(self.pasta / "2.jpg"))

        destino = self.pasta / "copia.zip"
        quantidade, tamanho = backup.salvar_pacote(self.conexao, self.caminho, destino)

        self.assertEqual(quantidade, 2)
        self.assertGreater(tamanho, 0)

        with zipfile.ZipFile(destino) as pacote:
            nomes = pacote.namelist()

        self.assertIn("assistec.db", nomes)
        self.assertEqual(sum(1 for n in nomes if n.startswith("fotos/")), 2)

    def test_restaurar_devolve_banco_e_fotos(self) -> None:
        relativo = fotos.guardar(self.caminho, self.ordem, imagem_de_teste(self.pasta / "a.jpg"))
        self.repo.registrar_foto(
            Foto(ordem_id=self.ordem, momento=MomentoFoto.ENTRADA, arquivo=relativo)
        )

        destino = self.pasta / "copia.zip"
        backup.salvar_pacote(self.conexao, self.caminho, destino)

        # Simula outro computador: pasta limpa, só com o pacote.
        outra = Path(tempfile.mkdtemp())
        banco_restaurado = backup.restaurar_pacote(outra / "loja.db", destino)

        self.assertTrue(banco_restaurado.is_file())
        self.assertTrue(fotos.caminho_da_foto(outra / "loja.db", relativo).is_file())

        conexao = banco.conectar(banco_restaurado)
        self.assertEqual(len(Repositorio(conexao).listar_fotos(self.ordem)), 1)
        conexao.close()

    def test_arquivo_que_nao_e_copia_do_sistema_e_recusado(self) -> None:
        falso = self.pasta / "qualquer.zip"
        with zipfile.ZipFile(falso, "w") as pacote:
            pacote.writestr("leiame.txt", "nada a ver")

        with self.assertRaises(ValueError):
            backup.restaurar_pacote(self.caminho, falso)

    def test_caminho_com_dois_pontos_no_pacote_e_ignorado(self) -> None:
        """Um pacote adulterado não pode escrever fora da pasta de fotos."""
        destino = self.pasta / "copia.zip"
        backup.salvar_pacote(self.conexao, self.caminho, destino)

        with zipfile.ZipFile(destino, "a") as pacote:
            pacote.writestr("fotos/../../invasor.txt", "não deveria ser gravado")

        backup.restaurar_pacote(self.caminho, destino)
        self.assertFalse((self.pasta.parent / "invasor.txt").exists())


class TestDemonstracaoComFotos(unittest.TestCase):
    def test_demonstracao_continua_funcionando(self) -> None:
        conexao = banco.conectar(":memory:")
        repo = Repositorio(conexao)
        demonstracao.carregar(repo)

        for ordem in repo.listar_ordens():
            self.assertEqual(repo.contar_fotos(ordem.id)["total"], 0)

        conexao.close()


if __name__ == "__main__":
    unittest.main()
