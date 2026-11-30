import os
import re
from functools import wraps
from decimal import Decimal
from flask import Flask, render_template_string, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "clave-secreta-cambiar")

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "gestion_ventas_db"),
}

TURNOS_VALIDOS = ("mañana", "tarde", "terreno")
ESTADOS_VALIDOS = ("En gestión", "Verificando", "Aprobada", "Instalada / Cerrada", "Caída")


def get_db():
    return mysql.connector.connect(**DB_CONFIG)


def slug_username(nombre_completo: str) -> str:
    limpio = re.sub(r"[^a-zA-Z0-9\s]", "", nombre_completo).strip().lower()
    partes = limpio.split()
    return ".".join(partes) if partes else "vendedor"


def asegurar_cuenta_portin(cursor, nombre_portin: str) -> int:
    """
    Busca al vendedor portin por nombre completo.
    Si no existe, crea su cuenta con rol 'vendedor' y es_portin=1.
    Retorna su id de usuario.
    """
    nombre_limpio = " ".join(nombre_portin.strip().split())
    cursor.execute(
        "SELECT id, es_portin FROM usuarios WHERE LOWER(nombre_completo) = LOWER(%s)",
        (nombre_limpio,),
    )
    fila = cursor.fetchone()
    if fila:
        usuario_id, es_portin = fila
        if not es_portin:
            cursor.execute("UPDATE usuarios SET es_portin = 1 WHERE id = %s", (usuario_id,))
        return usuario_id

    base_user = slug_username(nombre_limpio)
    username = base_user
    sufijo = 1
    while True:
        cursor.execute("SELECT id FROM usuarios WHERE username = %s", (username,))
        if not cursor.fetchone():
            break
        sufijo += 1
        username = f"{base_user}{sufijo}"

    clave_temporal = generate_password_hash("Movistar123!")
    cursor.execute(
        """
        INSERT INTO usuarios (nombre_completo, username, password_hash, rol, es_portin)
        VALUES (%s, %s, %s, 'vendedor', 1)
        """,
        (nombre_limpio, username, clave_temporal),
    )
    return cursor.lastrowid


def login_requerido(f):
    @wraps(f)
    def decorada(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorada


def admin_requerido(f):
    @wraps(f)
    def decorada(*args, **kwargs):
        if session.get("rol") != "administrador":
            flash("Acceso restringido a administradores.", "error")
            return redirect(url_for("dato_comision"))
        return f(*args, **kwargs)
    return decorada


LOGIN_HTML = """
<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>Login</title></head>
<body>
  <h2>Iniciar sesión</h2>
  {% for cat, msg in get_flashed_messages(with_categories=true) %}
    <p><strong>[{{ cat }}]</strong> {{ msg }}</p>
  {% endfor %}
  <form method="post">
    <label>Usuario o nombre completo:</label><br>
    <input type="text" name="identificador" required><br><br>
    <label>Contraseña:</label><br>
    <input type="password" name="password" required><br><br>
    <button type="submit">Entrar</button>
  </form>
</body>
</html>
"""

ADMIN_HTML = """
<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>Panel Admin - Ventas y Portin</title></head>
<body>
  <p>Sesión: <strong>{{ session.nombre_completo }}</strong> ({{ session.rol }}) |
     <a href="{{ url_for('dato_comision') }}">Ver bandeja Dato Comisión</a> |
     <a href="{{ url_for('logout') }}">Salir</a></p>
  {% for cat, msg in get_flashed_messages(with_categories=true) %}
    <p><strong>[{{ cat }}]</strong> {{ msg }}</p>
  {% endfor %}

  <h3>Cargar nueva venta</h3>
  <form method="post" action="{{ url_for('crear_venta') }}">
    <label>Ítem / Plan / Producto:</label>
    <input type="text" name="item_o_plan" required><br><br>

    <label>Vendedor real (quien ejecuta/cierra):</label>
    <input type="text" name="vendedor_real_nombre" placeholder="Ej: Juan Pérez" required><br><br>

    <label>Vendedor portin (nombre completo - filtro y comisión):</label>
    <input type="text" name="vendedor_portin_nombre" value="Ismael Gordillo" required><br><br>

    <label>Turno:</label>
    <select name="turno">
      <option value="mañana">mañana</option>
      <option value="tarde">tarde</option>
      <option value="terreno">terreno</option>
    </select><br><br>

    <label>Comisión portin ($):</label>
    <input type="number" step="0.01" name="comision_portin" value="0.00" required><br><br>

    <label>Estado del proceso:</label>
    <select name="estado_proceso">
      {% for est in estados %}
        <option value="{{ est }}">{{ est }}</option>
      {% endfor %}
    </select><br><br>

    <button type="submit">Guardar venta</button>
  </form>

  <hr>
  <h3>Filtrar ventas</h3>
  <form method="get">
    <input type="text" name="filtro_portin" value="{{ filtro_portin }}" placeholder="Filtrar por vendedor portin">
    <select name="filtro_turno">
      <option value="">Todos los turnos</option>
      {% for t in turnos %}
        <option value="{{ t }}" {% if filtro_turno == t %}selected{% endif %}>{{ t }}</option>
      {% endfor %}
    </select>
    <button type="submit">Filtrar</button>
  </form>

  <table border="1" cellpadding="6" cellspacing="0">
    <thead>
      <tr>
        <th>ID</th>
        <th>Ítem</th>
        <th>Vendedor real</th>
        <th>Vendedor portin</th>
        <th>Turno</th>
        <th>Comisión portin</th>
        <th>Estado proceso</th>
        <th>Actualizar estado</th>
      </tr>
    </thead>
    <tbody>
      {% for v in ventas %}
      <tr>
        <td>{{ v.id }}</td>
        <td>{{ v.item_o_plan }}</td>
        <td>{{ v.vendedor_real }}</td>
        <td>{{ v.vendedor_portin }}</td>
        <td>{{ v.turno }}</td>
        <td>${{ v.comision_portin }}</td>
        <td>{{ v.estado_proceso }}</td>
        <td>
          <form method="post" action="{{ url_for('actualizar_estado', venta_id=v.id) }}">
            <select name="estado_proceso">
              {% for est in estados %}
                <option value="{{ est }}" {% if v.estado_proceso == est %}selected{% endif %}>{{ est }}</option>
              {% endfor %}
            </select>
            <button type="submit">Guardar</button>
          </form>
        </td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
</body>
</html>
"""

COMISION_HTML = """
<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>Dato Comisión - Seguimiento</title></head>
<body>
  <p>Asesor: <strong>{{ session.nombre_completo }}</strong> ({{ session.rol }}) |
     {% if session.rol == 'administrador' %}
       <a href="{{ url_for('panel_admin') }}">Panel Admin</a> |
     {% endif %}
     <a href="{{ url_for('logout') }}">Salir</a></p>

  <h2>Dato Comisión — Seguimiento de ventas</h2>

  <form method="get">
    {% if session.rol == 'administrador' %}
      <label>Asesor portin:</label>
      <input type="text" name="asesor" value="{{ asesor_objetivo }}" placeholder="Ej: Ismael Gordillo">
    {% endif %}
    <label>Turno:</label>
    <select name="turno">
      <option value="">Todos</option>
      {% for t in turnos %}
        <option value="{{ t }}" {% if filtro_turno == t %}selected{% endif %}>{{ t }}</option>
      {% endfor %}
    </select>
    <button type="submit">Aplicar</button>
  </form>
  <br>

  <table border="1" cellpadding="6" cellspacing="0">
    <thead>
      <tr>
        <th>Venta / Ítem</th>
        <th>Vendedor real</th>
        <th>Turno</th>
        <th>Estado del proceso</th>
        <th>Comisión portin</th>
        <th>Última actualización</th>
      </tr>
    </thead>
    <tbody>
      {% for item in registros %}
      <tr>
        <td>{{ item.item_o_plan }}</td>
        <td>{{ item.vendedor_real }}</td>
        <td>{{ item.turno }}</td>
        <td><strong>{{ item.estado_proceso }}</strong></td>
        <td>${{ item.comision_portin }}</td>
        <td>{{ item.actualizado_en }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
</body>
</html>
"""


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identificador = request.form["identificador"].strip()
        password = request.form["password"]

        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT id, nombre_completo, username, password_hash, rol, activo
            FROM usuarios
            WHERE username = %s OR LOWER(nombre_completo) = LOWER(%s)
            """,
            (identificador, identificador),
        )
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user and user["activo"] and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["nombre_completo"] = user["nombre_completo"]
            session["rol"] = user["rol"]
            if user["rol"] == "administrador":
                return redirect(url_for("panel_admin"))
            return redirect(url_for("dato_comision"))

        flash("Credenciales inválidas.", "error")

    return render_template_string(LOGIN_HTML)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_requerido
def inicio():
    if session.get("rol") == "administrador":
        return redirect(url_for("panel_admin"))
    return redirect(url_for("dato_comision"))


@app.route("/admin", methods=["GET"])
@login_requerido
@admin_requerido
def panel_admin():
    filtro_portin = request.args.get("filtro_portin", "").strip()
    filtro_turno = request.args.get("filtro_turno", "").strip()

    sql = """
        SELECT v.id, v.item_o_plan, v.turno, v.estado_proceso, v.comision_portin,
               ur.nombre_completo AS vendedor_real,
               up.nombre_completo AS vendedor_portin
        FROM ventas v
        JOIN usuarios ur ON v.vendedor_real_id = ur.id
        JOIN usuarios up ON v.vendedor_portin_id = up.id
        WHERE 1=1
    """
    params = []
    if filtro_portin:
        sql += " AND LOWER(up.nombre_completo) LIKE LOWER(%s)"
        params.append(f"%{filtro_portin}%")
    if filtro_turno in TURNOS_VALIDOS:
        sql += " AND v.turno = %s"
        params.append(filtro_turno)
    sql += " ORDER BY v.id DESC"

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    ventas = cur.fetchall()
    cur.close()
    conn.close()

    return render_template_string(
        ADMIN_HTML,
        ventas=ventas,
        turnos=TURNOS_VALIDOS,
        estados=ESTADOS_VALIDOS,
        filtro_portin=filtro_portin,
        filtro_turno=filtro_turno,
    )


@app.route("/ventas/crear", methods=["POST"])
@login_requerido
@admin_requerido
def crear_venta():
    item_o_plan = request.form["item_o_plan"].strip()
    vendedor_real_nombre = " ".join(request.form["vendedor_real_nombre"].strip().split())
    vendedor_portin_nombre = " ".join(request.form["vendedor_portin_nombre"].strip().split())
    turno = request.form["turno"].strip()
    estado_proceso = request.form["estado_proceso"].strip()
    comision_portin = Decimal(request.form.get("comision_portin", "0.00") or "0.00")

    if turno not in TURNOS_VALIDOS:
        turno = "mañana"
    if estado_proceso not in ESTADOS_VALIDOS:
        estado_proceso = "En gestión"

    conn = get_db()
    cur = conn.cursor()
    try:
        # Asegura o crea cuenta de vendedor para el vendedor real si no existe
        cur.execute(
            "SELECT id FROM usuarios WHERE LOWER(nombre_completo) = LOWER(%s)",
            (vendedor_real_nombre,),
        )
        fila_real = cur.fetchone()
        if fila_real:
            vendedor_real_id = fila_real[0]
        else:
            user_real = slug_username(vendedor_real_nombre)
            cur.execute(
                """
                INSERT INTO usuarios (nombre_completo, username, password_hash, rol, es_portin)
                VALUES (%s, %s, %s, 'vendedor', 0)
                """,
                (vendedor_real_nombre, user_real, generate_password_hash("Movistar123!")),
            )
            vendedor_real_id = cur.lastrowid

        # Asegura o crea cuenta vendedor + datos portin para el vendedor portin
        vendedor_portin_id = asegurar_cuenta_portin(cur, vendedor_portin_nombre)

        cur.execute(
            """
            INSERT INTO ventas
                (item_o_plan, vendedor_real_id, vendedor_portin_id, turno, estado_proceso, comision_portin)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (item_o_plan, vendedor_real_id, vendedor_portin_id, turno, estado_proceso, comision_portin),
        )
        conn.commit()
        flash(
            f"Venta registrada. Comisión portin asignada a '{vendedor_portin_nombre}' (turno: {turno}).",
            "ok",
        )
    except Exception as e:
        conn.rollback()
        flash(f"Error al guardar la venta: {e}", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("panel_admin"))


@app.route("/ventas/<int:venta_id>/estado", methods=["POST"])
@login_requerido
@admin_requerido
def actualizar_estado(venta_id: int):
    nuevo_estado = request.form.get("estado_proceso", "").strip()
    if nuevo_estado not in ESTADOS_VALIDOS:
        flash("Estado no válido.", "error")
        return redirect(url_for("panel_admin"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE ventas SET estado_proceso = %s WHERE id = %s",
        (nuevo_estado, venta_id),
    )
    conn.commit()
    cur.close()
    conn.close()
    flash("Estado actualizado; el asesor portin ya lo ve reflejado.", "ok")
    return redirect(url_for("panel_admin"))


@app.route("/dato-comision", methods=["GET"])
@login_requerido
def dato_comision():
    filtro_turno = request.args.get("turno", "").strip()

    if session.get("rol") == "administrador":
        asesor_objetivo = request.args.get("asesor", "Ismael Gordillo").strip()
        sql = """
            SELECT v.item_o_plan, v.turno, v.estado_proceso, v.comision_portin, v.actualizado_en,
                   ur.nombre_completo AS vendedor_real
            FROM ventas v
            JOIN usuarios ur ON v.vendedor_real_id = ur.id
            JOIN usuarios up ON v.vendedor_portin_id = up.id
            WHERE 1=1
        """
        params = []
        if asesor_objetivo:
            sql += " AND LOWER(up.nombre_completo) LIKE LOWER(%s)"
            params.append(f"%{asesor_objetivo}%")
    else:
        # El vendedor portin solo ve sus ventas por comisión (proceso y vendedor real)
        asesor_objetivo = session["nombre_completo"]
        sql = """
            SELECT v.item_o_plan, v.turno, v.estado_proceso, v.comision_portin, v.actualizado_en,
                   ur.nombre_completo AS vendedor_real
            FROM ventas v
            JOIN usuarios ur ON v.vendedor_real_id = ur.id
            WHERE v.vendedor_portin_id = %s
        """
        params = [session["user_id"]]

    if filtro_turno in TURNOS_VALIDOS:
        sql += " AND v.turno = %s"
        params.append(filtro_turno)

    sql += " ORDER BY v.actualizado_en DESC"

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    registros = cur.fetchall()
    cur.close()
    conn.close()

    return render_template_string(
        COMISION_HTML,
        registros=registros,
        turnos=TURNOS_VALIDOS,
        filtro_turno=filtro_turno,
        asesor_objetivo=asesor_objetivo,
    )


if __name__ == "__main__":
    app.run(debug=True)
