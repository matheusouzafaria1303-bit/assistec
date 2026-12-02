"""Testes da API e do servidor do aplicativo do técnico.

A camada de API é exercitada direto, sem HTTP; o servidor sobe de verdade em
uma porta livre para conferir o transporte, a senha e os arquivos do aplicativo.
"""

from __future__ import annotations

import base64
import json
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtGui import QColor, QImage

from assistec import banco, checklist, configuracao, demonstracao
from assistec.configuracao import ConfigLoja
from assistec.dominio import EstadoItem, Papel, Status, TipoChecklist
from assistec.repositorio import Repositorio
from assistec.servidor import api
from assistec.servidor.servico import ServidorDoTecnico, endereco_na_rede


class BaseApi(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        demonstracao.carregar(self.repo)

        for ordem in self.repo.listar_ordens():
            checklist.criar_para_ordem(self.repo, ordem.id)

        self.ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)

    def tearDown(self) -> None:
        self.conexao.close()


class TestSessao(BaseApi):
    def test_sessao_traz_loja_tecnicos_e_etapas(self) -> None:
        configuracao.salvar(self.repo, ConfigLoja(nome="TecnoFix"))
        dados = api.abrir_sessao(self.repo)

        self.assertEqual(dados["loja"], "TecnoFix")
        # A lista vem do cadastro da equipe, não das preferências.
        self.assertEqual(dados["tecnicos"], self.repo.nomes_por_papel(Papel.TECNICO))
        self.assertTrue(all("valor" in e and "rotulo" in e for e in dados["etapas"]))

    def test_a_sessao_nao_oferece_tecnico_desligado(self) -> None:
        from datetime import date

        marina = self.repo.pessoa_por_nome("Marina")
        marina.desligado_em = date.today()
        self.repo.salvar_pessoa(marina)

        self.assertNotIn("Marina", api.abrir_sessao(self.repo)["tecnicos"])

    def test_etapas_oferecidas_sao_as_do_tecnico(self) -> None:
        valores = {e["valor"] for e in api.abrir_sessao(self.repo)["etapas"]}

        self.assertIn(Status.PRONTO.value, valores)
        self.assertIn(Status.AGUARDANDO_PECA.value, valores)
        # Entregar e cancelar são decisões do balcão.
        self.assertNotIn(Status.ENTREGUE.value, valores)
        self.assertNotIn(Status.CANCELADO.value, valores)


class TestListagem(BaseApi):
    def test_filtro_bancada_traz_o_que_esta_com_o_tecnico(self) -> None:
        ordens = api.listar_ordens(self.repo, "bancada")["ordens"]
        etapas = {o["status"] for o in ordens}

        self.assertTrue(etapas <= {"EM_REPARO", "AGUARDANDO_PECA", "APROVADO"})
        self.assertGreater(len(ordens), 0)

    def test_filtro_abertas_traz_tudo_que_esta_na_loja(self) -> None:
        ordens = api.listar_ordens(self.repo, "abertas")["ordens"]
        self.assertEqual(len(ordens), len(self.repo.listar_ordens(apenas_abertas=True)))

    def test_filtro_minhas_separa_por_tecnico(self) -> None:
        ordens = api.listar_ordens(self.repo, "minhas", "Marina")["ordens"]

        self.assertGreater(len(ordens), 0)
        self.assertTrue(all(o["tecnico"] == "Marina" for o in ordens))

    def test_filtro_minhas_exige_o_nome(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.listar_ordens(self.repo, "minhas", "")

    def test_filtro_desconhecido_e_recusado(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.listar_ordens(self.repo, "qualquer")

    def test_urgentes_aparecem_primeiro(self) -> None:
        ordens = api.listar_ordens(self.repo, "abertas")["ordens"]
        urgentes = [i for i, o in enumerate(ordens) if o["urgente"]]

        if urgentes:
            self.assertEqual(urgentes[0], 0)

    def test_resumo_mostra_o_andamento_dos_checklists(self) -> None:
        ordens = api.listar_ordens(self.repo, "abertas")["ordens"]
        alguma = ordens[0]

        self.assertIn("entrada", alguma["checklists"])
        self.assertGreater(alguma["checklists"]["entrada"]["total"], 0)


class TestDetalhe(BaseApi):
    def test_detalhe_traz_o_que_o_tecnico_precisa(self) -> None:
        dados = api.detalhar_ordem(self.repo, self.ordem.id)

        self.assertEqual(dados["identificacao"], "OS-00002")
        self.assertIn("defeito", dados)
        self.assertIn("senha", dados["aparelho_detalhes"])
        self.assertEqual(len(dados["produtos"]), 2)
        self.assertGreater(len(dados["itens_checklist"]["entrada"]), 0)
        self.assertGreater(len(dados["itens_checklist"]["bancada"]), 0)

    def test_ordem_inexistente_devolve_404(self) -> None:
        with self.assertRaises(api.ErroDaApi) as caso:
            api.detalhar_ordem(self.repo, 99999)
        self.assertEqual(caso.exception.codigo, 404)


class TestEtapas(BaseApi):
    def test_tecnico_conclui_o_servico(self) -> None:
        api.mudar_etapa(self.repo, self.ordem.id, {"status": "PRONTO", "tecnico": "Rafael"})

        atual = self.repo.obter_ordem(self.ordem.id)
        self.assertIs(atual.status, Status.PRONTO)
        self.assertEqual(atual.historico[0].por, "Rafael")

    def test_entregar_e_recusado_pelo_aplicativo(self) -> None:
        with self.assertRaises(api.ErroDaApi) as caso:
            api.mudar_etapa(self.repo, self.ordem.id, {"status": "ENTREGUE"})

        self.assertEqual(caso.exception.codigo, 403)
        self.assertIsNot(self.repo.obter_ordem(self.ordem.id).status, Status.ENTREGUE)

    def test_etapa_inexistente_e_recusada(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.mudar_etapa(self.repo, self.ordem.id, {"status": "VOANDO"})


class TestLaudo(BaseApi):
    def test_laudo_e_solucao_sao_gravados(self) -> None:
        api.salvar_laudo(
            self.repo,
            self.ordem.id,
            {"laudo": "Placa oxidada", "solucao": "Limpeza e troca do conector"},
        )

        atual = self.repo.obter_ordem(self.ordem.id)
        self.assertEqual(atual.laudo, "Placa oxidada")
        self.assertEqual(atual.solucao, "Limpeza e troca do conector")

    def test_tecnico_assume_a_ordem_ao_salvar(self) -> None:
        api.salvar_laudo(self.repo, self.ordem.id, {"laudo": "x", "tecnico": "Bia"})
        self.assertEqual(self.repo.obter_ordem(self.ordem.id).tecnico, "Bia")


class TestOrcamentoNaBancada(BaseApi):
    def test_ajustar_valor_sem_reenviar_mantem_a_etapa(self) -> None:
        antes = self.repo.obter_ordem(self.ordem.id).status

        api.revisar_orcamento(self.repo, self.ordem.id, {"valor_servico": 25000})

        atual = self.repo.obter_ordem(self.ordem.id)
        self.assertEqual(atual.valor_servico, 25000)
        self.assertIs(atual.status, antes)

    def test_reenviar_devolve_a_ordem_para_o_cliente_aprovar(self) -> None:
        api.revisar_orcamento(
            self.repo,
            self.ordem.id,
            {"valor_servico": 30000, "reenviar": True, "tecnico": "Rafael"},
        )

        atual = self.repo.obter_ordem(self.ordem.id)
        self.assertIs(atual.status, Status.AGUARDANDO_APROVACAO)
        self.assertEqual(atual.valor_servico, 30000)
        self.assertIn("revisado", atual.historico[0].nota)

    def test_valor_negativo_vira_zero(self) -> None:
        api.revisar_orcamento(self.repo, self.ordem.id, {"valor_servico": -500})
        self.assertEqual(self.repo.obter_ordem(self.ordem.id).valor_servico, 0)


class TestChecklistPelaApi(BaseApi):
    def setUp(self) -> None:
        super().setUp()
        self.itens = self.repo.listar_checklist(self.ordem.id, TipoChecklist.BANCADA)

    def test_responder_item_grava_estado_e_autor(self) -> None:
        resposta = api.responder_checklist(
            self.repo,
            self.itens[0].id,
            {"ordem_id": self.ordem.id, "estado": "OK", "tecnico": "Rafael"},
        )

        self.assertEqual(resposta["item"]["estado"], "OK")
        self.assertEqual(resposta["item"]["por"], "Rafael")
        self.assertIsNotNone(resposta["item"]["conferido_em"])

    def test_observacao_acompanha_o_problema(self) -> None:
        api.responder_checklist(
            self.repo,
            self.itens[1].id,
            {
                "ordem_id": self.ordem.id,
                "estado": "PROBLEMA",
                "observacao": "Parafuso espanado",
                "tecnico": "Rafael",
            },
        )

        item = self.repo.listar_checklist(self.ordem.id, TipoChecklist.BANCADA)[1]
        self.assertIs(item.estado, EstadoItem.PROBLEMA)
        self.assertEqual(item.observacao, "Parafuso espanado")

    def test_resposta_invalida_e_recusada(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.responder_checklist(
                self.repo, self.itens[0].id, {"ordem_id": self.ordem.id, "estado": "TALVEZ"}
            )

    def test_item_avulso_entra_no_checklist_de_bancada(self) -> None:
        antes = len(self.itens)

        dados = api.acrescentar_item(
            self.repo, self.ordem.id, {"tipo": "BANCADA", "descricao": "Testar botão de volume"}
        )

        self.assertEqual(len(dados["itens_checklist"]["bancada"]), antes + 1)
        self.assertEqual(
            dados["itens_checklist"]["bancada"][-1]["descricao"], "Testar botão de volume"
        )

    def test_item_sem_descricao_e_recusado(self) -> None:
        with self.assertRaises(api.ErroDaApi):
            api.acrescentar_item(self.repo, self.ordem.id, {"descricao": "   "})


def porta_livre() -> int:
    with socket.socket() as teste:
        teste.bind(("127.0.0.1", 0))
        return teste.getsockname()[1]


class TestServidorHttp(unittest.TestCase):
    """Sobe o servidor de verdade e conversa com ele por HTTP."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pasta = Path(tempfile.mkdtemp())
        cls.caminho = cls.pasta / "loja.db"

        conexao = banco.conectar(cls.caminho)
        repo = Repositorio(conexao)
        demonstracao.carregar(repo)
        for ordem in repo.listar_ordens():
            checklist.criar_para_ordem(repo, ordem.id)
        conexao.close()

        cls.porta = porta_livre()
        cls.senha = "senha-da-oficina"
        cls.servidor = ServidorDoTecnico(cls.caminho, cls.porta, cls.senha)
        cls.servidor.iniciar()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servidor.parar()

    def _url(self, caminho: str) -> str:
        return f"http://127.0.0.1:{self.porta}{caminho}"

    def _pedir(self, caminho: str, corpo: dict | None = None, senha: str | None = None):
        pedido = urllib.request.Request(self._url(caminho))
        pedido.add_header("X-Token", self.senha if senha is None else senha)

        if corpo is not None:
            pedido.data = json.dumps(corpo).encode("utf-8")
            pedido.add_header("Content-Type", "application/json")

        with urllib.request.urlopen(pedido, timeout=5) as resposta:
            return json.loads(resposta.read().decode("utf-8"))

    def test_servidor_esta_no_ar(self) -> None:
        self.assertTrue(self.servidor.ligado)
        self.assertIn(":", self.servidor.endereco())

    def test_aplicativo_e_servido_na_raiz(self) -> None:
        with urllib.request.urlopen(self._url("/"), timeout=5) as resposta:
            pagina = resposta.read().decode("utf-8")

        self.assertIn("<title>Bancada", pagina)
        self.assertEqual(resposta.status, 200)

    def test_arquivos_do_aplicativo_sao_servidos(self) -> None:
        for arquivo, trecho in (("/estilo.css", "--marca"), ("/app.js", "carregarLista")):
            with (
                self.subTest(arquivo=arquivo),
                urllib.request.urlopen(self._url(arquivo), timeout=5) as resposta,
            ):
                self.assertIn(trecho, resposta.read().decode("utf-8"))

    def test_senha_errada_e_barrada(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caso:
            self._pedir("/api/sessao", senha="errada")
        self.assertEqual(caso.exception.code, 401)

    def test_sessao_responde_com_a_loja(self) -> None:
        dados = self._pedir("/api/sessao")
        self.assertIn("loja", dados)
        self.assertIn("etapas", dados)

    def test_listagem_e_detalhe_pela_rede(self) -> None:
        lista = self._pedir("/api/ordens?filtro=abertas")
        self.assertGreater(len(lista["ordens"]), 0)

        primeira = lista["ordens"][0]
        detalhe = self._pedir(f"/api/ordens/{primeira['id']}")
        self.assertEqual(detalhe["id"], primeira["id"])
        self.assertIn("itens_checklist", detalhe)

    def test_responder_checklist_pela_rede(self) -> None:
        lista = self._pedir("/api/ordens?filtro=abertas")
        ordem = self._pedir(f"/api/ordens/{lista['ordens'][0]['id']}")
        item = ordem["itens_checklist"]["bancada"][0]

        resposta = self._pedir(
            f"/api/checklist/{item['id']}",
            {"ordem_id": ordem["id"], "estado": "OK", "tecnico": "Rafael"},
        )

        self.assertEqual(resposta["item"]["estado"], "OK")
        self.assertEqual(resposta["item"]["por"], "Rafael")

    def test_mudar_etapa_pela_rede(self) -> None:
        lista = self._pedir("/api/ordens?filtro=bancada")
        ordem_id = lista["ordens"][0]["id"]

        atualizada = self._pedir(
            f"/api/ordens/{ordem_id}/etapa", {"status": "PRONTO", "tecnico": "Rafael"}
        )
        self.assertEqual(atualizada["status"], "PRONTO")

    def test_foto_vai_e_volta_pela_rede(self) -> None:
        lista = self._pedir("/api/ordens?filtro=abertas")
        ordem_id = lista["ordens"][0]["id"]

        imagem = QImage(320, 240, QImage.Format.Format_RGB32)
        imagem.fill(QColor("#204060"))
        arquivo = self.pasta / "camera.jpg"
        imagem.save(str(arquivo), "JPEG", 90)

        enviada = self._pedir(
            f"/api/ordens/{ordem_id}/foto",
            {
                "momento": "BANCADA",
                "imagem": "data:image/jpeg;base64,"
                + base64.b64encode(arquivo.read_bytes()).decode("ascii"),
                "descricao": "Placa aberta",
                "tecnico": "Rafael",
            },
        )
        foto = enviada["fotos_da_ordem"][-1]
        self.assertEqual(foto["momento"], "BANCADA")

        # A imagem volta como JPEG de verdade, pronta para a tag <img>.
        pedido = urllib.request.Request(self._url(foto["url"]))
        pedido.add_header("X-Token", self.senha)
        with urllib.request.urlopen(pedido, timeout=5) as resposta:
            conteudo = resposta.read()
            self.assertEqual(resposta.headers["Content-Type"], "image/jpeg")
        # Todo JPEG começa com o mesmo par de bytes.
        self.assertEqual(conteudo[:2], bytes((0xFF, 0xD8)))

        # E some quando o técnico desiste dela.
        self._pedir(f"/api/fotos/{foto['id']}/remover", {})
        depois = self._pedir(f"/api/ordens/{ordem_id}")
        self.assertNotIn(foto["id"], [f["id"] for f in depois["fotos_da_ordem"]])

    def test_imagem_sem_senha_e_barrada(self) -> None:
        """A imagem é protegida como o resto: sem senha, não sai da loja."""
        with self.assertRaises(urllib.error.HTTPError) as caso:
            urllib.request.urlopen(self._url("/api/fotos/1"), timeout=5)
        self.assertEqual(caso.exception.code, 401)

    def test_foto_inexistente_devolve_404(self) -> None:
        pedido = urllib.request.Request(self._url("/api/fotos/999999"))
        pedido.add_header("X-Token", self.senha)
        with self.assertRaises(urllib.error.HTTPError) as caso:
            urllib.request.urlopen(pedido, timeout=5)
        self.assertEqual(caso.exception.code, 404)

    def test_endereco_nao_encontrado_devolve_404(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caso:
            self._pedir("/api/inexistente")
        self.assertEqual(caso.exception.code, 404)

    def test_caminho_com_dois_pontos_nao_escapa_da_pasta(self) -> None:
        """Um pedido malicioso não pode alcançar arquivos fora do aplicativo."""
        with self.assertRaises(urllib.error.HTTPError) as caso:
            urllib.request.urlopen(self._url("/../../assistec/banco.py"), timeout=5)
        self.assertIn(caso.exception.code, (400, 403, 404))

    def test_endereco_na_rede_tem_formato_de_ip(self) -> None:
        partes = endereco_na_rede().split(".")
        self.assertEqual(len(partes), 4)
        self.assertTrue(all(p.isdigit() for p in partes))


class TestServidorSemSenha(unittest.TestCase):
    def test_sem_senha_configurada_a_api_responde(self) -> None:
        pasta = Path(tempfile.mkdtemp())
        caminho = pasta / "loja.db"

        conexao = banco.conectar(caminho)
        demonstracao.carregar(Repositorio(conexao))
        conexao.close()

        servidor = ServidorDoTecnico(caminho, porta_livre(), token="")
        servidor.iniciar()
        endereco = f"http://127.0.0.1:{servidor.porta}/api/sessao"
        try:
            with urllib.request.urlopen(endereco, timeout=5) as resposta:
                self.assertEqual(resposta.status, 200)
        finally:
            servidor.parar()


class TestArquivosDoAplicativo(unittest.TestCase):
    """O aplicativo do técnico é feito de arquivos avulsos: eles precisam
    existir e ser encontrados também dentro do executável."""

    def test_pasta_web_tem_os_tres_arquivos(self) -> None:
        from assistec.servidor.servico import pasta_web

        arquivos = {a.name for a in pasta_web().iterdir()}
        self.assertEqual(arquivos, {"index.html", "estilo.css", "app.js"})

    def test_todo_id_procurado_pelo_javascript_e_criado_em_algum_lugar(self) -> None:
        """Um `elemento("x")` sem `id="x"` é um controle que nunca responde.

        Parte da tela vem pronta no HTML e parte é desenhada pelo próprio
        script; por isso a busca considera os dois arquivos.
        """
        import re

        from assistec.servidor.servico import pasta_web

        pasta = pasta_web()
        pagina = (pasta / "index.html").read_text(encoding="utf-8")
        script = (pasta / "app.js").read_text(encoding="utf-8")

        existentes = set(re.findall(r'id="([^"]+)"', pagina + script))
        procurados = set(re.findall(r"""elemento\((?:"|')([^"']+)(?:"|')\)""", script))

        self.assertTrue(procurados, "o script precisa buscar algum elemento")
        self.assertEqual(sorted(procurados - existentes), [])

    def test_imagem_e_buscada_com_a_senha_no_cabecalho(self) -> None:
        """Uma tag <img> não manda cabeçalho: apontar o `src` para a API daria
        401 e a foto nunca apareceria no celular do técnico."""
        from assistec.servidor.servico import pasta_web

        script = (pasta_web() / "app.js").read_text(encoding="utf-8")

        self.assertNotIn("<img src=", script)
        self.assertIn("data-src=", script)
        self.assertIn("createObjectURL", script)
        # Sem liberar os endereços locais, o celular acumula memória.
        self.assertIn("revokeObjectURL", script)

    def test_pagina_tem_a_captura_de_foto_do_celular(self) -> None:
        from assistec.servidor.servico import pasta_web

        pagina = (pasta_web() / "index.html").read_text(encoding="utf-8")
        script = (pasta_web() / "app.js").read_text(encoding="utf-8")

        # `capture` é o que abre a câmera direto em vez da galeria.
        self.assertIn('type="file"', pagina)
        self.assertIn('capture="environment"', pagina)
        self.assertIn("/foto", script)

    def test_receita_do_executavel_inclui_o_aplicativo(self) -> None:
        """Sem esta linha no build, o .exe subiria o servidor sem página."""
        receita = (
            Path(__file__).resolve().parent.parent / "ferramentas" / "gerar_executavel.py"
        ).read_text(encoding="utf-8")

        self.assertIn("--add-data", receita)
        self.assertIn("assistec/servidor/web", receita)

    def test_executavel_e_gerado_pelo_python_atual(self) -> None:
        """Chamar o `pyinstaller` do PATH já produziu um .exe sem o Qt dentro."""
        receita = (
            Path(__file__).resolve().parent.parent / "ferramentas" / "gerar_executavel.py"
        ).read_text(encoding="utf-8")

        self.assertIn("sys.executable", receita)
        self.assertIn('"PyInstaller"', receita)
        # O nome em minúsculas é o executável do PATH; o correto é o módulo.
        self.assertNotIn('"pyinstaller"', receita)


if __name__ == "__main__":
    unittest.main()
