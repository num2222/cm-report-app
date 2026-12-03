"""
CM Daily Report — Flask Full-Stack
Deploy on Render.com with PostgreSQL
"""
import os, io, json
from flask import Flask, request, jsonify, send_file, render_template, session, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from datetime import datetime
from pathlib import Path
import random, string, time

app = Flask(__name__)

DATABASE_URL = os.environ.get('DATABASE_URL', 'sqlite:///cm_local.db')
if DATABASE_URL.startswith('postgres://'):
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql+psycopg2://', 1)
elif DATABASE_URL.startswith('postgresql://') and 'psycopg2' not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg2://', 1)

app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'cm-dev-key-change-in-prod')

# ── Login (รหัสผ่านเดียวร่วมกันทั้งทีม) ─────────────────
APP_PASSWORD = os.environ.get('APP_PASSWORD', 'changeme123')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# อายุ session: ล็อกอินค้างไว้ได้ 30 วัน จะได้ไม่ต้อง login ใหม่บ่อยๆ
app.config['PERMANENT_SESSION_LIFETIME'] = 60 * 60 * 24 * 30

db = SQLAlchemy(app)

def login_required(f):
    """decorator: บังคับให้ login ก่อนเข้าถึง route นี้
    หน้าเว็บ (HTML) → redirect ไปหน้า login
    API (/api/*) → ตอบกลับ 401 JSON แทน เพื่อให้ frontend จัดการต่อได้"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('logged_in'):
            if request.path.startswith('/api/'):
                return jsonify(error='กรุณาเข้าสู่ระบบก่อนใช้งาน'), 401
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return wrapper

class Case(db.Model):
    __tablename__ = 'cases'
    id            = db.Column(db.String(20), primary_key=True)
    area          = db.Column(db.String(10), nullable=False, index=True)
    date          = db.Column(db.String(10), nullable=False, index=True)
    seq           = db.Column(db.String(20))
    job_no        = db.Column(db.String(100))
    sap_no        = db.Column(db.String(100), nullable=True)
    notify_time   = db.Column(db.String(20))
    kpi_val       = db.Column(db.String(50))
    response_time = db.Column(db.String(50))
    std           = db.Column(db.String(5))
    approve_time  = db.Column(db.String(20))
    arrive_time   = db.Column(db.String(20))
    start_time    = db.Column(db.String(20))
    close_time    = db.Column(db.String(20))
    close_date    = db.Column(db.String(10))   # วันที่ปิดงาน (กรณีปิดข้ามวัน)
    location      = db.Column(db.Text)
    problem       = db.Column(db.Text)
    solution      = db.Column(db.Text)
    reporter      = db.Column(db.String(200))
    receiver      = db.Column(db.String(200))
    technician    = db.Column(db.String(200))
    kpi1          = db.Column(db.String(10))
    kpi2          = db.Column(db.String(10))
    kpi3          = db.Column(db.String(10))
    # ── ปิด SAP ──────────────────────────────────────────
    sap_status    = db.Column(db.String(20), default='')
    sap_fail_reason = db.Column(db.Text)
    pending_reason  = db.Column(db.Text)
    work_obstacle   = db.Column(db.Text)   # ปัญหาและอุปสรรคในการทำงาน
    # ── ยกเลิกใบงาน ───────────────────────────────────────
    cancelled     = db.Column(db.Boolean, default=False)
    job_count     = db.Column(db.Integer, default=1)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at    = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'area': self.area, 'date': self.date,
            'seq': self.seq, 'jobNo': self.job_no, 'sapNo': self.sap_no,
            'notifyTime': self.notify_time, 'kpiVal': self.kpi_val,
            'responseTime': self.response_time, 'std': self.std,
            'approveTime': self.approve_time, 'arriveTime': self.arrive_time,
            'startTime': self.start_time, 'closeTime': self.close_time,
            'closeDate': self.close_date or '',
            'location': self.location, 'problem': self.problem,
            'solution': self.solution, 'reporter': self.reporter,
            'receiver': self.receiver, 'technician': self.technician,
            'kpi1': self.kpi1, 'kpi2': self.kpi2, 'kpi3': self.kpi3,
            'sapStatus': self.sap_status or '',
            'sapFailReason': self.sap_fail_reason or '',
            'pendingReason': self.pending_reason or '',
            'workObstacle': self.work_obstacle or '',
            'cancelled': bool(self.cancelled),
            'jobCount': self.job_count if self.job_count is not None else 1,
        }


class PendingCase(db.Model):
    """เคสที่รับมาจาก Line Bot รอการยืนยันก่อนเข้า Case จริง"""
    __tablename__ = 'pending_cases'
    id          = db.Column(db.Integer, primary_key=True, autoincrement=True)
    job_code    = db.Column(db.String(50), index=True)   # เช่น MTB_01
    report_date = db.Column(db.String(10), index=True)   # YYYY-MM-DD
    raw_data    = db.Column(db.Text)                     # JSON ทั้งก้อนจาก Bot
    confirmed   = db.Column(db.Boolean, default=False)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at  = db.Column(db.DateTime, default=datetime.utcnow)

with app.app_context():
    db.create_all()
    # ── Auto-migration: เพิ่ม column ใหม่ในฐานข้อมูลเดิมโดยไม่ลบข้อมูล ──
    new_columns = [
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS sap_status VARCHAR(20) DEFAULT ''",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS sap_fail_reason TEXT",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS pending_reason TEXT",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS work_obstacle TEXT",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS cancelled BOOLEAN DEFAULT FALSE",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS close_date VARCHAR(10)",
        "ALTER TABLE cases ADD COLUMN IF NOT EXISTS job_count INTEGER DEFAULT 1",
        # pending_cases table จะถูกสร้างโดย db.create_all() แต่เผื่อไว้
        """CREATE TABLE IF NOT EXISTS pending_cases (
            id SERIAL PRIMARY KEY,
            job_code VARCHAR(50),
            report_date VARCHAR(10),
            raw_data TEXT,
            confirmed BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW()
        )""",
    ]
    try:
        with db.engine.connect() as conn:
            for sql in new_columns:
                try:
                    conn.execute(db.text(sql))
                except Exception:
                    pass  # column มีอยู่แล้ว
            conn.commit()
    except Exception:
        pass  # SQLite ไม่รองรับ IF NOT EXISTS — ไม่เป็นไร

def gen_id():
    return ''.join(random.choices(string.ascii_lowercase+string.digits, k=8))+str(int(time.time()))[-4:]

def fmt_be(d):
    if not d: return ''
    p = d.split('-')
    return f"{p[2]}/{p[1]}/{str(int(p[0])+543)[-2:]}"

def kpi_sym(v):
    """ใช้ Unicode เครื่องหมายถูก/กากบาทจริง แทนตัวอักษร P/O
    เพื่อให้แสดงผลเหมือนกันทุก cell ไม่ขึ้นกับ font ของ template เดิม"""
    return '✓' if v == 'pass' else ('✗' if v == 'fail' else '')

def _seq_num(c):
    """แปลงค่า seq (ลำดับเคสต่อวัน) เป็นตัวเลขสำหรับ sort"""
    try:
        return int(c.get('seq') or 0)
    except (ValueError, TypeError):
        return 999999

def _is_cancelled(c):
    """เช็คว่าเคสนี้ถูกยกเลิกใบงานหรือไม่"""
    return bool(c.get('cancelled'))

def _kpi1_export(c):
    """KPI1 สำหรับ export Excel:
    - ยกเลิกใบงาน → 'pass' (ผ่านทั้งหมด)
    - มิฉะนั้น → ใช้ค่า kpi1 จริง"""
    if _is_cancelled(c): return 'pass'
    return c.get('kpi1', '')

def _kpi2_export(c):
    """KPI2 สำหรับ export Excel:
    - ยกเลิกใบงาน → 'pass' (ผ่านทั้งหมด)
    - ไม่มีเวลาปิดงาน → fail เสมอ (ยังไม่เสร็จ)
    - มีเวลาปิดงาน → ใช้ค่า kpi2 จริง"""
    if _is_cancelled(c): return 'pass'
    if not c.get('closeTime'): return 'fail'
    return c.get('kpi2', '')

def _kpi3_export(c):
    """KPI3 สำหรับ export Excel:
    - ยกเลิกใบงาน → 'pass' (ผ่านทั้งหมด)
    - มิฉะนั้น → ใช้ค่า kpi3 จริง"""
    if _is_cancelled(c): return 'pass'
    return c.get('kpi3', '')

def _kpi_export(c, key):
    """KPI1/KPI3 สำหรับ export แบบ symbol: ถ้ายกเลิกใบงาน → 'pass'"""
    if _is_cancelled(c): return 'pass'
    return c.get(key, '')

STD_LABELS = {'A':'5-30 นาที','B':'1-3 ชม.','C':'3 ชม.-1 วัน','D':'1-7 วัน','E':'7-14 วัน','F':'1 เดือน'}

# Thai Buddhist Era date format (สำหรับ Excel แสดงวันที่แบบไทย เช่น 27 กรกฎาคม 2569)
THAI_DATE_NUMFMT = '[$-107041E]d\\ mmmm\\ yyyy;@'

def to_thai_date(iso_str):
    """แปลง YYYY-MM-DD → datetime object (ค.ศ.) เพื่อให้ Excel แสดงเป็นวันที่ไทย
    ต้องตั้ง number_format = THAI_DATE_NUMFMT ที่ cell ด้วย"""
    if not iso_str: return None
    try:
        from datetime import date as _date
        parts = iso_str.split('-')
        return _date(int(parts[0]), int(parts[1]), int(parts[2]))
    except Exception:
        return None

# col N: เวลามาตรฐานในรูปแบบ ชม:นาที สำหรับ Excel
STD_HOURS = {'A':'0:30','B':'3:00','C':'24:00','D':'168:00','E':'336:00','F':'720:00'}

# ── KPI คำนวณฝั่ง Server (ใช้ตอน confirm pending case) ─────────────────────
STD_KPI1_MIN = {'A': 30, 'B': 180, 'C': 1440, 'D': 10080, 'E': 20160, 'F': 43200}
STD_KPI2_MIN = {'A': 30, 'B': 180, 'C': 1440, 'D': 10080, 'E': 20160, 'F': 43200}

def _to_min(t: str):
    """'HH:MM' → นาที (int) หรือ None"""
    if not t: return None
    t = t.strip().replace('.', ':')
    parts = t.split(':')
    try:
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return None

def _job_count_from_solution(solution: str) -> int:
    """นับจำนวนหลอดจาก solution: '10หลอด' → 10, ไม่มี → 1"""
    import re
    if not solution: return 1
    m = re.search(r'(\d+)\s*หลอด', solution)
    return max(1, int(m.group(1))) if m else 1

def calc_kpi_server(approve_time, arrive_time, start_time, close_time, std, solution):
    """คำนวณ KPI1 และ KPI2 ฝั่ง Python
    KPI1: เวลาอนุมัติ → เวลาถึงหน้างาน ≤ มาตรฐาน
    KPI2: เวลาเริ่มแก้ไข → เวลาปิดงาน (× jobCount) ≤ มาตรฐาน
    คืน tuple (kpi1, kpi2) เป็น 'pass'/'fail'/None
    """
    std_min = STD_KPI1_MIN.get(std)

    # KPI1
    kpi1 = None
    a = _to_min(approve_time)
    b = _to_min(arrive_time)
    if a is not None and b is not None and std_min is not None:
        diff = b - a if b >= a else b + 1440 - a   # handle overnight
        kpi1 = 'pass' if diff <= std_min else 'fail'

    # KPI2
    kpi2 = None
    s = _to_min(start_time) if start_time else _to_min(arrive_time)
    c = _to_min(close_time)
    if s is not None and c is not None and std_min is not None:
        job_count = _job_count_from_solution(solution)
        diff = c - s if c >= s else c + 1440 - s
        kpi2 = 'pass' if diff <= std_min * job_count else 'fail'

    return kpi1, kpi2

def fmt_response_decimal(raw):
    """แปลงเวลาตอบรับเป็น decimal string: '15นาที' → '0.15', '20นาที' → '0.20'
    ส่งกลับเป็น string เพื่อป้องกัน Excel แปลงเป็น time format อัตโนมัติ"""
    if not raw: return ''
    import re
    cleaned = re.sub(r'นาท[ีิ]\.?|น\.?$', '', str(raw)).strip()
    try:
        val = float(cleaned)
        if val >= 1 and val < 60:
            # 15 → "0.15", 20 → "0.20" (string เพื่อกัน Excel time interpretation)
            return f"0.{int(val):02d}"
        return str(val)
    except:
        return raw

def _trunc(val, max_len):
    """ตัดความยาวสตริงไม่ให้เกิน max_len — ป้องกัน DataError จาก backend
    แม้ frontend parse ผิดพลาด ระบบจะไม่ crash แต่จะตัดข้อมูลส่วนเกินทิ้ง"""
    s = (val or '')
    return s[:max_len] if len(s) > max_len else s

def apply_dict(c, d):
    c.area         = _trunc(d.get('area',''), 10)
    c.date         = _trunc(d.get('date',''), 10)
    c.seq          = _trunc(d.get('seq',''), 20)
    c.job_no       = _trunc(d.get('jobNo',''), 100)
    sap = _trunc(d.get('sapNo','') or '', 100)
    c.sap_no       = sap or None
    c.notify_time  = _trunc(d.get('notifyTime',''), 20)
    c.kpi_val      = _trunc(d.get('kpiVal',''), 50)
    c.response_time= _trunc(d.get('responseTime',''), 50)
    c.std          = _trunc(d.get('std',''), 5)
    c.approve_time = _trunc(d.get('approveTime',''), 20)
    c.arrive_time  = _trunc(d.get('arriveTime',''), 20)
    c.start_time   = _trunc(d.get('startTime','') or d.get('arriveTime',''), 20)
    c.close_time   = _trunc(d.get('closeTime',''), 20)
    c.close_date   = _trunc(d.get('closeDate','') or '', 10) or None
    c.location     = d.get('location','')      # Text column — ไม่จำกัด
    c.problem      = d.get('problem','')        # Text column — ไม่จำกัด
    c.solution     = d.get('solution','')       # Text column — ไม่จำกัด
    c.reporter     = _trunc(d.get('reporter',''), 200)
    c.receiver     = _trunc(d.get('receiver',''), 200)
    c.technician   = _trunc(d.get('technician',''), 200)
    c.kpi1         = d.get('kpi1','')
    c.kpi2         = d.get('kpi2','')
    c.kpi3         = d.get('kpi3','')
    # jobCount: ใช้ค่าที่ส่งมาจาก frontend (แก้ได้อิสระ), fallback=1
    try:    c.job_count = max(1, int(d.get('jobCount', 1) or 1))
    except: c.job_count = 1

    # ── ปิด SAP: auto-set สถานะตามว่ามี SAP No. หรือไม่ ──────
    # ถ้า frontend ส่ง sapStatus มาตรงๆ (กรณีแก้ไขในหน้า "ปิด SAP") ให้ใช้ตามนั้น
    incoming_status = d.get('sapStatus', None)
    if incoming_status is not None:
        c.sap_status = _trunc(incoming_status, 20)
    elif not sap:
        c.sap_status = ''  # ไม่มี SAP No. — ยังไม่เข้าสู่กระบวนการปิด SAP
    elif not c.sap_status:
        c.sap_status = 'pending'  # มี SAP No. แล้ว แต่ยังไม่เคยตั้งสถานะ → รอปิด SAP

    c.sap_fail_reason = d.get('sapFailReason', '') or ''
    c.pending_reason  = d.get('pendingReason', '') or ''
    c.work_obstacle   = d.get('workObstacle', '') or ''
    c.cancelled       = bool(d.get('cancelled', False))
    return c

@app.route('/login', methods=['GET'])
def login_page():
    if session.get('logged_in'):
        return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/api/login', methods=['POST'])
def do_login():
    d = request.get_json(silent=True) or {}
    password = d.get('password', '')
    if password == APP_PASSWORD:
        session.permanent = True
        session['logged_in'] = True
        return jsonify(ok=True)
    return jsonify(error='รหัสผ่านไม่ถูกต้อง'), 401

@app.route('/api/logout', methods=['POST'])
def do_logout():
    session.clear()
    return jsonify(ok=True)

@app.route('/')
@login_required
def index():
    return render_template('index.html')

@app.route('/ping')
def ping():
    try:
        db.session.execute(db.text('SELECT 1'))
        db_url = app.config['SQLALCHEMY_DATABASE_URI']
        db_type = 'postgresql' if 'postgresql' in db_url else 'sqlite (ยังไม่ได้เชื่อม PostgreSQL)'
        db_status = 'connected'
    except Exception as e:
        db_type = 'unknown'
        db_status = f'error: {str(e)}'
    return jsonify(ok=True, db=db_status, db_type=db_type)

@app.route('/debug/db-info')
def debug_db_info():
    """หน้าเช็คสถานะ database แบบละเอียด — เปิดผ่าน browser ได้เลย"""
    db_uri      = app.config['SQLALCHEMY_DATABASE_URI']
    is_postgres = db_uri.startswith('postgresql://')
    is_sqlite   = db_uri.startswith('sqlite://')

    info = {
        'db_type': 'PostgreSQL ✅' if is_postgres else
                   ('SQLite ⚠️ (ข้อมูลจะหายทุกครั้งที่ redeploy/restart)' if is_sqlite else 'Unknown'),
        'database_url_env_set': bool(os.environ.get('DATABASE_URL')),
        'connection_host': '',
        'total_cases': None,
        'sample_case_ids': [],
        'connection_ok': False,
        'error': None
    }

    try:
        if '@' in db_uri:
            info['connection_host'] = db_uri.split('@')[1].split('/')[0]
        else:
            info['connection_host'] = '(local sqlite file)'
    except Exception:
        pass

    try:
        count = Case.query.count()
        info['total_cases']    = count
        info['sample_case_ids']= [c.id for c in Case.query.limit(5).all()]
        info['connection_ok']  = True
    except Exception as e:
        info['error'] = str(e)

    return jsonify(info)

@app.route('/api/cases', methods=['GET'])
@login_required
def get_cases():
    area  = request.args.get('area')
    date  = request.args.get('date')
    month = request.args.get('month')
    q = Case.query
    if area and area != 'ALL': q = q.filter_by(area=area)
    if date:  q = q.filter_by(date=date)
    if month: q = q.filter(Case.date.like(f'{month}%'))
    cases = q.order_by(Case.date.desc(), Case.notify_time).all()
    return jsonify([c.to_dict() for c in cases])

@app.route('/api/cases', methods=['POST'])
@login_required
def add_case():
    d   = request.get_json()
    sap = (d.get('sapNo','') or '').strip()
    job = (d.get('jobNo','') or '').strip()
    if sap and Case.query.filter_by(sap_no=sap).first():
        return jsonify(error=f'SAP No. {sap} มีในฐานข้อมูลแล้ว'), 409
    if job and Case.query.filter_by(job_no=job).first():
        return jsonify(error=f'Job No. {job} มีในฐานข้อมูลแล้ว'), 409
    c   = apply_dict(Case(), d)
    c.id = d.get('id') or gen_id()
    db.session.add(c)
    db.session.commit()
    return jsonify(c.to_dict()), 201

@app.route('/api/cases/<cid>', methods=['PUT'])
@login_required
def update_case(cid):
    c = Case.query.get_or_404(cid)
    d = request.get_json()
    sap = (d.get('sapNo','') or '').strip()
    job = (d.get('jobNo','') or '').strip()
    if sap and sap != c.sap_no:
        dup = Case.query.filter_by(sap_no=sap).first()
        if dup and dup.id != cid:
            return jsonify(error=f'SAP No. {sap} มีในฐานข้อมูลแล้ว'), 409
    if job and job != c.job_no:
        dup = Case.query.filter_by(job_no=job).first()
        if dup and dup.id != cid:
            return jsonify(error=f'Job No. {job} มีในฐานข้อมูลแล้ว'), 409
    apply_dict(c, d)
    c.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(c.to_dict())

@app.route('/api/cases/<cid>', methods=['DELETE'])
@login_required
def delete_case(cid):
    c = Case.query.get_or_404(cid)
    db.session.delete(c)
    db.session.commit()
    return jsonify(ok=True)

@app.route('/api/cases/<cid>/sap', methods=['PUT'])
@login_required
def update_sap(cid):
    """อัปเดตเฉพาะข้อมูล SAP (เลข SAP / สถานะ / เหตุผล) ใช้สำหรับ:
    - เพิ่มเลข SAP ทีหลัง (กรณีเคสที่ไม่มี SAP No. ตอนแรก)
    - เปลี่ยนสถานะ ปิด SAP / ปิด SAP ไม่สำเร็จ"""
    c = Case.query.get_or_404(cid)
    d = request.get_json()

    sap = (d.get('sapNo','') or '').strip()
    if sap and sap != c.sap_no:
        dup = Case.query.filter_by(sap_no=sap).first()
        if dup and dup.id != cid:
            return jsonify(error=f'SAP No. {sap} มีในฐานข้อมูลแล้ว'), 409
        c.sap_no = _trunc(sap, 100)
        # เพิ่ม SAP No. ทีหลัง → เริ่มสถานะเป็น "รอปิด SAP" ถ้ายังไม่เคยตั้งสถานะ
        if not c.sap_status:
            c.sap_status = 'pending'

    if 'sapStatus' in d:
        c.sap_status = _trunc(d.get('sapStatus','') or '', 20)
    if 'sapFailReason' in d:
        c.sap_fail_reason = d.get('sapFailReason','') or ''

    c.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(c.to_dict())

def _write_rows(ws, cases, start_row=8):
    from openpyxl.styles import Font, Alignment
    # ── font หลักสำหรับข้อมูลทั่วไปทุก cell (TH SarabunPSK 12 เสมอ) ────────
    data_font     = Font(name='TH SarabunPSK', size=12)
    # ── font สำหรับ KPI result ✓/✗ (size 14 bold เพื่อให้เครื่องหมายชัด) ──
    kpi_font      = Font(name='TH SarabunPSK', size=10, bold=False, color='000000')  # สีดำ บาง
    kpi_font_fail = Font(name='TH SarabunPSK', size=10, bold=False, color='000000')  # สีดำ บาง
    center = Alignment(horizontal='center', vertical='center')
    wrap   = Alignment(wrap_text=True, vertical='center')
    left   = Alignment(vertical='center')

    def set_cell(ws, r, col, value, font=None, align=None):
        cell = ws.cell(row=r, column=col, value=value)
        # บังคับ font ทุก cell ไม่ให้ inherit จาก template เดิมที่อาจไม่สม่ำเสมอ
        cell.font      = font  or data_font
        cell.alignment = align or left
        return cell

    for i, c in enumerate(cases):
        r   = start_row + i
        std = c.get('std','')
        is_cancelled = c.get('cancelled', False)

        # ── reset row height ให้สม่ำเสมอทุก row ──────────────────────────────
        ws.row_dimensions[r].height = 20

        set_cell(ws, r,  1, c.get('seq') or (i+1),    align=center)
        set_cell(ws, r,  2, c.get('jobNo',''),         align=center)
        set_cell(ws, r,  3, c.get('sapNo',''),         align=center)
        set_cell(ws, r,  4, c.get('notifyTime',''),    align=center)
        # col E = ตำแหน่ง/สถานที่ — ใช้ location อย่างเดียว
        # (location เก็บ "พื้นที่ + บริเวณ" รวมกันไว้แล้ว เช่น "MTB ชั้น 4 ด้านตรวจ...")
        # ไม่ต้องเติม area ซ้ำอีก เพราะ sheet ชื่อ MTB/Z2/FZ/SAT1 บ่งบอก area อยู่แล้ว
        set_cell(ws, r,  5, c.get('location',''),      align=wrap)
        set_cell(ws, r,  6, c.get('problem',''),       align=wrap)
        set_cell(ws, r,  7, c.get('kpiVal',''),        align=center)
        set_cell(ws, r,  8, fmt_response_decimal(c.get('responseTime','')), align=center)
        set_cell(ws, r,  9, c.get('approveTime',''),   align=center)
        set_cell(ws, r, 10, c.get('arriveTime',''),    align=center)

        if is_cancelled:
            set_cell(ws, r, 11, kpi_sym('pass'), font=kpi_font, align=center)  # col K KPI1 ✓
        else:
            kpi1_val = c.get('kpi1')
            set_cell(ws, r, 11, kpi_sym(kpi1_val),
                     font=kpi_font if kpi1_val=='pass' else kpi_font_fail,
                     align=center)

        set_cell(ws, r, 12, c.get('solution',''),      align=wrap)
        set_cell(ws, r, 13, std,                       align=center)
        set_cell(ws, r, 14, STD_HOURS.get(std,''),     align=center)
        set_cell(ws, r, 15, c.get('closeTime',''),     align=center)

        # col Q = หมายเหตุ
        close_date   = c.get('closeDate','')
        obstacle     = c.get('workObstacle','')
        if is_cancelled:
            set_cell(ws, r, 16, kpi_sym('pass'), font=kpi_font, align=center)  # col P KPI2 ✓
            parts = ['ยกเลิกใบงาน']
            if obstacle: parts.append(obstacle)
            set_cell(ws, r, 17, ' / '.join(parts), align=wrap)
        else:
            kpi2_val = _kpi2_export(c)
            set_cell(ws, r, 16, kpi_sym(kpi2_val),
                     font=kpi_font if kpi2_val=='pass' else kpi_font_fail,
                     align=center)
            remark_parts = []
            if close_date and close_date != c.get('date',''):
                remark_parts.append(f'ปิดงานวันที่ {fmt_be(close_date)}')
            if obstacle:
                remark_parts.append(obstacle)
            if remark_parts:
                set_cell(ws, r, 17, ' / '.join(remark_parts), align=wrap)


def _add_logo_to_wb(wb, tmpl_bytes):
    """สกัด Logo จาก template แล้ว re-insert ลงทุก sheet
    ใช้ zipfile อ่านโดยตรงจาก xl/media/ เพราะ openpyxl._data() อาจ fail เงียบๆ"""
    import zipfile
    from openpyxl.drawing.image import Image as XLImage
    try:
        logo_bytes = None
        with zipfile.ZipFile(io.BytesIO(tmpl_bytes), 'r') as zf:
            media = sorted([n for n in zf.namelist() if n.startswith('xl/media/')])
            if not media:
                app.logger.warning("No media files in template — logo skipped")
                return
            logo_bytes = zf.read(media[0])
            app.logger.info(f"Logo extracted via zipfile: {media[0]} ({len(logo_bytes)} bytes)")
        for sn in wb.sheetnames:
            ws = wb[sn]
            ws._images = []
            img = XLImage(io.BytesIO(logo_bytes))
            img.anchor = 'A1'
            img.width  = 520
            img.height = 160
            ws.add_image(img)
    except Exception as e:
        app.logger.warning(f"Logo insert failed: {e}")

@app.route('/api/export/daily', methods=['POST'])
@login_required
def export_daily():
    from openpyxl import load_workbook
    d        = request.get_json()
    date_iso = d.get('date','')
    cases_all= d.get('cases',[])
    tmpl = Path('Template_Daily_Report.xlsx')
    if not tmpl.exists():
        return jsonify(error='ไม่พบ Template_Daily_Report.xlsx'), 500
    wb = load_workbook(io.BytesIO(tmpl.read_bytes()))
    areas = ['MTB','Z2','FZ','SAT1']
    date_be = fmt_be(date_iso)
    area_cases = {}
    for area in areas:
        ws    = wb[area]
        cases = sorted([c for c in cases_all if c.get('area')==area], key=lambda c: _seq_num(c))
        area_cases[area] = cases
        done     = [c for c in cases if c.get('closeTime') or c.get('cancelled')]
        not_done = [c for c in cases if not c.get('closeTime') and not c.get('cancelled')]
        # วันที่แสดงเป็นไทย "27 กรกฎาคม 2569" โดยใช้ datetime + numfmt
        _dt_cell = ws.cell(row=4,column=6)
        _dt_cell.value = to_thai_date(date_iso)
        _dt_cell.number_format = THAI_DATE_NUMFMT
        ws.cell(row=4,column=11).value = len(done)
        ws.cell(row=4,column=16).value = len(not_done)
        _write_rows(ws, cases, start_row=8)
    ws_cm = wb['Daily CM']
    all_c = [c for a in areas for c in area_cases[a]]
    all_d    = [c for c in all_c if c.get('closeTime') or c.get('cancelled')]
    all_nd   = [c for c in all_c if not c.get('closeTime') and not c.get('cancelled')]
    _cm_dt = ws_cm.cell(row=7,column=5)
    _cm_dt.value = to_thai_date(date_iso)
    _cm_dt.number_format = THAI_DATE_NUMFMT
    ws_cm.cell(row=13,column=8).value = len(all_c)
    ws_cm.cell(row=14,column=8).value = len(all_d)
    ws_cm.cell(row=15,column=8).value = len(all_nd)
    for area,(r1,r2,r3) in {'MTB':(19,20,21),'Z2':(23,24,25),'FZ':(27,28,29),'SAT1':(31,32,33)}.items():
        ac=area_cases[area]
        ad=[c for c in ac if c.get('closeTime') or c.get('cancelled')]
        and_=[c for c in ac if not c.get('closeTime') and not c.get('cancelled')]
        ws_cm.cell(row=r1,column=10).value=len(ac)
        ws_cm.cell(row=r2,column=10).value=len(ad)
        ws_cm.cell(row=r3,column=10).value=len(and_)
    # KPI1: ยกเลิกใบงาน = ผ่านทั้งหมด (_kpi1_export จัดการแล้ว)
    k1p=sum(1 for c in all_c if _kpi1_export(c)=='pass')
    k1f=sum(1 for c in all_c if _kpi1_export(c)=='fail')
    # KPI2: ยกเลิกใบงาน = ผ่านทั้งหมด (_kpi2_export จัดการแล้ว)
    k2p=sum(1 for c in all_c if _kpi2_export(c)=='pass')
    k2f=sum(1 for c in all_c if _kpi2_export(c)=='fail')
    # Daily CM: D38=KPI1 pass, D40=KPI1 fail, J38=KPI2 pass, J40=KPI2 fail
    # F38, L38, F40, L40 เป็น formula ใน template คำนวณ % อัตโนมัติ ไม่ต้องเขียน
    ws_cm.cell(row=38,column=4).value=k1p   # D38 KPI1 ผ่าน
    ws_cm.cell(row=40,column=4).value=k1f   # D40 KPI1 ไม่ผ่าน
    ws_cm.cell(row=38,column=10).value=k2p  # J38 KPI2 ผ่าน
    ws_cm.cell(row=40,column=10).value=k2f  # J40 KPI2 ไม่ผ่าน
    _add_logo_to_wb(wb, tmpl.read_bytes())
    out = io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'CM_Daily_{date_iso}.xlsx')

@app.route('/api/export/monthly', methods=['POST'])
@login_required
def export_monthly():
    from openpyxl import load_workbook
    d        = request.get_json()
    month    = d.get('month','')
    cases_all= d.get('cases',[])
    tmpl = Path('Template_Month_Report.xlsx')
    if not tmpl.exists():
        return jsonify(error='ไม่พบ Template_Month_Report.xlsx'), 500
    wb = load_workbook(io.BytesIO(tmpl.read_bytes()))
    yr,mo = month.split('-')
    month_be = f"{mo}/{int(yr)+543}"
    areas = ['MTB','Z2','FZ','SAT1']
    area_cases = {}

    def write_month_rows(ws, cases, is_all_zone=False):
        """เขียนข้อมูลลง sheet
        Area sheets (MTB/Z2/FZ/SAT1) — columns:
          A(1)=No. B(2)=วันที่ C(3)=JobNo D(4)=SapNo E(5)=เวลาแจ้ง
          F(6)=สถานที่ G(7)=ปัญหา H(8)=KPI No. I(9)=เวลามาตรฐาน
          J(10)=เวลาอนุมัติ K(11)=เวลาถึง L(12)=ผล KPI1
          M(13)=การแก้ไข N(14)=KPI No. O(15)=เวลามาตรฐาน P(16)=ปิดงาน
          Q(17)=ผล KPI2 R(18)=ผล KPI3 S(19)=หมายเหตุ
        ALL_ZONE — มี col C=พื้นที่ เพิ่ม ทำให้ทุก col เลื่อน +1 จาก col 3 เป็นต้นไป:
          A(1)=No. B(2)=วันที่ C(3)=พื้นที่ D(4)=JobNo E(5)=SapNo F(6)=เวลาแจ้ง
          G(7)=สถานที่ H(8)=ปัญหา I(9)=KPI No. J(10)=เวลามาตรฐาน
          K(11)=เวลาอนุมัติ L(12)=เวลาถึง M(13)=ผล KPI1
          N(14)=การแก้ไข O(15)=KPI No. P(16)=เวลามาตรฐาน Q(17)=ปิดงาน
          R(18)=ผล KPI2 S(19)=ผล KPI3 T(20)=หมายเหตุ
        """
        from openpyxl.styles import Font, Alignment
        data_font     = Font(name='TH SarabunPSK', size=12)
        kpi_font_pass = Font(name='TH SarabunPSK', size=10, bold=False, color='000000')
        kpi_font_fail = Font(name='TH SarabunPSK', size=10, bold=False, color='000000')
        center = Alignment(horizontal='center', vertical='center')
        wrap   = Alignment(wrap_text=True, vertical='center')

        def set_cell(ws, r, col, value, font=None, align=None):
            cell = ws.cell(row=r, column=col, value=value)
            cell.font      = font  or data_font
            cell.alignment = align or Alignment(vertical='center')

        def set_kpi_cell(ws, r, col, val):
            f = kpi_font_pass if val == 'pass' else kpi_font_fail
            set_cell(ws, r, col, kpi_sym(val), font=f, align=center)

        # offset = 1 สำหรับ ALL_ZONE (มี col พื้นที่ เพิ่ม), 0 สำหรับ area sheets
        o = 1 if is_all_zone else 0

        for i,c in enumerate(cases):
            r=3+i; std=c.get('std','')
            is_cancelled = c.get('cancelled', False)
            close_date   = c.get('closeDate','')
            date_display = fmt_be(c.get('date','')) if c.get('date') else ''
            set_cell(ws, r,  1, c.get('seq') or (i+1))
            set_cell(ws, r,  2, date_display,              align=center)   # B = วันที่
            if is_all_zone:
                set_cell(ws, r,  3, c.get('area',''),      align=center)   # C = พื้นที่ (ALL_ZONE เท่านั้น)
            set_cell(ws, r,  3+o, c.get('jobNo',''))                       # C/D = Job No.
            set_cell(ws, r,  4+o, c.get('sapNo',''))                       # D/E = SAP No.
            set_cell(ws, r,  5+o, c.get('notifyTime',''),  align=center)   # E/F = เวลาแจ้ง
            set_cell(ws, r,  6+o, c.get('location',''),    align=wrap)     # F/G = สถานที่
            set_cell(ws, r,  7+o, c.get('problem',''),     align=wrap)     # G/H = ปัญหา
            set_cell(ws, r,  8+o, c.get('kpiVal',''),      align=center)   # H/I = KPI No.
            set_cell(ws, r,  9+o, fmt_response_decimal(c.get('responseTime','')), align=center)  # เวลามาตรฐาน
            set_cell(ws, r, 10+o, c.get('approveTime',''), align=center)   # เวลาอนุมัติ
            set_cell(ws, r, 11+o, c.get('arriveTime',''),  align=center)   # เวลาถึงหน้างาน
            set_cell(ws, r, 13+o, c.get('solution',''),    align=wrap)     # M/N = การแก้ไข
            set_cell(ws, r, 14+o, std,                     align=center)   # N/O = KPI No. (มาตรฐาน)
            set_cell(ws, r, 15+o, STD_HOURS.get(std,''),   align=center)   # O/P = เวลามาตรฐาน
            set_cell(ws, r, 16+o, c.get('closeTime',''),   align=center)   # P/Q = ปิดงาน
            if is_cancelled:
                set_kpi_cell(ws, r, 12+o, 'pass')   # L/M = ผล KPI1 ✓
                set_kpi_cell(ws, r, 17+o, 'pass')   # Q/R = ผล KPI2 ✓
                set_kpi_cell(ws, r, 18+o, 'pass')   # R/S = ผล KPI3 ✓
                set_cell(ws, r, 19+o, 'ยกเลิกใบงาน')  # S/T = หมายเหตุ
            else:
                set_kpi_cell(ws, r, 12+o, c.get('kpi1'))
                set_kpi_cell(ws, r, 17+o, _kpi2_export(c))
                set_kpi_cell(ws, r, 18+o, c.get('kpi3'))
                if close_date and close_date != c.get('date',''):
                    set_cell(ws, r, 19+o, f'ปิดงานวันที่ {fmt_be(close_date)}')

    for area in areas:
        cases = sorted([c for c in cases_all if c.get('area')==area],
                       key=lambda c:(c.get('date',''), _seq_num(c)))
        area_cases[area] = cases
        write_month_rows(wb[area], cases, is_all_zone=False)

    all_sorted = sorted([c for a in areas for c in area_cases[a]],
                        key=lambda c:(c.get('date',''), c.get('area',''), _seq_num(c)))
    write_month_rows(wb['ALL_ZONE'], all_sorted, is_all_zone=True)

    ws_mc = wb['Month CM']
    ws_mc.cell(row=7,column=5).value = month_be
    all_c = all_sorted; all_d=[c for c in all_c if c.get('closeTime')]

    # MN30-34: รายงานที่เกี่ยวกับเอกสาร — ลงเลข 1 ทุกรายการ (col 13 = M, merged M:N)
    mn_rows = [30, 31, 32, 33, 34]
    mn_val  = 1
    for mn_r in mn_rows:
        ws_mc.cell(row=mn_r, column=13).value = mn_val   # MN30..MN34 = 1

    # H13 = ปริมาณงานทั้งหมด (เคส CM) + MN30-34 (5 รายงาน)
    # H14 = ดำเนินการแก้ไขเสร็จแล้ว + MN30-34 (5 รายงาน ถือว่าเสร็จ)
    mn_total = len(mn_rows) * mn_val   # = 5
    ws_mc.cell(row=13,column=8).value = len(all_c) + mn_total
    ws_mc.cell(row=14,column=8).value = len(all_d) + mn_total
    ws_mc.cell(row=15,column=8).value = len(all_c) - len(all_d)   # ยังไม่เสร็จ ไม่รวม MN

    for area,(r1,r2,r3) in {'MTB':(18,19,20),'Z2':(21,22,23),'FZ':(24,25,26),'SAT1':(27,28,29)}.items():
        ac=area_cases[area]; ad=[c for c in ac if c.get('closeTime')]
        ws_mc.cell(row=r1,column=13).value=len(ac)
        ws_mc.cell(row=r2,column=13).value=len(ad)
        ws_mc.cell(row=r3,column=13).value=len(ac)-len(ad)

    # Q30 = หัวข้อ "การจัดทำรายงานเกินมาตรฐานที่กำหนดหรือไม่"
    # R30 = ค่า (เกิน / ไม่เกิน) default = ไม่เกิน
    # อ่านค่าจาก request หรือ default ไม่เกิน
    report_exceed = d.get('reportExceed', 'ไม่เกิน')   # 'เกิน' หรือ 'ไม่เกิน'
    ws_mc.cell(row=30, column=17).value = 'การจัดทำรายงานเกินมาตรฐานที่กำหนดหรือไม่'
    ws_mc.cell(row=30, column=18).value = report_exceed

    # นับ pass/fail: ค่า '' (ไม่มีข้อมูล/ยังไม่คำนวณ) = fail เพื่อให้ pass+fail == total เสมอ
    k1p=sum(1 for c in all_c if _kpi1_export(c)=='pass')
    k1f=sum(1 for c in all_c if _kpi1_export(c)!='pass')
    k2p=sum(1 for c in all_c if _kpi2_export(c)=='pass')
    k2f=sum(1 for c in all_c if _kpi2_export(c)!='pass')
    k3p=sum(1 for c in all_c if _kpi3_export(c)=='pass')
    k3f=sum(1 for c in all_c if _kpi3_export(c)!='pass')
    k1t=(k1p+k1f) or 1; k2t=(k2p+k2f) or 1; k3t=(k3p+k3f) or 1

    # Month CM KPI summary:
    # H13 = len(all_c) + mn_total (mn_rows = 5 แถว)
    # KPI pass/fail ต้องรวม mn_total ทั้งหมดเพื่อให้ pass+fail == H13 เสมอ
    # ถ้า report_exceed == 'ไม่เกิน' → MN ทั้งหมด pass, ถ้า 'เกิน' → MN ทั้งหมด fail
    mn_kpi_pass = mn_total if report_exceed == 'ไม่เกิน' else 0
    mn_kpi_fail = mn_total if report_exceed == 'เกิน'    else 0

    k1p_r39 = k1p + mn_kpi_pass; k1f_r41 = k1f + mn_kpi_fail
    k2p_r39 = k2p + mn_kpi_pass; k2f_r41 = k2f + mn_kpi_fail
    k3p_r39 = k3p + mn_kpi_pass; k3f_r41 = k3f + mn_kpi_fail
    k1t_adj = (k1p_r39 + k1f_r41) or 1
    k2t_adj = (k2p_r39 + k2f_r41) or 1
    k3t_adj = (k3p_r39 + k3f_r41) or 1

    # Month CM cell addresses ตาม Template จริง:
    # KPI1: C39=pass count, E39=pass%,  C41=fail count, E41=fail%   (ทศนิยม 2 ตำแหน่ง)
    # KPI2: G39=pass count, I39=pass%,  G41=fail count, I41=fail%
    # KPI3: L39=pass count, N39=pass%,  L41=fail count, N41=fail%
    ws_mc.cell(row=39,column=3).value=k1p_r39; ws_mc.cell(row=39,column=5).value=round(k1p_r39/k1t_adj*100,2)  # C39, E39
    ws_mc.cell(row=41,column=3).value=k1f_r41; ws_mc.cell(row=41,column=5).value=round(k1f_r41/k1t_adj*100,2)  # C41, E41
    ws_mc.cell(row=39,column=7).value=k2p_r39; ws_mc.cell(row=39,column=9).value=round(k2p_r39/k2t_adj*100,2)  # G39, I39
    ws_mc.cell(row=41,column=7).value=k2f_r41; ws_mc.cell(row=41,column=9).value=round(k2f_r41/k2t_adj*100,2)  # G41, I41
    ws_mc.cell(row=39,column=12).value=k3p_r39;ws_mc.cell(row=39,column=14).value=round(k3p_r39/k3t_adj*100,2) # L39, N39
    ws_mc.cell(row=41,column=12).value=k3f_r41;ws_mc.cell(row=41,column=14).value=round(k3f_r41/k3t_adj*100,2) # L41, N41
    _add_logo_to_wb(wb, tmpl.read_bytes())
    out = io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'CM_Monthly_{month}.xlsx')

@app.route('/api/export/monthly-kpi12', methods=['POST'])
@login_required
def export_monthly_kpi12():
    from openpyxl import load_workbook
    d         = request.get_json()
    month     = d.get('month', '')
    cases_all = d.get('cases', [])
    # reportItems: list of 5 booleans (True=ผ่าน, False=ไม่ผ่าน)
    report_items = d.get('reportItems', [True, True, True, True, True])
    tmpl = Path('Template_Month_Report_KPI12.xlsx')
    if not tmpl.exists():
        return jsonify(error='ไม่พบ Template_Month_Report_KPI12.xlsx'), 500
    wb = load_workbook(io.BytesIO(tmpl.read_bytes()))
    yr, mo = month.split('-')
    thai_months = ['', 'มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
                   'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม']
    month_be_str = f"{thai_months[int(mo)]} {int(yr)+543}"  # e.g. "ธันวาคม 2568"
    areas = ['MTB', 'Z2', 'FZ', 'SAT1']
    area_cases = {}

    def write_kpi12_rows(ws, cases, is_all_zone=False):
        """เขียนข้อมูลลง KPI12 sheet (data เริ่ม row 7, 21 columns A-U)
        ALL_ZONE columns:
          A(1)=ลำดับ(global) B(2)=พื้นที่ C(3)=No.(per-area) D(4)=วันที่
          E(5)=JobNo F(6)=SAPNo G(7)=เวลาแจ้ง H(8)=ตำแหน่ง I(9)=รายละเอียดงานแจ้ง
          J(10)=KPINo K(11)=เวลามาตรฐาน L(12)=เวลาอนุมัติ M(13)=เวลาถึง N(14)=ผลKPI1
          O(15)=รายละเอียดการดำเนินงาน P(16)=KPINo(KPI2) Q(17)=เวลามาตรฐาน(KPI2)
          R(18)=เสร็จงาน S(19)=ผลKPI2 T(20)=หมายเหตุ U(21)=Bank
        Area sheets (MTB/Z2/FZ/SAT1) — same layout แต่ไม่มี B=พื้นที่
          offset: col C→B, D→C, ... (เลื่อน -1 จาก col 3 เป็นต้นไป)
        """
        from openpyxl.styles import Font, Alignment
        data_font     = Font(name='TH SarabunPSK', size=12)
        kpi_font      = Font(name='TH SarabunPSK', size=10, bold=False, color='000000')
        center = Alignment(horizontal='center', vertical='center')
        wrap   = Alignment(wrap_text=True, vertical='center')

        def set_cell(ws, r, col, value, font=None, align=None):
            cell = ws.cell(row=r, column=col, value=value)
            cell.font      = font  or data_font
            cell.alignment = align or Alignment(vertical='center')

        def set_kpi_cell(ws, r, col, val):
            sym = '✓' if val == 'pass' else ('✗' if val == 'fail' else '')
            cell = ws.cell(row=r, column=col, value=sym)
            cell.font      = kpi_font
            cell.alignment = center

        # offset: ALL_ZONE has B=พื้นที่ → data cols shift right by 1 from col 3
        o = 1 if is_all_zone else 0
        # track per-area running seq for C column
        area_seq = {}

        for i, c in enumerate(cases):
            r = 7 + i
            is_cancelled = c.get('cancelled', False)
            close_date   = c.get('closeDate', '')
            date_display = fmt_be(c.get('date', '')) if c.get('date') else ''
            area         = c.get('area', '')
            area_seq[area] = area_seq.get(area, 0) + 1
            std = c.get('std', '')

            set_cell(ws, r, 1, i + 1)                                          # A = global seq
            if is_all_zone:
                set_cell(ws, r, 2, area, align=center)                         # B = พื้นที่
                set_cell(ws, r, 3, area_seq[area], align=center)               # C = per-area No.
            else:
                set_cell(ws, r, 2, i + 1, align=center)                        # B = No.
            set_cell(ws, r, 4+o-1, date_display, align=center)                 # D/C = วันที่  (col 4 for ALL_ZONE, 3 for area)
            set_cell(ws, r, 5+o-1, c.get('jobNo', ''))                         # E/D = JobNo
            set_cell(ws, r, 6+o-1, c.get('sapNo', ''))                         # F/E = SAPNo
            set_cell(ws, r, 7+o-1, c.get('notifyTime', ''), align=center)      # G/F = เวลาแจ้ง
            set_cell(ws, r, 8+o-1, c.get('location', ''), align=wrap)          # H/G = ตำแหน่ง
            set_cell(ws, r, 9+o-1, c.get('problem', ''), align=wrap)           # I/H = รายละเอียดงานแจ้ง
            set_cell(ws, r, 10+o-1, c.get('kpiVal', ''), align=center)         # J/I = KPINo
            set_cell(ws, r, 11+o-1, fmt_response_decimal(c.get('responseTime', '')), align=center)  # K/J = เวลามาตรฐาน
            set_cell(ws, r, 12+o-1, c.get('approveTime', ''), align=center)    # L/K = เวลาอนุมัติ
            set_cell(ws, r, 13+o-1, c.get('arriveTime', ''), align=center)     # M/L = เวลาถึง
            set_cell(ws, r, 15+o-1, c.get('solution', ''), align=wrap)         # O/N = รายละเอียดการดำเนินงาน
            set_cell(ws, r, 16+o-1, std, align=center)                         # P/O = KPINo(KPI2)
            set_cell(ws, r, 17+o-1, STD_HOURS.get(std, ''), align=center)      # Q/P = เวลามาตรฐาน(KPI2)
            set_cell(ws, r, 18+o-1, c.get('closeTime', ''), align=center)      # R/Q = เสร็จงาน

            if is_cancelled:
                set_kpi_cell(ws, r, 14+o-1, 'pass')   # N/M = ผลKPI1 ✓
                set_kpi_cell(ws, r, 19+o-1, 'pass')   # S/R = ผลKPI2 ✓
                set_cell(ws, r, 20+o-1, 'ยกเลิกใบงาน')  # T/S = หมายเหตุ
            else:
                set_kpi_cell(ws, r, 14+o-1, c.get('kpi1'))
                set_kpi_cell(ws, r, 19+o-1, _kpi2_export(c))
                obstacle = c.get('workObstacle', '')
                remark_parts = []
                if close_date and close_date != c.get('date', ''):
                    remark_parts.append(f'ปิดงานวันที่ {fmt_be(close_date)}')
                if obstacle:
                    remark_parts.append(obstacle)
                if remark_parts:
                    set_cell(ws, r, 20+o-1, ' / '.join(remark_parts), align=wrap)

            # U/T = Bank (col 21 for ALL_ZONE, 20 for area)
            set_cell(ws, r, 21+o-1, c.get('bank', ''), align=center)

    # 5 รายงาน labels และค่า pass/fail
    report_labels = [
        'การจัดทำรายงานและส่งเอกสารประจำวันตามกำหนด',
        'การจัดทำรายงานและส่งเอกสารประจำเดือนตามกำหนด',
        'การจัดทำรายงานและส่งรายงานการประชุมตามกำหนด',
        'การจัดทำรายงานและส่งรายงานตามผู้ว่าจ้างสั่งการ',
        'รายงานวิเคราะห์หาสาเหตุปัญหา',
    ]
    rpt_pass = [report_items[i] if i < len(report_items) else True for i in range(5)]
    rpt_pass_count = sum(1 for p in rpt_pass if p)
    rpt_fail_count = sum(1 for p in rpt_pass if not p)

    for area in areas:
        cases = sorted([c for c in cases_all if c.get('area') == area],
                       key=lambda c: (c.get('date', ''), _seq_num(c)))
        area_cases[area] = cases
        write_kpi12_rows(wb[area], cases, is_all_zone=False)

    all_sorted = sorted([c for a in areas for c in area_cases[a]],
                        key=lambda c: (c.get('date', ''), c.get('area', ''), _seq_num(c)))
    write_kpi12_rows(wb['ALL_ZONE'], all_sorted, is_all_zone=True)

    all_c  = all_sorted
    all_d  = [c for c in all_c if c.get('closeTime') or c.get('cancelled')]
    all_nd = [c for c in all_c if not c.get('closeTime') and not c.get('cancelled')]
    n_cases = len(all_c)
    n_done  = len(all_d)
    n_nd    = len(all_nd)

    # --- ต่อท้าย 5 แถวรายงานใน ALL_ZONE ---
    # col: D(4)=วันที่(เดือนปี) H(8)=ชื่อรายงาน N(14)=ผลKPI1 S(19)=ผลKPI2
    ws_az = wb['ALL_ZONE']
    n_data_rows = len(all_sorted)
    for idx, label in enumerate(report_labels):
        r = 7 + n_data_rows + idx
        passed = rpt_pass[idx]
        result_text = 'ผ่าน' if passed else 'ไม่ผ่าน'
        ws_az.cell(row=r, column=1).value  = n_data_rows + idx + 1   # A = ลำดับ
        ws_az.cell(row=r, column=4).value  = month_be_str             # D = วันที่ (เดือน ปี)
        ws_az.cell(row=r, column=8).value  = label                    # H = ตำแหน่ง/ชื่อรายงาน
        ws_az.cell(row=r, column=14).value = result_text              # N = ผลKPI1
        ws_az.cell(row=r, column=19).value = result_text              # S = ผลKPI2

    # --- ALL_ZONE row 3 summary (N3 รวม 5 รายงานที่ผ่านด้วย) ---
    ws_az.cell(row=3, column=9).value  = month_be_str               # I3 = ประจำเดือน
    ws_az.cell(row=3, column=14).value = n_done + rpt_pass_count    # N3 = done + pass_reports
    ws_az.cell(row=3, column=19).value = n_nd                       # S3 = ยังไม่แล้วเสร็จ

    # --- ต่อท้าย 5 แถวรายงานใน area sheets (MTB/Z2/FZ/SAT1) ---
    # col: C(3)=วันที่ G(7)=ชื่อรายงาน M(13)=ผลKPI1 R(18)=ผลKPI2
    for area in areas:
        ws_a = wb[area]
        ac = area_cases[area]
        ac_done = [c for c in ac if c.get('closeTime') or c.get('cancelled')]
        ac_nd   = [c for c in ac if not c.get('closeTime') and not c.get('cancelled')]
        n_ac = len(ac)
        # row 3: I3=month, N3=done+pass_reports, S3=nd
        ws_a.cell(row=3, column=9).value  = month_be_str
        ws_a.cell(row=3, column=14).value = len(ac_done) + rpt_pass_count
        ws_a.cell(row=3, column=19).value = len(ac_nd)
        # ต่อท้าย 5 แถวรายงาน (col อ้างอิง area sheets: o=0 → col3=C, col7=G, col13=M, col18=R)
        for idx, label in enumerate(report_labels):
            r = 7 + n_ac + idx
            passed = rpt_pass[idx]
            result_text = 'ผ่าน' if passed else 'ไม่ผ่าน'
            ws_a.cell(row=r, column=1).value  = n_ac + idx + 1   # A = ลำดับ
            ws_a.cell(row=r, column=3).value  = month_be_str      # C = วันที่ (เดือน ปี)
            ws_a.cell(row=r, column=7).value  = label             # G = ตำแหน่ง/ชื่อรายงาน
            ws_a.cell(row=r, column=13).value = result_text       # M = ผลKPI1
            ws_a.cell(row=r, column=18).value = result_text       # R = ผลKPI2

    # --- Month CM ---
    ws_mc = wb['Month CM']
    ws_mc.cell(row=7,  column=5).value = month_be_str          # E7 (anchor E7:H7)
    ws_mc.cell(row=13, column=8).value = n_cases + 5           # H13 = total + 5 รายงาน
    ws_mc.cell(row=14, column=8).value = n_done + rpt_pass_count + rpt_fail_count  # H14 = done + 5
    ws_mc.cell(row=15, column=8).value = n_nd                  # H15 = ยังไม่แล้วเสร็จ (ไม่รวมรายงาน)

    # Area rows M col (anchor M:N merged)
    for area, (r1, r2, r3) in {'MTB': (18, 19, 20), 'Z2': (21, 22, 23),
                                'FZ': (24, 25, 26), 'SAT1': (27, 28, 29)}.items():
        ac = area_cases[area]
        ad = [c for c in ac if c.get('closeTime') or c.get('cancelled')]
        ws_mc.cell(row=r1, column=13).value = len(ac)
        ws_mc.cell(row=r2, column=13).value = len(ad)
        ws_mc.cell(row=r3, column=13).value = len(ac) - len(ad)

    # Rows 30-34: 5 report items — MN col (anchor col 13=M) = 1(ผ่าน) / 0(ไม่ผ่าน)
    # col Q (17) = ผ่าน / ไม่ผ่าน text
    for idx, row in enumerate([30, 31, 32, 33, 34]):
        passed = rpt_pass[idx]
        ws_mc.cell(row=row, column=13).value = 1 if passed else 0   # MN = 1/0
        ws_mc.cell(row=row, column=17).value = 'ผ่าน' if passed else 'ไม่ผ่าน'  # Q

    # KPI rows — ต้องรวม 5 รายงาน ให้ BC39+BC41 = HI13 (= n_cases+5)
    # spec: ถ้าผ่าน 3 ไม่ผ่าน 2 → BC39+3, BC41+2 / G39+3, G41+2 / L39+3, L41+2
    k1p = sum(1 for c in all_c if _kpi1_export(c) == 'pass')
    k1f = sum(1 for c in all_c if _kpi1_export(c) != 'pass')
    k2p = sum(1 for c in all_c if _kpi2_export(c) == 'pass')
    k2f = sum(1 for c in all_c if _kpi2_export(c) != 'pass')
    k3p = sum(1 for c in all_c if _kpi3_export(c) == 'pass')
    k3f = sum(1 for c in all_c if _kpi3_export(c) != 'pass')
    # รวมรายงาน: ผ่าน → pass, ไม่ผ่าน → fail
    k1p_tot = k1p + rpt_pass_count;  k1f_tot = k1f + rpt_fail_count
    k2p_tot = k2p + rpt_pass_count;  k2f_tot = k2f + rpt_fail_count
    k3p_tot = k3p + rpt_pass_count;  k3f_tot = k3f + rpt_fail_count
    k1t = (k1p_tot + k1f_tot) or 1
    k2t = (k2p_tot + k2f_tot) or 1
    k3t = (k3p_tot + k3f_tot) or 1
    # KPI1 (BC39:C39 merged → anchor col2=B)
    ws_mc.cell(row=39, column=2).value  = k1p_tot
    ws_mc.cell(row=39, column=5).value  = round(k1p_tot / k1t * 100, 2)
    ws_mc.cell(row=41, column=2).value  = k1f_tot
    ws_mc.cell(row=41, column=5).value  = round(k1f_tot / k1t * 100, 2)
    # KPI2 (G39, J39, G41, J41)
    ws_mc.cell(row=39, column=7).value  = k2p_tot
    ws_mc.cell(row=39, column=10).value = round(k2p_tot / k2t * 100, 2)
    ws_mc.cell(row=41, column=7).value  = k2f_tot
    ws_mc.cell(row=41, column=10).value = round(k2f_tot / k2t * 100, 2)
    # KPI3/SLA (L39, N39, L41, N41) — spec 1.5.2
    ws_mc.cell(row=39, column=12).value = k3p_tot
    ws_mc.cell(row=39, column=14).value = round(k3p_tot / k3t * 100, 2)
    ws_mc.cell(row=41, column=12).value = k3f_tot
    ws_mc.cell(row=41, column=14).value = round(k3f_tot / k3t * 100, 2)

    _add_logo_to_wb(wb, tmpl.read_bytes())
    out = io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'CM_Monthly_KPI12_{month}.xlsx')

@app.route('/api/export/sap', methods=['POST'])
@login_required
def export_sap():
    """Export หน้าปิด SAP เป็น Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    d = request.get_json()
    cases = d.get('cases', [])
    filters = d.get('filters', {})

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'ปิด SAP'

    # Header
    ws.merge_cells('A1:J1')
    ws['A1'] = 'รายงานปิด SAP — ระบบไฟฟ้าแรงดันต่ำ (LV System)'
    ws['A1'].font = Font(bold=True, size=13)
    ws['A1'].alignment = Alignment(horizontal='center')

    filter_desc = []
    if filters.get('area') and filters['area'] != 'ALL':
        filter_desc.append(f"พื้นที่: {filters['area']}")
    if filters.get('from'): filter_desc.append(f"จาก: {filters['from']}")
    if filters.get('to'):   filter_desc.append(f"ถึง: {filters['to']}")
    if filters.get('status') and filters['status'] != 'ALL':
        status_map = {'pending':'รอปิด SAP','closed':'ปิด SAP','failed':'ปิด SAP ไม่สำเร็จ'}
        filter_desc.append(f"สถานะ: {status_map.get(filters['status'], filters['status'])}")
    ws.merge_cells('A2:J2')
    ws['A2'] = '  '.join(filter_desc) if filter_desc else 'ทุกพื้นที่ / ทุกสถานะ'
    ws['A2'].alignment = Alignment(horizontal='center')
    ws['A2'].font = Font(size=11, color='555555')

    # Column headers
    headers = ['พื้นที่','วันที่','SAP No.','Job No.','บริเวณ','ปัญหา','KPI3','สถานะ SAP','เหตุผล (ถ้าไม่สำเร็จ)']
    col_widths = [8, 10, 12, 10, 22, 28, 8, 14, 30]
    hdr_fill = PatternFill('solid', fgColor='1A3A5C')
    hdr_font = Font(color='FFFFFF', bold=True, size=11)
    thin = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    for ci, (h, w) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=3, column=ci, value=h)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin
        ws.column_dimensions[get_column_letter(ci)].width = w

    status_map_th = {'pending':'รอปิด SAP', 'closed':'ปิด SAP', 'failed':'ปิด SAP ไม่สำเร็จ'}
    kpi3_map = {'pass':'ผ่าน', 'fail':'ไม่ผ่าน', '':'N/A', None:'N/A'}

    for ri, c in enumerate(cases, 4):
        st = c.get('sapStatus') or 'pending'
        row_data = [
            c.get('area',''), fmt_be(c.get('date','')),
            c.get('sapNo',''), c.get('jobNo',''),
            c.get('location',''), c.get('problem',''),
            kpi3_map.get(c.get('kpi3'),'N/A'),
            status_map_th.get(st, st),
            c.get('sapFailReason','') if st == 'failed' else ''
        ]
        fill_color = {'closed':'D4EDDA', 'failed':'F8D7DA', 'pending':'FFF3CD'}.get(st, 'FFFFFF')
        row_fill = PatternFill('solid', fgColor=fill_color)
        for ci, val in enumerate(row_data, 1):
            cell = ws.cell(row=ri, column=ci, value=val)
            cell.border = thin
            cell.fill = row_fill
            cell.alignment = Alignment(vertical='center', wrap_text=True)

    ws.row_dimensions[3].height = 20

    # Summary row
    summary_row = len(cases) + 4
    ws.cell(row=summary_row, column=1, value=f'รวม {len(cases)} เคส')
    ws.cell(row=summary_row, column=1).font = Font(bold=True)

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name='CM_SAP_Status.xlsx')

# ── EXPORT CASES (รายการเคส) ───────────────────────────────────────────
@app.route('/api/export/cases', methods=['POST'])
@login_required
def export_cases():
    """Export รายการเคสที่กรองแล้วเป็น Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    d = request.get_json()
    cases   = d.get('cases', [])
    filters = d.get('filters', {})

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'รายการเคส'

    # Title
    ws.merge_cells('A1:N1')
    ws['A1'] = 'รายการเคส CM — ระบบไฟฟ้าแรงดันต่ำ (LV System)'
    ws['A1'].font = Font(bold=True, size=13)
    ws['A1'].alignment = Alignment(horizontal='center')

    # Filter description row
    filter_desc = []
    area = filters.get('area','')
    if area and area != 'ALL': filter_desc.append(f"พื้นที่: {area}")
    if filters.get('from'): filter_desc.append(f"จาก: {filters['from']}")
    if filters.get('to'):   filter_desc.append(f"ถึง: {filters['to']}")
    close_map = {'done':'เสร็จแล้ว','pending':'ค้างดำเนินการ','cancelled':'ยกเลิกใบงาน'}
    if filters.get('close') and filters['close'] != 'ALL':
        filter_desc.append(f"สถานะ: {close_map.get(filters['close'], filters['close'])}")
    ws.merge_cells('A2:N2')
    ws['A2'] = '  '.join(filter_desc) if filter_desc else 'ทุกพื้นที่ / ทุกสถานะ'
    ws['A2'].alignment = Alignment(horizontal='center')
    ws['A2'].font = Font(size=11, color='555555')

    # Header — ครบทุก column เหมือนรายงานเดิม (23 col)
    headers = [
        'พื้นที่','วันที่','ลำดับ','Job No.','SAP No.','เวลาแจ้ง',
        'ตำแหน่ง / สถานที่','ปัญหา','การแก้ไข','ช่างผู้ซ่อม',
        'KPI No.','ตอบรับ','มาตรฐาน','อนุมัติ','ถึงหน้างาน','เริ่มแก้ไข','ปิดงาน',
        'KPI1','KPI2','KPI3',
        'สถานะ','สถานะ SAP','หมายเหตุ'
    ]
    col_widths = [8,10,6,10,12,9,26,32,30,18,9,9,9,9,12,9,9,7,7,7,10,14,18]
    hdr_fill = PatternFill('solid', fgColor='1A3A5C')
    hdr_font = Font(color='FFFFFF', bold=True, size=11)
    thin = Border(left=Side(style='thin'), right=Side(style='thin'),
                  top=Side(style='thin'), bottom=Side(style='thin'))
    ws.merge_cells('A1:W1')
    ws.merge_cells('A2:W2')
    for ci,(h,w) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=3, column=ci, value=h)
        cell.fill = hdr_fill; cell.font = hdr_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin
        ws.column_dimensions[get_column_letter(ci)].width = w

    kpi_sym_map = {'pass':'✓','fail':'✗','':''}
    # sap_label: ถ้าไม่มี SAP No. → NON-SAP เสมอ (เหมือน App แสดง) ไม่สนใจค่า sapStatus ใน db
    def sap_label(c):
        if not c.get('sapNo'): return 'NON-SAP'
        st = c.get('sapStatus') or 'pending'
        return {'pending':'รอปิด SAP','closed':'ปิด SAP แล้ว','failed':'ปิด SAP ไม่สำเร็จ'}.get(st, st)
    status_map = {'done':'ปิดแล้ว','pending':'ค้างดำเนินการ','cancelled':'ยกเลิกใบงาน'}
    center = Alignment(horizontal='center', vertical='center')
    wrap   = Alignment(wrap_text=True, vertical='center')
    pass_font = Font(color='1E6B2E', bold=True, size=11)
    fail_font = Font(color='C0392B', bold=True, size=11)
    data_font = Font(size=11)

    for ri, c in enumerate(cases, 4):
        is_cancelled = c.get('cancelled', False)
        k1 = _kpi1_export(c); k2 = _kpi2_export(c); k3 = _kpi3_export(c)
        # สถานะงาน
        if is_cancelled:  st = 'ยกเลิกใบงาน'
        elif c.get('closeTime'): st = 'ปิดแล้ว'
        else: st = 'ค้างดำเนินการ'
        ws.row_dimensions[ri].height = 20
        vals = [
            c.get('area',''),           # A พื้นที่
            fmt_be(c.get('date','')),   # B วันที่
            c.get('seq',''),            # C ลำดับ
            c.get('jobNo',''),          # D Job No.
            c.get('sapNo',''),          # E SAP No.
            c.get('notifyTime',''),     # F เวลาแจ้ง
            c.get('location',''),       # G ตำแหน่ง/สถานที่
            c.get('problem',''),        # H ปัญหา
            c.get('solution',''),       # I การแก้ไข
            c.get('technician',''),     # J ช่างผู้ซ่อม
            c.get('kpiVal',''),         # K KPI No.
            c.get('responseTime',''),   # L ตอบรับ
            c.get('std',''),            # M มาตรฐาน
            c.get('approveTime',''),    # N อนุมัติ
            c.get('arriveTime',''),     # O ถึงหน้างาน
            c.get('startTime',''),      # P เริ่มแก้ไข
            c.get('closeTime',''),      # Q ปิดงาน
            kpi_sym_map.get(k1,''),    # R KPI1
            kpi_sym_map.get(k2,''),    # S KPI2
            kpi_sym_map.get(k3,''),    # T KPI3
            st,                         # U สถานะ
            sap_label(c),                                            # V สถานะ SAP
            'ยกเลิกใบงาน' if is_cancelled else (
                f"ปิดงานวันที่ {fmt_be(c.get('closeDate',''))}" if c.get('closeDate') and c.get('closeDate') != c.get('date') else ''
            ),  # W หมายเหตุ
        ]
        aligns = [center,center,center,center,center,center,wrap,wrap,wrap,wrap,
                  center,center,center,center,center,center,center,
                  center,center,center,center,center,wrap]
        for ci,(v,al) in enumerate(zip(vals, aligns), 1):
            cell = ws.cell(row=ri, column=ci, value=v)
            cell.alignment = al
            cell.border = thin
            if ci in (18,19,20):  # KPI columns
                cell.font = pass_font if v=='✓' else (fail_font if v=='✗' else data_font)
            else:
                cell.font = data_font

    # Summary row
    sr = len(cases) + 4
    ws.merge_cells(f'A{sr}:Q{sr}')
    ws[f'A{sr}'] = f'รวมทั้งหมด {len(cases)} เคส'
    ws[f'A{sr}'].font = Font(bold=True, size=11)
    ws[f'A{sr}'].alignment = Alignment(horizontal='right', vertical='center')

    out = io.BytesIO(); wb.save(out); out.seek(0)
    area_str = area if area and area != 'ALL' else 'ALL'
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'Cases_{area_str}.xlsx')


# ── EXPORT PENDING (เคสค้างดำเนินการ) ─────────────────────────────────
@app.route('/api/export/pending', methods=['POST'])
@login_required
def export_pending():
    """Export เคสค้างดำเนินการเป็น Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    d = request.get_json()
    cases   = d.get('cases', [])
    filters = d.get('filters', {})

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'เคสค้างดำเนินการ'

    ws['A1'] = 'เคสค้างดำเนินการ CM — ระบบไฟฟ้าแรงดันต่ำ (LV System)'
    ws['A1'].font = Font(bold=True, size=13)
    ws['A1'].alignment = Alignment(horizontal='center')

    filter_desc = []
    area = filters.get('area','')
    if area and area != 'ALL': filter_desc.append(f"พื้นที่: {area}")
    if filters.get('month'): filter_desc.append(f"เดือน: {filters['month']}")
    ws['A2'] = '  '.join(filter_desc) if filter_desc else 'ทุกพื้นที่ / ทุกเดือน'
    ws['A2'].alignment = Alignment(horizontal='center')
    ws['A2'].font = Font(size=11, color='555555')

    headers = ['พื้นที่','วันที่','ลำดับ','Job No.','SAP No.','เวลาแจ้ง','บริเวณ','ปัญหา','ช่างผู้ซ่อม','KPI1','KPI2','เหตุผลที่ค้าง']
    col_widths = [8,10,6,10,12,9,24,32,18,7,7,30]
    hdr_fill = PatternFill('solid', fgColor='7B2D00')
    hdr_font = Font(color='FFFFFF', bold=True, size=11)
    thin = Border(left=Side(style='thin'), right=Side(style='thin'),
                  top=Side(style='thin'), bottom=Side(style='thin'))
    ws.merge_cells('A1:L1')
    ws.merge_cells('A2:L2')
    for ci,(h,w) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=3, column=ci, value=h)
        cell.fill = hdr_fill; cell.font = hdr_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin
        ws.column_dimensions[get_column_letter(ci)].width = w

    center = Alignment(horizontal='center', vertical='center')
    wrap   = Alignment(wrap_text=True, vertical='center')
    pass_font = Font(color='1E6B2E', bold=True, size=11)
    fail_font = Font(color='C0392B', bold=True, size=11)
    kpi_sym_map = {'pass':'✓','fail':'✗','':''}

    for ri, c in enumerate(cases, 4):
        k1 = _kpi1_export(c); k2 = _kpi2_export(c)
        ws.row_dimensions[ri].height = 18
        vals = [
            c.get('area',''), fmt_be(c.get('date','')), c.get('seq',''),
            c.get('jobNo',''), c.get('sapNo',''), c.get('notifyTime',''),
            c.get('location',''), c.get('problem',''),
            c.get('technician',''),
            kpi_sym_map.get(k1,''), kpi_sym_map.get(k2,''),
            c.get('pendingReason','')
        ]
        aligns = [center,center,center,center,center,center,wrap,wrap,wrap,center,center,wrap]
        for ci,(v,al) in enumerate(zip(vals, aligns), 1):
            cell = ws.cell(row=ri, column=ci, value=v)
            cell.alignment = al; cell.border = thin
            if ci in (10,11):
                cell.font = pass_font if v=='✓' else (fail_font if v=='✗' else Font(size=11))

    sr = len(cases) + 4
    ws.merge_cells(f'A{sr}:J{sr}')
    ws[f'A{sr}'] = f'รวมค้างดำเนินการ {len(cases)} เคส'
    ws[f'A{sr}'].font = Font(bold=True, size=11)
    ws[f'A{sr}'].alignment = Alignment(horizontal='right', vertical='center')

    out = io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name='CM_Pending.xlsx')


# ── BACKUP / IMPORT ────────────────────────────────────────────────────
@app.route('/api/backup', methods=['GET'])
@login_required
def backup_db():
    """Export ข้อมูลทั้งหมดเป็น JSON file สำหรับ backup
    เรียกผ่าน GET /api/backup → ดาวน์โหลดไฟล์ cm_backup_YYYYMMDD.json"""
    cases = Case.query.order_by(Case.date, Case.area, Case.seq).all()
    data = {
        'version': '1.0',
        'exported_at': datetime.utcnow().isoformat(),
        'total': len(cases),
        'cases': [c.to_dict() for c in cases]
    }
    json_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    buf = io.BytesIO(json_bytes)
    buf.seek(0)
    from datetime import date
    filename = f"cm_backup_{date.today().strftime('%Y%m%d')}.json"
    return send_file(buf, mimetype='application/json',
                     as_attachment=True, download_name=filename)

@app.route('/api/import', methods=['POST'])
@login_required
def import_db():
    """Import ข้อมูลจากไฟล์ JSON backup กลับเข้า database
    Body: multipart/form-data
      - file: ไฟล์ .json จาก /api/backup
      - mode: 'merge' (default) = เพิ่มเคสที่ยังไม่มีใน DB
              'replace' = ลบทั้งหมดแล้ว import ใหม่ (ต้องส่ง confirm=true ด้วย)"""

    # อ่าน mode/confirm จาก form data ก่อนเสมอ (multipart)
    ct = request.content_type or ''
    if 'multipart' in ct or 'form' in ct:
        mode    = request.form.get('mode', 'merge')
        confirm = request.form.get('confirm', '')
    else:
        d       = request.get_json(silent=True) or {}
        mode    = d.get('mode', 'merge')
        confirm = str(d.get('confirm', ''))

    # รับ file จาก multipart upload
    if 'file' not in request.files:
        return jsonify(error='ไม่พบ file ใน request — ส่งเป็น multipart/form-data field "file"'), 400

    f = request.files['file']
    try:
        raw = f.read().decode('utf-8')
        payload = json.loads(raw)
    except Exception as e:
        return jsonify(error=f'ไฟล์ไม่ถูกต้อง: {e}'), 400

    cases_data = payload.get('cases', [])
    if not cases_data:
        return jsonify(error='ไม่พบข้อมูล cases ในไฟล์'), 400

    if mode == 'replace':
        if str(confirm).lower() not in ('true', '1', 'yes'):
            return jsonify(error='mode=replace ต้องส่ง confirm=true เพื่อยืนยันการลบข้อมูลเดิมทั้งหมด'), 400
        Case.query.delete()
        db.session.flush()

    imported = skipped = errors = 0
    for d in cases_data:
        try:
            existing = Case.query.get(d.get('id'))
            if existing and mode == 'merge':
                skipped += 1
                continue
            if existing:
                apply_dict(existing, d)
                existing.updated_at = datetime.utcnow()
            else:
                c = apply_dict(Case(), d)
                c.id = d.get('id') or gen_id()
                db.session.add(c)
            imported += 1
        except Exception as e:
            app.logger.error(f"Import error for case {d.get('id')}: {e}")
            errors += 1

    db.session.commit()
    return jsonify(
        ok=True,
        mode=mode,
        imported=imported,
        skipped=skipped,
        errors=errors,
        total_in_db=Case.query.count()
    )


def handle_500(e):
    """ทุก error ที่ไม่ถูกจับจะ return JSON แทน HTML error page เสมอ"""
    db.session.rollback()
    app.logger.error(f"Unhandled 500 error: {e}")
    return jsonify(error=f'เกิดข้อผิดพลาดที่ server: {str(e)}'), 500

@app.errorhandler(404)
def handle_404(e):
    return jsonify(error='ไม่พบ endpoint ที่ร้องขอ'), 404

@app.errorhandler(Exception)
def handle_exception(e):
    """จับ exception ทุกชนิดที่ไม่มี handler เฉพาะ — กัน DataError, IntegrityError ฯลฯ"""
    db.session.rollback()
    app.logger.error(f"Unhandled exception: {type(e).__name__}: {e}")
    code = getattr(e, 'code', 500)
    if not isinstance(code, int):
        code = 500
    return jsonify(error=f'เกิดข้อผิดพลาด: {str(e)}'), code

if __name__ == '__main__':
    app.run(debug=True, port=5000)
