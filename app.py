import os
import socket
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_mysqldb import MySQL
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

app = Flask(__name__)
app.config.from_object(Config)

UPLOAD_FOLDER = os.path.join(app.root_path, 'static', 'uploads', 'profil')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

mysql = MySQL(app)
_data_initialized = False

NAMA_BULAN = {
    1: 'Januari', 2: 'Februari', 3: 'Maret', 4: 'April',
    5: 'Mei', 6: 'Juni', 7: 'Juli', 8: 'Agustus',
    9: 'September', 10: 'Oktober', 11: 'November', 12: 'Desember'
}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_access_url():
    host = request.host
    if host.startswith('127.0.0.1') or host.startswith('localhost'):
        port = host.split(':')[1] if ':' in host else '5000'
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(('8.8.8.8', 80))
            ip = s.getsockname()[0]
            s.close()
            return f"http://{ip}:{port}"
        except Exception:
            return request.url_root.rstrip('/')
    return request.url_root.rstrip('/')


@app.before_request
def auto_setup_awal():
    global _data_initialized
    if _data_initialized or request.endpoint == 'static':
        return
    try:
        cur = mysql.connection.cursor()

        cur.execute("SHOW COLUMNS FROM tabel_user LIKE 'role'")
        col_role = cur.fetchone()
        if col_role:
            role_type = str(col_role['Type']).lower()
            if 'tamu_luar_negeri' not in role_type or 'tamu_umum' not in role_type or 'pengguna' not in role_type or "'user'" in role_type or "'pengelola'" in role_type or "'tamu'" in role_type:
                cur.execute("""
                    ALTER TABLE tabel_user
                    MODIFY COLUMN role ENUM('admin','pengelola','user','pengguna','tamu','tamu_luar_negeri','tamu_umum')
                    NOT NULL DEFAULT 'tamu_umum'
                """)
                cur.execute("UPDATE tabel_user SET role='pengguna' WHERE role='pengelola'")
                cur.execute("""
                    UPDATE tabel_user u
                    JOIN tabel_tamu t ON t.user_id = u.id
                    SET u.role = 'tamu_luar_negeri'
                    WHERE u.role IN ('user', 'tamu')
                """)
                cur.execute("UPDATE tabel_user SET role='tamu_umum' WHERE role IN ('user', 'tamu')")
                cur.execute("""
                    ALTER TABLE tabel_user
                    MODIFY COLUMN role ENUM('admin','pengguna','tamu_luar_negeri','tamu_umum')
                    NOT NULL DEFAULT 'tamu_umum'
                """)

        cur.execute("SHOW COLUMNS FROM tabel_user LIKE 'status_verifikasi'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE tabel_user ADD COLUMN status_verifikasi ENUM('menunggu','disetujui','ditolak') NOT NULL DEFAULT 'disetujui'")
        else:
            cur.execute("ALTER TABLE tabel_user MODIFY COLUMN status_verifikasi ENUM('menunggu','disetujui','ditolak') NOT NULL DEFAULT 'disetujui'")

        cur.execute("SHOW COLUMNS FROM tabel_user LIKE 'foto'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE tabel_user ADD COLUMN foto VARCHAR(255) NULL")

        cur.execute("SHOW COLUMNS FROM tabel_user LIKE 'minta_reset'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE tabel_user ADD COLUMN minta_reset TINYINT(1) NOT NULL DEFAULT 0")

        # Penyesuaian tabel_kunjungan agar Buku Tamu bisa diisi tanpa wajib Data Diri dulu
        cur.execute("SHOW COLUMNS FROM tabel_kunjungan LIKE 'user_id'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE tabel_kunjungan ADD COLUMN user_id INT NULL AFTER id")

        cur.execute("SHOW COLUMNS FROM tabel_kunjungan LIKE 'tamu_id'")
        col_tamu_id = cur.fetchone()
        if col_tamu_id and col_tamu_id.get('Null') == 'NO':
            cur.execute("ALTER TABLE tabel_kunjungan MODIFY COLUMN tamu_id INT NULL")

        cur.execute("""
            UPDATE tabel_kunjungan k
            JOIN tabel_tamu t ON k.tamu_id = t.id
            SET k.user_id = t.user_id
            WHERE k.user_id IS NULL
        """)

        pw_hash = generate_password_hash('admin123')
        cur.execute("SELECT id FROM tabel_user WHERE username = 'admin' OR email = 'admin12@gmail.com'")
        admin_row = cur.fetchone()
        if not admin_row:
            cur.execute(
                "INSERT INTO tabel_user (nama, email, username, password, role, status_verifikasi) VALUES (%s, %s, %s, %s, 'admin', 'disetujui')",
                ('Administrator P4MI', 'admin12@gmail.com', 'admin', pw_hash)
            )
        else:
            cur.execute(
                "UPDATE tabel_user SET email=%s, password=%s, role='admin', status_verifikasi='disetujui' WHERE id=%s",
                ('admin12@gmail.com', pw_hash, admin_row['id'])
            )

        cur.execute("SELECT id FROM tabel_user WHERE role = 'pengguna'")
        if not cur.fetchone():
            cur.execute("SELECT id FROM tabel_user WHERE email = 'pengelola@gmail.com' OR username = 'pengelola' OR username = 'pengguna'")
            if not cur.fetchone():
                cur.execute(
                    "INSERT INTO tabel_user (nama, email, username, password, role, status_verifikasi) VALUES (%s, %s, %s, %s, 'pengguna', 'disetujui')",
                    ('Petugas Pengguna P4MI', 'pengelola@gmail.com', 'pengguna', generate_password_hash('pengelola123'))
                )

        cur.execute("SELECT COUNT(*) AS total FROM tabel_negara")
        if cur.fetchone()['total'] == 0:
            cur.executemany("INSERT INTO tabel_negara (nama_negara) VALUES (%s)", [
                ('Taiwan',), ('Malaysia',), ('Jepang',), ('Hong Kong',), ('Singapura',), ('Korea Selatan',)
            ])

        cur.execute("SELECT COUNT(*) AS total FROM tabel_pendidikan")
        if cur.fetchone()['total'] == 0:
            cur.executemany("INSERT INTO tabel_pendidikan (nama_pendidikan) VALUES (%s)", [
                ('SD',), ('SMP',), ('SMA / SMK',), ('D3',), ('S1 / D4',), ('S2',)
            ])

        cur.execute("SELECT COUNT(*) AS total FROM tabel_profesi")
        if cur.fetchone()['total'] == 0:
            cur.executemany("INSERT INTO tabel_profesi (nama_profesi) VALUES (%s)", [
                ('Caregiver / Perawat Lansia',), ('Operator Pabrik',), ('Konstruksi',),
                ('Asisten Rumah Tangga',), ('Pelaut / Perikanan',), ('Lainnya',)
            ])

        mysql.connection.commit()
        cur.close()
        _data_initialized = True
    except Exception as e:
        print("Error auto setup:", e)
        if request.endpoint == 'login':
            flash(f'Error Database: {str(e)}', 'danger')


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Silakan login terlebih dahulu.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def pengelola_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') not in ('admin', 'pengguna'):
            flash('Akses ditolak! Halaman ini khusus Admin atau Pengguna.', 'danger')
            return redirect(url_for('user_dashboard'))
        return f(*args, **kwargs)
    return decorated


def admin_only_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('Akses ditolak! Halaman kelola akun hanya untuk Admin utama.', 'danger')
            if session.get('role') == 'pengguna':
                return redirect(url_for('admin_dashboard'))
            return redirect(url_for('user_dashboard'))
        return f(*args, **kwargs)
    return decorated


@app.route('/')
def index():
    return render_template('landing.html', qr_url=get_access_url())


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email_input = (request.form.get('email') or request.form.get('username') or '').strip().lower()
        password_input = request.form.get('password', '')

        if not email_input.endswith('@gmail.com'):
            flash('Login harus menggunakan email @gmail.com!', 'danger')
            return redirect(url_for('login'))

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM tabel_user WHERE email = %s", (email_input,))
        user = cur.fetchone()
        cur.close()

        if not user or not check_password_hash(user['password'], password_input):
            flash('Email atau Password salah! Pastikan sesuai dengan akun yang Anda daftarkan.', 'danger')
            return redirect(url_for('login'))

        if user.get('status_verifikasi') == 'ditolak':
            flash('Maaf, akun Anda dinonaktifkan oleh Admin.', 'danger')
            return redirect(url_for('login'))

        session['user_id'] = user['id']
        session['nama'] = user['nama']
        session['username'] = user['username']
        session['role'] = user['role']
        session['foto'] = user.get('foto')

        if user['role'] in ('admin', 'pengguna'):
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('user_dashboard'))

    return render_template('auth/login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        nama = request.form.get('nama', '').strip()
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        role = request.form.get('role', 'tamu_umum').strip()
        password = request.form.get('password', '')
        konfirmasi = request.form.get('konfirmasi_password', '')

        if role not in ('tamu_luar_negeri', 'tamu_umum'):
            role = 'tamu_umum'

        if not nama or not username or not email or not password:
            flash('Semua kolom wajib diisi!', 'danger')
            return redirect(url_for('register'))

        if not email.endswith('@gmail.com'):
            flash('Email pendaftaran harus menggunakan @gmail.com!', 'danger')
            return redirect(url_for('register'))

        if konfirmasi and password != konfirmasi:
            flash('Konfirmasi password tidak cocok!', 'danger')
            return redirect(url_for('register'))

        try:
            cur = mysql.connection.cursor()
            cur.execute("SELECT id FROM tabel_user WHERE username = %s OR email = %s", (username, email))
            if cur.fetchone():
                cur.close()
                flash('Username atau Email sudah terdaftar! Gunakan email/username lain atau langsung Login.', 'danger')
                return redirect(url_for('register'))

            pw_hash = generate_password_hash(password)
            cur.execute(
                "INSERT INTO tabel_user (nama, email, username, password, role, status_verifikasi) VALUES (%s, %s, %s, %s, %s, 'disetujui')",
                (nama, email, username, pw_hash, role)
            )
            mysql.connection.commit()
            cur.close()

            flash('Akun tamu berhasil dibuat! Silakan langsung Login menggunakan Email & Password Anda.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            flash(f'Gagal mendaftar: {str(e)}', 'danger')
            return redirect(url_for('register'))

    return render_template('auth/register.html')


@app.route('/lupa-password', methods=['GET', 'POST'])
def lupa_password():
    if request.method == 'POST':
        aksi = request.form.get('aksi', 'cek')
        email = request.form.get('email', '').strip().lower()
        username = request.form.get('username', '').strip()

        cur = mysql.connection.cursor()
        cur.execute("SELECT id, role, minta_reset FROM tabel_user WHERE email = %s AND username = %s", (email, username))
        user = cur.fetchone()

        if not user:
            cur.close()
            flash('Email dan Username tidak cocok atau tidak terdaftar!', 'danger')
            return redirect(url_for('lupa_password'))

        if user['role'] == 'admin':
            cur.close()
            flash('Akun Admin utama tidak dapat di-reset lewat form ini.', 'warning')
            return redirect(url_for('lupa_password'))

        if aksi == 'simpan_password':
            if user['minta_reset'] != 2:
                cur.close()
                flash('Permintaan reset belum disetujui oleh Admin!', 'danger')
                return redirect(url_for('lupa_password'))

            password_baru = request.form.get('password_baru', '')
            konfirmasi = request.form.get('konfirmasi_password', '')
            if len(password_baru) < 6:
                cur.close()
                flash('Password baru minimal 6 karakter!', 'danger')
                return render_template('auth/lupa_password.html', step='buat_password', email=email, username=username)
            if password_baru != konfirmasi:
                cur.close()
                flash('Konfirmasi password baru tidak cocok!', 'danger')
                return render_template('auth/lupa_password.html', step='buat_password', email=email, username=username)

            cur.execute("UPDATE tabel_user SET password=%s, minta_reset=0 WHERE id=%s", (generate_password_hash(password_baru), user['id']))
            mysql.connection.commit()
            cur.close()
            flash('Password baru berhasil dibuat! Silakan Login dengan password baru Anda.', 'success')
            return redirect(url_for('login'))

        if user['minta_reset'] == 2:
            cur.close()
            return render_template('auth/lupa_password.html', step='buat_password', email=email, username=username)
        elif user['minta_reset'] == 1:
            cur.close()
            flash('Permintaan Anda masih menunggu persetujuan Admin. Coba cek lagi setelah Admin klik Setujui Reset.', 'warning')
            return redirect(url_for('lupa_password'))
        else:
            cur.execute("UPDATE tabel_user SET minta_reset = 1 WHERE id = %s", (user['id'],))
            mysql.connection.commit()
            cur.close()
            flash('Permintaan reset terkirim ke Admin! Setelah Admin menyetujui, masukkan kembali Email & Username Anda di sini untuk membuat password baru.', 'success')
            return redirect(url_for('lupa_password'))

    return render_template('auth/lupa_password.html', step='cek')


@app.route('/logout')
def logout():
    session.clear()
    flash('Anda telah keluar dari sistem.', 'success')
    return redirect(url_for('index'))


@app.route('/user/dashboard')
@login_required
def user_dashboard():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM tabel_tamu WHERE user_id = %s", (session['user_id'],))
    tamu = cur.fetchone()

    if tamu:
        cur.execute("SELECT COUNT(*) AS total FROM tabel_kunjungan WHERE user_id = %s OR tamu_id = %s", (session['user_id'], tamu['id']))
    else:
        cur.execute("SELECT COUNT(*) AS total FROM tabel_kunjungan WHERE user_id = %s", (session['user_id'],))
    total_kunjungan = cur.fetchone()['total']

    cur.close()
    return render_template('user/dashboard.html', tamu=tamu, total_kunjungan=total_kunjungan)


@app.route('/user/data-diri', methods=['GET', 'POST'])
@login_required
def user_data_diri():
    if session.get('role') == 'tamu_umum':
        flash('Menu Data Diri khusus untuk akun Tamu Tujuan Luar Negeri. Anda bisa langsung mengisi Buku Tamu.', 'info')
        return redirect(url_for('user_dashboard'))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM tabel_tamu WHERE user_id = %s", (session['user_id'],))
    tamu = cur.fetchone()

    if request.method == 'POST':
        nama = request.form['nama'].strip()
        nik = request.form['nik'].strip()
        jenis_kelamin = request.form['jenis_kelamin']
        tempat_lahir = request.form['tempat_lahir'].strip()
        tanggal_lahir = request.form['tanggal_lahir']
        alamat = request.form['alamat'].strip()
        no_hp = request.form['no_hp'].strip()
        pendidikan_id = request.form['pendidikan_id']
        negara_id = request.form['negara_id']
        profesi_id = request.form['profesi_id']

        if tamu:
            cur.execute("SELECT id FROM tabel_tamu WHERE nik = %s AND id != %s", (nik, tamu['id']))
            if cur.fetchone():
                cur.close()
                flash('NIK sudah digunakan oleh tamu lain!', 'danger')
                return redirect(url_for('user_data_diri'))

            cur.execute("""
                UPDATE tabel_tamu
                SET nama=%s, nik=%s, jenis_kelamin=%s, tempat_lahir=%s, tanggal_lahir=%s,
                    alamat=%s, no_hp=%s, pendidikan_id=%s, negara_id=%s, profesi_id=%s
                WHERE user_id=%s
            """, (nama, nik, jenis_kelamin, tempat_lahir, tanggal_lahir, alamat, no_hp,
                  pendidikan_id, negara_id, profesi_id, session['user_id']))
            flash('Data diri berhasil diperbarui!', 'success')
        else:
            cur.execute("SELECT id FROM tabel_tamu WHERE nik = %s", (nik,))
            if cur.fetchone():
                cur.close()
                flash('NIK sudah terdaftar di sistem!', 'danger')
                return redirect(url_for('user_data_diri'))

            cur.execute("""
                INSERT INTO tabel_tamu
                (nama, nik, jenis_kelamin, tempat_lahir, tanggal_lahir, alamat, no_hp,
                 pendidikan_id, negara_id, profesi_id, user_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (nama, nik, jenis_kelamin, tempat_lahir, tanggal_lahir, alamat, no_hp,
                  pendidikan_id, negara_id, profesi_id, session['user_id']))
            tamu_baru_id = cur.lastrowid
            cur.execute("UPDATE tabel_kunjungan SET tamu_id = %s WHERE user_id = %s AND tamu_id IS NULL", (tamu_baru_id, session['user_id']))
            flash('Data diri berhasil disimpan!', 'success')

        mysql.connection.commit()
        cur.close()
        return redirect(url_for('user_data_diri'))

    cur.execute("SELECT * FROM tabel_pendidikan ORDER BY id ASC")
    list_pendidikan = cur.fetchall()
    cur.execute("SELECT * FROM tabel_negara ORDER BY nama_negara ASC")
    list_negara = cur.fetchall()
    cur.execute("SELECT * FROM tabel_profesi ORDER BY nama_profesi ASC")
    list_profesi = cur.fetchall()
    cur.close()

    return render_template('user/data_diri.html', tamu=tamu, list_pendidikan=list_pendidikan, list_negara=list_negara, list_profesi=list_profesi)


@app.route('/user/buku-tamu', methods=['GET', 'POST'])
@login_required
def user_buku_tamu():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM tabel_tamu WHERE user_id = %s", (session['user_id'],))
    tamu = cur.fetchone()

    if request.method == 'POST':
        tamu_id = tamu['id'] if tamu else None
        cur.execute(
            "INSERT INTO tabel_kunjungan (user_id, tamu_id, tanggal, jam_datang, keperluan, petugas, catatan) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (session['user_id'], tamu_id, request.form['tanggal'], request.form['jam_datang'], request.form['keperluan'].strip(), '', request.form.get('catatan', '').strip())
        )
        mysql.connection.commit()
        cur.close()
        flash('Buku tamu berhasil dikirim! Terima kasih telah berkunjung.', 'success')
        return redirect(url_for('user_riwayat'))

    cur.close()
    return render_template('user/buku_tamu.html', tamu=tamu, today=date.today().isoformat(), now_time=datetime.now().strftime('%H:%M'))


@app.route('/user/riwayat-kunjungan')
@login_required
def user_riwayat():
    cur = mysql.connection.cursor()
    cur.execute("SELECT id FROM tabel_tamu WHERE user_id = %s", (session['user_id'],))
    tamu = cur.fetchone()

    if tamu:
        cur.execute("SELECT * FROM tabel_kunjungan WHERE user_id = %s OR tamu_id = %s ORDER BY tanggal DESC, jam_datang DESC", (session['user_id'], tamu['id']))
    else:
        cur.execute("SELECT * FROM tabel_kunjungan WHERE user_id = %s ORDER BY tanggal DESC, jam_datang DESC", (session['user_id'],))
    riwayat = cur.fetchall()

    cur.close()
    return render_template('user/riwayat_kunjungan.html', riwayat=riwayat)


@app.route('/user/profil', methods=['GET', 'POST'])
@login_required
def user_profil():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM tabel_user WHERE id = %s", (session['user_id'],))
    user = cur.fetchone()

    if request.method == 'POST':
        nama = request.form['nama'].strip()
        username = request.form['username'].strip()
        email = request.form['email'].strip().lower()
        password_baru = request.form.get('password_baru', '')

        if not email.endswith('@gmail.com'):
            cur.close()
            flash('Email harus menggunakan @gmail.com!', 'danger')
            return redirect(url_for('user_profil'))

        cur.execute("SELECT id FROM tabel_user WHERE (username = %s OR email = %s) AND id != %s", (username, email, session['user_id']))
        if cur.fetchone():
            cur.close()
            flash('Username atau Email sudah dipakai akun lain!', 'danger')
            return redirect(url_for('user_profil'))

        nama_foto = user.get('foto')
        file_foto = request.files.get('foto')
        if file_foto and file_foto.filename:
            if allowed_file(file_foto.filename):
                ext = file_foto.filename.rsplit('.', 1)[1].lower()
                nama_foto = f"profil_{session['user_id']}_{int(datetime.now().timestamp())}.{ext}"
                file_foto.save(os.path.join(UPLOAD_FOLDER, nama_foto))
            else:
                cur.close()
                flash('Format foto tidak didukung! Gunakan JPG, PNG, JPEG, WEBP, atau GIF.', 'danger')
                return redirect(url_for('user_profil'))

        if password_baru:
            cur.execute(
                "UPDATE tabel_user SET nama=%s, username=%s, email=%s, password=%s, foto=%s WHERE id=%s",
                (nama, username, email, generate_password_hash(password_baru), nama_foto, session['user_id'])
            )
        else:
            cur.execute(
                "UPDATE tabel_user SET nama=%s, username=%s, email=%s, foto=%s WHERE id=%s",
                (nama, username, email, nama_foto, session['user_id'])
            )

        mysql.connection.commit()
        session['nama'] = nama
        session['username'] = username
        session['foto'] = nama_foto
        flash('Profil & foto berhasil diperbarui!', 'success')
        cur.close()
        return redirect(url_for('user_profil'))

    cur.close()
    return render_template('user/profile.html', user=user)


@app.route('/admin/dashboard')
@pengelola_required
def admin_dashboard():
    cur = mysql.connection.cursor()

    cur.execute("SELECT COUNT(*) AS total FROM tabel_tamu")
    total_tamu = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'tamu_luar_negeri'")
    total_tamu_luar_negeri = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'tamu_umum'")
    total_tamu_umum = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) AS total FROM tabel_kunjungan")
    total_kunjungan = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) AS total FROM tabel_kunjungan WHERE tanggal = CURDATE()")
    kunjungan_hari_ini = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'pengguna'")
    total_pengguna = cur.fetchone()['total']

    cur.execute("""
        SELECT k.*, COALESCE(t.nama, u.nama, 'Tamu') AS nama_tamu,
               COALESCE(u.role, 'tamu_umum') AS role_tamu,
               COALESCE(n.nama_negara, '-') AS nama_negara
        FROM tabel_kunjungan k
        LEFT JOIN tabel_tamu t ON k.tamu_id = t.id
        LEFT JOIN tabel_user u ON k.user_id = u.id
        LEFT JOIN tabel_negara n ON t.negara_id = n.id
        ORDER BY k.tanggal DESC, k.jam_datang DESC
        LIMIT 5
    """)
    kunjungan_terbaru = cur.fetchall()

    cur.execute("""
        SELECT n.nama_negara, COUNT(t.id) AS jumlah
        FROM tabel_negara n
        LEFT JOIN tabel_tamu t ON n.id = t.negara_id
        GROUP BY n.id, n.nama_negara
        ORDER BY jumlah DESC
    """)
    rekap_negara = cur.fetchall()

    cur.close()
    return render_template(
        'admin/dashboard.html',
        total_tamu=total_tamu,
        total_tamu_luar_negeri=total_tamu_luar_negeri,
        total_tamu_umum=total_tamu_umum,
        total_kunjungan=total_kunjungan,
        kunjungan_hari_ini=kunjungan_hari_ini,
        total_pengguna=total_pengguna,
        kunjungan_terbaru=kunjungan_terbaru,
        rekap_negara=rekap_negara,
        qr_url=get_access_url()
    )


@app.route('/admin/data-tamu')
@pengelola_required
def admin_data_tamu():
    keyword = request.args.get('q', '').strip()
    filter_role = request.args.get('role', '').strip()
    cur = mysql.connection.cursor()

    query_akun = """
        SELECT u.id AS user_id, u.nama, u.username, u.email, u.role AS role_tamu,
               t.id AS tamu_id, t.nik, t.no_hp, n.nama_negara,
               (SELECT COUNT(*) FROM tabel_kunjungan k WHERE k.user_id = u.id OR (t.id IS NOT NULL AND k.tamu_id = t.id)) AS total_kunjungan
        FROM tabel_user u
        LEFT JOIN tabel_tamu t ON t.user_id = u.id
        LEFT JOIN tabel_negara n ON t.negara_id = n.id
        WHERE u.role IN ('tamu_luar_negeri', 'tamu_umum')
    """
    params_akun = []
    if filter_role in ('tamu_luar_negeri', 'tamu_umum'):
        query_akun += " AND u.role = %s"
        params_akun.append(filter_role)
    if keyword:
        query_akun += " AND (u.nama LIKE %s OR u.email LIKE %s OR COALESCE(t.nik, '') LIKE %s)"
        like_kw = f"%{keyword}%"
        params_akun.extend([like_kw, like_kw, like_kw])
    query_akun += " ORDER BY u.id DESC"
    cur.execute(query_akun, tuple(params_akun))
    list_tamu_akun = cur.fetchall()

    query = """
        SELECT t.*, COALESCE(u.role, 'tamu_luar_negeri') AS role_tamu,
               n.nama_negara, p.nama_profesi, pd.nama_pendidikan
        FROM tabel_tamu t
        LEFT JOIN tabel_user u ON t.user_id = u.id
        LEFT JOIN tabel_negara n ON t.negara_id = n.id
        LEFT JOIN tabel_profesi p ON t.profesi_id = p.id
        LEFT JOIN tabel_pendidikan pd ON t.pendidikan_id = pd.id
        WHERE 1=1
    """
    params = []
    if filter_role in ('tamu_luar_negeri', 'tamu_umum'):
        query += " AND u.role = %s"
        params.append(filter_role)
    if keyword:
        query += " AND (t.nama LIKE %s OR t.nik LIKE %s)"
        like_kw = f"%{keyword}%"
        params.extend([like_kw, like_kw])
    query += " ORDER BY t.id DESC"
    cur.execute(query, tuple(params))
    list_tamu = cur.fetchall()

    cur.close()
    return render_template(
        'admin/data_tamu.html',
        list_tamu=list_tamu,
        list_tamu_akun=list_tamu_akun,
        keyword=keyword,
        filter_role=filter_role
    )


@app.route('/admin/detail-tamu/<int:id>')
@pengelola_required
def admin_detail_tamu(id):
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT t.*, n.nama_negara, p.nama_profesi, pd.nama_pendidikan
        FROM tabel_tamu t
        LEFT JOIN tabel_negara n ON t.negara_id = n.id
        LEFT JOIN tabel_profesi p ON t.profesi_id = p.id
        LEFT JOIN tabel_pendidikan pd ON t.pendidikan_id = pd.id
        WHERE t.id = %s
    """, (id,))
    tamu = cur.fetchone()

    if not tamu:
        cur.close()
        flash('Data tamu tidak ditemukan!', 'danger')
        return redirect(url_for('admin_data_tamu'))

    cur.execute("SELECT * FROM tabel_kunjungan WHERE tamu_id = %s ORDER BY tanggal DESC, jam_datang DESC", (id,))
    riwayat = cur.fetchall()
    cur.close()
    return render_template('admin/detail_tamu.html', tamu=tamu, riwayat=riwayat)


@app.route('/admin/hapus-tamu/<int:id>', methods=['POST'])
@pengelola_required
def admin_hapus_tamu(id):
    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM tabel_kunjungan WHERE tamu_id = %s", (id,))
        cur.execute("DELETE FROM tabel_tamu WHERE id = %s", (id,))
        mysql.connection.commit()
        flash('Data biodata tamu dan riwayat kunjungannya berhasil dihapus.', 'success')
    except Exception as e:
        mysql.connection.rollback()
        flash(f'Gagal menghapus tamu: {str(e)}', 'danger')
    cur.close()
    return redirect(url_for('admin_data_tamu'))


@app.route('/admin/data-kunjungan')
@pengelola_required
def admin_data_kunjungan():
    keyword = request.args.get('q', '').strip()
    filter_tanggal = request.args.get('tanggal', '').strip()
    filter_tahun = request.args.get('tahun', '').strip()
    filter_role = request.args.get('role', '').strip()
    filter_user_id = request.args.get('user_id', '').strip()
    cur = mysql.connection.cursor()

    cur.execute("SELECT YEAR(tanggal) AS tahun, COUNT(*) AS total FROM tabel_kunjungan GROUP BY YEAR(tanggal) ORDER BY tahun DESC")
    arsip_tahun = cur.fetchall()

    rekap_bulanan = []
    if filter_tahun.isdigit():
        cur.execute("SELECT MONTH(tanggal) AS bulan_angka, COUNT(*) AS total FROM tabel_kunjungan WHERE YEAR(tanggal) = %s GROUP BY MONTH(tanggal) ORDER BY bulan_angka ASC", (int(filter_tahun),))
        for row in cur.fetchall():
            rekap_bulanan.append({'bulan_nama': NAMA_BULAN.get(row['bulan_angka'], str(row['bulan_angka'])), 'total': row['total']})

    query = """
        SELECT k.*, COALESCE(t.nama, u.nama, 'Tamu') AS nama_tamu,
               COALESCE(t.no_hp, u.email, '-') AS no_hp,
               COALESCE(u.role, 'tamu_umum') AS role_tamu
        FROM tabel_kunjungan k
        LEFT JOIN tabel_tamu t ON k.tamu_id = t.id
        LEFT JOIN tabel_user u ON k.user_id = u.id
        WHERE 1=1
    """
    params = []
    if filter_user_id.isdigit():
        query += " AND k.user_id = %s"
        params.append(int(filter_user_id))
    if filter_tahun.isdigit():
        query += " AND YEAR(k.tanggal) = %s"
        params.append(int(filter_tahun))
    if filter_tanggal:
        query += " AND k.tanggal = %s"
        params.append(filter_tanggal)
    if filter_role in ('tamu_luar_negeri', 'tamu_umum'):
        query += " AND u.role = %s"
        params.append(filter_role)
    if keyword:
        query += " AND (COALESCE(t.nama, u.nama) LIKE %s OR k.keperluan LIKE %s)"
        like_kw = f"%{keyword}%"
        params.extend([like_kw, like_kw])

    query += " ORDER BY k.tanggal DESC, k.jam_datang DESC"
    cur.execute(query, tuple(params))
    list_kunjungan = cur.fetchall()
    cur.close()

    return render_template(
        'admin/data_kunjungan.html',
        list_kunjungan=list_kunjungan,
        arsip_tahun=arsip_tahun,
        rekap_bulanan=rekap_bulanan,
        keyword=keyword,
        filter_tanggal=filter_tanggal,
        filter_tahun=filter_tahun,
        filter_role=filter_role,
        filter_user_id=filter_user_id
    )


@app.route('/admin/update-kunjungan/<int:id>', methods=['POST'])
@pengelola_required
def admin_update_kunjungan(id):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE tabel_kunjungan SET petugas=%s, catatan=%s WHERE id=%s", (request.form.get('petugas', '').strip(), request.form.get('catatan', '').strip(), id))
    mysql.connection.commit()
    cur.close()
    flash('Data petugas/catatan kunjungan diperbarui.', 'success')
    return redirect(url_for('admin_data_kunjungan'))


@app.route('/admin/hapus-kunjungan/<int:id>', methods=['POST'])
@pengelola_required
def admin_hapus_kunjungan(id):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM tabel_kunjungan WHERE id = %s", (id,))
    mysql.connection.commit()
    cur.close()
    flash('Catatan kunjungan berhasil dihapus.', 'success')
    return redirect(url_for('admin_data_kunjungan'))


@app.route('/admin/negara', methods=['GET', 'POST'])
@pengelola_required
def admin_negara():
    cur = mysql.connection.cursor()
    if request.method == 'POST':
        cur.execute("INSERT INTO tabel_negara (nama_negara) VALUES (%s)", (request.form['nama_negara'].strip(),))
        mysql.connection.commit()
        flash('Negara berhasil ditambahkan.', 'success')
        cur.close()
        return redirect(url_for('admin_negara'))
    cur.execute("SELECT * FROM tabel_negara ORDER BY nama_negara ASC")
    list_negara = cur.fetchall()
    cur.close()
    return render_template('admin/negara.html', list_negara=list_negara)


@app.route('/admin/negara/edit/<int:id>', methods=['POST'])
@pengelola_required
def admin_edit_negara(id):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE tabel_negara SET nama_negara=%s WHERE id=%s", (request.form['nama_negara'].strip(), id))
    mysql.connection.commit()
    cur.close()
    flash('Nama negara berhasil diubah.', 'success')
    return redirect(url_for('admin_negara'))


@app.route('/admin/negara/hapus/<int:id>', methods=['POST'])
@pengelola_required
def admin_hapus_negara(id):
    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM tabel_negara WHERE id = %s", (id,))
        mysql.connection.commit()
        flash('Negara berhasil dihapus.', 'success')
    except Exception:
        mysql.connection.rollback()
        flash('Tidak bisa dihapus karena negara ini masih dipakai di data tamu!', 'danger')
    cur.close()
    return redirect(url_for('admin_negara'))


@app.route('/admin/profesi', methods=['GET', 'POST'])
@pengelola_required
def admin_profesi():
    cur = mysql.connection.cursor()
    if request.method == 'POST':
        cur.execute("INSERT INTO tabel_profesi (nama_profesi) VALUES (%s)", (request.form['nama_profesi'].strip(),))
        mysql.connection.commit()
        flash('Profesi berhasil ditambahkan.', 'success')
        cur.close()
        return redirect(url_for('admin_profesi'))
    cur.execute("SELECT * FROM tabel_profesi ORDER BY nama_profesi ASC")
    list_profesi = cur.fetchall()
    cur.close()
    return render_template('admin/profesi.html', list_profesi=list_profesi)


@app.route('/admin/profesi/edit/<int:id>', methods=['POST'])
@pengelola_required
def admin_edit_profesi(id):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE tabel_profesi SET nama_profesi=%s WHERE id=%s", (request.form['nama_profesi'].strip(), id))
    mysql.connection.commit()
    cur.close()
    flash('Nama profesi berhasil diubah.', 'success')
    return redirect(url_for('admin_profesi'))


@app.route('/admin/profesi/hapus/<int:id>', methods=['POST'])
@pengelola_required
def admin_hapus_profesi(id):
    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM tabel_profesi WHERE id = %s", (id,))
        mysql.connection.commit()
        flash('Profesi berhasil dihapus.', 'success')
    except Exception:
        mysql.connection.rollback()
        flash('Tidak bisa dihapus karena profesi ini masih dipakai di data tamu!', 'danger')
    cur.close()
    return redirect(url_for('admin_profesi'))


@app.route('/admin/pendidikan', methods=['GET', 'POST'])
@pengelola_required
def admin_pendidikan():
    cur = mysql.connection.cursor()
    if request.method == 'POST':
        cur.execute("INSERT INTO tabel_pendidikan (nama_pendidikan) VALUES (%s)", (request.form['nama_pendidikan'].strip(),))
        mysql.connection.commit()
        flash('Pendidikan berhasil ditambahkan.', 'success')
        cur.close()
        return redirect(url_for('admin_pendidikan'))
    cur.execute("SELECT * FROM tabel_pendidikan ORDER BY id ASC")
    list_pendidikan = cur.fetchall()
    cur.close()
    return render_template('admin/pendidikan.html', list_pendidikan=list_pendidikan)


@app.route('/admin/pendidikan/edit/<int:id>', methods=['POST'])
@pengelola_required
def admin_edit_pendidikan(id):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE tabel_pendidikan SET nama_pendidikan=%s WHERE id=%s", (request.form['nama_pendidikan'].strip(), id))
    mysql.connection.commit()
    cur.close()
    flash('Data pendidikan berhasil diubah.', 'success')
    return redirect(url_for('admin_pendidikan'))


@app.route('/admin/pendidikan/hapus/<int:id>', methods=['POST'])
@pengelola_required
def admin_hapus_pendidikan(id):
    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM tabel_pendidikan WHERE id = %s", (id,))
        mysql.connection.commit()
        flash('Data pendidikan berhasil dihapus.', 'success')
    except Exception:
        mysql.connection.rollback()
        flash('Tidak bisa dihapus karena pendidikan ini masih dipakai di data tamu!', 'danger')
    cur.close()
    return redirect(url_for('admin_pendidikan'))


@app.route('/admin/pengguna', methods=['GET', 'POST'])
@admin_only_required
def admin_pengguna():
    cur = mysql.connection.cursor()

    if request.method == 'POST':
        nama = request.form['nama'].strip()
        username = request.form['username'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        role = request.form['role']

        if not email.endswith('@gmail.com'):
            cur.close()
            flash('Email harus menggunakan @gmail.com!', 'danger')
            return redirect(url_for('admin_pengguna'))

        if role not in ('pengguna', 'tamu_luar_negeri', 'tamu_umum'):
            role = 'tamu_umum'

        cur.execute("SELECT id FROM tabel_user WHERE username = %s OR email = %s", (username, email))
        if cur.fetchone():
            cur.close()
            flash('Username atau Email sudah terdaftar!', 'danger')
            return redirect(url_for('admin_pengguna'))

        cur.execute(
            "INSERT INTO tabel_user (nama, email, username, password, role, status_verifikasi) VALUES (%s, %s, %s, %s, %s, 'disetujui')",
            (nama, email, username, generate_password_hash(password), role)
        )
        mysql.connection.commit()
        cur.close()
        flash('Akun berhasil ditambahkan!', 'success')
        return redirect(url_for('admin_pengguna'))

    keyword = request.args.get('q', '').strip()
    filter_role = request.args.get('role', '').strip()

    query = "SELECT id, nama, email, username, role, status_verifikasi, foto, minta_reset FROM tabel_user WHERE 1=1"
    params = []
    if filter_role in ('admin', 'pengguna', 'tamu_luar_negeri', 'tamu_umum'):
        query += " AND role = %s"
        params.append(filter_role)
    if keyword:
        query += " AND (nama LIKE %s OR email LIKE %s OR username LIKE %s)"
        like_kw = f"%{keyword}%"
        params.extend([like_kw, like_kw, like_kw])

    query += " ORDER BY FIELD(minta_reset, 1, 2, 0), FIELD(role, 'admin', 'pengguna', 'tamu_luar_negeri', 'tamu_umum'), id DESC"
    cur.execute(query, tuple(params))
    list_pengguna = cur.fetchall()

    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE minta_reset = 1")
    total_minta_reset = cur.fetchone()['total']
    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'pengguna'")
    total_pengguna = cur.fetchone()['total']
    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'tamu_luar_negeri'")
    total_tamu_luar_negeri = cur.fetchone()['total']
    cur.execute("SELECT COUNT(*) AS total FROM tabel_user WHERE role = 'tamu_umum'")
    total_tamu_umum = cur.fetchone()['total']
    cur.close()

    return render_template(
        'admin/kelola_pengguna.html',
        list_pengguna=list_pengguna,
        keyword=keyword,
        filter_role=filter_role,
        total_minta_reset=total_minta_reset,
        total_pengguna=total_pengguna,
        total_tamu_luar_negeri=total_tamu_luar_negeri,
        total_tamu_umum=total_tamu_umum
    )


@app.route('/admin/pengguna/izinkan-reset/<int:id>', methods=['POST'])
@admin_only_required
def admin_izinkan_reset(id):
    cur = mysql.connection.cursor()
    cur.execute("SELECT nama FROM tabel_user WHERE id=%s AND role != 'admin'", (id,))
    u = cur.fetchone()
    if not u:
        cur.close()
        flash('Akun tidak ditemukan!', 'danger')
        return redirect(url_for('admin_pengguna'))

    cur.execute("UPDATE tabel_user SET minta_reset=2 WHERE id=%s", (id,))
    mysql.connection.commit()
    cur.close()
    flash(f'Permintaan reset untuk {u["nama"]} disetujui! Pengguna sekarang bisa membuat password baru di halaman Lupa Password.', 'success')
    return redirect(url_for('admin_pengguna'))


@app.route('/admin/pengguna/role/<int:id>', methods=['POST'])
@admin_only_required
def admin_ubah_role(id):
    if id == session['user_id']:
        flash('Tidak bisa mengubah role akun Anda sendiri.', 'warning')
        return redirect(url_for('admin_pengguna'))

    role_baru = request.form.get('role')
    if role_baru not in ('pengguna', 'tamu_luar_negeri', 'tamu_umum'):
        flash('Role tidak valid!', 'danger')
        return redirect(url_for('admin_pengguna'))

    cur = mysql.connection.cursor()
    cur.execute("UPDATE tabel_user SET role=%s WHERE id=%s", (role_baru, id))
    mysql.connection.commit()
    cur.close()
    flash('Role akun berhasil diubah.', 'success')
    return redirect(url_for('admin_pengguna'))


@app.route('/admin/pengguna/hapus/<int:id>', methods=['POST'])
@admin_only_required
def admin_hapus_pengguna(id):
    if id == session['user_id']:
        flash('Tidak bisa menghapus akun yang sedang dipakai login.', 'warning')
        return redirect(url_for('admin_pengguna'))

    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM tabel_kunjungan WHERE user_id = %s", (id,))
        cur.execute("SELECT id FROM tabel_tamu WHERE user_id = %s", (id,))
        tamu = cur.fetchone()
        if tamu:
            cur.execute("DELETE FROM tabel_kunjungan WHERE tamu_id = %s", (tamu['id'],))
            cur.execute("DELETE FROM tabel_tamu WHERE id = %s", (tamu['id'],))
        cur.execute("DELETE FROM tabel_user WHERE id = %s", (id,))
        mysql.connection.commit()
        flash('Akun berhasil dihapus.', 'success')
    except Exception as e:
        mysql.connection.rollback()
        flash(f'Gagal menghapus akun: {str(e)}', 'danger')
    cur.close()
    return redirect(url_for('admin_pengguna'))


if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=True)