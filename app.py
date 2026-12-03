"""Interfaz del control de reventa en Vinted.

Ejecutar con:   streamlit run app.py
"""

import hmac
import os
from datetime import date

import pandas as pd
import streamlit as st

import db

st.set_page_config(page_title="Control de reventa Vinted", page_icon="👕", layout="wide")


def leer_secreto(nombre):
    """Lee un valor de los 'secrets' de Streamlit o de variables de entorno.
    Si no existe (por ejemplo, en tu ordenador sin configurar), devuelve None."""
    try:
        valor = st.secrets[nombre]
        if valor:
            return str(valor)
    except Exception:
        pass
    return os.environ.get(nombre) or None


def pedir_contrasena():
    """Si hay APP_PASSWORD configurada, no deja ver nada hasta introducirla."""
    clave = leer_secreto("APP_PASSWORD")
    if not clave or st.session_state.get("acceso_ok"):
        return
    st.title("🔒 Control de reventa")
    with st.form("login"):
        intento = st.text_input("Contraseña", type="password")
        entrar = st.form_submit_button("Entrar")
    if entrar:
        if hmac.compare_digest(intento.encode(), clave.encode()):
            st.session_state["acceso_ok"] = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta.")
    st.stop()


@st.cache_resource
def obtener_conexion(url):
    return db.conectar(url)


pedir_contrasena()

URL_BASE_DATOS = leer_secreto("DATABASE_URL")

# En Streamlit Cloud los archivos locales se borran al reiniciar: sin base de
# datos online NO se debe usar la app, o perderías los datos.
if not URL_BASE_DATOS and os.path.exists("/mount/src"):
    st.error(
        "Falta DATABASE_URL en los Secrets, así que la app no puede guardar datos "
        "de forma permanente. En Streamlit: Manage app > Settings > Secrets, "
        "pega APP_PASSWORD y DATABASE_URL (ver secrets_ejemplo.txt) y guarda."
    )
    st.stop()
try:
    con = obtener_conexion(URL_BASE_DATOS)
except Exception as e:
    st.error(
        "No se pudo conectar con la base de datos. Revisa DATABASE_URL en los "
        "Secrets (o que el proyecto de Supabase no esté pausado)."
    )
    st.caption(f"Detalle técnico: {type(e).__name__}")
    st.stop()


# ----------------------------------------------------------------------------
# Utilidades de interfaz
# ----------------------------------------------------------------------------
def filtros(df, clave):
    """Muestra filtros por producto, marca, color y fecha y devuelve el df filtrado."""
    if df.empty:
        return df
    c1, c2, c3, c4 = st.columns(4)
    productos = c1.multiselect("Producto", sorted(df["producto"].unique()), key=f"{clave}_p")
    marcas = c2.multiselect("Marca", sorted(df["marca"].unique()), key=f"{clave}_m")
    colores = c3.multiselect("Color", sorted(df["color"].unique()), key=f"{clave}_c")
    fechas = pd.to_datetime(df["fecha_publicacion"])
    rango = c4.date_input(
        "Fecha de publicación",
        value=(fechas.min().date(), fechas.max().date()),
        key=f"{clave}_f",
    )
    out = df
    if productos:
        out = out[out["producto"].isin(productos)]
    if marcas:
        out = out[out["marca"].isin(marcas)]
    if colores:
        out = out[out["color"].isin(colores)]
    if isinstance(rango, tuple) and len(rango) == 2:
        f = pd.to_datetime(out["fecha_publicacion"])
        out = out[(f >= pd.Timestamp(rango[0])) & (f <= pd.Timestamp(rango[1]))]
    return out


def euros(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def mostrar_error(e):
    st.error(str(e))


# ----------------------------------------------------------------------------
# Datos
# ----------------------------------------------------------------------------
todas = db.cargar_prendas(con)
ventas = db.vendidas(todas)

st.title("👕 Control de reventa en Vinted")
st.caption(
    "Datos guardados en: "
    + ("☁️ base de datos online" if URL_BASE_DATOS else "💾 archivo local (vinted.db)")
)

resumen = db.resumen_global(todas, ventas)
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("En venta", resumen["prendas_en_venta"])
m2.metric("Dinero en stock", euros(resumen["dinero_en_stock"]))
m3.metric("Vendidas", resumen["prendas_vendidas"])
m4.metric("Beneficio neto total", euros(resumen["beneficio_total"]))
m5.metric("Días medios hasta vender", f"{resumen['dias_medios']:.1f}")

tab_add, tab_stock, tab_sold, tab_stats = st.tabs(
    ["➕ Añadir prendas", "🛍️ En venta", "✅ Vendidas", "📊 Estadísticas"]
)

# ----------------------------------------------------------------------------
# Añadir prendas
# ----------------------------------------------------------------------------
with tab_add:
    st.subheader("Añadir prendas")
    st.caption(
        "Etiqueta: **producto_marca_color_fecha** (la fecha es la de publicación). "
        "Ejemplo: `jersey_ralphlauren_azul_2024-11-15`. Si la marca tiene varias "
        "palabras, escríbela junta."
    )
    with st.form("form_add", clear_on_submit=True):
        etiqueta = st.text_input("Etiqueta", placeholder="jersey_nike_azul_2024-11-15")
        a, b = st.columns(2)
        precio_compra = a.number_input("Precio de compra (por prenda, €)", min_value=0.0, step=0.5, format="%.2f")
        cantidad = b.number_input("Cantidad (prendas iguales)", min_value=1, value=1, step=1)
        enviar = st.form_submit_button("Añadir")
    if enviar:
        try:
            ids = db.anadir_prendas(con, etiqueta, precio_compra, int(cantidad))
            lista = ", ".join(db.formatear_id(i) for i in ids)
            st.success(f"Añadida(s) con ID: {lista}")
            st.rerun()
        except ValueError as e:
            mostrar_error(e)

# ----------------------------------------------------------------------------
# En venta
# ----------------------------------------------------------------------------
with tab_stock:
    st.subheader("Prendas en venta")
    stock = db.en_venta(todas)
    if stock.empty:
        st.info("No tienes prendas en venta. Añade alguna en la primera pestaña.")
    else:
        stock = filtros(stock, "stock")
        vista = stock.copy()
        vista["días en venta"] = (
            pd.Timestamp(date.today()) - pd.to_datetime(vista["fecha_publicacion"])
        ).dt.days
        st.dataframe(
            vista[["ID", "etiqueta", "producto", "marca", "color",
                   "fecha_publicacion", "precio_compra", "días en venta"]],
            use_container_width=True,
            hide_index=True,
        )
        st.caption(f"{len(vista)} prendas · {euros(vista['precio_compra'].sum())} invertidos")

        if not stock.empty:
            st.markdown("#### Marcar como vendida")
            opciones = {f"{r.ID} · {r.etiqueta}": r.id for r in stock.itertuples()}
            with st.form("form_vender"):
                elegida = st.selectbox("Prenda", list(opciones.keys()))
                a, b, c = st.columns(3)
                precio_venta = a.number_input("Precio de venta (€)", min_value=0.0, step=0.5, format="%.2f")
                fecha_venta = b.date_input("Fecha de venta", value=date.today())
                gastos = c.number_input("Gastos (comisión, envío...) €", min_value=0.0, step=0.5, format="%.2f")
                vender = st.form_submit_button("Marcar como vendida")
            if vender:
                try:
                    db.marcar_vendida(con, opciones[elegida], precio_venta, fecha_venta, gastos)
                    st.success("Venta registrada.")
                    st.rerun()
                except ValueError as e:
                    mostrar_error(e)

# ----------------------------------------------------------------------------
# Vendidas
# ----------------------------------------------------------------------------
with tab_sold:
    st.subheader("Prendas vendidas")
    if ventas.empty:
        st.info("Todavía no has registrado ninguna venta.")
    else:
        filtradas = filtros(ventas, "sold")
        if filtradas.empty:
            st.warning("Ninguna prenda cumple esos filtros.")
        else:
            x1, x2, x3, x4 = st.columns(4)
            x1.metric("Beneficio neto total", euros(filtradas["beneficio_neto"].sum()))
            x2.metric("Beneficio neto medio", euros(filtradas["beneficio_neto"].mean()))
            x3.metric("Rentabilidad media", f"{filtradas['rentabilidad_%'].mean():.1f} %")
            x4.metric("Días medios hasta vender", f"{filtradas['dias_hasta_venta'].mean():.1f}")

            tabla = filtradas[[
                "ID", "etiqueta", "fecha_publicacion", "fecha_venta", "dias_hasta_venta",
                "precio_compra", "precio_venta", "gastos",
                "beneficio_neto", "margen_%", "rentabilidad_%",
            ]].round(2)
            st.dataframe(tabla, use_container_width=True, hide_index=True)

with tab_stats:
    st.subheader("Medias por lista")
    if ventas.empty:
        st.info("Las estadísticas aparecerán cuando registres ventas.")
    else:
        agrupar = st.radio(
            "Agrupar por", ["producto", "marca", "color"], horizontal=True
        )
        tabla = db.estadisticas_por(ventas, agrupar)
        st.dataframe(tabla, use_container_width=True)
        st.bar_chart(tabla["beneficio_neto_medio"])
        st.caption(
            "Ordenado por beneficio neto medio. Con pocas ventas por grupo, "
            "las medias no son muy fiables: mira también la columna 'vendidas'."
        )

# ----------------------------------------------------------------------------
# Corregir errores
# ----------------------------------------------------------------------------
with st.expander("🛠️ Corregir errores"):
    if todas.empty:
        st.write("No hay prendas todavía.")
    else:
        opciones = {f"{r.ID} · {r.etiqueta} · {r.estado}": r for r in todas.itertuples()}
        elegida = st.selectbox("Prenda", list(opciones.keys()), key="corregir")
        fila = opciones[elegida]
        c1, c2 = st.columns(2)
        if fila.estado == "vendida" and c1.button("Deshacer venta (volver a 'en venta')"):
            db.devolver_a_venta(con, fila.id)
            st.rerun()
        if c2.button("Eliminar prenda"):
            db.eliminar_prenda(con, fila.id)
            st.rerun()
