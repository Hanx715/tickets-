from flask import Flask, render_template, request, redirect, url_for, Response, jsonify
import sqlite3
from datetime import datetime
import csv, os
from werkzeug.security import generate_password_hash, check_password_hash

# ──────────────────────────────────────────────────────────────────────────────
# Catálogos IT
# ──────────────────────────────────────────────────────────────────────────────
CUBICULOS = [
    'A01','A02','A03','A04','A05','A06','A07','A08','A09','A10','A11','A12','A13','A14','A15','A16',
    'A17','A18','A19','A20','A21','A22','A23','A24','A25','A26','A27','A28','A29','A30','A31','A32',
    'A33','A34','A35','A36','A37','A38','A39','A40','A41','A42','A43','A44','A45','A46','A47','A48',
    'B01','B02','B03','B04','B05','B06','B07','B08','B09','B10','B11','B12','B13','B14','B15','B16',
    'B17','B18','B19','B20','B21','B22',
    'C01','C02','C03','C04','C05','C06','C07','C08','C09','C10','C11','C12','C13','C14','C15','C16',
    'C17','C18','C19','C20','C21','C22',
    'D01','D02','D03','D04','D05','D06','D07','D08','D09','D10','D11','D12','D13','D14','D15','D16',
    'D17','D18','D19','D20','D21',
    'E01','E02','E03','E04','E05','E06','E07','E08','E09','E10','E11','E12','E13','E14','E15','E16',
    'E17','E18','E19','E20','E21','E22',
    'F01','F02','F03','F04','F05','F06','F07','F08','F09','F10',
    'G01','G02','G03','G04','G05','G06','G07','G08','G09','G10',
    'H01','H02','H03','H04','H05','H06','H07','H08','H09','H10',
    'I01','I02','I03','I04','I05','I06','I07','I08','I09','I10',
    'J01','J02','J03','J04','J05','J06','J07','J08','J09','J10',
    'K1','K2','K3','TM Ricky','TM Dany','TM Julio','TM Manuel','TM Nora','TM Masao', 'TM Oscar', 'Back Office LCR',
    'Back Office BTR', 'Contabilidad','reclutamiento','RH','Psicologia','Marketing',
    'Mantenimiento','Ovalle','Training'
]
PROBLEMAS = [
    'Audio','Cableado','Cambio de cubículo','Computadora no enciende','Correo', 'HeadSet', 'Impresora',
    'Inicio de sesion','Instalación de equipo','Live caption','Llamadas cortadas','Logixx',
    'Monitor sin imagen','Mouse','Movimiento agente','No internet','Página congelada',
    'Pagina no carga', 'Pantalla', 'Sheets/Docs','Reloj checador', 'Sistema congelado','Slack','Teclado','Wifi',
    'Ytel congelado','Ytel delay','Ytel Interferencias','Ytel latencia','Ytel login',
    'Ytel logout','Ytel script'
]
TECHNICOS = ['Brayan', 'Hans', 'Diana', 'Ismael']

# Normalización de cubículos (case-insensitive)
CUBICULOS_MAP = {c.lower(): c for c in CUBICULOS}
def canon_cubiculo(name: str):
    if not name:
        return None
    return CUBICULOS_MAP.get(name.strip().lower())

# Password fallback para borrar seleccionados si no hay ajustes
ADMIN_PASS_FALLBACK = os.getenv('ADMIN_PASS', 'cambia-esto')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, 'tickets.db')

app = Flask(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# DB helpers
# ──────────────────────────────────────────────────────────────────────────────
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()

    # IT tickets
    conn.execute('''
        CREATE TABLE IF NOT EXISTS tickets (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            cubiculo      TEXT    NOT NULL,
            problema      TEXT    NOT NULL,
            solucion      TEXT,
            status        TEXT    NOT NULL DEFAULT 'pendiente',
            atendido_por  TEXT,
            hora          TEXT,
            observaciones TEXT
        );
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_ticket_cub_status ON tickets (cubiculo, status)')
    cols_it = [r['name'] for r in conn.execute("PRAGMA table_info(tickets)").fetchall()]
    if 'observaciones' not in cols_it:
        conn.execute("ALTER TABLE tickets ADD COLUMN observaciones TEXT")

    # Ajustes
    conn.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    ''')

    # Nurse tickets
    conn.execute('''
        CREATE TABLE IF NOT EXISTS nurse_tickets (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            agente_num    TEXT    NOT NULL,
            servicio      TEXT    NOT NULL,
            prioridad     TEXT    NOT NULL DEFAULT 'amarillo',
            status        TEXT    NOT NULL DEFAULT 'nuevo',
            atendido_por  TEXT,
            solucion      TEXT,
            hora          TEXT,
            observaciones TEXT
        );
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_nurse_status_prio ON nurse_tickets (status, prioridad, id)')

    conn.commit()
    conn.close()

def get_setting(key: str):
    conn = get_db_connection()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row['value'] if row else None

def set_setting(key: str, value: str):
    conn = get_db_connection()
    conn.execute("REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def verify_admin_password(pwd: str) -> bool:
    hash_in_db = get_setting('admin_pass_hash')
    if hash_in_db:
        return check_password_hash(hash_in_db, pwd or '')
    return (pwd or '') == ADMIN_PASS_FALLBACK

# ──────────────────────────────────────────────────────────────────────────────
# Hooks
# ──────────────────────────────────────────────────────────────────────────────
@app.before_request
def _init():
    init_db()

# ──────────────────────────────────────────────────────────────────────────────
# IT — Formularios y dashboard
# ──────────────────────────────────────────────────────────────────────────────
def query_tickets(status: str, tech: str):
    conn = get_db_connection()
    where, params = [], []
    if status in ('pendiente', 'en progreso', 'resuelto'):
        where.append("status=?"); params.append(status)
    if tech and tech != 'todos':
        where.append("atendido_por=?"); params.append(tech)
    sql = "SELECT * FROM tickets"
    if where: sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC"
    rows = conn.execute(sql, tuple(params)).fetchall()
    conn.close()
    return rows

@app.route('/', methods=['GET', 'POST'])
def submit_ticket():
    if request.method == 'POST':
        cubiculo_in = request.form['cubiculo']
        problema = request.form['problema'].strip()

        cubiculo = canon_cubiculo(cubiculo_in)
        if not cubiculo:
            return redirect(url_for('submit_ticket', message='❌ Cubículo inválido.', category='error'))
        if problema not in PROBLEMAS:
            return redirect(url_for('submit_ticket', message='❌ Problema inválido.', category='error'))

        conn = get_db_connection()
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM tickets WHERE lower(cubiculo)=lower(?) AND status!='resuelto'",
            (cubiculo,)
        ).fetchone()
        if row['cnt'] > 0:
            conn.close()
            return redirect(url_for('submit_ticket',
                message='❌ Ya tienes un ticket pendiente en tu cubículo. Espera a que sea atendido.',
                category='error'))

        hora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute('INSERT INTO tickets (cubiculo, problema, hora) VALUES (?, ?, ?)',
                     (cubiculo, problema, hora))
        conn.commit(); conn.close()
        return redirect(url_for('submit_ticket',
            message='🎫 Ticket generado correctamente', category='success'))

    message  = request.args.get('message')
    category = request.args.get('category', 'success')
    return render_template('form.html',
        message=message, category=category,
        cubiculos=CUBICULOS, problemas=PROBLEMAS)

@app.route('/dashboard')
def dashboard():
    status = request.args.get('status', 'todos')
    tech   = request.args.get('tech', 'todos')
    tickets = query_tickets(status, tech)
    message  = request.args.get('message')
    category = request.args.get('category', 'success')
    return render_template('dashboard.html',
        tickets=tickets, tecnicos=TECHNICOS,
        cubiculos=CUBICULOS, problemas=PROBLEMAS,
        selected_status=status, selected_tech=tech,
        message=message, category=category)

@app.route('/dashboard/table')
def dashboard_table():
    status   = request.args.get('status', 'todos')
    tech     = request.args.get('tech', 'todos')
    since_id = request.args.get('since_id', type=int, default=0)

    conn = get_db_connection()

    where, params = [], []
    if status in ('pendiente', 'en progreso', 'resuelto'):
        where.append("status=?"); params.append(status)
    if tech and tech != 'todos':
        where.append("atendido_por=?"); params.append(tech)
    sql = "SELECT * FROM tickets"
    if where: sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC"
    tickets = conn.execute(sql, tuple(params)).fetchall()
    html = render_template('_tickets_tbody.html', tickets=tickets, tecnicos=TECHNICOS)

    row_max = conn.execute("SELECT MAX(id) AS maxid FROM tickets").fetchone()
    max_id_global = row_max['maxid'] or 0

    pending_ids = [r['id'] for r in conn.execute(
        "SELECT id FROM tickets WHERE status='pendiente'").fetchall()
    ]

    news_rows = conn.execute(
        "SELECT id, cubiculo, problema, hora FROM tickets "
        "WHERE status='pendiente' AND id > ? ORDER BY id DESC",
        (since_id,)
    ).fetchall()
    news = [{'id': r['id'], 'cubiculo': r['cubiculo'], 'problema': r['problema'], 'hora': r['hora']}
            for r in news_rows]

    conn.close()
    return jsonify({
        'html': html,
        'max_id_global': max_id_global,
        'news': news,
        'pending_ids': pending_ids
    })

@app.route('/process/<int:ticket_id>')
def process_ticket(ticket_id):
    conn = get_db_connection()
    conn.execute("UPDATE tickets SET status='en progreso' WHERE id=?", (ticket_id,))
    conn.commit(); conn.close()
    return redirect(url_for('dashboard'))

@app.route('/resolve/<int:ticket_id>', methods=['POST'])
def resolve_ticket(ticket_id):
    tecnico  = request.form['atendido_por'].strip()
    solucion = request.form['solucion'].strip()
    if tecnico not in TECHNICOS:
        return redirect(url_for('dashboard', message='❌ Técnico inválido.', category='error'))
    conn = get_db_connection()
    conn.execute("UPDATE tickets SET solucion=?, status='resuelto', atendido_por=? WHERE id=?",
                 (solucion, tecnico, ticket_id))
    conn.commit(); conn.close()
    return redirect(url_for('dashboard'))

@app.route('/ticket/<int:ticket_id>/edit', methods=['POST'])
def edit_ticket(ticket_id):
    cubiculo_in = request.form.get('cubiculo','')
    problema = request.form.get('problema','').strip()
    status   = request.form.get('status','').strip()
    tecnico  = request.form.get('atendido_por','').strip()
    solucion = request.form.get('solucion','').strip()
    hora_in  = request.form.get('hora','').strip()
    observaciones = request.form.get('observaciones','').strip() or None

    cubiculo = canon_cubiculo(cubiculo_in)
    if not cubiculo:
        return redirect(url_for('dashboard', message='❌ Cubículo inválido.', category='error'))
    if problema not in PROBLEMAS or status not in ('pendiente','en progreso','resuelto'):
        return redirect(url_for('dashboard', message='❌ Datos inválidos en edición.', category='error'))

    if status == 'resuelto':
        if tecnico not in TECHNICOS or not solucion:
            return redirect(url_for('dashboard', message='❌ Para "resuelto" elige técnico y escribe solución.', category='error'))
    else:
        tecnico = None
        solucion = None

    def normalize_hora(s):
        if not s:
            return None
        s = s.replace('T', ' ')
        for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S'):
            try:
                dt = datetime.strptime(s, fmt)
                return dt.strftime('%Y-%m-%d %H:%M:%S')
            except ValueError:
                continue
        return None

    hora_norm = normalize_hora(hora_in)
    conn = get_db_connection()
    if not hora_norm:
        row = conn.execute("SELECT hora FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        if not row:
            conn.close()
            return redirect(url_for('dashboard', message='❌ Ticket no encontrado.', category='error'))
        hora_norm = row['hora']

    conn.execute(
        "UPDATE tickets SET cubiculo=?, problema=?, status=?, atendido_por=?, solucion=?, hora=?, observaciones=? WHERE id=?",
        (cubiculo, problema, status, tecnico, solucion, hora_norm, observaciones, ticket_id)
    )
    conn.commit(); conn.close()
    return redirect(url_for('dashboard', message='✏️ Ticket actualizado.', category='success'))

@app.route('/admin/delete_selected', methods=['POST'])
def admin_delete_selected():
    pwd = request.form.get('password', '')
    confirm = request.form.get('confirm', '')
    ids_str = request.form.get('ids', '').strip()

    if not verify_admin_password(pwd) or confirm != 'ELIMINAR':
        return jsonify({'ok': False, 'error': 'Clave o confirmación incorrecta.'}), 400

    ids = [int(x) for x in ids_str.split(',') if x.isdigit()]
    if not ids:
        return jsonify({'ok': False, 'error': 'Sin IDs válidos.'}), 400

    conn = get_db_connection()
    qmarks = ','.join(['?'] * len(ids))
    conn.execute(f"DELETE FROM tickets WHERE id IN ({qmarks})", ids)
    conn.commit(); conn.close()
    return jsonify({'ok': True, 'deleted': len(ids)})

@app.route('/admin/settings', methods=['GET', 'POST'])
def admin_settings():
    hash_in_db = get_setting('admin_pass_hash')
    if request.method == 'POST':
        current = request.form.get('current', '')
        new     = request.form.get('new', '').strip()
        confirm = request.form.get('confirm', '').strip()
        if not new or len(new) < 4:
            return render_template('admin_settings.html',
                has_hash=bool(hash_in_db), message='❌ La nueva clave debe tener al menos 4 caracteres.', category='error')
        if new != confirm:
            return render_template('admin_settings.html',
                has_hash=bool(hash_in_db), message='❌ Las claves no coinciden.', category='error')
        if hash_in_db and not verify_admin_password(current):
            return render_template('admin_settings.html',
                has_hash=True, message='❌ Clave actual incorrecta.', category='error')
        set_setting('admin_pass_hash', generate_password_hash(new))
        return redirect(url_for('dashboard', message='🔐 Clave actualizada correctamente.', category='success'))
    return render_template('admin_settings.html', has_hash=bool(hash_in_db))

@app.route('/export')
def export_tickets():
    conn = get_db_connection()
    tickets = conn.execute('SELECT * FROM tickets').fetchall()
    conn.close()

    def csv_escape(s):
        if s is None: return ''
        return str(s).replace('"', '""')

    def generate():
        yield '\ufeff'
        yield 'id,cubiculo,problema,solucion,status,atendido_por,hora,observaciones\r\n'
        for t in tickets:
            row = [str(t['id']), csv_escape(t['cubiculo']), csv_escape(t['problema']),
                   csv_escape(t['solucion']), csv_escape(t['status']),
                   csv_escape(t['atendido_por']), csv_escape(t['hora']),
                   csv_escape(t['observaciones'] if 'observaciones' in t.keys() else '')]
            yield ','.join(f'"{c}"' for c in row) + '\r\n'

    return Response(generate(), mimetype='text/csv',
        headers={"Content-Disposition": "attachment; filename=tickets.csv"})

# ──────────────────────────────────────────────────────────────────────────────
# ENFERMERÍA — Catálogos y reglas
# ──────────────────────────────────────────────────────────────────────────────
NURSE_SERVICIOS = [
    # Verde
    'Cefalea leve', 'Dolor muscular', 'Emesis y diarrea sin deshidratación',
    'Enfermedad venérea aguda', 'Tos crónica', 'Signos de infección local',
    'Dolor en el epigastrio', 'Dolor abdominal', 'Faringitis', 'Trauma o lesión menor',
    'Estrés emocional', 'Dolor torácico no sugestivo', 'Quemaduras de 1 grado',
    # Amarillo
    'Cefalea moderada', 'Dolor torácico', 'Asma leve o moderada',
    'Sangrado leve o moderado', 'Síncope', 'Fiebre mayor a 38.5',
    'Reacción alérgica', 'Diabetes descompensada', 'Crisis hipertensiva',
    # Rojo
    'Dificultad respiratoria severa', 'Estado de incontinencia',
    'Ausencia de signos vitales', 'Trauma mayor', 'Hemorragia masiva',
    'Problemas cardiorrespiratorios o neurológicos severos', 'Pérdida de extremidad',
    'Quemaduras de 2 y 3 grado', 'Frialdad generalizada', 'Estado convulsivo',
    'Ingesta de sustancias tóxicas o envenenamiento',
    # Otro
    'Otro'
]
NURSE_PRIORIDADES = ['rojo','amarillo','verde']
NURSE_PERSONAL = ['Perla']

PRIO_MAP = {p.lower(): p for p in NURSE_PRIORIDADES}
def canon_prioridad(s: str):
    return PRIO_MAP.get((s or '').strip().lower())

# Reglas automáticas de prioridad por servicio
SERVICIO_PRIORIDAD = {
    # Verde
    'Cefalea leve': 'verde', 'Dolor muscular': 'verde', 'Emesis y diarrea sin deshidratación': 'verde',
    'Enfermedad venérea aguda': 'verde', 'Tos crónica': 'verde', 'Signos de infección local': 'verde',
    'Dolor en el epigastrio': 'verde', 'Dolor abdominal': 'verde', 'Faringitis': 'verde', 'Trauma o lesión menor': 'verde',
    'Estrés emocional': 'verde', 'Dolor torácico no sugestivo': 'verde', 'Quemaduras de 1 grado': 'verde',
    # Amarillo
    'Cefalea moderada': 'amarillo', 'Dolor torácico': 'amarillo', 'Asma leve o moderada': 'amarillo',
    'Sangrado leve o moderado': 'amarillo', 'Síncope': 'amarillo', 'Fiebre mayor a 38.5': 'amarillo',
    'Reacción alérgica': 'amarillo', 'Diabetes descompensada': 'amarillo', 'Crisis hipertensiva': 'amarillo',
    # Rojo
    'Dificultad respiratoria severa': 'rojo', 'Estado de incontinencia': 'rojo',
    'Ausencia de signos vitales': 'rojo', 'Trauma mayor': 'rojo', 'Hemorragia masiva': 'rojo',
    'Problemas cardiorrespiratorios o neurológicos severos': 'rojo', 'Pérdida de extremidad': 'rojo',
    'Quemaduras de 2 y 3 grado': 'rojo', 'Frialdad generalizada': 'rojo', 'Estado convulsivo': 'rojo',
    'Ingesta de sustancias tóxicas o envenenamiento': 'rojo',
    # Default
    'Otro': 'verde',
}

# ──────────────────────────────────────────────────────────────────────────────
# ENFERMERÍA — Dashboard y API
# ──────────────────────────────────────────────────────────────────────────────
@app.route('/nurse')
@app.route('/enfermeria')
def nurse_dashboard_mock():
    # El tbody se llena vía /nurse/table
    return render_template(
        'Enfermeria.html',
        tickets=[],
        servicios=NURSE_SERVICIOS,
        prioridades=NURSE_PRIORIDADES,
        personal=NURSE_PERSONAL,
        selected_status='todos',
        selected_prio='todas',
        selected_personal='todos',
        message=None,
        category='success'
    )

@app.route('/nurse/table')
def nurse_table():
    """
    Devuelve:
      - html: <tbody> de enfermería según filtros
      - max_id_global: mayor ID global
      - news: solicitudes NUEVAS con id > since_id
      - pending_ids: IDs en 'nuevo'
    Filtros (alias tolerados):
      status=todos|nuevo|en curso|resuelto|cerrado
      prio=todas|rojo|naranja|amarillo|verde
      svc|service=<servicio>|todos
      staff|tech=<nombre>|todos
      since_id=<int>
    """
    status   = (request.args.get('status')   or 'todos').strip().lower()
    prio     = (request.args.get('prio')     or 'todas').strip().lower()
    svc      = (request.args.get('svc')      or request.args.get('service') or 'todos').strip()
    staff    = (request.args.get('staff')    or request.args.get('tech')    or 'todos').strip()
    since_id = request.args.get('since_id', type=int, default=0)

    where, params = [], []

    if status in ('nuevo', 'en curso', 'resuelto', 'cerrado'):
        where.append("status=?"); params.append(status)

    if prio in NURSE_PRIORIDADES:
        where.append("lower(prioridad)=?"); params.append(prio)

    if svc and svc != 'todos':
        where.append("servicio=?"); params.append(svc)

    if staff and staff != 'todos':
        where.append("atendido_por=?"); params.append(staff)

    # ── Orden deseado:
    #   1) Estado: nuevo (1), en curso (2), resuelto (3), cerrado (4)
    #   2) Prioridad: rojo (1), amarillo (2), verde (3)
    #   3) Antigüedad: id ASC
    status_order = (
        "CASE status "
        "WHEN 'nuevo' THEN 1 "
        "WHEN 'en curso' THEN 2 "
        "WHEN 'resuelto' THEN 3 "
        "ELSE 4 END"
    )
    prio_order = (
        "CASE lower(prioridad) "
        "WHEN 'rojo' THEN 1 "
        "WHEN 'amarillo' THEN 2 "
        "ELSE 3 END"
    )

    sql = "SELECT * FROM nurse_tickets"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {status_order}, {prio_order}, id ASC"

    conn = get_db_connection()
    rows = conn.execute(sql, tuple(params)).fetchall()
    html = render_template('_nurse_tbody.html', rows=rows)

    row_max = conn.execute("SELECT MAX(id) AS maxid FROM nurse_tickets").fetchone()
    max_id_global = row_max['maxid'] or 0

    pending_ids = [r['id'] for r in conn.execute(
        "SELECT id FROM nurse_tickets WHERE status='nuevo'").fetchall()
    ]

    news_rows = conn.execute(
        "SELECT id, agente_num, servicio, hora, prioridad "
        "FROM nurse_tickets WHERE status='nuevo' AND id > ? ORDER BY id ASC",
        (since_id,)
    ).fetchall()
    news = [
        {'id': r['id'], 'agente_num': r['agente_num'], 'servicio': r['servicio'],
         'hora': r['hora'], 'prioridad': r['prioridad']}
        for r in news_rows
    ]

    conn.close()
    return jsonify({
        'html': html,
        'max_id_global': max_id_global,
        'news': news,
        'pending_ids': pending_ids
    })

@app.route('/nurse/admin/delete_selected', methods=['POST'])
def nurse_admin_delete_selected():
    pwd = request.form.get('password', '')
    ids_str = request.form.get('ids', '').strip()

    if pwd != '3e2w1q':
        return jsonify({'ok': False, 'error': 'Clave incorrecta.'}), 400

    ids = [int(x) for x in ids_str.split(',') if x.isdigit()]
    if not ids:
        return jsonify({'ok': False, 'error': 'Sin IDs válidos.'}), 400

    conn = get_db_connection()
    qmarks = ','.join(['?'] * len(ids))
    conn.execute(f"DELETE FROM nurse_tickets WHERE id IN ({qmarks})", ids)
    conn.commit(); conn.close()
    return jsonify({'ok': True, 'deleted': len(ids)})


# AJAX: Tomar sin recargar ni navegar (evita “borrado” temporal de tabla)
@app.route('/nurse/api/process/<int:tid>', methods=['POST'])
def nurse_api_process(tid):
    conn = get_db_connection()
    cur = conn.execute("UPDATE nurse_tickets SET status='en curso' WHERE id=?", (tid,))
    conn.commit()
    ok = (cur.rowcount > 0)
    conn.close()
    if not ok:
        return jsonify({'ok': False, 'error': 'Solicitud no encontrada'}), 404
    return jsonify({'ok': True})

# (Opcional) versión con redirect por si navegas vía link
@app.route('/nurse/process/<int:tid>')
def nurse_process(tid):
    conn = get_db_connection()
    conn.execute("UPDATE nurse_tickets SET status='en curso' WHERE id=?", (tid,))
    conn.commit(); conn.close()
    return redirect(url_for('nurse_dashboard_mock'))

@app.route('/nurse/resolve/<int:tid>', methods=['POST'])
def nurse_resolve(tid):
    atendido = (request.form.get('atendido_por') or '').strip()
    solucion = (request.form.get('solucion') or '').strip()
    if atendido not in NURSE_PERSONAL or not solucion:
        return redirect(url_for('nurse_dashboard_mock', message='❌ Completa "Atendido por" y "Resultado".', category='error'))
    conn = get_db_connection()
    conn.execute("UPDATE nurse_tickets SET status='resuelto', atendido_por=?, solucion=? WHERE id=?",
                 (atendido, solucion, tid))
    conn.commit(); conn.close()
    return redirect(url_for('nurse_dashboard_mock'))

@app.route('/nurse/edit/<int:tid>', methods=['POST'])
def nurse_edit(tid):
    agente    = (request.form.get('agente_num') or '').strip()
    servicio  = (request.form.get('servicio') or '').strip()
    prioridad = canon_prioridad(request.form.get('prioridad'))
    status    = (request.form.get('status') or '').strip()
    atendido  = (request.form.get('atendido_por') or '').strip() or None
    solucion  = (request.form.get('solucion') or '').strip() or None
    hora_in   = (request.form.get('hora') or '').strip()
    obs       = (request.form.get('observaciones') or '').strip() or None

    if not agente:
        return redirect(url_for('nurse_dashboard_mock', message='❌ Agente inválido.', category='error'))
    if servicio not in NURSE_SERVICIOS:
        return redirect(url_for('nurse_dashboard_mock', message='❌ Servicio inválido.', category='error'))
    if not prioridad:
        return redirect(url_for('nurse_dashboard_mock', message='❌ Prioridad inválida.', category='error'))
    if status not in ('nuevo','en curso','resuelto','cerrado'):
        return redirect(url_for('nurse_dashboard_mock', message='❌ Estado inválido.', category='error'))
    if status == 'resuelto' and (not atendido or not solucion or atendido not in NURSE_PERSONAL):
        return redirect(url_for('nurse_dashboard_mock', message='❌ Para "resuelto" elige personal y escribe resultado.', category='error'))

    def normalize_dt(s):
        if not s: return None
        s = s.replace('T', ' ')
        for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S'):
            try:
                return datetime.strptime(s, fmt).strftime('%Y-%m-%d %H:%M:%S')
            except ValueError:
                continue
        return None

    conn = get_db_connection()
    hora_norm = normalize_dt(hora_in)
    if not hora_norm:
        row = conn.execute("SELECT hora FROM nurse_tickets WHERE id=?", (tid,)).fetchone()
        if not row:
            conn.close()
            return redirect(url_for('nurse_dashboard_mock', message='❌ Solicitud no encontrada.', category='error'))
        hora_norm = row['hora']

    if status != 'resuelto':
        atendido, solucion = None, None

    conn.execute("""
        UPDATE nurse_tickets
           SET agente_num=?, servicio=?, prioridad=?, status=?, atendido_por=?, solucion=?, hora=?, observaciones=?
         WHERE id=?
    """, (agente, servicio, prioridad, status, atendido, solucion, hora_norm, obs, tid))
    conn.commit(); conn.close()
    return redirect(url_for('nurse_dashboard_mock', message='✏️ Solicitud actualizada.', category='success'))

@app.route('/nurse/export')
def nurse_export():
    conn = get_db_connection()
    rows = conn.execute('SELECT * FROM nurse_tickets ORDER BY id ASC').fetchall()
    conn.close()

    def csv_escape(s):
        if s is None: return ''
        return str(s).replace('"','""')

    def generate():
        yield '\ufeff'
        yield 'id,agente_num,servicio,prioridad,status,atendido_por,solucion,hora,observaciones\r\n'
        for r in rows:
            vals = [
                str(r['id']), csv_escape(r['agente_num']), csv_escape(r['servicio']),
                csv_escape(r['prioridad']), csv_escape(r['status']),
                csv_escape(r['atendido_por']), csv_escape(r['solucion']),
                csv_escape(r['hora']), csv_escape(r['observaciones'])
            ]
            yield ','.join(f'"{v}"' for v in vals) + '\r\n'

    return Response(generate(), mimetype='text/csv',
        headers={"Content-Disposition": "attachment; filename=nurse_tickets.csv"})

# ──────────────────────────────────────────────────────────────────────────────
# ENFERMERÍA — Formulario público de captura
# ──────────────────────────────────────────────────────────────────────────────
@app.route('/nurse/new', methods=['GET', 'POST'])
def nurse_new():
    if request.method == 'POST':
        agente    = (request.form.get('agente_num') or '').strip()
        servicio  = (request.form.get('servicio') or '').strip()
        # Prioridad automática según el servicio (usa tu diccionario SERVICIO_PRIORIDAD)
        prioridad = SERVICIO_PRIORIDAD.get(servicio, 'amarillo')
        obs       = (request.form.get('observaciones') or '').strip() or None

        if not agente:
            return redirect(url_for('nurse_new', message='❌ Agente requerido.', category='error'))
        if servicio not in NURSE_SERVICIOS:
            return redirect(url_for('nurse_new', message='❌ Servicio inválido.', category='error'))

        # Bloquear solicitudes duplicadas abiertas del mismo agente
        conn = get_db_connection()
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM nurse_tickets WHERE agente_num=? AND status IN ('nuevo','en curso')",
            (agente,)
        ).fetchone()
        if row['cnt'] > 0:
            conn.close()
            return redirect(url_for('nurse_new',
                                    message='❌ Ya existe una solicitud abierta para este agente.',
                                    category='error'))

        ahora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute("""
            INSERT INTO nurse_tickets (agente_num, servicio, prioridad, status, hora, observaciones)
            VALUES (?, ?, ?, 'nuevo', ?, ?)
        """, (agente, servicio, prioridad, ahora, obs))
        conn.commit()
        conn.close()

        # Volvemos al mismo formulario (PRG) con mensaje
        return redirect(url_for('nurse_new',
                                message='🩺 Solicitud registrada correctamente.',
                                category='success'))

    # GET -> renderiza el formulario
    return render_template(
        'NurseForm.html',
        servicios=NURSE_SERVICIOS,
        prioridades=NURSE_PRIORIDADES,
        message=request.args.get('message'),
        category=request.args.get('category', 'success')
    )

# ──────────────────────────────────────────────────────────────────────────────
# INICIO — Portada de servicios
# ──────────────────────────────────────────────────────────────────────────────
@app.route('/inicio')
def inicio():
    return render_template('Inicio.html')


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)
