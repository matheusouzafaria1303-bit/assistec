// Entrega a licença assinada de uma loja, pelo código dela.
//
// É o que torna a renovação automática: o vendedor emite no AssisTec
// Administração, publica aqui, e o sistema da loja pega sozinho na próxima
// abertura. A assinatura continua sendo feita no computador de quem vende —
// este servidor só guarda e entrega.
//
// A leitura é aberta de propósito. A licença não é segredo: ela diz o nome da
// loja, o plano e a data de vencimento, e não serve para nada em outra
// instalação quando está presa a uma máquina. Exigir senha aqui só criaria
// mais uma coisa para a loja perder.

import { get } from '@vercel/edge-config';

// O código é gerado por `Repositorio.novo_codigo` como 8 dígitos
// hexadecimais. Conferir o formato antes de consultar evita que um caminho
// qualquer vire chave de busca no armazenamento.
const FORMATO = /^[0-9a-f]{8}$/;

export default async function handler(request, response) {
  if (request.method !== 'GET') {
    return response.status(405).send('Use GET.');
  }

  const codigo = String(request.query.codigo || '').toLowerCase();
  if (!FORMATO.test(codigo)) {
    return response.status(400).send('Código de loja inválido.');
  }

  let licenca;
  try {
    licenca = await get(`licenca_${codigo}`);
  } catch (erro) {
    // Mesma razão do aviso de atualização: resposta vazia seria lida como
    // "não há licença", e a loja não pode ser rebaixada por uma falha nossa.
    return response.status(503).send('Não deu para consultar a licença.');
  }

  if (!licenca) {
    return response.status(404).send('Nenhuma licença publicada para esta loja.');
  }

  // Cache bem curto: uma renovação tem de chegar à loja no dia em que foi
  // emitida, e no vencimento a diferença de uma hora importa.
  response.setHeader('Content-Type', 'text/plain; charset=utf-8');
  response.setHeader('Cache-Control', 'public, max-age=30, s-maxage=60');
  return response.status(200).send(licenca);
}
