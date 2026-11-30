import os
import re
import secrets
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import text

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'clave-secreta-directv-2026-cambiar')

database_url = os.environ.get('DATABASE_URL', 'sqlite:///directv_ventas.db')
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Matriz Tarifaria Oficial Noviembre 2026 (Sin SuperLite ni Oro Plus HD+)
TARIFARIO = {
    "Todo País menos Patagonia": {
        "Oro HD + Disney + Amazon": {
            "Tarjeta de Crédito": {"precio": "$34.900", "detalle": "70% dto x 12m (Reg. $128.750) | UFF Deco: $0 (2x1)"},
            "Tarjeta de Débito": {"precio": "$55.900", "detalle": "55% dto x 12m (Reg. $128.750) | UFF Deco: $16.500"}
        },
        "Flex 1 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$44.900", "detalle": "24% dto x 8m (Reg. $59.110) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$49.900", "detalle": "15% dto x 6m (Reg. $59.110) | UFF Deco: $16.500"}
        },
        "Flex 2 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$55.900", "detalle": "30% dto x 8m (Reg. $82.960) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$62.900", "detalle": "24% dto x 6m (Reg. $82.960) | UFF Deco: $16.500"}
        }
    },
    "Patagonia": {
        "Oro HD + Disney + Amazon": {
            "Tarjeta de Crédito": {"precio": "$40.624", "detalle": "70% dto x 12m (Reg. $149.865) | UFF Deco: $0 (2x1)"},
            "Tarjeta de Débito": {"precio": "$65.068", "detalle": "55% dto x 12m (Reg. $149.865) | UFF Deco: $16.500"}
        },
        "Flex 1 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$51.370", "detalle": "24% dto x 8m (Reg. $67.628) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$57.091", "detalle": "15% dto x 6m (Reg. $67.628) | UFF Deco: $16.500"}
        },
        "Flex 2 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$63.868", "detalle": "30% dto x 8m (Reg. $94.785) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$71.866", "detalle": "24% dto x 6m (Reg. $94.785) | UFF Deco: $16.500"}
        }
    },
    "Tierra del Fuego": {
        "Oro HD + Disney + Amazon": {
            "Tarjeta de Crédito": {"precio": "$33.573", "detalle": "70% dto x 12m (Reg. $123.855) | UFF Deco: $0 (2x1)"},
            "Tarjeta de Débito": {"precio": "$53.775", "detalle": "55% dto x 12m (Reg. $123.855) | UFF Deco: $16.500"}
        },
        "Flex 1 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$42.455", "detalle": "24% dto x 8m (Reg. $55.891) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$47.182", "detalle": "15% dto x 6m (Reg. $55.891) | UFF Deco: $16.500"}
        },
        "Flex 2 + Dsports + Amazon": {
            "Tarjeta de Crédito": {"precio": "$52.783", "detalle": "30% dto x 8m (Reg. $78.335) | UFF Deco: $0"},
            "Tarjeta de Débito": {"precio": "$59.393", "detalle": "24% dto x 6m (Reg. $78.335) | UFF Deco: $16.500"}
        }
    }
}

COSTO_DECO_EXTRA = {
    "Todo País menos Patagonia": {
        "Tarjeta de Crédito": {"extra_1": "$0 (2x1)", "extra_2": "No aplica", "extra_3": "No aplica", "mensual": "$12.720/mes c/u"},
        "Tarjeta de Débito": {"extra_1": "$16.500", "extra_2": "No aplica", "extra_3": "No aplica", "mensual": "$12.720/mes c/u"}
    },
    "Patagonia": {
        "Tarjeta de Crédito": {"extra_1": "$0 (Bonif 100% x12m)", "extra_2": "$16.500", "extra_3": "$16.500", "mensual": "$13.850/mes (Go Box $12.720)"},
        "Tarjeta de Débito": {"extra_1": "$16.500", "extra_2": "No aplica", "extra_3": "No aplica", "mensual": "$13.850/mes (Go Box $12.720)"}
    },
    "Tierra del Fuego": {
        "Tarjeta de Crédito": {"extra_1": "$0", "extra_2": "$13.636", "extra_3": "$13.636", "mensual": "$11.446/mes (Go Box $10.512)"},
        "Tarjeta de Débito": {"extra_1": "$13.636", "extra_2": "No aplica", "extra_3": "No aplica", "mensual": "$11.446/mes (Go Box $10.512)"}
    }
}

ESTADOS_VENTA = ["Pendiente", "En curso", "Aprobada / Instalada", "Cancelada"]
TURNOS_VENTA = ["Mañana", "Tarde", "Terreno"]


def calcular_detalle_decos(zona, metodo_pago, decos_extra):
    decos_extra = max(0, min(3, int(decos_extra or 0)))
    if decos_extra == 0:
        return "0 decos extra (solo principal) | Costo extra: $0"
    regla = COSTO_DECO_EXTRA.get(zona, {}).get(metodo_pago, {})
    mensual = regla.get("mensual", "")
    detalle_tramos = []
    for i in range(1, decos_extra + 1):
        val = regla.get(f"extra_{i}", "Consultar")
        detalle_tramos.append(f"Deco +{i}: {val}")
    return f"{decos_extra} deco(s) extra ({', '.join(detalle_tramos)}) | Abono deco: {mensual}"


def generar_dni_sintetico(nombre_completo):
    base = re.sub(r'[^A-Za-z0-9]', '', nombre_completo.lower())[:10] or "portin"
    sufijo = secrets.token_hex(2)
    return f"P-{base}-{sufijo}"


def obtener_o_crear_portin(nombre_portin):
    nombre_limpio = " ".join((nombre_portin or "").strip().split())
    if not nombre_limpio:
        return None

    existente = Usuario.query.filter(db.func.lower(Usuario.nombre) == nombre_limpio.lower()).first()
    if existente:
        return existente

    dni_inicial = generar_dni_sintetico(nombre_limpio)
    nuevo_portin = Usuario(
        dni=dni_inicial,
        nombre=nombre_limpio,
        password_hash=generate_password_hash(dni_inicial),
        rol='vendedor',
        activo=True
    )
    db.session.add(nuevo_portin)
    db.session.flush()
    return nuevo_portin


class Usuario(UserMixin, db.Model):
    __tablename__ = 'usuarios'
    id = db.Column(db.Integer, primary_key=True)
    dni = db.Column(db.String(30), unique=True, nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(20), nullable=False, default='vendedor')
    activo = db.Column(db.Boolean, default=True)


class Venta(db.Model):
    __tablename__ = 'ventas'
    id = db.Column(db.Integer, primary_key=True)
    vendedor_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    portin_usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=True)
    vendedor_portin_nombre = db.Column(db.String(120), nullable=False, default='')
    turno = db.Column(db.String(20), nullable=False, default='Mañana')
    fecha_creacion = db.Column(db.DateTime, default=datetime.now)
    fecha_actualizacion = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    cliente_nombre = db.Column(db.String(120), nullable=False)
    cliente_dni = db.Column(db.String(20), nullable=False)
    telefono = db.Column(db.String(40), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    direccion = db.Column(db.String(200), nullable=True)

    zona = db.Column(db.String(50), nullable=False)
    plan = db.Column(db.String(80), nullable=False)
    metodo_pago = db.Column(db.String(50), nullable=False)
    monto_promo = db.Column(db.String(180), nullable=False)
    decos_extra = db.Column(db.Integer, default=0)
    costo_decos_detalle = db.Column(db.String(220), default='')

    estado = db.Column(db.String(40), default='Pendiente', nullable=False)
    motivo = db.Column(db.Text, default='Aguardando revisión de administración')

    vendedor = db.relationship('Usuario', foreign_keys=[vendedor_id], backref='ventas_cargadas')
    portin_usuario = db.relationship('Usuario', foreign_keys=[portin_usuario_id], backref='ventas_comision_portin')


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))


def asegurar_columnas_ventas():
    if db.engine.dialect.name == 'postgresql':
        sentencias = [
            "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS portin_usuario_id INTEGER REFERENCES usuarios(id)",
            "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS vendedor_portin_nombre VARCHAR(120) NOT NULL DEFAULT ''",
            "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS turno VARCHAR(20) NOT NULL DEFAULT 'Mañana'",
            "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS decos_extra INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS costo_decos_detalle VARCHAR(220) NOT NULL DEFAULT ''"
        ]
        for sql in sentencias:
            db.session.execute(text(sql))
        db.session.commit()


with app.app_context():
    db.create_all()
    asegurar_columnas_ventas()
    if not Usuario.query.filter_by(dni='12345678').first():
        admin_inicial = Usuario(
            dni='12345678',
            nombre='Administrador Principal',
            password_hash=generate_password_hash('admin123'),
            rol='admin',
            activo=True
        )
        db.session.add(admin_inicial)
        db.session.commit()


def crear_venta_desde_form(form_data, usuario_id):
    zona = form_data.get('zona')
    plan = form_data.get('plan')
    metodo_pago = form_data.get('metodo_pago')
    decos_extra = int(form_data.get('decos_extra', 0))
    turno = form_data.get('turno', 'Mañana')
    if turno not in TURNOS_VENTA:
        turno = 'Mañana'

    nombre_portin = " ".join((form_data.get('vendedor_portin', '') or '').strip().split())
    usuario_portin = obtener_o_crear_portin(nombre_portin)
    nombre_final_portin = usuario_portin.nombre if usuario_portin else nombre_portin

    info_tarifa = TARIFARIO.get(zona, {}).get(plan, {}).get(metodo_pago, {})
    monto_promo = f"{info_tarifa.get('precio', '')} — {info_tarifa.get('detalle', '')}"
    detalle_decos = calcular_detalle_decos(zona, metodo_pago, decos_extra)

    return Venta(
        vendedor_id=usuario_id,
        portin_usuario_id=usuario_portin.id if usuario_portin else None,
        vendedor_portin_nombre=nombre_final_portin,
        turno=turno,
        cliente_nombre=form_data.get('cliente_nombre', '').strip(),
        cliente_dni=form_data.get('cliente_dni', '').strip(),
        telefono=form_data.get('telefono', '').strip(),
        email=form_data.get('email', '').strip(),
        direccion=form_data.get('direccion', '').strip(),
        zona=zona,
        plan=plan,
        metodo_pago=metodo_pago,
        monto_promo=monto_promo,
        decos_extra=decos_extra,
        costo_decos_detalle=detalle_decos,
        estado='Pendiente',
        motivo='Cargada en el sistema. Pendiente de validación.'
    )


@app.route('/', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('panel_admin' if current_user.rol == 'admin' else 'panel_vendedor'))

    if request.method == 'POST':
        dni = request.form.get('dni', '').strip()
        password = request.form.get('password', '')
        user = Usuario.query.filter_by(dni=dni).first()

        if user and check_password_hash(user.password_hash, password):
            if not user.activo:
                flash('Tu cuenta está desactivada. Contactá a administración.', 'danger')
                return redirect(url_for('login'))
            login_user(user)
            return redirect(url_for('panel_admin' if user.rol == 'admin' else 'panel_vendedor'))
        else:
            flash('DNI o contraseña incorrectos.', 'danger')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/vendedor', methods=['GET', 'POST'])
@login_required
def panel_vendedor():
    if current_user.rol != 'vendedor':
        return redirect(url_for('panel_admin'))

    if request.method == 'POST':
        nueva_venta = crear_venta_desde_form(request.form, current_user.id)
        db.session.add(nueva_venta)
        db.session.commit()
        flash('Cambio completado — Venta cargada.', 'success')
        return redirect(url_for('panel_vendedor'))

    mis_ventas = Venta.query.filter_by(vendedor_id=current_user.id).order_by(Venta.fecha_creacion.desc()).all()
    ventas_comision = Venta.query.filter(
        db.or_(
            Venta.portin_usuario_id == current_user.id,
            db.func.lower(Venta.vendedor_portin_nombre) == current_user.nombre.lower()
        )
    ).order_by(Venta.fecha_creacion.desc()).all()

    return render_template(
        'vendedor.html',
        ventas=mis_ventas,
        ventas_comision=ventas_comision,
        turnos=TURNOS_VENTA,
        tarifario=TARIFARIO,
        costo_decos=COSTO_DECO_EXTRA
    )


@app.route('/admin', methods=['GET', 'POST'])
@login_required
def panel_admin():
    if current_user.rol != 'admin':
        return redirect(url_for('panel_vendedor'))

    if request.method == 'POST':
        nueva_venta = crear_venta_desde_form(request.form, current_user.id)
        db.session.add(nueva_venta)
        db.session.commit()
        flash('Cambio completado — Venta cargada desde administración.', 'success')
        return redirect(url_for('panel_admin'))

    filtro_estado = request.args.get('estado', '')
    filtro_vendedor = request.args.get('vendedor_id', '')
    filtro_portin = request.args.get('portin', '').strip()
    filtro_turno = request.args.get('turno', '')
    solo_mias = request.args.get('solo_mias', '')

    query = Venta.query
    if solo_mias == '1':
        query = query.filter_by(vendedor_id=current_user.id)
    elif filtro_vendedor:
        query = query.filter_by(vendedor_id=int(filtro_vendedor))

    if filtro_portin:
        query = query.filter(Venta.vendedor_portin_nombre.ilike(f"%{filtro_portin}%"))
    if filtro_turno:
        query = query.filter_by(turno=filtro_turno)
    if filtro_estado:
        query = query.filter_by(estado=filtro_estado)

    ventas = query.order_by(Venta.fecha_creacion.desc()).all()
    mis_ventas_admin = Venta.query.filter_by(vendedor_id=current_user.id).order_by(Venta.fecha_creacion.desc()).all()
    usuarios_activos = Usuario.query.filter_by(activo=True).order_by(Usuario.nombre).all()

    return render_template(
        'admin.html',
        ventas=ventas,
        mis_ventas_admin=mis_ventas_admin,
        usuarios_activos=usuarios_activos,
        estados=ESTADOS_VENTA,
        turnos=TURNOS_VENTA,
        filtro_estado=filtro_estado,
        filtro_vendedor=filtro_vendedor,
        filtro_portin=filtro_portin,
        filtro_turno=filtro_turno,
        solo_mias=solo_mias,
        tarifario=TARIFARIO,
        costo_decos=COSTO_DECO_EXTRA
    )


@app.route('/admin/venta/<int:venta_id>/actualizar', methods=['POST'])
@login_required
def actualizar_venta(venta_id):
    if current_user.rol != 'admin':
        return redirect(url_for('panel_vendedor'))

    venta = db.session.get(Venta, venta_id)
    if venta:
        venta.estado = request.form.get('estado')
        venta.motivo = request.form.get('motivo', '').strip()
        db.session.commit()
        flash(f'Cambio completado — Venta #{venta.id} en "{venta.estado}".', 'success')
    return redirect(url_for('panel_admin'))


@app.route('/admin/usuarios', methods=['GET', 'POST'])
@login_required
def gestionar_usuarios():
    if current_user.rol != 'admin':
        return redirect(url_for('panel_vendedor'))

    if request.method == 'POST':
        accion = request.form.get('accion')

        if accion == 'crear':
            dni = request.form.get('dni').strip()
            if Usuario.query.filter_by(dni=dni).first():
                flash('Ya existe un usuario con ese DNI.', 'danger')
            else:
                nuevo = Usuario(
                    dni=dni,
                    nombre=request.form.get('nombre').strip(),
                    password_hash=generate_password_hash(request.form.get('password')),
                    rol=request.form.get('rol'),
                    activo=True
                )
                db.session.add(nuevo)
                db.session.commit()
                flash('Cambio completado — Usuario creado.', 'success')

        elif accion == 'editar':
            user_id = int(request.form.get('user_id'))
            usuario = db.session.get(Usuario, user_id)
            if usuario:
                usuario.rol = request.form.get('rol')
                usuario.activo = (request.form.get('activo') == '1')
                nueva_pass = request.form.get('nueva_password', '').strip()
                if nueva_pass:
                    usuario.password_hash = generate_password_hash(nueva_pass)
                db.session.commit()
                flash('Cambio completado — Usuario actualizado.', 'success')

        return redirect(url_for('gestionar_usuarios'))

    usuarios = Usuario.query.order_by(Usuario.rol, Usuario.nombre).all()
    return render_template('usuarios.html', usuarios=usuarios)


if __name__ == '__main__':
    app.run(debug=True)
