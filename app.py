"""
RVTools VMware Assessment Tool - Dashboard
Sources: vInfo (CPUs + Memory MiB) | vHost (Cores + Memory MiB) | vDatastore
"""
import os, uuid, warnings
warnings.filterwarnings('ignore')

from flask import Flask, render_template, request, jsonify
import pandas as pd

app = Flask(__name__)
app.secret_key = 'rvtools-2025'
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

DATA_STORE = {}  # file_id → {raw, result}

# ---------------------------------------------------------------------------
# Column detection
# ---------------------------------------------------------------------------
ALIASES = {
    # vInfo
    'vm_name':    ['VM', 'Name', 'VM Name', 'Virtual Machine'],
    'powerstate': ['Powerstate', 'Power State', 'Power state'],
    'vcpus':      ['CPUs', 'vCPUs', '# vCPUs', 'CPU'],
    'vm_mem':     ['Memory', 'Memory MB', 'Memory (MB)', 'RAM', 'Mem'],   # MiB
    'vm_dc':      ['Datacenter', 'DC', 'Data Center'],
    'vm_cl':      ['Cluster', 'Cluster Name'],
    'vm_host':    ['Host', 'ESX Host', 'ESXi Host'],
    'template':   ['Template'],
    # vHost
    'host_name':  ['Host', 'ESX Host', 'Host Name'],
    'host_dc':    ['Datacenter', 'DC', 'Data Center'],
    'host_cl':    ['Cluster', 'Cluster Name'],
    'host_cores': ['# Cores', '# CPU Cores', 'Total Cores'],              # raw int
    'host_mem':   ['# Memory', 'Memory', 'Memory MB', 'Total Memory'],    # MiB
    # vDatastore
    'ds_name':    ['Name', 'Datastore Name'],
    'ds_type':    ['Type', 'Datastore Type'],
    'ds_cl':      ['Cluster name', 'Cluster', 'Cluster Name'],
    'ds_cap':     ['Capacity MiB', 'Capacity MB', 'Capacity (MB)'],
    'ds_free':    ['Free MiB', 'Free MB', 'Free Space MB'],
    'ds_use':     ['In Use MiB', 'In Use MB', 'Used MB'],
}

def fc(df, key):
    for name in ALIASES.get(key, []):
        if name in df.columns: return name
    for name in ALIASES.get(key, []):
        for col in df.columns:
            if col.strip().lower() == name.lower(): return col
    return None

def safe_num(val, default=0.0):
    try:
        if pd.isna(val): return default
        return float(val)
    except: return default

def mib_to_tb(mib):
    """MiB → decimal TB  (X × 1.048576 / 1_000_000)"""
    return float(mib) * 1.048576 / 1_000_000

def arch_factor(aa):
    """Active-Active splits capacity 50/50 across sites; otherwise 100%."""
    return 0.5 if aa else 1.0

# ---------------------------------------------------------------------------
# Parse
# ---------------------------------------------------------------------------
def parse_rvtools(filepath):
    xl = pd.ExcelFile(filepath)
    raw = {}
    for sheet in ['vInfo', 'vHost', 'vDatastore']:
        if sheet in xl.sheet_names:
            try:
                df = pd.read_excel(filepath, sheet_name=sheet, header=0)
                df.columns = [str(c).strip() for c in df.columns]
                raw[sheet] = df
            except Exception as e:
                print(f'Warning: {sheet}: {e}')
    return raw

# ---------------------------------------------------------------------------
# Analyse
# ---------------------------------------------------------------------------
def analyse(raw, aa=False):
    # ── vInfo ────────────────────────────────────────────────────────────────
    vms = []
    if 'vInfo' in raw:
        df    = raw['vInfo']
        c_nm  = fc(df, 'vm_name');  c_ps = fc(df, 'powerstate')
        c_cpu = fc(df, 'vcpus');    c_mm = fc(df, 'vm_mem')
        c_dc  = fc(df, 'vm_dc');    c_cl = fc(df, 'vm_cl')
        c_hst = fc(df, 'vm_host');  c_tp = fc(df, 'template')

        for _, r in df.iterrows():
            name = str(r[c_nm]).strip() if c_nm else ''
            if not name or name.lower() == 'nan': continue
            ps  = str(r[c_ps]).lower() if c_ps else ''
            tmpl = str(r[c_tp]).lower() if c_tp else 'false'
            vms.append({
                'name':     name,
                'on':       ('poweredon' in ps or 'powered on' in ps),
                'template': tmpl in ('true', '1', 'yes'),
                'cpus':     int(safe_num(r[c_cpu])) if c_cpu else 0,
                'mem_mib':  safe_num(r[c_mm])       if c_mm  else 0,
                'dc':       str(r[c_dc]).strip()     if c_dc  else 'Unknown',
                'cl':       str(r[c_cl]).strip()     if c_cl  else 'Unknown',
                'host':     str(r[c_hst]).strip()    if c_hst else 'Unknown',
            })

    # ── vHost ────────────────────────────────────────────────────────────────
    hosts = []
    if 'vHost' in raw:
        df    = raw['vHost']
        c_nm  = fc(df, 'host_name'); c_dc = fc(df, 'host_dc')
        c_cl  = fc(df, 'host_cl');   c_co = fc(df, 'host_cores')
        c_mm  = fc(df, 'host_mem')

        for _, r in df.iterrows():
            name = str(r[c_nm]).strip() if c_nm else ''
            if not name or name.lower() == 'nan': continue
            cl = str(r[c_cl]).strip() if c_cl else 'Unknown'
            if cl == 'nan': cl = 'Standalone'
            hosts.append({
                'name':    name,
                'dc':      str(r[c_dc]).strip() if c_dc else 'Unknown',
                'cl':      cl,
                'cores':   int(safe_num(r[c_co])) if c_co else 0,
                'mem_mib': safe_num(r[c_mm])       if c_mm else 0,
            })

    # ── vDatastore ───────────────────────────────────────────────────────────
    cl_to_dc = {h['cl']: h['dc'] for h in hosts}
    datastores = []
    ds_type_map = {}

    if 'vDatastore' in raw:
        df   = raw['vDatastore']
        c_nm = fc(df, 'ds_name'); c_ty = fc(df, 'ds_type')
        c_cl = fc(df, 'ds_cl');   c_ca = fc(df, 'ds_cap')
        c_fr = fc(df, 'ds_free'); c_us = fc(df, 'ds_use')

        for _, r in df.iterrows():
            name = str(r[c_nm]).strip() if c_nm else ''
            if not name or name.lower() == 'nan': continue
            dtype = str(r[c_ty]).strip() if c_ty else 'Unknown'
            cl    = str(r[c_cl]).strip() if c_cl else ''
            if cl == 'nan': cl = ''
            dc    = cl_to_dc.get(cl, 'Unknown')
            cap   = safe_num(r[c_ca]) if c_ca else 0
            free  = safe_num(r[c_fr]) if c_fr else 0
            use   = safe_num(r[c_us]) if c_us else cap - free
            pct   = round(use / cap * 100, 1) if cap > 0 else 0

            datastores.append({'name': name, 'type': dtype, 'dc': dc, 'cl': cl,
                               'cap_mib': cap, 'use_mib': use, 'free_mib': free, 'used_pct': pct})

            t = ds_type_map.setdefault(dtype, {'cap': 0, 'use': 0, 'free': 0, 'n': 0})
            t['cap'] += cap; t['use'] += use; t['free'] += free; t['n'] += 1

    # Finalise ds_by_type
    ds_by_type = {}
    for dtype, v in ds_type_map.items():
        cap = v['cap']
        ds_by_type[dtype] = {
            'count': v['n'],
            'cap_mib': cap,  'use_mib': v['use'],  'free_mib': v['free'],
            'cap_tb':  round(mib_to_tb(cap), 2),
            'use_tb':  round(mib_to_tb(v['use']), 2),
            'free_tb': round(mib_to_tb(v['free']), 2),
            'used_pct': round(v['use'] / cap * 100, 1) if cap else 0,
        }

    # ── Group hosts by cluster → apply arch factor per cluster ───────────────
    f = arch_factor(aa)   # global factor: 0.5 (AA) or 1.0 (normal)
    cl_hosts = {}
    for h in hosts:
        cl_hosts.setdefault(h['cl'], []).append(h)

    by_cl = {}
    for cl, hl in cl_hosts.items():
        n  = len(hl)
        dc = hl[0]['dc']
        raw_cores = sum(h['cores']   for h in hl)
        raw_mem   = sum(h['mem_mib'] for h in hl)
        by_cl[cl] = {
            'dc': dc, 'n_hosts': n,
            'factor_pct': round(f * 100, 1),
            'raw_cores': raw_cores,   'eff_cores':      round(raw_cores * f, 1),
            'vcpu_cap':  round(raw_cores * f * 4, 1),   # 1:4 vCPU overcommit capacity
            'raw_mem_mib': raw_mem,   'eff_mem_mib': raw_mem * f,
            'raw_mem_tb':  round(mib_to_tb(raw_mem), 3),
            'eff_mem_tb':  round(mib_to_tb(raw_mem * f), 3),
        }

    # ── Aggregate DCs (sum of per-cluster effectives) ────────────────────────
    by_dc = {}
    for cl, g in by_cl.items():
        d = by_dc.setdefault(g['dc'], {
            'n_hosts': 0, 'n_clusters': 0,
            'raw_cores': 0, 'eff_cores': 0.0, 'vcpu_cap': 0.0,
            'raw_mem_mib': 0, 'eff_mem_mib': 0.0,
        })
        d['n_hosts']     += g['n_hosts'];     d['n_clusters']  += 1
        d['raw_cores']   += g['raw_cores'];   d['eff_cores']   += g['eff_cores']
        d['vcpu_cap']    += g['vcpu_cap']
        d['raw_mem_mib'] += g['raw_mem_mib']; d['eff_mem_mib'] += g['eff_mem_mib']

    for dc, d in by_dc.items():
        d['raw_mem_tb'] = round(mib_to_tb(d['raw_mem_mib']), 3)
        d['eff_mem_tb'] = round(mib_to_tb(d['eff_mem_mib']), 3)
        d['eff_cores']  = round(d['eff_cores'], 1)
        d['vcpu_cap']   = round(d['vcpu_cap'], 1)

    # ── Per-host view ────────────────────────────────────────────────────────
    by_host = {h['name']: {
        'dc': h['dc'], 'cl': h['cl'],
        'cores': h['cores'],
        'vcpu_cap': h['cores'] * 4,            # 1:4 vCPU capacity per host
        'mem_mib': h['mem_mib'],
        'mem_tb': round(mib_to_tb(h['mem_mib']), 3),
    } for h in hosts}

    # ── VM aggregates by DC, Cluster, Host (ALL rows, no filtering) ──────────
    vm_by = {'dc': {}, 'cl': {}, 'host': {}}
    for v in vms:
        for gk, gval in [('dc', v['dc']), ('cl', v['cl']), ('host', v['host'])]:
            g = vm_by[gk].setdefault(gval, {
                'total': 0, 'on': 0,
                'total_vcpu': 0, 'on_vcpu': 0,
                'total_mem_mib': 0, 'on_mem_mib': 0,
            })
            g['total']         += 1
            g['total_vcpu']    += v['cpus']
            g['total_mem_mib'] += v['mem_mib']
            if v['on']:
                g['on']         += 1
                g['on_vcpu']    += v['cpus']
                g['on_mem_mib'] += v['mem_mib']

    # ── Overall summary ──────────────────────────────────────────────────────
    powered_on = [v for v in vms if v['on']]

    tot_pcores   = sum(h['cores']   for h in hosts)
    tot_pmem_mib = sum(h['mem_mib'] for h in hosts)
    eff_pcores   = sum(g['eff_cores']   for g in by_cl.values())
    eff_pmem_mib = sum(g['eff_mem_mib'] for g in by_cl.values())

    on_vcpus    = sum(v['cpus']    for v in vms)   # ALL rows
    on_vmem_mib = sum(v['mem_mib'] for v in vms)   # ALL rows

    summary = {
        'arch': 'aa50' if aa else 'aa100',
        # VM counts
        'total_vms':      len(vms),
        'powered_on_vms': len(powered_on),
        'templates':      sum(1 for v in vms if v['template']),
        # CPU (vInfo + vHost) — capacity = eff_pcores × 4 (1:4 overcommit ratio)
        'on_vcpus':    on_vcpus,
        'tot_pcores':  tot_pcores,
        'eff_pcores':  round(eff_pcores, 1),
        'vcpu_cap':    round(eff_pcores * 4, 1),             # vCPU capacity at 1:4
        'cpu_ratio':   round(on_vcpus / tot_pcores, 2)       if tot_pcores   else 0,
        'cpu_eff_pct': round(on_vcpus / (eff_pcores * 4) * 100, 1) if eff_pcores else 0,
        # Memory: vInfo (MiB → /1024 → GiB) | vHost (MiB → ×1.048576/1e6 → decimal TB)
        'on_vmem_mib':   on_vmem_mib,
        'on_vmem_gib':   round(on_vmem_mib / 1024, 1),
        'on_vmem_tb':    round(mib_to_tb(on_vmem_mib), 2),
        'tot_pmem_mib':  tot_pmem_mib,
        'tot_pmem_tb':   round(mib_to_tb(tot_pmem_mib), 2),
        'eff_pmem_mib':  eff_pmem_mib,
        'eff_pmem_tb':   round(mib_to_tb(eff_pmem_mib), 2),
        'mem_ratio':     round(on_vmem_mib / eff_pmem_mib, 3) if eff_pmem_mib else 0,
        'mem_eff_pct':   round(on_vmem_mib / eff_pmem_mib * 100, 1) if eff_pmem_mib else 0,
        # Infrastructure
        'total_hosts':  len(hosts),
        'num_clusters': len(by_cl),
        'num_dcs':      len(by_dc),
        # Storage
        'total_ds':    len(datastores),
        'tot_cap_tb':  round(mib_to_tb(sum(d['cap_mib'] for d in datastores)), 2),
        'tot_use_tb':  round(mib_to_tb(sum(d['use_mib'] for d in datastores)), 2),
        'tot_free_tb': round(mib_to_tb(sum(d['free_mib'] for d in datastores)), 2),
    }

    # ── Datastore aggregates by DC and Cluster ───────────────────────────────
    ds_by_dc = {}
    ds_by_cl = {}
    for d in datastores:
        for grp, key in [(ds_by_dc, d['dc']), (ds_by_cl, d['cl'])]:
            if not key: continue
            g = grp.setdefault(key, {'cap_mib': 0, 'use_mib': 0, 'free_mib': 0})
            g['cap_mib']  += d['cap_mib']
            g['use_mib']  += d['use_mib']
            g['free_mib'] += d['free_mib']
    for grp in [ds_by_dc, ds_by_cl]:
        for key, g in grp.items():
            cap = g['cap_mib']
            g['cap_tb']   = round(mib_to_tb(cap), 2)
            g['use_tb']   = round(mib_to_tb(g['use_mib']), 2)
            g['free_tb']  = round(mib_to_tb(g['free_mib']), 2)
            g['used_pct'] = round(g['use_mib'] / cap * 100, 1) if cap else 0

    return {
        'summary':    summary,
        'by_dc':      by_dc,
        'by_cl':      by_cl,
        'by_host':    by_host,
        'vm_by_dc':   vm_by['dc'],
        'vm_by_cl':   vm_by['cl'],
        'vm_by_host': vm_by['host'],
        'ds_by_type': ds_by_type,
        'ds_by_dc':   ds_by_dc,
        'ds_by_cl':   ds_by_cl,
    }

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    f = request.files['file']
    if not f.filename.endswith(('.xlsx', '.xls')):
        return jsonify({'error': 'Upload .xlsx or .xls'}), 400

    fid  = str(uuid.uuid4())
    path = os.path.join(app.config['UPLOAD_FOLDER'], f'{fid}.xlsx')
    f.save(path)

    try:
        raw    = parse_rvtools(path)
        result = analyse(raw, aa=False)
        DATA_STORE[fid] = {'raw': raw}
        return jsonify({'file_id': fid, **result})
    except Exception as e:
        import traceback
        return jsonify({'error': str(e), 'trace': traceback.format_exc()}), 500

@app.route('/api/analyse', methods=['POST'])
def reanalyse():
    data = request.json or {}
    fid  = data.get('file_id')
    aa   = bool(data.get('aa', False))
    if not fid or fid not in DATA_STORE:
        return jsonify({'error': 'No data'}), 400
    result = analyse(DATA_STORE[fid]['raw'], aa=aa)
    return jsonify(result)

if __name__ == '__main__':
    print('=' * 60)
    print('  RVTools VMware Assessment Tool')
    print('  http://localhost:5000')
    print('=' * 60)
    app.run(debug=True, port=5000)
