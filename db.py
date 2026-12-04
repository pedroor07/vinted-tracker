"""Lógica del control de inventario de reventa en Vinted.

Este archivo no depende de Streamlit, así que se puede probar por separado.
La base de datos es un único archivo SQLite (vinted.db) que se crea sola.
"""

import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).with_name("vinted.db")

COLUMNAS_DDL = """
    producto           TEXT NOT NULL,
    marca              TEXT NOT NULL,
    color              TEXT NOT NULL,
    talla              TEXT NOT NULL DEFAULT 'sintalla',
    fecha_publicacion  TEXT NOT NULL,            -- AAAA-MM-DD
    precio_compra      DOUBLE PRECISION NOT NULL,
    estado             TEXT NOT NULL DEFAULT 'en_venta',  -- en_venta | vendida
    precio_venta       DOUBLE PRECISION,
    fecha_venta        TEXT,                     -- AAAA-MM-DD
    gastos             DOUBLE PRECISION DEFAULT 0  -- comisión, envío, etc.
"""


# ----------------------------------------------------------------------------
# Base de datos
#   - Sin URL  -> archivo local SQLite (vinted.db), para usar en tu ordenador.
#   - Con URL  -> PostgreSQL online (por ejemplo Supabase), para usar desde
#                 cualquier dispositivo. El resto del código es idéntico.
# ----------------------------------------------------------------------------
class Conexion:
    """Envoltorio mínimo para que SQLite y PostgreSQL se usen igual."""

    def __init__(self, tipo, destino):
        self.tipo = tipo          # "sqlite" o "postgres"
        self.destino = destino    # ruta del archivo o URL de conexión
        self.raw = self._abrir()

    def _abrir(self):
        if self.tipo == "sqlite":
            return sqlite3.connect(self.destino, check_same_thread=False)
        import psycopg2  # solo hace falta si usas la base de datos online

        return psycopg2.connect(self.destino, connect_timeout=15)

    def _adaptar(self, sql):
        # En SQLite los parámetros son '?', en PostgreSQL son '%s'.
        return sql.replace("?", "%s") if self.tipo == "postgres" else sql

    def ejecutar(self, sql, params=()):
        """Ejecuta una consulta y devuelve el cursor. Reintenta si se cayó la conexión."""
        sql = self._adaptar(sql)
        for intento in (1, 2):
            try:
                cur = self.raw.cursor()
                cur.execute(sql, params)
                return cur
            except Exception as e:
                if self.tipo != "postgres":
                    raise
                nombre = type(e).__name__
                try:
                    self.raw.rollback()
                except Exception:
                    pass
                conexion_caida = nombre in ("OperationalError", "InterfaceError")
                if conexion_caida and intento == 1:
                    self.raw = self._abrir()   # reconectar y reintentar una vez
                    continue
                raise

    def commit(self):
        self.raw.commit()

    def asegurar_columna(self, tabla, columna, definicion):
        """Añade una columna si la tabla ya existía sin ella (sin perder datos)."""
        if self.tipo == "postgres":
            self.ejecutar(
                f"ALTER TABLE {tabla} ADD COLUMN IF NOT EXISTS {columna} {definicion}"
            )
        else:
            existentes = [r[1] for r in self.ejecutar(f"PRAGMA table_info({tabla})").fetchall()]
            if columna not in existentes:
                self.ejecutar(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")

    def fila(self, sql, params=()):
        """Devuelve una fila como diccionario, o None."""
        cur = self.ejecutar(sql, params)
        datos = cur.fetchone()
        columnas = [d[0] for d in cur.description]
        self._cerrar_lectura()
        if datos is None:
            return None
        return dict(zip(columnas, datos))

    def tabla(self, sql, params=()):
        """Devuelve el resultado como DataFrame de pandas."""
        cur = self.ejecutar(sql, params)
        columnas = [d[0] for d in cur.description]
        filas = cur.fetchall()
        self._cerrar_lectura()
        return pd.DataFrame(filas, columns=columnas)

    def _cerrar_lectura(self):
        # En PostgreSQL cada consulta abre una transacción: la cerramos al leer.
        if self.tipo == "postgres":
            self.raw.commit()


def conectar(url=None, ruta=DB_PATH):
    """Abre la base de datos y crea la tabla si no existe."""
    if url:
        con = Conexion("postgres", url)
        con.ejecutar(
            "CREATE TABLE IF NOT EXISTS prendas ("
            "id BIGSERIAL PRIMARY KEY, " + COLUMNAS_DDL + ")"
        )
        con.asegurar_columna("prendas", "talla", "TEXT NOT NULL DEFAULT 'sintalla'")
        # Seguridad en Supabase: bloquea el acceso público por su API.
        # (Tu app se conecta como propietario y no se ve afectada.)
        con.ejecutar("ALTER TABLE prendas ENABLE ROW LEVEL SECURITY")
    else:
        con = Conexion("sqlite", str(ruta))
        con.ejecutar(
            "CREATE TABLE IF NOT EXISTS prendas ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, " + COLUMNAS_DDL + ")"
        )
        con.asegurar_columna("prendas", "talla", "TEXT NOT NULL DEFAULT 'sintalla'")
    con.commit()
    return con


# ----------------------------------------------------------------------------
# Etiquetas: producto_marca_color_fecha
# ----------------------------------------------------------------------------
def limpiar_texto(texto):
    """Minúsculas y todo junto: 'Ralph Lauren' -> 'ralphlauren'."""
    return re.sub(r"[\s\-_]+", "", texto.strip().lower())


def parsear_fecha(texto):
    """Acepta AAAA-MM-DD, DD-MM-AAAA o DD/MM/AAAA. Devuelve un date."""
    texto = texto.strip()
    for formato in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(
        f"Fecha no válida: '{texto}'. Usa AAAA-MM-DD (por ejemplo 2024-11-15)."
    )


TALLA_POR_DEFECTO = "sintalla"


def parsear_etiqueta(etiqueta):
    """'jersey_nike_azul_m_2024-11-15' -> (producto, marca, color, talla, fecha).

    También acepta la etiqueta sin talla (producto_marca_color_fecha); en ese
    caso la talla queda como 'sintalla'.
    """
    partes = etiqueta.strip().split("_")
    if len(partes) == 5:
        producto, marca, color, talla, fecha = partes
    elif len(partes) == 4:
        producto, marca, color, fecha = partes
        talla = TALLA_POR_DEFECTO
    else:
        raise ValueError(
            "La etiqueta debe tener 5 partes separadas por '_': "
            "producto_marca_color_talla_fecha (ej: jersey_nike_azul_m_2024-11-15). "
            "Si la marca tiene varias palabras, escríbela junta (ralphlauren)."
        )
    producto, marca, color, talla = (
        limpiar_texto(p) for p in (producto, marca, color, talla)
    )
    if not (producto and marca and color and talla):
        raise ValueError("Producto, marca, color y talla no pueden estar vacíos.")
    return producto, marca, color, talla, parsear_fecha(fecha)


def formatear_id(n):
    return f"{int(n):04d}"


def etiqueta_de_fila(fila):
    return (
        f"{fila['producto']}_{fila['marca']}_{fila['color']}_"
        f"{fila['talla']}_{fila['fecha_publicacion']}"
    )


# ----------------------------------------------------------------------------
# Operaciones
# ----------------------------------------------------------------------------
def anadir_prendas(con, etiqueta, precio_compra, cantidad=1):
    """Añade 'cantidad' prendas con la misma etiqueta; cada una recibe su ID."""
    if precio_compra < 0:
        raise ValueError("El precio de compra no puede ser negativo.")
    if cantidad < 1:
        raise ValueError("La cantidad debe ser al menos 1.")
    producto, marca, color, talla, fecha = parsear_etiqueta(etiqueta)
    ids = []
    for _ in range(cantidad):
        cur = con.ejecutar(
            "INSERT INTO prendas (producto, marca, color, talla, fecha_publicacion, precio_compra) "
            "VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
            (producto, marca, color, talla, fecha.isoformat(), float(precio_compra)),
        )
        ids.append(cur.fetchone()[0])
    con.commit()
    return ids


def marcar_vendida(con, prenda_id, precio_venta, fecha_venta, gastos=0.0):
    fila = con.fila("SELECT * FROM prendas WHERE id = ?", (int(prenda_id),))
    if fila is None:
        raise ValueError(f"No existe la prenda {formatear_id(prenda_id)}.")
    if precio_venta < 0 or gastos < 0:
        raise ValueError("El precio de venta y los gastos no pueden ser negativos.")
    if isinstance(fecha_venta, str):
        fecha_venta = parsear_fecha(fecha_venta)
    if fecha_venta < date.fromisoformat(fila["fecha_publicacion"]):
        raise ValueError("La fecha de venta no puede ser anterior a la de publicación.")
    con.ejecutar(
        "UPDATE prendas SET estado='vendida', precio_venta=?, fecha_venta=?, gastos=? "
        "WHERE id=?",
        (float(precio_venta), fecha_venta.isoformat(), float(gastos), int(prenda_id)),
    )
    con.commit()


def devolver_a_venta(con, prenda_id):
    """Deshace una venta registrada por error."""
    con.ejecutar(
        "UPDATE prendas SET estado='en_venta', precio_venta=NULL, fecha_venta=NULL, "
        "gastos=0 WHERE id=?",
        (int(prenda_id),),
    )
    con.commit()


def editar_prenda(con, prenda_id, precio_compra=None, precio_venta=None,
                  gastos=None, fecha_venta=None):
    """Corrige datos de una prenda. Los campos de venta solo se aplican si está vendida."""
    fila = con.fila("SELECT * FROM prendas WHERE id = ?", (int(prenda_id),))
    if fila is None:
        raise ValueError(f"No existe la prenda {formatear_id(prenda_id)}.")
    for nombre, valor in (("El precio de compra", precio_compra),
                          ("El precio de venta", precio_venta), ("Los gastos", gastos)):
        if valor is not None and valor < 0:
            raise ValueError(f"{nombre} no puede ser negativo." if nombre.startswith("El")
                             else f"{nombre} no pueden ser negativos.")
    nuevos = {}
    if precio_compra is not None:
        nuevos["precio_compra"] = float(precio_compra)
    if fila["estado"] == "vendida":
        if precio_venta is not None:
            nuevos["precio_venta"] = float(precio_venta)
        if gastos is not None:
            nuevos["gastos"] = float(gastos)
        if fecha_venta is not None:
            if isinstance(fecha_venta, str):
                fecha_venta = parsear_fecha(fecha_venta)
            if fecha_venta < date.fromisoformat(fila["fecha_publicacion"]):
                raise ValueError("La fecha de venta no puede ser anterior a la de publicación.")
            nuevos["fecha_venta"] = fecha_venta.isoformat()
    if not nuevos:
        return
    campos = ", ".join(f"{k}=?" for k in nuevos)
    con.ejecutar(
        f"UPDATE prendas SET {campos} WHERE id=?", (*nuevos.values(), int(prenda_id))
    )
    con.commit()


def eliminar_prenda(con, prenda_id):
    con.ejecutar("DELETE FROM prendas WHERE id=?", (int(prenda_id),))
    con.commit()


# ----------------------------------------------------------------------------
# Consultas y cálculos
# ----------------------------------------------------------------------------
def cargar_prendas(con):
    df = con.tabla("SELECT * FROM prendas ORDER BY id")
    if df.empty:
        return df
    df["ID"] = df["id"].map(formatear_id)
    df["etiqueta"] = df.apply(etiqueta_de_fila, axis=1)
    return df


def en_venta(df):
    return df[df["estado"] == "en_venta"].copy() if not df.empty else df


def vendidas(df):
    """Prendas vendidas con las columnas calculadas."""
    if df.empty:
        return df
    v = df[df["estado"] == "vendida"].copy()
    if v.empty:
        return v
    pub = pd.to_datetime(v["fecha_publicacion"])
    ven = pd.to_datetime(v["fecha_venta"])
    v["dias_hasta_venta"] = (ven - pub).dt.days
    v["beneficio_neto"] = v["precio_venta"] - v["precio_compra"] - v["gastos"]
    # Si el precio de venta o de compra es 0 evitamos dividir por cero.
    v["margen_%"] = (
        v["beneficio_neto"] / v["precio_venta"].where(v["precio_venta"] > 0) * 100
    )
    v["rentabilidad_%"] = (
        v["beneficio_neto"] / v["precio_compra"].where(v["precio_compra"] > 0) * 100
    )
    return v


def estadisticas_por(v, columna):
    """Medias agrupadas por producto, marca, color..."""
    if v.empty:
        return v
    g = v.groupby(columna).agg(
        vendidas=("id", "count"),
        beneficio_neto_medio=("beneficio_neto", "mean"),
        beneficio_neto_total=("beneficio_neto", "sum"),
        rentabilidad_media_pct=("rentabilidad_%", "mean"),
        margen_medio_pct=("margen_%", "mean"),
        dias_medios_venta=("dias_hasta_venta", "mean"),
    )
    return g.round(2).sort_values("beneficio_neto_medio", ascending=False)


def resumen_global(df, v):
    inv_en_venta = en_venta(df)["precio_compra"].sum() if not df.empty else 0.0
    if v.empty:
        return {
            "prendas_en_venta": 0 if df.empty else len(en_venta(df)),
            "dinero_en_stock": float(inv_en_venta),
            "prendas_vendidas": 0,
            "beneficio_total": 0.0,
            "beneficio_medio": 0.0,
            "rentabilidad_media": 0.0,
            "dias_medios": 0.0,
        }
    return {
        "prendas_en_venta": len(en_venta(df)),
        "dinero_en_stock": float(inv_en_venta),
        "prendas_vendidas": len(v),
        "beneficio_total": float(v["beneficio_neto"].sum()),
        "beneficio_medio": float(v["beneficio_neto"].mean()),
        "rentabilidad_media": float(v["rentabilidad_%"].mean()),
        "dias_medios": float(v["dias_hasta_venta"].mean()),
    }


# ----------------------------------------------------------------------------
# Análisis visual y resumen de stock
# ----------------------------------------------------------------------------
# nombre en pantalla -> (columna calculada, ¿mayor es mejor?, unidad)
MEDIDAS = {
    "Rentabilidad media (%)": ("rentabilidad_media_pct", True, "%"),
    "Beneficio neto medio (€)": ("beneficio_neto_medio", True, "€"),
    "Beneficio neto total (€)": ("beneficio_neto_total", True, "€"),
    "Margen medio (%)": ("margen_medio_pct", True, "%"),
    "Días medios hasta vender": ("dias_medios_venta", False, "días"),
    "Número de prendas vendidas": ("vendidas", True, ""),
}


def datos_grafico(v, columna, medida, min_ventas=1, top=10):
    """Grupos ordenados de mejor a peor según la medida elegida.

    Devuelve columnas: grupo, valor, vendidas. El primero es el mejor.
    """
    if v.empty:
        return pd.DataFrame(columns=["grupo", "valor", "vendidas"])
    col, mayor_es_mejor, _ = MEDIDAS[medida]
    est = estadisticas_por(v, columna)
    est = est[est["vendidas"] >= min_ventas].dropna(subset=[col])
    if est.empty:
        return pd.DataFrame(columns=["grupo", "valor", "vendidas"])
    est = est.sort_values(col, ascending=not mayor_es_mejor).head(top)
    out = est[[col, "vendidas"]].copy()
    out.columns = ["valor", "vendidas"]
    out.index.name = "grupo"
    return out.reset_index()


def resumen_stock_por(stock, columna, hoy=None):
    """Prendas en venta agrupadas por producto, marca, color o talla."""
    if stock.empty:
        return stock
    s = stock.copy()
    hoy = pd.Timestamp(hoy or date.today())
    s["dias_en_venta"] = (hoy - pd.to_datetime(s["fecha_publicacion"])).dt.days
    g = s.groupby(columna).agg(
        prendas=("id", "count"),
        dinero_invertido=("precio_compra", "sum"),
        precio_compra_medio=("precio_compra", "mean"),
        dias_medios_en_venta=("dias_en_venta", "mean"),
    )
    return g.round(2).sort_values("prendas", ascending=False)


def fechas_es(df, columnas=("fecha_publicacion", "fecha_venta")):
    """Copia del DataFrame con las fechas como DD/MM/AAAA (solo para mostrar)."""
    out = df.copy()
    for c in columnas:
        if c in out.columns:
            out[c] = pd.to_datetime(out[c]).dt.strftime("%d/%m/%Y")
    return out


# ----------------------------------------------------------------------------
# Comparativas entre periodos (día, semana, mes, año) según la fecha de VENTA
# ----------------------------------------------------------------------------
TIPOS_PERIODO = ["Día", "Semana", "Mes", "Año"]
MESES_ES = ["ene", "feb", "mar", "abr", "may", "jun",
            "jul", "ago", "sep", "oct", "nov", "dic"]

# nombre en pantalla -> (columna, ¿mayor es mejor?, unidad)
MEDIDAS_PERIODO = {
    "Facturación (€)": ("facturacion", True, "€"),
    "Beneficio neto (€)": ("beneficio_neto", True, "€"),
    "Rentabilidad media (%)": ("rentabilidad_media", True, "%"),
    "Margen medio (%)": ("margen_medio", True, "%"),
    "Prendas vendidas": ("ventas", True, ""),
    "Beneficio medio por prenda (€)": ("beneficio_medio", True, "€"),
    "Días medios hasta vender": ("dias_medios", False, "días"),
}


def claves_periodo(fechas, tipo):
    """Devuelve (clave ordenable, texto para mostrar) del periodo de cada fecha."""
    f = pd.to_datetime(fechas)
    if tipo == "Día":
        inicio = f.dt.normalize()
        texto = inicio.dt.strftime("%d/%m/%Y")
    elif tipo == "Semana":
        inicio = (f - pd.to_timedelta(f.dt.weekday, unit="D")).dt.normalize()
        texto = "Sem. " + inicio.dt.strftime("%d/%m/%Y")
    elif tipo == "Mes":
        inicio = f.dt.to_period("M").dt.to_timestamp()
        texto = inicio.dt.month.map(lambda m: MESES_ES[m - 1]) + " " + inicio.dt.year.astype(str)
    elif tipo == "Año":
        inicio = f.dt.to_period("Y").dt.to_timestamp()
        texto = inicio.dt.year.astype(str)
    else:
        raise ValueError(f"Periodo no válido: {tipo}")
    return inicio.dt.strftime("%Y-%m-%d"), texto


def _medidas(g):
    """Agregaciones comunes a cualquier grupo de ventas."""
    return g.agg(
        ventas=("id", "count"),
        facturacion=("precio_venta", "sum"),
        gastos_total=("gastos", "sum"),
        coste_total=("precio_compra", "sum"),
        beneficio_neto=("beneficio_neto", "sum"),
        beneficio_medio=("beneficio_neto", "mean"),
        rentabilidad_media=("rentabilidad_%", "mean"),
        margen_medio=("margen_%", "mean"),
        dias_medios=("dias_hasta_venta", "mean"),
    )


def metricas_por_periodo(v, tipo, desglose=None, rellenar=True):
    """Tabla de medidas por periodo (ordenada de más antiguo a más reciente).

    Con 'desglose' (marca, color, talla, producto) hay una fila por periodo y
    grupo. Sin desglose, y con rellenar=True, los periodos sin ventas
    aparecen con 0 para que el gráfico no se salte días, semanas o meses.
    """
    if v.empty:
        return pd.DataFrame()
    w = v.copy()
    w["periodo"], w["periodo_txt"] = claves_periodo(w["fecha_venta"], tipo)
    claves = ["periodo", "periodo_txt"] + ([desglose] if desglose else [])
    g = _medidas(w.groupby(claves)).reset_index()

    if rellenar and not desglose:
        fechas = pd.to_datetime(w["fecha_venta"])
        ini, fin = fechas.min().normalize(), fechas.max().normalize()
        if tipo == "Día":
            rango = pd.date_range(ini, fin, freq="D")
        elif tipo == "Semana":
            rango = pd.date_range(ini - pd.Timedelta(days=ini.weekday()), fin, freq="7D")
        elif tipo == "Mes":
            rango = pd.date_range(ini.to_period("M").to_timestamp(), fin, freq="MS")
        else:
            rango = pd.date_range(ini.to_period("Y").to_timestamp(), fin, freq="YS")
        k, t = claves_periodo(pd.Series(rango), tipo)
        todos = pd.DataFrame({"periodo": k, "periodo_txt": t}).drop_duplicates()
        g = todos.merge(g, on=["periodo", "periodo_txt"], how="left")
        for c in ("ventas", "facturacion", "gastos_total", "coste_total", "beneficio_neto"):
            g[c] = g[c].fillna(0)
        g["ventas"] = g["ventas"].astype(int)
    return g.sort_values(["periodo"] + ([desglose] if desglose else [])).reset_index(drop=True)


def mejores_periodos(tabla):
    """Para cada medida, el periodo con mejor resultado: {medida: (periodo, valor, unidad)}."""
    out = {}
    if tabla.empty:
        return out
    t = tabla[tabla["ventas"] > 0]
    for nombre, (col, mayor_es_mejor, unidad) in MEDIDAS_PERIODO.items():
        s = t[col].dropna()
        if s.empty:
            continue
        idx = s.idxmax() if mayor_es_mejor else s.idxmin()
        out[nombre] = (t.loc[idx, "periodo_txt"], float(s.loc[idx]), unidad)
    return out


def ventas_en_periodo(v, tipo, clave):
    """Ventas cuya fecha de venta cae en el periodo con esa clave."""
    if v.empty:
        return v
    k, _ = claves_periodo(v["fecha_venta"], tipo)
    return v[k == clave]


def periodos_disponibles(v, tipo):
    """Periodos con al menos una venta: DataFrame(periodo, periodo_txt), de antiguo a reciente."""
    if v.empty:
        return pd.DataFrame(columns=["periodo", "periodo_txt"])
    k, t = claves_periodo(v["fecha_venta"], tipo)
    return (
        pd.DataFrame({"periodo": k, "periodo_txt": t})
        .drop_duplicates()
        .sort_values("periodo")
        .reset_index(drop=True)
    )


def resumen_periodo(sub):
    """Medidas globales de un conjunto de ventas (un periodo)."""
    if sub.empty:
        return {"ventas": 0, "facturacion": 0.0, "beneficio_neto": 0.0,
                "beneficio_medio": float("nan"), "rentabilidad_media": float("nan"),
                "margen_medio": float("nan"), "dias_medios": float("nan")}
    return {
        "ventas": int(len(sub)),
        "facturacion": float(sub["precio_venta"].sum()),
        "beneficio_neto": float(sub["beneficio_neto"].sum()),
        "beneficio_medio": float(sub["beneficio_neto"].mean()),
        "rentabilidad_media": float(sub["rentabilidad_%"].mean()),
        "margen_medio": float(sub["margen_%"].mean()),
        "dias_medios": float(sub["dias_hasta_venta"].mean()),
    }


def top_en_periodo(sub, columna, top=5):
    """Lo más vendido de un periodo por producto, marca, color o talla."""
    if sub.empty:
        return pd.DataFrame()
    g = _medidas(sub.groupby(columna))[
        ["ventas", "facturacion", "beneficio_neto", "rentabilidad_media"]
    ]
    return g.sort_values(["ventas", "beneficio_neto"], ascending=False).head(top).round(2)


def comparar_categoria(sub_a, sub_b, columna, medida, etiqueta_a, etiqueta_b, top=10):
    """Compara dos periodos por categoría. Devuelve (ancho, largo).

    ancho: una fila por grupo y una columna por periodo (para tabla).
    largo: grupo, periodo, valor (para gráfico agrupado).
    """
    col, _, _ = MEDIDAS_PERIODO[medida]
    vacio = pd.DataFrame(columns=["grupo", "periodo", "valor"])
    partes = {}
    for nombre, sub in ((etiqueta_a, sub_a), (etiqueta_b, sub_b)):
        if not sub.empty:
            partes[nombre] = _medidas(sub.groupby(columna))[col]
    if not partes:
        return pd.DataFrame(), vacio
    ancho = pd.DataFrame({n: partes.get(n, pd.Series(dtype=float)) for n in (etiqueta_a, etiqueta_b)})
    if col in ("ventas", "facturacion", "beneficio_neto"):
        ancho = ancho.fillna(0)     # sin ventas = 0; en las medias se deja vacío
    orden = ancho.max(axis=1).sort_values(ascending=False).head(top).index
    ancho = ancho.loc[orden].round(2)
    ancho.index.name = "grupo"
    largo = ancho.reset_index().melt(id_vars="grupo", var_name="periodo", value_name="valor")
    return ancho.reset_index(), largo.dropna(subset=["valor"])
