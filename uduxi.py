import base64
import csv
import io
import re
import mysql.connector
from mysql.connector import Error
from flask import Flask, render_template, request, redirect, url_for, session, Response

app = Flask(__name__)
app.secret_key = "uduxi_itm_secret_2026"

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "1324",
    "database": "uduxi_itm",
    "autocommit": False,
}


def get_db():
    return mysql.connector.connect(**DB_CONFIG)


def slug_clave(texto):
    limpio = re.sub(r"[^a-zA-Z0-9]+", "_", texto.strip().lower()).strip("_")
    return limpio[:40] or "item"


def obtener_config(cur):
    cur.execute("SELECT * FROM configuracion WHERE id = 1")
    cfg = cur.fetchone()
    defaults = {
        "nombre_plataforma": "EcoITM",
        "institucion": "Instituto Tecnológico de Morelia",
        "correo_contacto": "sostenibilidad@itm.mx",
        "permitir_registro": 1,
        "requiere_aprobacion": 1,
        "puntos_por_kg": 10,
        "min_puntos_canje": 50,
        "limite_piezas": 15,
        "factor_co2": 2.50,
        "logo_url": None,
        "notif_depositos": 1,
        "notif_alertas_contenedor": 1,
        "sesion_minutos": 60,
        "doble_validacion_admin": 1,
    }
    if not cfg:
        return defaults
    for k, v in defaults.items():
        if k not in cfg or cfg[k] is None:
            cfg[k] = v
    return cfg


def obtener_catalogo(cur):
    cur.execute("SELECT * FROM catalogo_materiales ORDER BY id ASC")
    rows = cur.fetchall()
    catalogo = {}
    for r in rows:
        catalogo[r["clave"]] = {
            "id": r["id"],
            "clave": r["clave"],
            "nombre": r["nombre"],
            "material": r["material"],
            "kg": float(r["kg"]),
            "pts": int(r["pts"]),
            "icono": r["icono"] or "♻️",
        }
    return catalogo


def obtener_puntos_acopio(cur, solo_activos=False):
    if solo_activos:
        cur.execute("SELECT * FROM puntos_acopio WHERE estado = 'Activo' ORDER BY id ASC")
    else:
        cur.execute("SELECT * FROM puntos_acopio ORDER BY id ASC")
    return cur.fetchall()


def init_db():
    try:
        conn = get_db()
        cur = conn.cursor(dictionary=True)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS usuarios (
                id INT AUTO_INCREMENT PRIMARY KEY,
                nombre VARCHAR(120) NOT NULL,
                correo VARCHAR(120) UNIQUE NOT NULL,
                password VARCHAR(120) NOT NULL,
                rol ENUM('estudiante', 'admin') NOT NULL,
                carrera VARCHAR(120),
                numero_control VARCHAR(30) NULL,
                puntos INT DEFAULT 120,
                kg_totales DECIMAL(10, 3) DEFAULT 12.000,
                nivel VARCHAR(50) DEFAULT 'Reciclador',
                foto_url LONGTEXT NULL
            )
        """)

        cur.execute("SHOW COLUMNS FROM usuarios LIKE 'numero_control'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE usuarios ADD COLUMN numero_control VARCHAR(30) NULL AFTER carrera")

        cur.execute("SHOW COLUMNS FROM usuarios LIKE 'foto_url'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE usuarios ADD COLUMN foto_url LONGTEXT NULL AFTER nivel")

        cur.execute(
            """
            UPDATE usuarios
            SET numero_control = '22120643'
            WHERE correo = 'edgar@itm.mx' AND (numero_control IS NULL OR numero_control = '')
            """
        )

        cur.execute("""
            CREATE TABLE IF NOT EXISTS registros (
                id INT AUTO_INCREMENT PRIMARY KEY,
                usuario_id INT NOT NULL,
                punto_acopio VARCHAR(120) NOT NULL,
                detalle VARCHAR(160) NOT NULL,
                material VARCHAR(50) NOT NULL,
                cantidad_kg DECIMAL(10, 3) NOT NULL,
                puntos_ganados INT NOT NULL,
                estado VARCHAR(30) DEFAULT 'Validado',
                fecha DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS recompensas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                titulo VARCHAR(120) NOT NULL,
                descripcion VARCHAR(255) NOT NULL,
                costo_pts INT NOT NULL,
                ubicacion VARCHAR(120) NOT NULL,
                estado VARCHAR(20) DEFAULT 'Activa'
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS configuracion (
                id INT PRIMARY KEY,
                nombre_plataforma VARCHAR(120) DEFAULT 'EcoITM',
                institucion VARCHAR(160) DEFAULT 'Instituto Tecnológico de Morelia',
                correo_contacto VARCHAR(120) DEFAULT 'sostenibilidad@itm.mx',
                permitir_registro TINYINT(1) DEFAULT 1,
                requiere_aprobacion TINYINT(1) DEFAULT 1,
                puntos_por_kg INT DEFAULT 10,
                min_puntos_canje INT DEFAULT 50,
                limite_piezas INT DEFAULT 15,
                factor_co2 DECIMAL(5, 2) DEFAULT 2.50,
                logo_url LONGTEXT NULL,
                notif_depositos TINYINT(1) DEFAULT 1,
                notif_alertas_contenedor TINYINT(1) DEFAULT 1,
                sesion_minutos INT DEFAULT 60,
                doble_validacion_admin TINYINT(1) DEFAULT 1
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS catalogo_materiales (
                id INT AUTO_INCREMENT PRIMARY KEY,
                clave VARCHAR(50) UNIQUE NOT NULL,
                nombre VARCHAR(120) NOT NULL,
                material VARCHAR(50) NOT NULL,
                kg DECIMAL(10, 3) NOT NULL,
                pts INT NOT NULL,
                icono VARCHAR(16) DEFAULT '♻️'
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS puntos_acopio (
                id INT AUTO_INCREMENT PRIMARY KEY,
                codigo_qr VARCHAR(40) UNIQUE NOT NULL,
                nombre VARCHAR(120) NOT NULL,
                pin_validacion VARCHAR(10) DEFAULT '1024',
                nivel_llenado INT DEFAULT 20,
                estado VARCHAR(20) DEFAULT 'Activo'
            )
        """)

        cur.execute("SHOW COLUMNS FROM puntos_acopio LIKE 'pin_validacion'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE puntos_acopio ADD COLUMN pin_validacion VARCHAR(10) DEFAULT '1024' AFTER nombre")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS notificaciones (
                id INT AUTO_INCREMENT PRIMARY KEY,
                titulo VARCHAR(120) NOT NULL,
                mensaje VARCHAR(255) NOT NULL,
                tipo VARCHAR(30) DEFAULT 'Aviso',
                activa TINYINT(1) DEFAULT 1,
                fecha DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cur.execute("SELECT id FROM configuracion WHERE id = 1")
        if not cur.fetchone():
            cur.execute("INSERT INTO configuracion (id, requiere_aprobacion) VALUES (1, 1)")
        else:
            cur.execute("UPDATE configuracion SET requiere_aprobacion = 1 WHERE id = 1")

        cur.execute("SELECT COUNT(*) AS c FROM catalogo_materiales")
        if cur.fetchone()["c"] == 0:
            cur.executemany(
                "INSERT INTO catalogo_materiales (clave, nombre, material, kg, pts, icono) VALUES (%s, %s, %s, %s, %s, %s)",
                [
                    ("pet_chico", "Botella PET (500-600 ml)", "Plástico", 0.025, 2, "🧴"),
                    ("pet_grande", "Botella PET (1.5-2 L)", "Plástico", 0.050, 4, "🍼"),
                    ("lata", "Lata de Aluminio (355 ml)", "Aluminio", 0.015, 3, "🥫"),
                    ("libreta", "Libreta / Cuaderno usado", "Papel", 0.350, 10, "📓"),
                    ("hojas", "Puñado de hojas (~20 hojas)", "Papel", 0.100, 3, "📄"),
                    ("carton", "Caja de Cartón mediana", "Cartón", 0.250, 8, "📦"),
                    ("vidrio", "Botella de Vidrio estándar", "Vidrio", 0.250, 5, "🍾"),
                ],
            )

        cur.execute("SELECT COUNT(*) AS c FROM puntos_acopio")
        if cur.fetchone()["c"] == 0:
            cur.executemany(
                "INSERT INTO puntos_acopio (codigo_qr, nombre, pin_validacion, nivel_llenado, estado) VALUES (%s, %s, %s, %s, %s)",
                [
                    ("PA-01", "Contenedor Edificio Sistemas", "1024", 85, "Activo"),
                    ("PA-02", "Contenedor Cafetería Central", "2048", 45, "Activo"),
                    ("PA-03", "Contenedor Biblioteca", "3072", 20, "Activo"),
                ],
            )

        cur.execute("SELECT id FROM usuarios WHERE correo = %s", ("edgar@itm.mx",))
        estudiante = cur.fetchone()
        if not estudiante:
            cur.execute(
                """
                INSERT INTO usuarios (nombre, correo, password, rol, carrera, numero_control, puntos, kg_totales)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                ("Edgar García", "edgar@itm.mx", "1234", "estudiante", "Ingeniería en Sistemas", "22120643", 120, 12.0),
            )
            conn.commit()
            uid_demo = cur.lastrowid
        else:
            uid_demo = estudiante["id"]

        cur.execute("SELECT id FROM usuarios WHERE correo = %s", ("admin@itm.mx",))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO usuarios (nombre, correo, password, rol, carrera)
                VALUES (%s, %s, %s, %s, %s)
                """,
                ("Administrador ITM", "admin@itm.mx", "admin123", "admin", "Gestión Ambiental"),
            )

        cur.execute("SELECT COUNT(*) AS c FROM recompensas")
        if cur.fetchone()["c"] == 0:
            cur.executemany(
                "INSERT INTO recompensas (titulo, descripcion, costo_pts, ubicacion, estado) VALUES (%s, %s, %s, %s, %s)",
                [
                    ("Café gratis", "Café americano en cafetería del ITM", 100, "Cafetería Central", "Activa"),
                    ("Descuento papelería", "20% de descuento en papelería", 150, "Papelería ITM", "Activa"),
                    ("Botella reutilizable", "Botella ecológica oficial del ITM", 200, "Oficina Sustentabilidad", "Activa"),
                    ("Kit ecológico", "Kit con productos sostenibles", 250, "Oficina Sustentabilidad", "Inactiva"),
                    ("Entrada evento", "Entrada a evento institucional", 300, "Auditorio ITM", "Activa"),
                ],
            )

        cur.execute("SELECT COUNT(*) AS c FROM registros")
        if cur.fetchone()["c"] == 0:
            cur.executemany(
                """
                INSERT INTO registros (usuario_id, punto_acopio, detalle, material, cantidad_kg, puntos_ganados, estado, fecha)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (uid_demo, "Contenedor Edificio Sistemas", "4x Botella PET (500-600 ml)", "Plástico", 0.100, 8, "Validado", "2026-11-25 10:15:00"),
                    (uid_demo, "Contenedor Cafetería Central", "3x Libreta / Cuaderno usado", "Papel", 1.050, 30, "Validado", "2026-11-26 12:30:00"),
                    (uid_demo, "Contenedor Biblioteca", "2x Botella de Vidrio estándar", "Vidrio", 0.500, 10, "Validado", "2026-11-28 09:45:00"),
                    (uid_demo, "Contenedor Edificio Sistemas", "3x Caja de Cartón mediana", "Cartón", 0.750, 24, "Validado", "2026-11-30 14:20:00"),
                    (uid_demo, "Canje Tienda", "Canje: Café gratis", "Canje", 0.000, -100, "Canjeado", "2026-11-30 16:05:00"),
                    (uid_demo, "Centro de Acopio (Báscula)", "Entrega a granel", "Papel", 2.500, 25, "Pendiente", "2026-12-01 08:30:00"),
                ],
            )

        conn.commit()
        cur.close()
        conn.close()
    except Error as e:
        print(f"[Error MySQL al inicializar]: {e}")


# --- RUTAS DE ACCESO ---
@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    registro_msg = request.args.get("registro_msg")
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cfg = obtener_config(cur)

    if request.method == "POST":
        cur.execute(
            "SELECT * FROM usuarios WHERE correo = %s AND password = %s",
            (request.form.get("correo"), request.form.get("password")),
        )
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user:
            session["user_id"] = user["id"]
            session["rol"] = user["rol"]
            return redirect(url_for("admin_panel" if user["rol"] == "admin" else "estudiante_app"))
        error = "Credenciales incorrectas."
    else:
        cur.close()
        conn.close()

    return render_template("login.html", error=error, registro_msg=registro_msg, cfg=cfg)


@app.route("/registro", methods=["POST"])
def registro_usuario():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cfg = obtener_config(cur)

    if not cfg["permitir_registro"]:
        cur.close()
        conn.close()
        return render_template("login.html", error="El registro de nuevos usuarios está deshabilitado.", cfg=cfg)

    nombre = request.form.get("nombre", "").strip()
    correo = request.form.get("correo", "").strip().lower()
    carrera = request.form.get("carrera", "Ingeniería en Sistemas").strip()
    password = request.form.get("password", "").strip()

    if not nombre or not correo or len(password) < 4:
        cur.close()
        conn.close()
        return render_template("login.html", error="Completa todos los campos (contraseña de al menos 4 caracteres).", cfg=cfg)

    try:
        cur.execute(
            """
            INSERT INTO usuarios (nombre, correo, password, rol, carrera, puntos, kg_totales)
            VALUES (%s, %s, %s, 'estudiante', %s, 0, 0.000)
            """,
            (nombre, correo, password, carrera),
        )
        conn.commit()
        cur.close()
        conn.close()
        return redirect(url_for("login", registro_msg="Cuenta creada. Ya puedes iniciar sesión."))
    except Error:
        conn.rollback()
        cur.close()
        conn.close()
        return render_template("login.html", error="Ese correo ya está registrado.", cfg=cfg)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# --- RUTAS ESTUDIANTE ---
@app.route("/app", methods=["GET", "POST"])
def estudiante_app():
    if session.get("rol") != "estudiante":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    uid = session["user_id"]
    msg = request.args.get("msg")

    cfg = obtener_config(cur)
    catalogo = obtener_catalogo(cur)
    puntos_qr = obtener_puntos_acopio(cur, solo_activos=True)

    limite_pz = int(cfg["limite_piezas"])
    factor_co2 = float(cfg["factor_co2"])
    pts_por_kg = int(cfg["puntos_por_kg"])

    if request.method == "POST":
        modo = request.form.get("modo")
        punto = request.form.get("punto_acopio", "").strip()
        pin_ingresado = request.form.get("pin_validacion", "").strip()

        # Verificar PIN dinámico del punto de acopio seleccionado (validación estricta)
        cur.execute("SELECT pin_validacion FROM puntos_acopio WHERE nombre = %s AND estado = 'Activo'", (punto,))
        punto_row = cur.fetchone()
        pin_esperado = str(punto_row["pin_validacion"]).strip() if (punto_row and punto_row["pin_validacion"]) else ""
        pin_valido = bool(pin_esperado and pin_ingresado and pin_ingresado == pin_esperado)

        if modo == "piezas":
            item_key = request.form.get("item_key")
            cantidad = int(request.form.get("cantidad", 1))
            if 1 <= cantidad <= limite_pz and item_key in catalogo:
                item = catalogo[item_key]
                kg_total = round(item["kg"] * cantidad, 3)
                pts_total = item["pts"] * cantidad
                detalle = f"{cantidad}x {item['nombre']}"

                # SOLO valida al instante si se ingresó el PIN correcto; de lo contrario SIEMPRE queda Pendiente
                estado_ini = "Validado" if pin_valido else "Pendiente"

                cur.execute(
                    """
                    INSERT INTO registros (usuario_id, punto_acopio, detalle, material, cantidad_kg, puntos_ganados, estado)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (uid, punto, detalle, item["material"], kg_total, pts_total, estado_ini),
                )
                folio_id = cur.lastrowid

                if estado_ini == "Validado":
                    cur.execute(
                        "UPDATE usuarios SET puntos = puntos + %s, kg_totales = kg_totales + %s WHERE id = %s",
                        (pts_total, kg_total, uid),
                    )
                conn.commit()
                cur.close()
                conn.close()

                if estado_ini == "Validado":
                    aviso = f"¡Folio #UDX-{folio_id:04d} validado al instante! +{pts_total} pts ({kg_total} kg)"
                elif pin_ingresado and not pin_valido:
                    aviso = f"Folio #UDX-{folio_id:04d} en Pendiente (PIN incorrecto). Solicita validación al encargado."
                else:
                    aviso = f"Folio #UDX-{folio_id:04d} registrado como Pendiente. Muestra este folio al encargado en el punto de acopio."
                return redirect(url_for("estudiante_app", msg=aviso))

        elif modo == "granel":
            material = request.form.get("material_granel")
            kg_total = float(request.form.get("kg_granel", 0))
            if kg_total > 0:
                pts_total = int(kg_total * pts_por_kg)
                estado_ini = "Validado" if pin_valido else "Pendiente"
                punto_destino = punto or "Centro de Acopio (Báscula)"

                cur.execute(
                    """
                    INSERT INTO registros (usuario_id, punto_acopio, detalle, material, cantidad_kg, puntos_ganados, estado)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (uid, punto_destino, "Entrega a granel", material, kg_total, pts_total, estado_ini),
                )
                folio_id = cur.lastrowid

                if estado_ini == "Validado":
                    cur.execute(
                        "UPDATE usuarios SET puntos = puntos + %s, kg_totales = kg_totales + %s WHERE id = %s",
                        (pts_total, kg_total, uid),
                    )
                conn.commit()
                cur.close()
                conn.close()

                if estado_ini == "Validado":
                    aviso = f"¡Folio #UDX-{folio_id:04d} validado en báscula! +{pts_total} pts ({kg_total} kg)"
                elif pin_ingresado and not pin_valido:
                    aviso = f"Folio #UDX-{folio_id:04d} en Pendiente (PIN incorrecto). Pasa con el encargado para validar."
                else:
                    aviso = f"Folio #UDX-{folio_id:04d} registrado como Pendiente. Pasa con el encargado para validar tus puntos."
                return redirect(url_for("estudiante_app", msg=aviso))

    cur.execute("SELECT * FROM usuarios WHERE id = %s", (uid,))
    user = cur.fetchone()
    user["kg_totales"] = float(user["kg_totales"])

    cur.execute("SELECT * FROM registros WHERE usuario_id = %s ORDER BY id DESC", (uid,))
    historial = cur.fetchall()

    cur.execute("SELECT * FROM recompensas WHERE estado = 'Activa'")
    recompensas = cur.fetchall()

    cur.execute("SELECT * FROM notificaciones WHERE activa = 1 ORDER BY id DESC")
    notificaciones_activas = cur.fetchall()

    cur.close()
    conn.close()

    co2 = round(user["kg_totales"] * factor_co2, 2)
    return render_template(
        "estudiante.html",
        user=user,
        historial=historial,
        recompensas=recompensas,
        notificaciones_activas=notificaciones_activas,
        catalogo=catalogo,
        puntos_qr=puntos_qr,
        limite_pz=limite_pz,
        min_canje=int(cfg["min_puntos_canje"]),
        co2=co2,
        msg=msg,
    )


@app.route("/app/canjear/<int:rec_id>", methods=["POST"])
def canjear_recompensa(rec_id):
    if session.get("rol") != "estudiante":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    uid = session["user_id"]
    cfg = obtener_config(cur)

    cur.execute("SELECT * FROM usuarios WHERE id = %s", (uid,))
    user = cur.fetchone()
    cur.execute("SELECT * FROM recompensas WHERE id = %s AND estado = 'Activa'", (rec_id,))
    rec = cur.fetchone()

    if rec and user["puntos"] >= rec["costo_pts"] and rec["costo_pts"] >= int(cfg["min_puntos_canje"]):
        cur.execute("UPDATE usuarios SET puntos = puntos - %s WHERE id = %s", (rec["costo_pts"], uid))
        cur.execute(
            """
            INSERT INTO registros (usuario_id, punto_acopio, detalle, material, cantidad_kg, puntos_ganados, estado)
            VALUES (%s, 'Canje Tienda', %s, 'Canje', 0, %s, 'Canjeado')
            """,
            (uid, f"Canje: {rec['titulo']}", -rec["costo_pts"]),
        )
        conn.commit()
        cur.close()
        conn.close()
        return redirect(url_for("estudiante_app", msg=f"¡Canjeaste '{rec['titulo']}'! Muestra este mensaje en {rec['ubicacion']}."))

    cur.close()
    conn.close()
    return redirect(url_for("estudiante_app", msg="Puntos insuficientes o recompensa debajo del mínimo de canje."))


@app.route("/app/perfil/editar", methods=["POST"])
def editar_perfil_estudiante():
    if session.get("rol") != "estudiante":
        return redirect(url_for("login"))

    uid = session["user_id"]
    nombre = request.form.get("nombre", "").strip()
    correo = request.form.get("correo", "").strip().lower()
    numero_control = request.form.get("numero_control", "").strip()
    carrera = request.form.get("carrera", "Ingeniería en Sistemas").strip()

    if not nombre or not correo:
        return redirect(url_for("estudiante_app", msg="Nombre y correo son obligatorios."))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT foto_url FROM usuarios WHERE id = %s", (uid,))
    actual = cur.fetchone()
    foto_url = actual["foto_url"] if actual else None

    archivo_foto = request.files.get("foto_archivo")
    if archivo_foto and archivo_foto.filename:
        mime = archivo_foto.mimetype or "image/png"
        contenido = archivo_foto.read()
        if len(contenido) <= 2 * 1024 * 1024 and mime in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
            b64 = base64.b64encode(contenido).decode("utf-8")
            foto_url = f"data:{mime};base64,{b64}"

    try:
        cur.execute(
            """
            UPDATE usuarios
            SET nombre=%s, correo=%s, numero_control=%s, carrera=%s, foto_url=%s
            WHERE id=%s
            """,
            (nombre, correo, numero_control or None, carrera, foto_url, uid),
        )
        conn.commit()
        cur.close()
        conn.close()
        return redirect(url_for("estudiante_app", msg="Perfil actualizado correctamente."))
    except Error:
        conn.rollback()
        cur.close()
        conn.close()
        return redirect(url_for("estudiante_app", msg="No se pudo actualizar: ese correo ya está en uso."))


# --- RUTAS ADMINISTRADOR ---
@app.route("/admin")
def admin_panel():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    tab = request.args.get("tab", "dashboard")
    subtab = request.args.get("subtab", "general")
    msg_cfg = request.args.get("msg_cfg")

    conn = get_db()
    cur = conn.cursor(dictionary=True)

    cur.execute(
        """
        SELECT COALESCE(SUM(cantidad_kg), 0) AS kg,
               COALESCE(SUM(CASE WHEN puntos_ganados > 0 THEN puntos_ganados ELSE 0 END), 0) AS pts
        FROM registros WHERE estado = 'Validado'
        """
    )
    stats = cur.fetchone()
    stats["kg"] = float(stats["kg"])

    cur.execute("SELECT COUNT(*) AS total FROM registros WHERE estado = 'Canjeado'")
    recompensas_completadas = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) AS c FROM usuarios WHERE rol = 'estudiante'")
    total_users = cur.fetchone()["c"]

    cur.execute("SELECT * FROM usuarios ORDER BY id ASC")
    todos_usuarios = cur.fetchall()
    for u in todos_usuarios:
        u["kg_totales"] = float(u["kg_totales"])

    buscar_u = request.args.get("q", "").strip().lower()
    if buscar_u:
        usuarios_filtrados = [
            u for u in todos_usuarios
            if buscar_u in u["nombre"].lower() or buscar_u in u["correo"].lower() or buscar_u in (u["carrera"] or "").lower()
        ]
    else:
        usuarios_filtrados = todos_usuarios

    f_inicio = request.args.get("fecha_inicio", "").strip()
    f_fin = request.args.get("fecha_fin", "").strip()
    f_mat = request.args.get("material", "Todos").strip()

    query_reg = """
        SELECT r.*, u.nombre
        FROM registros r
        JOIN usuarios u ON r.usuario_id = u.id
        WHERE 1=1
    """
    params_reg = []
    if f_inicio:
        query_reg += " AND DATE(r.fecha) >= %s"
        params_reg.append(f_inicio)
    if f_fin:
        query_reg += " AND DATE(r.fecha) <= %s"
        params_reg.append(f_fin)
    if f_mat and f_mat != "Todos":
        query_reg += " AND r.material = %s"
        params_reg.append(f_mat)
    query_reg += " ORDER BY r.fecha DESC, r.id DESC"

    cur.execute(query_reg, tuple(params_reg))
    registros = cur.fetchall()

    cur.execute(
        """
        SELECT r.*, u.nombre
        FROM registros r
        JOIN usuarios u ON r.usuario_id = u.id
        ORDER BY r.fecha DESC, r.id DESC
        LIMIT 8
        """
    )
    actividad_reciente = cur.fetchall()

    cur.execute("SELECT * FROM recompensas ORDER BY id ASC")
    recompensas = cur.fetchall()

    cur.execute("SELECT * FROM notificaciones ORDER BY id DESC")
    notificaciones = cur.fetchall()

    cfg = obtener_config(cur)
    catalogo = obtener_catalogo(cur)
    puntos_acopio = obtener_puntos_acopio(cur, solo_activos=False)

    cur.execute(
        """
        SELECT material, COALESCE(SUM(cantidad_kg), 0) AS total_kg
        FROM registros
        WHERE estado = 'Validado' AND material != 'Canje'
        GROUP BY material
        """
    )
    rows_cat = cur.fetchall()
    mapa_cat = {"Papel": 0.0, "Vidrio": 0.0, "Cartón": 0.0}
    for row in rows_cat:
        mapa_cat[row["material"]] = float(row["total_kg"])

    cat_labels = list(mapa_cat.keys())
    cat_values = [round(mapa_cat[k], 3) for k in cat_labels]

    cur.execute(
        """
        SELECT DATE(fecha) AS dia, COALESCE(SUM(cantidad_kg), 0) AS total_kg
        FROM registros
        WHERE estado = 'Validado' AND material != 'Canje'
        GROUP BY DATE(fecha)
        ORDER BY dia ASC
        """
    )
    rows_tiempo = cur.fetchall()
    tiempo_labels = [str(r["dia"]) for r in rows_tiempo]
    tiempo_values = [round(float(r["total_kg"]), 3) for r in rows_tiempo]

    rep_mes = request.args.get("mes", "Todos")
    rep_anio = request.args.get("anio", "Todos")
    rep_query = "SELECT * FROM registros WHERE estado = 'Validado' AND material != 'Canje'"
    rep_params = []
    if rep_mes != "Todos":
        rep_query += " AND MONTH(fecha) = %s"
        rep_params.append(int(rep_mes))
    if rep_anio != "Todos":
        rep_query += " AND YEAR(fecha) = %s"
        rep_params.append(int(rep_anio))

    cur.execute(rep_query, tuple(rep_params))
    rep_rows = cur.fetchall()

    rep_kg = round(sum(float(x["cantidad_kg"]) for x in rep_rows), 2)
    rep_pts = sum(int(x["puntos_ganados"]) for x in rep_rows if int(x["puntos_ganados"]) > 0)
    rep_count = len(rep_rows)

    rep_mat_map = {}
    for x in rep_rows:
        rep_mat_map[x["material"]] = round(rep_mat_map.get(x["material"], 0.0) + float(x["cantidad_kg"]), 3)

    cur.close()
    conn.close()

    return render_template(
        "admin.html",
        tab=tab,
        subtab=subtab,
        msg_cfg=msg_cfg,
        stats=stats,
        recompensas_completadas=recompensas_completadas,
        total_users=total_users,
        usuarios=usuarios_filtrados,
        buscar_u=buscar_u,
        registros=registros,
        f_inicio=f_inicio,
        f_fin=f_fin,
        f_mat=f_mat,
        actividad_reciente=actividad_reciente,
        recompensas=recompensas,
        notificaciones=notificaciones,
        catalogo=catalogo,
        puntos_acopio=puntos_acopio,
        cfg=cfg,
        cat_labels=cat_labels,
        cat_values=cat_values,
        tiempo_labels=tiempo_labels,
        tiempo_values=tiempo_values,
        rep_mes=rep_mes,
        rep_anio=rep_anio,
        rep_kg=rep_kg,
        rep_pts=rep_pts,
        rep_count=rep_count,
        rep_mat_labels=list(rep_mat_map.keys()),
        rep_mat_values=list(rep_mat_map.values()),
    )


# --- CRUD USUARIOS ---
@app.route("/admin/usuarios/guardar", methods=["POST"])
def guardar_usuario():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    uid = request.form.get("id")
    nombre = request.form.get("nombre")
    correo = request.form.get("correo")
    password = request.form.get("password") or "1234"
    rol = request.form.get("rol", "estudiante")
    carrera = request.form.get("carrera", "Ingeniería en Sistemas")
    puntos = int(request.form.get("puntos", 0))

    conn = get_db()
    cur = conn.cursor()
    try:
        if uid:
            cur.execute(
                """
                UPDATE usuarios
                SET nombre=%s, correo=%s, rol=%s, carrera=%s, puntos=%s
                WHERE id=%s
                """,
                (nombre, correo, rol, carrera, puntos, int(uid)),
            )
        else:
            cur.execute(
                """
                INSERT INTO usuarios (nombre, correo, password, rol, carrera, puntos, kg_totales)
                VALUES (%s, %s, %s, %s, %s, %s, 0.000)
                """,
                (nombre, correo, password, rol, carrera, puntos),
            )
        conn.commit()
    except Error as e:
        conn.rollback()
        print(f"[Error guardando usuario]: {e}")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_panel", tab="usuarios"))


@app.route("/admin/usuarios/eliminar/<int:uid>", methods=["POST"])
def eliminar_usuario(uid):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    if uid != session.get("user_id"):
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM usuarios WHERE id = %s", (uid,))
        conn.commit()
        cur.close()
        conn.close()

    return redirect(url_for("admin_panel", tab="usuarios"))


# --- ACCIONES Y CRUD REGISTROS DE RECICLAJE ---
@app.route("/admin/validar/<int:reg_id>", methods=["POST"])
def validar_registro(reg_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM registros WHERE id = %s AND estado = 'Pendiente'", (reg_id,))
    reg = cur.fetchone()

    if reg:
        cur.execute("UPDATE registros SET estado = 'Validado' WHERE id = %s", (reg_id,))
        cur.execute(
            "UPDATE usuarios SET puntos = puntos + %s, kg_totales = kg_totales + %s WHERE id = %s",
            (reg["puntos_ganados"], reg["cantidad_kg"], reg["usuario_id"]),
        )
        conn.commit()

    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="reportes"))


@app.route("/admin/rechazar/<int:reg_id>", methods=["POST"])
def rechazar_registro(reg_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM registros WHERE id = %s", (reg_id,))
    reg = cur.fetchone()

    if reg and reg["estado"] == "Validado":
        cur.execute(
            "UPDATE usuarios SET puntos = GREATEST(0, puntos - %s), kg_totales = GREATEST(0, kg_totales - %s) WHERE id = %s",
            (reg["puntos_ganados"], reg["cantidad_kg"], reg["usuario_id"]),
        )
    if reg:
        cur.execute("UPDATE registros SET estado = 'Rechazado' WHERE id = %s", (reg_id,))
        conn.commit()

    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="reportes"))


@app.route("/admin/registros/editar", methods=["POST"])
def editar_registro():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    reg_id = int(request.form.get("id"))
    material = request.form.get("material")
    nuevo_kg = float(request.form.get("cantidad_kg", 0))
    nuevos_pts = int(request.form.get("puntos_ganados", 0))
    nuevo_estado = request.form.get("estado")

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM registros WHERE id = %s", (reg_id,))
    anterior = cur.fetchone()

    if anterior:
        if anterior["estado"] == "Validado":
            cur.execute(
                "UPDATE usuarios SET puntos = GREATEST(0, puntos - %s), kg_totales = GREATEST(0, kg_totales - %s) WHERE id = %s",
                (anterior["puntos_ganados"], anterior["cantidad_kg"], anterior["usuario_id"]),
            )
        cur.execute(
            """
            UPDATE registros
            SET material=%s, cantidad_kg=%s, puntos_ganados=%s, estado=%s
            WHERE id=%s
            """,
            (material, nuevo_kg, nuevos_pts, nuevo_estado, reg_id),
        )
        if nuevo_estado == "Validado":
            cur.execute(
                "UPDATE usuarios SET puntos = puntos + %s, kg_totales = kg_totales + %s WHERE id = %s",
                (nuevos_pts, nuevo_kg, anterior["usuario_id"]),
            )
        conn.commit()

    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="reportes"))


@app.route("/admin/registros/eliminar/<int:reg_id>", methods=["POST"])
def eliminar_registro(reg_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM registros WHERE id = %s", (reg_id,))
    reg = cur.fetchone()

    if reg:
        if reg["estado"] == "Validado":
            cur.execute(
                "UPDATE usuarios SET puntos = GREATEST(0, puntos - %s), kg_totales = GREATEST(0, kg_totales - %s) WHERE id = %s",
                (reg["puntos_ganados"], reg["cantidad_kg"], reg["usuario_id"]),
            )
        cur.execute("DELETE FROM registros WHERE id = %s", (reg_id,))
        conn.commit()

    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="reportes"))


@app.route("/admin/exportar")
def exportar_csv():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT r.id, u.nombre, r.punto_acopio, r.detalle, r.material, r.cantidad_kg, r.puntos_ganados, r.estado, r.fecha
        FROM registros r
        JOIN usuarios u ON r.usuario_id = u.id
        ORDER BY r.id DESC
        """
    )
    registros = cur.fetchall()
    cur.close()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Estudiante", "Punto Acopio", "Detalle", "Material", "Peso (kg)", "Puntos", "Estado", "Fecha"])
    for r in registros:
        writer.writerow(list(r))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=reporte_uduxi_itm.csv"},
    )


# --- CRUD RECOMPENSAS ---
@app.route("/admin/recompensas/guardar", methods=["POST"])
def guardar_recompensa():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    rec_id = request.form.get("id")
    titulo = request.form.get("titulo")
    descripcion = request.form.get("descripcion")
    costo_pts = int(request.form.get("costo_pts", 100))
    ubicacion = request.form.get("ubicacion", "Cafetería Central")
    estado = request.form.get("estado", "Activa")

    conn = get_db()
    cur = conn.cursor()
    if rec_id:
        cur.execute(
            """
            UPDATE recompensas
            SET titulo=%s, descripcion=%s, costo_pts=%s, ubicacion=%s, estado=%s
            WHERE id=%s
            """,
            (titulo, descripcion, costo_pts, ubicacion, estado, int(rec_id)),
        )
    else:
        cur.execute(
            """
            INSERT INTO recompensas (titulo, descripcion, costo_pts, ubicacion, estado)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (titulo, descripcion, costo_pts, ubicacion, estado),
        )
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="recompensas"))


@app.route("/admin/recompensas/eliminar/<int:rec_id>", methods=["POST"])
def eliminar_recompensa(rec_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM recompensas WHERE id = %s", (rec_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="recompensas"))


# --- CRUD CATÁLOGO DE MATERIALES (BD) ---
@app.route("/admin/materiales/guardar", methods=["POST"])
def guardar_material():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    mat_id = request.form.get("id")
    nombre = request.form.get("nombre", "").strip()
    material = request.form.get("material", "Plástico").strip()
    kg = float(request.form.get("kg", 0.025))
    pts = int(request.form.get("pts", 2))
    icono = (request.form.get("icono") or "♻️").strip()

    conn = get_db()
    cur = conn.cursor()
    try:
        if mat_id:
            cur.execute(
                """
                UPDATE catalogo_materiales
                SET nombre=%s, material=%s, kg=%s, pts=%s, icono=%s
                WHERE id=%s
                """,
                (nombre, material, kg, pts, icono, int(mat_id)),
            )
        else:
            base_clave = slug_clave(nombre)
            clave = base_clave
            contador = 1
            while True:
                cur.execute("SELECT id FROM catalogo_materiales WHERE clave = %s", (clave,))
                if not cur.fetchone():
                    break
                contador += 1
                clave = f"{base_clave}_{contador}"

            cur.execute(
                """
                INSERT INTO catalogo_materiales (clave, nombre, material, kg, pts, icono)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (clave, nombre, material, kg, pts, icono),
            )
        conn.commit()
        msg = "Material guardado en base de datos."
    except Error as e:
        conn.rollback()
        msg = f"Error al guardar material: {e}"
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_panel", tab="config", subtab="materiales", msg_cfg=msg))


@app.route("/admin/materiales/eliminar/<int:mat_id>", methods=["POST"])
def eliminar_material(mat_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM catalogo_materiales WHERE id = %s", (mat_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="config", subtab="materiales", msg_cfg="Material eliminado de base de datos."))


# --- CRUD PUNTOS DE RECICLAJE Y PIN DINÁMICO (BD) ---
@app.route("/admin/puntos/guardar", methods=["POST"])
def guardar_punto():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    punto_id = request.form.get("id")
    codigo_qr = request.form.get("codigo_qr", "").strip().upper()
    nombre = request.form.get("nombre", "").strip()
    pin_validacion = request.form.get("pin_validacion", "1024").strip() or "1024"
    nivel_llenado = int(request.form.get("nivel_llenado", 0))
    estado = request.form.get("estado", "Activo")

    conn = get_db()
    cur = conn.cursor()
    try:
        if punto_id:
            cur.execute(
                """
                UPDATE puntos_acopio
                SET codigo_qr=%s, nombre=%s, pin_validacion=%s, nivel_llenado=%s, estado=%s
                WHERE id=%s
                """,
                (codigo_qr, nombre, pin_validacion, nivel_llenado, estado, int(punto_id)),
            )
        else:
            cur.execute(
                """
                INSERT INTO puntos_acopio (codigo_qr, nombre, pin_validacion, nivel_llenado, estado)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (codigo_qr, nombre, pin_validacion, nivel_llenado, estado),
            )
        conn.commit()
        msg = "Punto de reciclaje y PIN guardados en base de datos."
    except Error as e:
        conn.rollback()
        msg = f"Error al guardar punto de reciclaje: {e}"
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_panel", tab="config", subtab="puntos_qr", msg_cfg=msg))


@app.route("/admin/puntos/eliminar/<int:punto_id>", methods=["POST"])
def eliminar_punto(punto_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM puntos_acopio WHERE id = %s", (punto_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="config", subtab="puntos_qr", msg_cfg="Punto de reciclaje eliminado."))


# --- CRUD NOTIFICACIONES PERSONALIZADAS (BD) ---
@app.route("/admin/notificaciones/agregar", methods=["POST"])
def agregar_notificacion():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    titulo = request.form.get("titulo", "").strip()
    mensaje = request.form.get("mensaje", "").strip()
    tipo = request.form.get("tipo", "Aviso").strip()

    if titulo and mensaje:
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO notificaciones (titulo, mensaje, tipo, activa) VALUES (%s, %s, %s, 1)",
            (titulo, mensaje, tipo),
        )
        conn.commit()
        cur.close()
        conn.close()

    return redirect(url_for("admin_panel", tab="config", subtab="notificaciones", msg_cfg="Notificación agregada."))


@app.route("/admin/notificaciones/toggle/<int:notif_id>", methods=["POST"])
def toggle_notificacion(notif_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE notificaciones SET activa = IF(activa = 1, 0, 1) WHERE id = %s", (notif_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="config", subtab="notificaciones", msg_cfg="Estado de notificación actualizado."))


@app.route("/admin/notificaciones/eliminar/<int:notif_id>", methods=["POST"])
def eliminar_notificacion(notif_id):
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM notificaciones WHERE id = %s", (notif_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="config", subtab="notificaciones", msg_cfg="Notificación eliminada."))


# --- GUARDAR CONFIGURACIÓN ---
@app.route("/admin/config/guardar", methods=["POST"])
def guardar_config():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    subtab = request.form.get("subtab", "general")
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    actual = obtener_config(cur)

    nombre_plat = request.form.get("nombre_plataforma", actual["nombre_plataforma"])
    institucion = request.form.get("institucion", actual["institucion"])
    correo = request.form.get("correo_contacto", actual["correo_contacto"])
    pts_kg = int(request.form.get("puntos_por_kg", actual["puntos_por_kg"]))
    min_canje = int(request.form.get("min_puntos_canje", actual["min_puntos_canje"]))
    limite_pz = int(request.form.get("limite_piezas", actual["limite_piezas"]))
    factor_co2 = float(request.form.get("factor_co2", actual["factor_co2"]))
    sesion_min = int(request.form.get("sesion_minutos", actual["sesion_minutos"]))

    if subtab == "general":
        permitir_reg = 1 if request.form.get("permitir_registro") == "on" else 0
        requiere_aprob = 1 if request.form.get("requiere_aprobacion") == "on" else 0
    else:
        permitir_reg = int(actual["permitir_registro"])
        requiere_aprob = int(actual["requiere_aprobacion"])

    if subtab == "notificaciones":
        notif_dep = 1 if request.form.get("notif_depositos") == "on" else 0
        notif_cont = 1 if request.form.get("notif_alertas_contenedor") == "on" else 0
    else:
        notif_dep = int(actual["notif_depositos"])
        notif_cont = int(actual["notif_alertas_contenedor"])

    if subtab == "seguridad":
        doble_val = 1 if request.form.get("doble_validacion_admin") == "on" else 0
    else:
        doble_val = int(actual["doble_validacion_admin"])

    logo_url = actual["logo_url"]
    archivo_logo = request.files.get("logo_archivo")
    if archivo_logo and archivo_logo.filename:
        mime = archivo_logo.mimetype or "image/png"
        contenido = archivo_logo.read()
        if len(contenido) <= 2 * 1024 * 1024 and mime in ("image/png", "image/jpeg", "image/jpg"):
            b64 = base64.b64encode(contenido).decode("utf-8")
            logo_url = f"data:{mime};base64,{b64}"

    cur.execute(
        """
        UPDATE configuracion
        SET nombre_plataforma=%s, institucion=%s, correo_contacto=%s,
            permitir_registro=%s, requiere_aprobacion=%s,
            puntos_por_kg=%s, min_puntos_canje=%s,
            limite_piezas=%s, factor_co2=%s,
            logo_url=%s, notif_depositos=%s, notif_alertas_contenedor=%s,
            sesion_minutos=%s, doble_validacion_admin=%s
        WHERE id=1
        """,
        (
            nombre_plat, institucion, correo,
            permitir_reg, requiere_aprob,
            pts_kg, min_canje,
            limite_pz, factor_co2,
            logo_url, notif_dep, notif_cont,
            sesion_min, doble_val,
        ),
    )
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel", tab="config", subtab=subtab, msg_cfg="Configuración guardada correctamente."))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)