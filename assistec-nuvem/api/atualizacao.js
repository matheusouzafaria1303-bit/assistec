// Entrega o aviso de atualização que o AssisTec Administração publicou.
//
// O servidor não assina nada: a chave privada fica no computador de quem
// vende, e aqui só passa adiante um texto que já veio assinado. Se esta conta
// for invadida, o atacante consegue apagar ou servir lixo — não consegue
// fabricar uma atualização, porque o sistema da loja confere a assinatura
// Ed25519 com a chave pública embutida no próprio executável.
//
// Formato da resposta: o manifesto `AM1.<dados>.<assinatura>`, em texto puro.

import { get } from '@vercel/edge-config';

// Os três programas que recebem atualização. Qualquer outro valor é recusado
// antes de tocar no armazenamento: assim um parâmetro estranho não vira
// consulta a uma chave arbitrária.
const ALVOS = ['sistema', 'balcao', 'admin'];

export default async function handler(request, response) {
  if (request.method !== 'GET') {
    return response.status(405).send('Use GET.');
  }

  const alvo = String(request.query.alvo || 'sistema');
  if (!ALVOS.includes(alvo)) {
    return response.status(400).send(`Alvo desconhecido. Use: ${ALVOS.join(', ')}.`);
  }

  let aviso;
  try {
    aviso = await get(`atualizacao_${alvo}`);
  } catch (erro) {
    // Falha no armazenamento não pode virar um aviso vazio que o sistema da
    // loja interpretaria como "não há versão nova": 503 diz que a resposta
    // não é confiável, e o sistema da loja segue na versão que está.
    return response.status(503).send('Não deu para consultar as atualizações.');
  }

  if (!aviso) {
    return response.status(404).send('Nenhuma atualização publicada para este programa.');
  }

  // Cache curto: publicar uma versão nova precisa chegar às lojas no mesmo
  // dia, e o arquivo é pequeno o bastante para não valer um cache longo.
  response.setHeader('Content-Type', 'text/plain; charset=utf-8');
  response.setHeader('Cache-Control', 'public, max-age=60, s-maxage=300');
  return response.status(200).send(aviso);
}
