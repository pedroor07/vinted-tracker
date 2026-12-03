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
