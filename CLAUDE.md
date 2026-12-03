# Xereta — De olho na Câmara de Campinas

Site estático de acompanhamento cidadão da Câmara Municipal de Campinas, uma iniciativa da **Minha Campinas**.
Publicado em `xereta.minhacampinas.org` (GitHub Pages, arquivo `CNAME`) e também embutido num iframe do Wix.
Público: cidadãos leigos. Todo o texto do site, do código e dos commits é em **português do Brasil**, em linguagem simples.

## Como o site funciona

Não há framework, bundler nem `npm`. Um robô em Python coleta os dados e gera páginas HTML autossuficientes:

```
API do SAPL + planilha de emendas + pastas orcamento/ e eleicao/
        │  coletar.py
        ▼
modelo.html  ──(troca __DATA__ por um JSON com todos os dados)──►  index.html
```

- **`modelo.html`** é a fonte de verdade da interface: HTML + CSS + JS num arquivo só (~3.500 linhas). **Toda mudança visual ou de comportamento é feita aqui.**
- **`index.html`** (legislatura atual) e **`leg-N.html`** (legislaturas anteriores) são **gerados**. Nunca edite esses arquivos à mão: são enormes (4 MB, com fotos em base64) e o robô sobrescreve tudo.
- Os dados ficam em `<script type="application/json" id="data">` e são lidos com `JSON.parse` em `const D`. No JSON, `</` vira `<\/`.
- **Exceção: a aba Gastos.** Os dados dela não entram no `index.html`. O `gastos.py` gera a pasta `gastos/`, e o `modelo.html` lê esses arquivos com `fetch` quando alguém abre `#gastos`.

```
gastos/brutos/pagamentos-AAAA.csv.gz  ──gastos.py──►  gastos/resumo.json, gastos/forn-AAAA.json, gastos/pag/AAAA/XX.json
```

## Arquivos

| Arquivo | O que é |
|---|---|
| `coletar.py` | Robô: coleta, processa e monta as páginas (`montar()` no fim do arquivo) |
| `modelo.html` | Modelo da página (editar aqui) |
| `index.html`, `leg-18.html` | Páginas geradas (não editar) |
| `leg-18.json.gz` | Coleta bruta guardada da 18ª legislatura, para refazer `leg-18.html` sem coletar de novo |
| `cache_materias.json` | Cache de matérias e autores do SAPL (versionado; o robô atualiza) |
| `legislaturas.json` | Lista do seletor de legislaturas (`n`, `periodo`, `url`). Atualizar ao adicionar uma legislatura |
| `orcamento/AAAA.xls` | RREO do 6º bimestre da Prefeitura (Siconfi), um por ano. Alimenta a aba Orçamento |
| `eleicao/votos-AAAA.csv`, `eleicao/locais-AAAA.csv` | Votos por local (TSE) e coordenadas. Alimentam a aba "Votos de 2024" |
| `gastos.py` | Gera os arquivos da aba Gastos a partir de `gastos/brutos/` |
| `gastos/brutos/pagamentos-AAAA.csv.gz` | Pagamentos da Prefeitura do Portal da Transparência (fase pagamento, desde 2020), um por ano, já ligados à planilha de contratos. Comprimidos: o CSV inteiro tem 480 MB |
| `gastos/resumo.json`, `gastos/forn-AAAA.json`, `gastos/pag/AAAA/XX.json` | Gerados pelo `gastos.py` (não editar). Totais, fornecedores por ano e cada pagamento, separados pelos 2 primeiros dígitos do CNPJ |
| `gastos/inicio.json` | Gerado pelo `gastos.py`. Poucos números por ano (total, nº de pagamentos, nº de fornecedores, 3 maiores áreas) para o destaque da página inicial |
| `Contratos Prefeitura/` | Pasta de trabalho local (planilhas de contratos, CSV completo). Fica fora do Git (`.gitignore`) |
| `logo.png`, `favicon.png`, `apple-touch-icon.png` | Imagens |
| `.github/workflows/main.yml` | Atualização automática: todo dia às 6h e 20h (Brasília), roda `coletar.py` e `--refazer-legs` e faz commit como `robo-xereta` |
| `.github/workflows/legislatura.yml` | Manual: coleta uma legislatura anterior (`--leg N`) |

## Comandos

Dependências: `pip install requests pillow` (o `xlrd` é instalado sozinho quando precisa).

```powershell
python coletar.py                      # coleta tudo na API e gera index.html (demora; faz muitas requisições)
python coletar.py --bruto coleta.json  # gera index.html a partir de uma coleta salva, sem acessar a API
python coletar.py --refazer-legs       # refaz leg-N.html com o modelo.html atual, a partir de leg-N.json.gz
python coletar.py --leg 18             # coleta uma legislatura anterior
python gastos.py --importar "Contratos Prefeitura\pagamentos-2020-2026.csv"  # divide os pagamentos por ano em gastos/brutos/ e gera gastos/
python gastos.py                       # só refaz gastos/ a partir de gastos/brutos/
```

A aba Gastos **não é atualizada pelo robô**: quando houver pagamentos novos, monte o CSV completo (mesmas colunas), rode `gastos.py --importar` e faça commit de `gastos/`. Os arquivos só são regravados quando o conteúdo muda, então os anos fechados não mexem no histórico.

Para testar uma mudança no `modelo.html` sem coletar de novo: `python coletar.py --refazer-legs` (gera `leg-18.html`) ou, se houver um `coleta.json` local, `--bruto coleta.json`. Depois abra o HTML gerado no navegador. Abrindo direto do disco (`file:`), o `fetch('legislaturas.json')` falha e o seletor de legislatura não aparece; para ver tudo, sirva a pasta com `python -m http.server`.

`coleta.json` é gerado a cada coleta e não é versionado.
Neste computador o `git` não está no PATH do PowerShell.

## Fontes de dados

- **SAPL** (`https://sapl.campinas.sp.leg.br/api`): parlamentares, partidos, filiações, mandatos, sessões, pauta, votações, votos, presença, comissões, reuniões, relatorias, matérias. Listas sempre com `o=id` (sem isso a API repete e pula linhas).
- **Emendas parlamentares**: planilha do Google em CSV (`EMENDAS_URL`, pode vir de variável de ambiente). Só entram pagamentos com `VL_PAGO > 0`. CPFs são removidos. Se a planilha falhar, reaproveita as emendas do `index.html` publicado.
- **Orçamento**: RREO do Siconfi em `orcamento/`. IPCA e população em `IPCA_ANO` e `POP_CAMPINAS`. Anos novos são buscados nas APIs do IBGE.
- **Gastos da Prefeitura**: pagamentos do Portal da Transparência (`portal-transparencia.campinas.sp.gov.br`, Despesas, fase pagamento), baixados mês a mês e ligados à planilha de contratos (processo + CNPJ, depois nº do contrato + CNPJ, depois só o processo). Áreas, grupos de gasto (pela natureza da despesa) e origem do dinheiro (4º dígito da fonte) já vêm classificados no CSV. Nomes de quem recebe aparecem como no Portal, que já mascara os CPFs.
- **Eleição**: CSVs do TSE em `eleicao/`. O nome do candidato é ligado ao parlamentar pelo nome completo no SAPL (igual, contido ou parecido).

Classificações feitas no Python e que costumam precisar de ajuste:
- `AREAS_PROJ`: área de cada projeto pela ementa (regex sem acento, a **ordem importa**, a primeira regra que casar vence). O log lista os que caíram em "Outros".
- `ORGAOS_CONHECIDOS` e `AREAS_PALAVRAS`: área de cada órgão nas emendas. O log lista os órgãos em "Outros".

Proteção: se a coleta vier com menos de 100 votações ou menos de 20 parlamentares, o script sai com erro para não publicar uma página quebrada.

## Estrutura do `modelo.html`

- **CSS** no `<head>`: cores como variáveis em `:root`, tema escuro por `prefers-color-scheme` e por `data-theme`, tamanho de texto por `data-texto`. Fontes: Overpass e Jersey 15 (Google Fonts).
- **Navegação por hash** (SPA): `VIEWS` e `rota()`, perto do fim do script. Rotas: `#inicio`, `#votacoes`, `#busca`, `#afinidade`, `#projetos`, `#emendas`, `#orcamento`, `#gastos`, `#presenca`, `#comissoes`, `#vereadores`, `#eleicao`, `#sobre`, mais `#v-ID` (parlamentar), `#s-ID` (sessão) e `#c-ID` (comissão).
- Cada seção tem uma função `viewX()` que escreve HTML em `#app` por template string. Use `esc()` para qualquer texto vindo dos dados.
- Menus: `nav.tabs#menuSec` (topo/lateral) e `nav.botnav` (barra de baixo no celular). As abas Projetos, Emendas, Orçamento e Eleição ficam `hidden` e só aparecem se os dados existirem (`D.PROJ`, `D.EME`, `D.ORC`, `D.ELE`).
- O menu é dividido em grupos: **Câmara** (roxo, `--p1`) e **Prefeitura** (laranja, `--p2`). Cada grupo tem um título `p.mgrupo` (`mg-cam`, `mg-pref`) e os links levam `data-g="cam"` ou `data-g="pref"`. Seção nova: ponha o link no grupo certo. Um grupo sem nenhum link visível tem o título escondido. A página inicial (`viewInicio`) repete os mesmos grupos ("Na Câmara" e "Na Prefeitura") com as mesmas cores, e mostra os destaques de Emendas e de Gastos (este lido de `gastos/inicio.json`).
- Legislatura encerrada (`D.LEG.atual === false`): aparece uma faixa de aviso e não há Orçamento, Gastos, Eleição nem Emendas.
- A aba Gastos (`viewGastos`) fica toda dentro de uma função própria e usa classes com prefixo `g-`, para não esbarrar nos nomes das outras seções. Abrindo do disco (`file:`), ela não carrega: sirva a pasta com `python -m http.server`.
- Mapas: Leaflet carregado sob demanda do jsDelivr.
- Google Analytics (`G-GQW7ZFZRHZ`) só depois do consentimento no aviso. Preferências em `localStorage` (`pa-tema`, `pa-texto`, `xereta-menu`, `xereta-medicao`), sempre com `try/catch`.
- Há código específico para rodar dentro do iframe do Wix (barra de baixo que acompanha a parte visível).

### Chaves do JSON de dados (`D`)

`gerado`, `hoje`, `LEG`, `LEGS`, `res` (resultados), `V` (parlamentares), `S` (sessões), `VT` (votações, em listas posicionais), `NOM` (votos nominais `"idS,idN,..."`), `MAT` (matérias; posição 6 = índice da área), `AREAS_P`, `PROJ`, `COM`, `PRES`, `TIPOS`, `FOTOS`, `REU`, `REL`, `TFIM`, `ORC`, `ELE`, `EME`.
Muitas estruturas são **listas posicionais** para economizar espaço: ao mudar a ordem ou o número de campos em `montar()`, atualize também o JS do `modelo.html`.

## Cuidados ao mudar

- Mudou o formato de algum dado em `coletar.py`? Confira o que o `modelo.html` lê, e lembre que `leg-18.html` é refeito a partir de `leg-18.json.gz` (coleta antiga): o código precisa aceitar coletas antigas (use `R.get(...)`).
- Acessibilidade e celular importam: o site tem `aria-*`, link "Pular para o conteúdo", foco em `#app` ao trocar de rota, `prefers-reduced-motion` e layouts específicos abaixo de 640px. Mantenha esse padrão.
- O repositório é público. Não versione contatos de quem não teve mandato, nem CPFs ou dados pessoais.
- O robô faz commit sozinho duas vezes por dia. Antes de editar, puxe as mudanças (`git pull`) para evitar conflito em `index.html` e `cache_materias.json`.
- Textos para o público: frases curtas, sem jargão, explicando termos legislativos.
