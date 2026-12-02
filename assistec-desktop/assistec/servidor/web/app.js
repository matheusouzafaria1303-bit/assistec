/*
  Aplicativo do técnico.

  Conversa com a API do sistema da loja. A senha e o nome do técnico ficam
  guardados no próprio celular, para que a bancada não precise digitar tudo de
  novo a cada aparelho.
*/

const estado = {
  senha: localStorage.getItem("assistec.senha") || "",
  tecnico: localStorage.getItem("assistec.tecnico") || "",
  filtro: "bancada",
  ordem: null,
};

const elemento = (id) => document.getElementById(id);
const escapar = (texto) =>
  String(texto ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );

const dinheiro = (centavos) =>
  (Number(centavos || 0) / 100).toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });

const dataCurta = (iso) => {
  if (!iso) return "—";
  const [ano, mes, dia] = iso.slice(0, 10).split("-");
  return `${dia}/${mes}/${ano}`;
};

const dataHora = (iso) => {
  if (!iso) return "—";
  const data = new Date(iso);
  if (Number.isNaN(data.getTime())) return dataCurta(iso);
  return data.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
};

// --------------------------------------------------------------- mensagens

let temporizador = null;

function avisar(mensagem, erro = false) {
  const caixa = elemento("aviso-flutuante");
  caixa.textContent = mensagem;
  caixa.classList.toggle("erro", erro);
  caixa.hidden = false;

  clearTimeout(temporizador);
  temporizador = setTimeout(() => {
    caixa.hidden = true;
  }, erro ? 4000 : 2000);
}

// -------------------------------------------------------------------- rede

async function chamar(caminho, opcoes = {}) {
  const resposta = await fetch(`/api${caminho}`, {
    ...opcoes,
    headers: {
      "Content-Type": "application/json",
      "X-Token": estado.senha,
      ...(opcoes.headers || {}),
    },
  });

  const dados = await resposta.json().catch(() => ({}));

  if (!resposta.ok) {
    // 401 significa senha trocada no balcão: volta para a entrada.
    if (resposta.status === 401) {
      localStorage.removeItem("assistec.senha");
      estado.senha = "";
      mostrarTela("tela-entrada");
    }
    throw new Error(dados.erro || `Falha na comunicação (${resposta.status})`);
  }

  return dados;
}

const enviar = (caminho, corpo) =>
  chamar(caminho, { method: "POST", body: JSON.stringify({ ...corpo, tecnico: estado.tecnico }) });

/*
  A senha viaja no cabeçalho `X-Token`, e uma tag <img> não sabe mandar
  cabeçalho — apontar o `src` direto para a API devolveria 401 e a foto nunca
  apareceria. Por isso a imagem é buscada com `fetch` e vira um endereço local
  (`blob:`), que a tag entende. Os endereços criados são liberados quando a
  tela é redesenhada, senão o celular acumularia memória a cada ordem aberta.
*/
const enderecosLocais = new Set();

function esquecerImagens() {
  for (const endereco of enderecosLocais) URL.revokeObjectURL(endereco);
  enderecosLocais.clear();
}

async function carregarImagem(elementoImagem, caminho) {
  try {
    const resposta = await fetch(caminho, { headers: { "X-Token": estado.senha } });
    if (!resposta.ok) throw new Error(String(resposta.status));

    const endereco = URL.createObjectURL(await resposta.blob());
    enderecosLocais.add(endereco);
    elementoImagem.src = endereco;
  } catch {
    elementoImagem.alt = "Não foi possível carregar esta foto.";
    elementoImagem.classList.add("sem-imagem");
  }
}

const carregarImagensDe = (alvo) =>
  alvo.querySelectorAll("img[data-src]").forEach((imagem) => {
    carregarImagem(imagem, imagem.dataset.src);
  });

// -------------------------------------------------------------------- telas

function mostrarTela(id) {
  document.querySelectorAll(".tela").forEach((tela) => {
    tela.classList.toggle("ativa", tela.id === id);
  });
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ entrada

async function carregarSessao() {
  const dados = await chamar("/sessao");

  elemento("nome-loja").textContent = dados.loja;
  const lista = elemento("tecnico");
  lista.innerHTML = dados.tecnicos
    .map((nome) => `<option value="${escapar(nome)}">${escapar(nome)}</option>`)
    .join("");

  if (estado.tecnico && dados.tecnicos.includes(estado.tecnico)) {
    lista.value = estado.tecnico;
  }
  elemento("campo-tecnico").hidden = dados.tecnicos.length === 0;

  return dados;
}

async function entrar() {
  const erro = elemento("erro-entrada");
  erro.hidden = true;
  estado.senha = elemento("senha").value.trim();

  try {
    // As etapas vêm com a sessão: sem guardá-las, a tela da ordem ficaria sem
    // nenhum botão de próxima etapa.
    const dados = await carregarSessao();
    estado.etapas = dados.etapas;
  } catch (falha) {
    erro.textContent = falha.message;
    erro.hidden = false;
    return;
  }

  estado.tecnico = elemento("tecnico").value || "";
  localStorage.setItem("assistec.senha", estado.senha);
  localStorage.setItem("assistec.tecnico", estado.tecnico);

  elemento("assinatura-tecnico").textContent = estado.tecnico
    ? `Bancada de ${estado.tecnico}`
    : "";

  mostrarTela("tela-lista");
  await carregarLista();
}

// -------------------------------------------------------------------- lista

async function carregarLista() {
  const alvo = elemento("lista-ordens");
  alvo.innerHTML = "";

  let dados;
  try {
    dados = await chamar(
      `/ordens?filtro=${estado.filtro}&tecnico=${encodeURIComponent(estado.tecnico)}`,
    );
  } catch (falha) {
    avisar(falha.message, true);
    return;
  }

  elemento("lista-vazia").hidden = dados.ordens.length > 0;

  alvo.innerHTML = dados.ordens.map(cartaoDaOrdem).join("");
  alvo.querySelectorAll("[data-ordem]").forEach((cartao) => {
    cartao.addEventListener("click", () => abrirOrdem(Number(cartao.dataset.ordem)));
  });
}

function cartaoDaOrdem(ordem) {
  const pendentes =
    ordem.checklists.entrada.total -
    ordem.checklists.entrada.respondidos +
    (ordem.checklists.bancada.total - ordem.checklists.bancada.respondidos);

  const selos = [
    `<span class="etiqueta marca">${escapar(ordem.status_rotulo)}</span>`,
    ordem.urgente ? '<span class="etiqueta perigo">Urgente</span>' : "",
    ordem.atrasada ? '<span class="etiqueta alerta">Atrasada</span>' : "",
    pendentes
      ? `<span class="etiqueta">${pendentes} a conferir</span>`
      : '<span class="etiqueta ok">Checklists completos</span>',
    ordem.fotos ? `<span class="etiqueta">${ordem.fotos} foto(s)</span>` : "",
  ]
    .filter(Boolean)
    .join("");

  return `
    <button class="ordem ${ordem.urgente ? "urgente" : ""} ${
      ordem.atrasada ? "atrasada" : ""
    }" data-ordem="${ordem.id}">
      <div class="linha">
        <span class="numero">${escapar(ordem.identificacao)}</span>
        <span class="fraca">${dataCurta(ordem.entrada_em)}</span>
      </div>
      <div class="cliente">${escapar(ordem.aparelho)}</div>
      <div class="fraca">${escapar(ordem.cliente)}</div>
      <p class="defeito">${escapar(ordem.defeito)}</p>
      <div class="etiquetas">${selos}</div>
    </button>`;
}

// -------------------------------------------------------------------- ordem

async function abrirOrdem(id) {
  try {
    estado.ordem = await chamar(`/ordens/${id}`);
  } catch (falha) {
    avisar(falha.message, true);
    return;
  }

  desenharOrdem();
  mostrarTela("tela-ordem");
}

function desenharOrdem() {
  // A tela é refeita do zero: os endereços locais das fotos antigas somem.
  esquecerImagens();

  const ordem = estado.ordem;
  const aparelho = ordem.aparelho_detalhes;

  const detalhes = [
    ["Cliente", ordem.cliente],
    ["Aparelho", `${ordem.aparelho}${aparelho.cor ? ` · ${aparelho.cor}` : ""}`],
    aparelho.serie ? ["Série/IMEI", aparelho.serie] : null,
    aparelho.senha ? ["Senha", aparelho.senha] : null,
    aparelho.acessorios ? ["Acessórios", aparelho.acessorios] : null,
    ["Entrada", dataCurta(ordem.entrada_em)],
    ["Previsão", dataCurta(ordem.previsao_em)],
  ].filter(Boolean);

  elemento("conteudo-ordem").innerHTML = `
    <div class="cartao">
      <div class="linha">
        <h1>${escapar(ordem.identificacao)}</h1>
        <span class="etiqueta marca">${escapar(ordem.status_rotulo)}</span>
      </div>
      <p class="suave">${escapar(ordem.aparelho)} · ${escapar(ordem.cliente)}</p>
      <div class="etiquetas">
        ${ordem.urgente ? '<span class="etiqueta perigo">Urgente</span>' : ""}
        ${ordem.atrasada ? '<span class="etiqueta alerta">Atrasada</span>' : ""}
      </div>
    </div>

    <div class="cartao">
      <h2>Defeito relatado</h2>
      <p>${escapar(ordem.defeito) || "—"}</p>
      <dl class="dados">
        ${detalhes
          .map(([rotulo, valor]) => `<dt>${escapar(rotulo)}</dt><dd>${escapar(valor)}</dd>`)
          .join("")}
      </dl>
    </div>

    <div class="cartao">
      <h2>Próxima etapa</h2>
      <div class="etapas" id="etapas"></div>
    </div>

    <div class="cartao">
      <h2>Laudo e solução</h2>
      <label class="campo">
        <span>O que foi encontrado</span>
        <textarea id="campo-laudo">${escapar(ordem.laudo)}</textarea>
      </label>
      <label class="campo">
        <span>O que foi feito</span>
        <textarea id="campo-solucao">${escapar(ordem.solucao)}</textarea>
      </label>
      <button class="principal grande" id="botao-salvar-laudo">Salvar laudo</button>
    </div>

    <div class="cartao">
      <h2>Orçamento</h2>
      <dl class="dados">
        <dt>Peças</dt><dd>${dinheiro(ordem.total_itens)}</dd>
        <dt>Total</dt><dd><b>${dinheiro(ordem.total)}</b></dd>
        <dt>Pago</dt><dd>${dinheiro(ordem.pago)}</dd>
      </dl>
      <label class="campo">
        <span>Mão de obra (R$)</span>
        <input id="campo-mao-de-obra" type="number" inputmode="decimal" step="0.01" min="0"
               value="${(ordem.valor_servico / 100).toFixed(2)}" />
      </label>
      <p class="fraca">
        Achou mais serviço? Ajuste o valor e reenvie: a ordem volta para o cliente aprovar.
      </p>
      <div class="etapas">
        <button id="botao-salvar-orcamento">Só salvar</button>
        <button class="principal" id="botao-reenviar-orcamento">Salvar e reenviar</button>
      </div>
    </div>

    <div class="cartao">
      <h2>Fotos</h2>
      <p class="fraca">
        Registre como o aparelho chegou, o que justifica o orçamento e o que você
        encontrou na bancada.
      </p>
      <div class="fotos" id="galeria"></div>
      <div class="envio">
        <button data-momento="ENTRADA">+ Entrada</button>
        <button data-momento="ORCAMENTO">+ Orçamento</button>
        <button data-momento="BANCADA">+ Bancada</button>
      </div>
    </div>

    <div class="cartao">
      <h2>Checklist de entrada</h2>
      <p class="fraca">Como o aparelho chegou. Preenchido no balcão.</p>
      <div id="checklist-entrada"></div>
    </div>

    <div class="cartao">
      <h2>Checklist de bancada</h2>
      <p class="fraca">Sua conferência durante e ao fim do reparo.</p>
      <div id="checklist-bancada"></div>
      <label class="campo">
        <span>Acrescentar item</span>
        <input id="novo-item" placeholder="O que mais precisa ser conferido" />
      </label>
      <button id="botao-novo-item">Adicionar ao checklist</button>
    </div>`;

  desenharEtapas();
  desenharGaleria();
  desenharChecklist("entrada", ordem.itens_checklist.entrada);
  desenharChecklist("bancada", ordem.itens_checklist.bancada);

  elemento("botao-salvar-laudo").addEventListener("click", salvarLaudo);
  elemento("botao-salvar-orcamento").addEventListener("click", () => salvarOrcamento(false));
  elemento("botao-reenviar-orcamento").addEventListener("click", () => salvarOrcamento(true));
  elemento("botao-novo-item").addEventListener("click", acrescentarItem);

  document.querySelectorAll("[data-momento]").forEach((botao) => {
    botao.addEventListener("click", () => escolherFoto(botao.dataset.momento));
  });
}

// -------------------------------------------------------------------- fotos

function desenharGaleria() {
  const alvo = elemento("galeria");
  const lista = estado.ordem.fotos_da_ordem || [];

  if (!lista.length) {
    alvo.innerHTML = '<p class="fraca">Nenhuma foto ainda.</p>';
    return;
  }

  alvo.innerHTML = lista
    .map(
      (foto) => `
      <button class="foto" data-foto="${foto.id}">
        <img data-src="${foto.url}" alt="${escapar(foto.descricao || foto.momento_rotulo)}" />
        <div class="legenda">
          <span class="etiqueta">${escapar(foto.momento_rotulo)}</span>
          <p>${escapar(foto.descricao) || "Sem descrição"}</p>
        </div>
      </button>`,
    )
    .join("");

  alvo.querySelectorAll("[data-foto]").forEach((cartao) => {
    cartao.addEventListener("click", () => abrirFoto(Number(cartao.dataset.foto)));
  });

  carregarImagensDe(alvo);
}

function escolherFoto(momento) {
  const entrada = elemento("entrada-foto");
  entrada.value = "";
  // O mesmo campo serve os três botões; guarda para quem é a foto.
  entrada.dataset.momento = momento;
  entrada.click();
}

async function enviarFotos(arquivos, momento) {
  let enviadas = 0;

  for (const arquivo of arquivos) {
    avisar(`Enviando foto ${enviadas + 1} de ${arquivos.length}…`);
    try {
      const imagem = await lerComoBase64(arquivo);
      estado.ordem = await enviar(`/ordens/${estado.ordem.id}/foto`, { momento, imagem });
      enviadas += 1;
    } catch (falha) {
      avisar(falha.message, true);
      break;
    }
  }

  if (enviadas) {
    desenharOrdem();
    avisar(`${enviadas} foto(s) registrada(s)`);
  }
}

const lerComoBase64 = (arquivo) =>
  new Promise((resolver, rejeitar) => {
    const leitor = new FileReader();
    leitor.onload = () => resolver(leitor.result);
    leitor.onerror = () => rejeitar(new Error("Não foi possível ler a foto."));
    leitor.readAsDataURL(arquivo);
  });

function abrirFoto(id) {
  const foto = (estado.ordem.fotos_da_ordem || []).find((f) => f.id === id);
  if (!foto) return;

  const visor = document.createElement("div");
  visor.className = "visor";
  visor.innerHTML = `
    <div class="barra">
      <button data-acao="fechar">‹ Fechar</button>
      <button data-acao="remover">Remover</button>
    </div>
    <img data-src="${foto.url}" alt="${escapar(foto.descricao)}" />
    <div class="rodape">
      <div>${escapar(foto.momento_rotulo)}${foto.por ? ` · ${escapar(foto.por)}` : ""}</div>
      <input id="descricao-foto" placeholder="O que esta foto mostra"
             value="${escapar(foto.descricao)}" />
    </div>`;

  document.body.appendChild(visor);
  carregarImagensDe(visor);

  const fechar = async (recarregar) => {
    visor.remove();
    if (recarregar) {
      estado.ordem = await chamar(`/ordens/${estado.ordem.id}`);
      desenharOrdem();
    }
  };

  visor.querySelector('[data-acao="fechar"]').addEventListener("click", async () => {
    const texto = visor.querySelector("#descricao-foto").value;
    if (texto !== foto.descricao) {
      try {
        await enviar(`/fotos/${foto.id}/descricao`, { descricao: texto });
        avisar("Descrição salva");
        await fechar(true);
        return;
      } catch (falha) {
        avisar(falha.message, true);
      }
    }
    await fechar(false);
  });

  visor.querySelector('[data-acao="remover"]').addEventListener("click", async () => {
    if (!confirm("Apagar esta foto definitivamente?")) return;
    try {
      estado.ordem = await enviar(`/fotos/${foto.id}/remover`, {});
      visor.remove();
      desenharOrdem();
      avisar("Foto removida");
    } catch (falha) {
      avisar(falha.message, true);
    }
  });
}

function desenharEtapas() {
  const alvo = elemento("etapas");
  alvo.innerHTML = estado.etapas
    .filter((etapa) => etapa.valor !== estado.ordem.status)
    .map(
      (etapa) =>
        `<button data-etapa="${escapar(etapa.valor)}">${escapar(etapa.rotulo)}</button>`,
    )
    .join("");

  alvo.querySelectorAll("[data-etapa]").forEach((botao) => {
    botao.addEventListener("click", () => mudarEtapa(botao.dataset.etapa));
  });
}

const RESPOSTAS = [
  ["OK", "Certo"],
  ["PROBLEMA", "Problema"],
  ["NAO_SE_APLICA", "N/A"],
];

function desenharChecklist(tipo, itens) {
  const alvo = elemento(`checklist-${tipo}`);

  if (!itens.length) {
    alvo.innerHTML = '<p class="fraca">Sem itens.</p>';
    return;
  }

  alvo.innerHTML = itens
    .map(
      (item) => `
      <div class="item" data-item="${item.id}">
        <p>${escapar(item.descricao)}</p>
        <div class="respostas">
          ${RESPOSTAS.map(
            ([valor, texto]) => `
            <button class="resposta ${item.estado === valor ? "escolhida" : ""}"
                    data-estado="${valor}">${texto}</button>`,
          ).join("")}
        </div>
        <input class="observacao" placeholder="Observação"
               value="${escapar(item.observacao)}" />
        <p class="fraca assinatura">${
          item.conferido_em
            ? `${escapar(item.estado_rotulo)}${
                item.por ? ` por ${escapar(item.por)}` : ""
              } em ${dataHora(item.conferido_em)}`
            : ""
        }</p>
      </div>`,
    )
    .join("");

  alvo.querySelectorAll(".item").forEach((caixa) => {
    const itemId = Number(caixa.dataset.item);

    caixa.querySelectorAll("[data-estado]").forEach((botao) => {
      botao.addEventListener("click", () => responder(itemId, botao.dataset.estado, caixa));
    });

    caixa.querySelector(".observacao").addEventListener("change", (evento) => {
      responder(itemId, null, caixa, evento.target.value);
    });
  });
}

// ------------------------------------------------------------------ ações

async function responder(itemId, novoEstado, caixa, observacao) {
  const escolhido =
    novoEstado || caixa.querySelector(".resposta.escolhida")?.dataset.estado || "PENDENTE";

  try {
    const resposta = await enviar(`/checklist/${itemId}`, {
      ordem_id: estado.ordem.id,
      estado: escolhido,
      ...(observacao === undefined ? {} : { observacao }),
    });

    // Atualiza só esta linha: recarregar a tela toda perderia a rolagem.
    caixa.querySelectorAll("[data-estado]").forEach((botao) => {
      botao.classList.toggle("escolhida", botao.dataset.estado === resposta.item.estado);
    });
    caixa.querySelector(".assinatura").textContent = resposta.item.conferido_em
      ? `${resposta.item.estado_rotulo}${
          resposta.item.por ? ` por ${resposta.item.por}` : ""
        } em ${dataHora(resposta.item.conferido_em)}`
      : "";

    avisar("Conferência registrada");
  } catch (falha) {
    avisar(falha.message, true);
  }
}

async function mudarEtapa(status) {
  try {
    estado.ordem = await enviar(`/ordens/${estado.ordem.id}/etapa`, { status });
    desenharOrdem();
    avisar(`Agora: ${estado.ordem.status_rotulo}`);
  } catch (falha) {
    avisar(falha.message, true);
  }
}

async function salvarLaudo() {
  try {
    estado.ordem = await enviar(`/ordens/${estado.ordem.id}/laudo`, {
      laudo: elemento("campo-laudo").value,
      solucao: elemento("campo-solucao").value,
    });
    avisar("Laudo salvo");
  } catch (falha) {
    avisar(falha.message, true);
  }
}

async function salvarOrcamento(reenviar) {
  const reais = Number(elemento("campo-mao-de-obra").value.replace(",", "."));
  if (Number.isNaN(reais) || reais < 0) {
    avisar("Valor inválido", true);
    return;
  }

  try {
    estado.ordem = await enviar(`/ordens/${estado.ordem.id}/orcamento`, {
      valor_servico: Math.round(reais * 100),
      reenviar,
    });
    desenharOrdem();
    avisar(reenviar ? "Orçamento reenviado ao cliente" : "Orçamento salvo");
  } catch (falha) {
    avisar(falha.message, true);
  }
}

async function acrescentarItem() {
  const campo = elemento("novo-item");
  const descricao = campo.value.trim();
  if (!descricao) return;

  try {
    estado.ordem = await enviar(`/ordens/${estado.ordem.id}/checklist`, {
      tipo: "BANCADA",
      descricao,
    });
    campo.value = "";
    desenharOrdem();
    avisar("Item acrescentado");
  } catch (falha) {
    avisar(falha.message, true);
  }
}

// ------------------------------------------------------------------- início

function ligarEventos() {
  elemento("botao-entrar").addEventListener("click", entrar);
  elemento("senha").addEventListener("keydown", (evento) => {
    if (evento.key === "Enter") entrar();
  });

  elemento("botao-sair").addEventListener("click", () => {
    localStorage.removeItem("assistec.senha");
    estado.senha = "";
    mostrarTela("tela-entrada");
  });

  elemento("botao-voltar").addEventListener("click", async () => {
    mostrarTela("tela-lista");
    await carregarLista();
  });

  elemento("botao-atualizar").addEventListener("click", () => abrirOrdem(estado.ordem.id));

  elemento("entrada-foto").addEventListener("change", (evento) => {
    const arquivos = [...evento.target.files];
    if (arquivos.length) {
      enviarFotos(arquivos, evento.target.dataset.momento || "BANCADA");
    }
  });

  document.querySelectorAll(".filtro").forEach((botao) => {
    botao.addEventListener("click", async () => {
      document.querySelectorAll(".filtro").forEach((b) => b.classList.remove("ativo"));
      botao.classList.add("ativo");
      estado.filtro = botao.dataset.filtro;
      await carregarLista();
    });
  });
}

async function iniciar() {
  ligarEventos();

  if (!estado.senha) {
    // Sem senha guardada, tenta assim mesmo: a loja pode estar sem senha.
    try {
      const dados = await carregarSessao();
      estado.etapas = dados.etapas;
    } catch {
      /* segue para a tela de entrada */
    }
    return;
  }

  elemento("senha").value = estado.senha;
  try {
    const dados = await carregarSessao();
    estado.etapas = dados.etapas;
    estado.tecnico = elemento("tecnico").value || estado.tecnico;
    elemento("assinatura-tecnico").textContent = estado.tecnico
      ? `Bancada de ${estado.tecnico}`
      : "";
    mostrarTela("tela-lista");
    await carregarLista();
  } catch {
    /* senha não vale mais: fica na entrada */
  }
}

// As etapas chegam junto com a sessão; começa vazio para não quebrar o desenho.
estado.etapas = [];

iniciar();
