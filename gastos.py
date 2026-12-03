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
from datetime import datetime, timedelta, timezone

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
    """Todos os pagamentos. Os meses que estão em recentes.csv.gz (buscados agora na API) substituem os dos arquivos por ano."""
    rec = []
    if os.path.exists(RECENTES):
        with gzip.open(RECENTES, 'rt', encoding='utf-8', newline='') as f:
            rec = list(csv.DictReader(f))
    meses_rec = {r['data'][:7] for r in rec}
    for arq in sorted(glob.glob(os.path.join(BRUTOS, 'pagamentos-*.csv.gz'))):
        with gzip.open(arq, 'rt', encoding='utf-8', newline='') as f:
            yield from (r for r in csv.DictReader(f) if r['data'][:7] not in meses_rec)
    yield from rec


# ---------- Atualização automática pela API de Dados Abertos da Prefeitura ----------
# A API devolve as mesmas linhas da consulta de Despesas do Portal (conferido em out/2026: 8.701 pagamentos, mesmo total).
# Ela não traz as colunas que vêm da planilha de contratos nem as nossas classificações: essas são copiadas do histórico.
#   - Meses fechados (até o retrasado) entram nos arquivos por ano, uma vez só.
#   - O mês atual e o anterior ainda mudam: ficam em recentes.csv.gz (fora do Git) e são buscados de novo a cada execução.
#     Assim o robô não regrava 7 MB de .csv.gz duas vezes por dia.
API = 'https://portal-transparencia.campinas.sp.gov.br/index.php'
RECENTES = os.path.join(BRUTOS, 'recentes.csv.gz')
FECHADO = os.path.join(BRUTOS, 'fechado.json')   # {"fechado_ate": "AAAA-MM"}: até esse mês, os arquivos por ano estão completos
DA_API = {   # coluna do CSV <- campo da API
    'orgao': 'UnidadeGestoraDESC', 'unidade_orcamentaria': 'UnidadeOrcamentariaDESC', 'poder': 'poder',
    'natureza': 'NaturezaDESC', 'funcao': 'FuncaoDESC', 'subfuncao': 'SubFuncaoDESC', 'programa': 'ProgramaDESC',
    'acao': 'NomeAcao', 'fonte': 'FonteDetalhadaDESC', 'codigo_estruturado': 'CodigoEstruturado',
    'tipo_licitacao': 'TipoLicitacaoDesc', 'contrato': 'Contrato', 'processo_desc': 'ProcessoDESC',
    'nota_empenho': 'NotaEmpenhoID', 'objeto': 'ObjetoDetalhamento'}
DO_EMPENHO = ('fundamento_legal', 'licitacao', 'contrato2', 'prazo_contratual')   # não vêm na API: copiados do mesmo empenho
LIGACAO = ('vinculo', 'ct_objeto', 'ct_arquivo', 'ct_data', 'ct_tipo', 'ct_valor', 'ct_termo', 'ct_categoria')
GRUPO_NAT = (('31', 'Pessoal e encargos'), ('32', 'Dívida'), ('46', 'Dívida'), ('3390', 'Compras, serviços e obras'),
             ('3391', 'Compras, serviços e obras'), ('4490', 'Compras, serviços e obras'), ('4491', 'Compras, serviços e obras'),
             ('3350', 'Repasses e parcerias'), ('3360', 'Repasses e parcerias'), ('3370', 'Repasses e parcerias'),
             ('3371', 'Repasses e parcerias'), ('4450', 'Repasses e parcerias'))
GRUPO_LIC = ((r'ADES', 'Adesão a ata de outro órgão'), (r'PREG', 'Pregão'), (r'INEXIG', 'Inexigibilidade'),
             (r'DISPENSA', 'Dispensa'), (r'CONV.NIO', 'Convênio / parceria'), (r'N.O SE APLICA', 'Não se aplica'),
             (r'CONCORR|TOMADA|CARTA CONVITE|RDC|CONCURSO', 'Concorrência e outras licitações'),
             (r'COMPRA DIRETA', 'Compra direta (outra)'))
SO_PROCESSO = re.compile(r'[\d/ .-]*|PROCESSO SEI|(SEI\s*)?([A-Z]+\.)?\d{4}\.\d+-\d+', re.I)   # só o nº do processo
PREFIXO = re.compile(r'^(contrata[çc][ãa]o de empresa( especializada)?( (para|em|na|no|de|do|da))?'
                     r'|presta[çc][ãa]o de servi[çc]os? de'
                     r'|registro de pre[çc]os? para (a )?(eventual )?(contrata[çc][ãa]o|aquisi[çc][ãa]o) de)\s+', re.I)
NUM_PROCESSO = re.compile(r'\b[A-Z]{2,8}\.\d{4}\.\d{8}-\d{2}\b')   # PMC.2026.00154985-76, HMMG..., CAMPREV...
CPF = re.compile(r'\b\d{3}\.?\d{3}\.?\d{3}-\d{2}\b')


def mes_seguinte(m):
    a, n = int(m[:4]), int(m[5:7])
    return f'{a + n // 12}-{n % 12 + 1:02d}'


def ler_ano(arq):
    with gzip.open(arq, 'rt', encoding='utf-8', newline='') as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def escrever_csv_gz(destino, cab, linhas_):
    txt = io.StringIO()
    w = csv.DictWriter(txt, cab, lineterminator='\n', extrasaction='ignore')
    w.writeheader()
    w.writerows(linhas_)
    dados = gzip.compress(txt.getvalue().encode('utf-8'), compresslevel=9, mtime=0)
    if os.path.exists(destino) and open(destino, 'rb').read() == dados:
        return False
    open(destino, 'wb').write(dados)
    return True


def baixar_mes(mes):
    """Pagamentos de um mês ('AAAA-MM') na API. Devolve a lista de registros ou levanta erro."""
    import calendar, html, requests
    a, m = int(mes[:4]), int(mes[5:])
    # Defeito da API (dez/2026): pedir só um mês com menos de 31 dias (fev, abr, jun, set, nov) devolve lista vazia.
    # Então pedimos esse mês junto com o seguinte e ficamos só com as datas do mês.
    fim = m if m == 12 or calendar.monthrange(a, m)[1] == 31 else m + 1
    p = {'action': 'ws', 'mode': 'getDespesas', 'ano': a, 'mesinicio': m, 'mestermino': fim, 'tipotr': 'pagamento'}
    for tentativa in range(3):
        try:
            r = requests.get(API, params=p, timeout=300, headers={'User-Agent': 'xereta-robo'})
            r.raise_for_status()
            t = r.content.decode('utf-8', errors='replace')
            t = t[t.find('['):t.rfind(']') + 1]
            try:
                regs = json.loads(t)
            except ValueError:   # um registro quebrado não derruba o mês inteiro
                regs = []
                for x in re.findall(r'\{[^{}]*\}', t):
                    try:
                        regs.append(json.loads(x))
                    except ValueError:
                        log(f'  {mes}: registro malformado ignorado: {x[:120]}')
            regs = [{k: html.unescape(str(v if v is not None else '')).strip() for k, v in x.items()} for x in regs]
            return [x for x in regs if x.get('mesAno', '')[:7] == mes]
        except Exception as e:
            log(f'  {mes}: tentativa {tentativa + 1} falhou: {e}')
    raise RuntimeError(f'API não respondeu para {mes}')


def resumo_portal(objeto):
    """Resumo curto feito da descrição do Portal (quando não há contrato da planilha)."""
    t = re.sub(r'\s+', ' ', objeto or '').strip()
    if not t or SO_PROCESSO.fullmatch(t):
        return ''
    t = NUM_PROCESSO.sub('', t)
    t = CPF.sub('***', t)
    t = re.sub(r'\s*;\s*', ' · ', t)
    t = re.sub(r'\s+', ' ', t).strip(' -·').rstrip('.').strip(' -')
    t = PREFIXO.sub('', t)
    t = t[:1].upper() + t[1:]
    if len(t) > 110:
        t = t[:110].rsplit(' ', 1)[0].rstrip(',;:-') + '…'
    return t


class Memoria:
    """O que já sabemos do histórico: classificações e ligações com a planilha de contratos."""
    def __init__(self):
        self.sec, self.nat, self.lic = {}, {}, {}
        self.emp, self.proc_cnpj, self.ct_cnpj, self.proc = {}, {}, {}, {}
        for r in linhas():
            self.sec[r['orgao']] = r['secretaria']
            self.nat[r['natureza'][:4]] = r['grupo_natureza']
            self.lic[r['tipo_licitacao']] = r['grupo_licitacao']
            ext = {k: r[k] for k in DO_EMPENHO + LIGACAO}
            ext['resumo_ct'] = r['resumo'] if r['objeto_fonte'] == 'contrato (planilha)' else ''
            ext['ligado'] = bool(r['ct_arquivo'] or r['ct_objeto'])
            self.emp[(r['nota_empenho'], r['cnpj'])] = ext
            if ext['ligado']:
                if r['processo_desc']:
                    self.proc_cnpj[(r['processo_desc'], r['cnpj'])] = ext
                    self.proc[r['processo_desc']] = ext
                if r['contrato']:
                    self.ct_cnpj[(r['contrato'], r['cnpj'])] = ext
        self.novos = C.Counter()

    def secretaria(self, orgao):
        if orgao not in self.sec:
            self.novos[f'órgão novo: {orgao}'] += 1
            return orgao.split('-', 1)[-1].strip().title() or 'Outros'
        return self.sec[orgao]

    def grupo_nat(self, nat):
        if nat[:4] in self.nat:
            return self.nat[nat[:4]]
        for pre, g in GRUPO_NAT:
            if nat.startswith(pre):
                return g
        self.novos[f'natureza nova: {nat}'] += 1
        return 'Outros'

    def grupo_lic(self, tipo):
        if tipo in self.lic:
            return self.lic[tipo]
        self.novos[f'tipo de licitação novo: {tipo}'] += 1
        sem = tipo.upper()
        return next((g for pad, g in GRUPO_LIC if re.search(pad, sem)), 'Outros')

    def linha(self, a):
        """Converte um registro da API numa linha do CSV de pagamentos."""
        cnpj, _, nome = a.get('CredorDESCc', '').partition(' - ')
        v = float(a.get('ValorTransacao') or 0)
        r = {k: a.get(c, '') for k, c in DA_API.items()}
        r.update(data=a['mesAno'][:10], ano=a['mesAno'][:4], valor=repr(v),   # mesmo formato da importação: 5864.0
                 cnpj=cnpj.strip(), fornecedor=nome.strip())
        r['contrato'] = '' if r['contrato'] == '-' else r['contrato']
        r['secretaria'] = self.secretaria(r['orgao'])
        r['grupo_natureza'] = self.grupo_nat(r['natureza'])
        r['grupo_licitacao'] = self.grupo_lic(r['tipo_licitacao'])
        mesmo = self.emp.get((r['nota_empenho'], r['cnpj']))
        if mesmo:
            r.update({k: mesmo[k] for k in DO_EMPENHO})
        # Ligação com o contrato: primeiro pelo mesmo empenho; depois na ordem usada na ligação original
        lig = (mesmo if mesmo and mesmo['ligado'] else None) \
            or self.proc_cnpj.get((r['processo_desc'], r['cnpj'])) \
            or self.ct_cnpj.get((r['contrato'], r['cnpj'])) \
            or self.proc.get(r['processo_desc'] or None)
        if lig:
            r.update({k: lig[k] for k in LIGACAO})
        else:
            r['vinculo'] = 'sem contrato na planilha'
        if lig and lig['resumo_ct']:
            r['resumo'], r['objeto_fonte'] = lig['resumo_ct'], 'contrato (planilha)'
        else:
            r['resumo'] = resumo_portal(r['objeto'])
            r['objeto_fonte'] = 'Portal da Transparência' if r['resumo'] else ''
        return r


def atualizar_api(meses=None):
    """Busca os meses na API e grava. Devolve False se algo falhou (aí os arquivos de gastos/ ficam como estavam)."""
    arqs = sorted(glob.glob(os.path.join(BRUTOS, 'pagamentos-*.csv.gz')))
    if not arqs:
        sys.exit(f'Não há pagamentos em {BRUTOS}/. Use antes: python gastos.py --importar pagamentos.csv')
    hoje = datetime.now(timezone.utc) - timedelta(hours=3)   # horário de Brasília
    atual = hoje.strftime('%Y-%m')
    anterior = (hoje.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    por_mes = C.Counter()
    for arq in arqs:
        with gzip.open(arq, 'rt', encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                por_mes[r['data'][:7]] += 1
    fechado = ler_fechado(por_mes)
    if not meses:   # do mês seguinte ao último já fechado até o mês atual
        m, meses = mes_seguinte(fechado), []
        while m <= atual:
            meses.append(m)
            m = mes_seguinte(m)
    mem = Memoria()
    novos = {}
    for m in meses:
        try:
            regs = baixar_mes(m)
        except RuntimeError as e:
            log(f'ERRO: {e}. Nada foi alterado em {PASTA}/.')
            return False
        antes = por_mes.get(m, 0)
        if antes and len(regs) < 0.9 * antes:
            log(f'ERRO: a API devolveu {len(regs)} pagamentos de {m}, mas já temos {antes}. Nada foi alterado.')
            return False
        novos[m] = [mem.linha(a) for a in regs]
        tot = sum(float(r['valor']) for r in novos[m])
        log(f'{m}: {len(regs)} pagamentos, R$ {tot:,.2f}' + (f' (antes: {antes})' if antes else ''))
    for msg, n in mem.novos.most_common():
        log(f'  aviso: {msg} ({n} pagamentos). Confira a classificação.')
    cab = ler_ano(arqs[-1])[0]
    # Meses fechados: entram de vez no arquivo do ano
    for ano in sorted({m[:4] for m in novos if m < anterior}):
        destino = os.path.join(BRUTOS, f'pagamentos-{ano}.csv.gz')
        cab_ano, velhas = ler_ano(destino) if os.path.exists(destino) else (cab, [])
        trocar = {m for m in novos if m[:4] == ano and m < anterior}
        todas = [r for r in velhas if r['data'][:7] not in trocar] + [r for m in sorted(trocar) for r in novos[m]]
        todas.sort(key=lambda r: r['data'][:7])   # estável: dentro do mês, a ordem fica como veio
        if escrever_csv_gz(destino, cab_ano, todas):
            log(f'{destino}: gravado ({len(todas)} pagamentos)')
    feitos = [m for m in novos if m < anterior]
    if feitos and max(feitos) > fechado:
        grava(FECHADO, json.dumps({'fechado_ate': max(feitos)}) + '\n')
    # Mês atual e anterior: só em recentes.csv.gz (fora do Git)
    rec = [r for m in sorted(novos) if m >= anterior for r in novos[m]]
    if rec:
        escrever_csv_gz(RECENTES, cab, rec)
    elif os.path.exists(RECENTES):
        os.remove(RECENTES)
    return True


def ler_fechado(por_mes=None):
    """Último mês guardado de vez nos arquivos por ano (os seguintes são buscados de novo na API)."""
    try:
        with open(FECHADO, encoding='utf-8') as f:
            return json.load(f)['fechado_ate']
    except (OSError, ValueError, KeyError):
        # sem o arquivo: considera fechado o retrasado do último mês guardado (o importado pode estar incompleto)
        ult = max(por_mes) if por_mes else datetime.now().strftime('%Y-%m')
        a, n = int(ult[:4]), int(ult[5:7]) - 2
        return f'{a + (n - 1) // 12}-{(n - 1) % 12 + 1:02d}'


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
        res = CPF.sub('***', (r['resumo'] or '').strip())   # o Portal às vezes escreve o CPF completo na descrição
        if res and not RESUMO_RUIM.fullmatch(res):
            resumos[(a, c)][res] += v
        if r['ct_arquivo']:
            pdf.setdefault(c, r['ct_arquivo'])
        lote = re.sub(r'\D', '', c)[:2] or '00'
        pag[(a, lote)].append([c, r['data'], round(v, 2), s, l, I['NAT'][natureza(r['natureza'])], r['nota_empenho'],
                               res or CPF.sub('***', (r['objeto'] or '')[:160]), r['contrato'] or '', r['ct_arquivo'] or ''])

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
        if os.path.exists(RECENTES):
            os.remove(RECENTES)   # o CSV importado substitui os meses buscados antes
        importar(sys.argv[sys.argv.index('--importar') + 1])
        if os.path.exists(FECHADO):
            os.remove(FECHADO)    # recalculado a partir do último mês importado
    if '--api' in sys.argv:
        meses = [m for m in sys.argv[sys.argv.index('--api') + 1:] if re.fullmatch(r'\d{4}-\d\d', m)]
        if not atualizar_api(meses):
            sys.exit(0)   # sem a API, a aba Gastos fica como estava; o resto do robô segue
    gerar()
