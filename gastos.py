#!/usr/bin/env python3
"""
Gastos da Prefeitura: gera os arquivos da aba "Gastos" do Xereta a partir dos pagamentos do Portal da Transparência.

  python gastos.py --importar pagamentos.csv   divide o CSV de pagamentos (todos os anos, já ligado aos contratos)
                                               em gastos/brutos/pagamentos-AAAA.csv.gz e depois gera os resumos
  python gastos.py                             só gera os resumos, a partir de gastos/brutos/

Saída (lida pelo modelo.html quando alguém abre #gastos; nada disso vai para dentro do index.html):
  gastos/resumo.json          totais por ano, mês, área, tipo de gasto, forma de contratação e origem do dinheiro
  gastos/forn-AAAA.json       quanto cada fornecedor recebeu no ano, por mês, área, tipo e contratação
  gastos/pag/AAAA/XX.json     cada pagamento, separado pelos 2 primeiros dígitos do CNPJ (para a ficha do fornecedor)

Os arquivos só são regravados quando o conteúdo muda: anos fechados não mexem no histórico do Git.
"""
import csv, glob, gzip, io, json, os, re, sys, collections as C
from datetime import datetime

csv.field_size_limit(10**8)
PASTA = 'gastos'
BRUTOS = os.path.join(PASTA, 'brutos')
ORIGEM = {'1': 'Próprios', '2': 'Estado', '3': 'Fundos', '4': 'Previdência', '5': 'União', '7': 'Empréstimos', '8': 'Emendas'}
NOMEADOS = ('Compras, serviços e obras', 'Repasses e parcerias')   # grupos em que o nome de quem recebe aparece
RESUMO_RUIM = re.compile(r'[\d/ .-]+|PROCESSO SEI')                 # "18/10/24822", "PROCESSO SEI": não explicam nada


def log(*a):
    print(datetime.now().strftime('%H:%M:%S'), *a, flush=True)


def grava(caminho, texto):
    """Grava só se mudou. Devolve True se gravou."""
    if os.path.exists(caminho):
        with open(caminho, encoding='utf-8') as f:
            if f.read() == texto:
                return False
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8', newline='\n') as f:
        f.write(texto)
    return True


def importar(arq):
    """Divide o CSV grande em um .csv.gz por ano. gzip com data fixa: o mesmo conteúdo dá sempre os mesmos bytes."""
    with open(arq, encoding='utf-8', newline='') as f:
        r = csv.reader(f)
        cab = next(r)
        i_ano = cab.index('ano')
        anos = C.defaultdict(list)
        for linha in r:
            anos[linha[i_ano]].append(linha)
    for ano, linhas in sorted(anos.items()):
        txt = io.StringIO()
        w = csv.writer(txt, lineterminator='\n')
        w.writerow(cab)
        w.writerows(linhas)
        dados = gzip.compress(txt.getvalue().encode('utf-8'), compresslevel=9, mtime=0)
        destino = os.path.join(BRUTOS, f'pagamentos-{ano}.csv.gz')
        if os.path.exists(destino) and open(destino, 'rb').read() == dados:
            log(f'{destino}: sem mudança ({len(linhas)} pagamentos)')
            continue
        os.makedirs(BRUTOS, exist_ok=True)
        open(destino, 'wb').write(dados)
        log(f'{destino}: {len(linhas)} pagamentos, {len(dados) // 1024} KB')


def linhas():
    for arq in sorted(glob.glob(os.path.join(BRUTOS, 'pagamentos-*.csv.gz'))):
        with gzip.open(arq, 'rt', encoding='utf-8', newline='') as f:
            yield from csv.DictReader(f)


def origem(fonte):
    return ORIGEM.get(fonte[3:4], 'Outros') if len(fonte) > 3 else 'Outros'


def natureza(n):
    return n.split(' - ', 1)[-1].strip()


def gerar():
    if not glob.glob(os.path.join(BRUTOS, 'pagamentos-*.csv.gz')):
        sys.exit(f'Não há pagamentos em {BRUTOS}/. Use: python gastos.py --importar pagamentos.csv')
    # 1ª passada: listas de nomes em ordem alfabética, para os números (índices) não mudarem à toa entre atualizações
    nomes = {k: set() for k in ('SEC', 'GR', 'LI', 'OR', 'NAT')}
    ultima = ''
    for r in linhas():
        nomes['SEC'].add(r['secretaria']); nomes['GR'].add(r['grupo_natureza'])
        nomes['LI'].add(r['grupo_licitacao'] or 'Outros'); nomes['OR'].add(origem(r['fonte']))
        nomes['NAT'].add(natureza(r['natureza'])); ultima = max(ultima, r['data'])
    L = {k: sorted(v) for k, v in nomes.items()}
    I = {k: {n: i for i, n in enumerate(v)} for k, v in L.items()}

    # 2ª passada: somas
    cubo = C.defaultdict(float)                      # (ano, mês, área, tipo, contratação, origem) -> valor
    forn = C.defaultdict(lambda: [0.0, 0, 99, 0])    # (ano, mês, área, tipo, contratação, cnpj) -> [valor, nº, 1º dia, último dia]
    nome, pdf = {}, {}
    resumos = C.defaultdict(C.Counter)               # (ano, cnpj) -> resumo -> valor
    pag = C.defaultdict(list)                        # (ano, lote) -> pagamentos
    total, n = C.Counter(), C.Counter()
    for r in linhas():
        a, m, dia = int(r['ano']), int(r['data'][5:7]), int(r['data'][8:10])
        v = float(r['valor'] or 0)
        s, g, l = I['SEC'][r['secretaria']], I['GR'][r['grupo_natureza']], I['LI'][r['grupo_licitacao'] or 'Outros']
        cubo[(a, m, s, g, l, I['OR'][origem(r['fonte'])])] += v
        total[a] += v; n[a] += 1
        c = r['cnpj']
        if r['grupo_natureza'] not in NOMEADOS or not c:
            continue
        x = forn[(a, m, s, g, l, c)]
        x[0] += v; x[1] += 1; x[2] = min(x[2], dia); x[3] = max(x[3], dia)
        nome.setdefault(c, r['fornecedor'][:90])
        res = (r['resumo'] or '').strip()
        if res and not RESUMO_RUIM.fullmatch(res):
            resumos[(a, c)][res] += v
        if r['ct_arquivo']:
            pdf.setdefault(c, r['ct_arquivo'])
        lote = re.sub(r'\D', '', c)[:2] or '00'
        pag[(a, lote)].append([c, r['data'], round(v, 2), s, l, I['NAT'][natureza(r['natureza'])], r['nota_empenho'],
                               res or (r['objeto'] or '')[:160], r['contrato'] or '', r['ct_arquivo'] or ''])

    js = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':'))
    mudou = 0
    resumo = {'ate': ultima, 'anos': {a: [round(total[a]), n[a]] for a in sorted(total)}, **L,
              'cubo': sorted([list(k) + [round(v)] for k, v in cubo.items() if round(v)])}
    mudou += grava(os.path.join(PASTA, 'resumo.json'), js(resumo))
    # inicio.json: poucos números para o destaque da página inicial (arquivo pequeno, sem precisar baixar o resumo)
    areas = C.defaultdict(C.Counter)
    for (a, m, s, g, l, o), v in cubo.items():
        areas[a][L['SEC'][s]] += v
    nforn = C.Counter(a for a, c in {(k[0], k[5]) for k, x in forn.items() if round(x[0])})   # mesma conta da aba Gastos
    inicio = {'ate': ultima, 'anos': {a: [round(total[a]), n[a], nforn[a], [[s, round(v)] for s, v in areas[a].most_common(3)]] for a in sorted(total)}}
    mudou += grava(os.path.join(PASTA, 'inicio.json'), js(inicio))
    for a in sorted(total):
        F = sorted([list(k[1:]) + [round(x[0]), x[1], x[2], x[3]] for k, x in forn.items() if k[0] == a and round(x[0])])
        cs = sorted({f[4] for f in F})
        info = {c: [nome[c], [t for t, _ in resumos[(a, c)].most_common(10)], pdf.get(c, '')] for c in cs}
        mudou += grava(os.path.join(PASTA, f'forn-{a}.json'), js({'forn': F, 'info': info}))
    for (a, lote), P in sorted(pag.items()):
        P.sort(key=lambda p: (p[0], p[1], -p[2]))
        txt, pdfs = {}, {}
        for p in P:   # textos e links repetidos viram números
            p[7] = txt.setdefault(p[7], len(txt))
            p[9] = pdfs.setdefault(p[9], len(pdfs)) if p[9] else -1
        mudou += grava(os.path.join(PASTA, 'pag', str(a), lote + '.json'), js({'p': P, 'txt': list(txt), 'pdf': list(pdfs)}))
    log(f'Gastos: {sum(n.values())} pagamentos até {ultima}, {len(nome)} fornecedores; {mudou} arquivos atualizados')


if __name__ == '__main__':
    if '--importar' in sys.argv:
        importar(sys.argv[sys.argv.index('--importar') + 1])
    gerar()
