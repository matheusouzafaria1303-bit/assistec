# AssisTec Nuvem

Dois endereços de leitura, para as lojas. Nada mais.

```
GET /api/atualizacao?alvo=sistema|balcao|admin   → AM1.<dados>.<assinatura>
GET /api/licenca/<codigo-da-loja>                → AT1.<dados>.<assinatura>
```

## O que este servidor não faz

**Não assina.** A chave privada que assina licenças e avisos fica no
computador de quem vende, em `%LOCALAPPDATA%\AssisTecAdmin\emissor.chave`, e
nunca sai de lá.

Isso é o que limita o estrago de uma invasão desta conta: quem a tomar pode
apagar o conteúdo ou servir lixo, e as lojas simplesmente não atualizam e
seguem com a licença que já têm. Fabricar uma licença ou uma atualização falsa
exigiria a chave privada, porque o sistema instalado em cada loja confere a
assinatura Ed25519 contra a chave pública embutida no próprio executável.

**Não guarda dado de loja.** Ordem de serviço, venda, cliente e estoque ficam
no SQLite do computador da loja. Aqui só existem textos já assinados.

## Onde o conteúdo fica

Vercel Edge Config, store `assistec`:

| Chave | Conteúdo |
| --- | --- |
| `atualizacao_sistema` | aviso do sistema completo |
| `atualizacao_balcao` | aviso do Balcão |
| `atualizacao_admin` | aviso da Administração |
| `licenca_<codigo>` | licença assinada daquela loja |

Quem escreve é o AssisTec Administração, direto na API da Vercel, com um token
guardado só na máquina dele. Por isso não existe endpoint de escrita aqui: sem
rota de escrita, não há rota de escrita para invadir.

## Os pacotes de atualização

Não ficam aqui. Cada pacote tem cerca de 101 MB, e o limite de arquivo
estático no plano Hobby é 100 MB. Eles vão para o GitHub Releases, e o aviso
publicado aqui aponta para o endereço de lá.

O sistema da loja confere o SHA-256 que vem dentro do aviso assinado antes de
abrir o pacote, então a origem do download não precisa ser confiável.

## Proteção de acesso

A leitura precisa ser pública: é uma loja sem login nenhum que consulta. Por
isso o **Vercel Authentication tem de ficar desligado** neste projeto, em
Settings → Deployment Protection. Com ele ligado, a loja recebe uma página de
login em vez do texto assinado.
