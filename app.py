"""Interfaz del control de reventa en Vinted.

Ejecutar en tu ordenador:   py -m streamlit run app.py
"""

import hmac
import os
from datetime import date

import pandas as pd
import streamlit as st

import db

st.set_page_config(page_title="Control de reventa Vinted", page_icon="👕", layout="wide")

# Nombres bonitos para las columnas de las tablas
NOMBRES = {
    "ID": "ID",
    "etiqueta": "Etiqueta",
    "producto": "Producto",
    "marca": "Marca",
    "color": "Color",
    "talla": "Talla",
    "fecha_publicacion": "Publicada",
    "fecha_venta": "Vendida",
    "precio_compra": "Compra (€)",
    "precio_venta": "Venta (€)",
    "gastos": "Gastos (€)",
    "días en venta": "Días en venta",
    "dias_hasta_venta": "Días hasta venta",
    "beneficio_neto": "Beneficio neto (€)",
    "margen_%": "Margen (%)",
    "rentabilidad_%": "Rentabilidad (%)",
    "vendidas": "Vendidas",
    "prendas": "Prendas",
    "dinero_invertido": "Invertido (€)",
    "precio_compra_medio": "Compra media (€)",
    "dias_medios_en_venta": "Días medios en venta",
    "beneficio_neto_medio": "Beneficio neto medio (€)",
    "beneficio_neto_total": "Beneficio neto total (€)",
    "rentabilidad_media_pct": "Rentabilidad media (%)",
    "margen_medio_pct": "Margen medio (%)",
    "dias_medios_venta": "Días medios hasta vender",
}


# ----------------------------------------------------------------------------
# Secretos, contraseña y conexión
# ----------------------------------------------------------------------------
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
def ancho_total(funcion, *args, **kwargs):
    """Llama a un elemento de Streamlit a todo el ancho, sea cual sea la versión
    (Streamlit cambió el nombre de ese parámetro)."""
    ultimo_error = None
    for extra in ({"width": "stretch"}, {"use_container_width": True}, {}):
        try:
            return funcion(*args, **kwargs, **extra)
        except Exception as e:  # noqa: BLE001
            ultimo_error = e
    raise ultimo_error


def mostrar_tabla(df, columnas=None):
    """Muestra una tabla con fechas DD/MM/AAAA y nombres de columna legibles."""
    vista = db.fechas_es(df if columnas is None else df[columnas])
    vista = vista.rename(columns=NOMBRES)
    ancho_total(st.dataframe, vista, hide_index=True)


def euros(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def formatear_valor(valor, unidad):
    if unidad == "€":
        return euros(valor)
    if unidad == "%":
        return f"{valor:.1f} %"
    if unidad == "días":
        return f"{valor:.1f} días"
    return f"{valor:.0f}"


def mostrar_error(e):
    st.error(str(e))


def filtros(df, clave):
    """Filtros por producto, marca, color, talla y (opcional) fecha de publicación."""
    if df.empty:
        return df
    c1, c2, c3, c4 = st.columns(4)
    productos = c1.multiselect("Tipo de prenda", sorted(df["producto"].unique()), key=f"{clave}_p")
    marcas = c2.multiselect("Marca", sorted(df["marca"].unique()), key=f"{clave}_m")
    colores = c3.multiselect("Color", sorted(df["color"].unique()), key=f"{clave}_c")
    tallas = c4.multiselect("Talla", sorted(df["talla"].unique()), key=f"{clave}_t")

    out = df
    if productos:
        out = out[out["producto"].isin(productos)]
    if marcas:
        out = out[out["marca"].isin(marcas)]
    if colores:
        out = out[out["color"].isin(colores)]
    if tallas:
        out = out[out["talla"].isin(tallas)]

    # Por defecto NO se filtra por fecha. Solo si marcas la casilla.
    if st.checkbox("Filtrar por fecha de publicación", key=f"{clave}_usar_fecha"):
        fechas = pd.to_datetime(df["fecha_publicacion"])
        minimo, maximo = fechas.min().date(), fechas.max().date()
        # La clave incluye el rango para que el selector se actualice
        # cuando entran prendas con fechas nuevas.
        rango = st.date_input(
            "Entre estas fechas",
            value=(minimo, maximo),
            format="DD/MM/YYYY",
            key=f"{clave}_fecha_{minimo}_{maximo}",
        )
        if isinstance(rango, (tuple, list)) and len(rango) == 2:
            f = pd.to_datetime(out["fecha_publicacion"])
            out = out[(f >= pd.Timestamp(rango[0])) & (f <= pd.Timestamp(rango[1]))]
        else:
            st.caption("Elige también la fecha final del rango.")
    return out


def grafico_barras(datos, categoria, valor, titulo_x, ascendente=False,
                   resaltar_primero=False, decimales=1, extra_tooltip=None):
    """Barras horizontales ordenadas. La primera fila de 'datos' es la mejor."""
    try:
        import altair as alt

        orden = "x" if ascendente else "-x"
        tooltip = [categoria, valor] + (extra_tooltip or [])
        base = alt.Chart(datos).encode(
            y=alt.Y(f"{categoria}:N", sort=orden, title=None),
            x=alt.X(f"{valor}:Q", title=titulo_x),
        )
        if resaltar_primero and len(datos) > 0:
            mejor = datos.iloc[0][categoria]
            color = alt.condition(
                alt.datum[categoria] == mejor,
                alt.value("#2e7d32"),
                alt.value("#8fa3b8"),
            )
        else:
            color = alt.value("#4c78a8")
        barras = base.mark_bar().encode(color=color, tooltip=tooltip)
        textos = base.mark_text(align="left", dx=4).encode(
            text=alt.Text(f"{valor}:Q", format=f".{decimales}f")
        )
        ancho_total(st.altair_chart, barras + textos)
    except Exception:  # noqa: BLE001  (plan B si falla la librería de gráficos)
        st.bar_chart(datos.set_index(categoria)[valor])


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

tab_add, tab_stock, tab_sold, tab_analisis = st.tabs(
    ["➕ Añadir prendas", "🛍️ En venta", "✅ Vendidas", "📊 Análisis"]
)

# ----------------------------------------------------------------------------
# Añadir prendas
# ----------------------------------------------------------------------------
with tab_add:
    st.subheader("Añadir prendas")
    st.caption(
        "Etiqueta: **producto_marca_color_talla_fecha** (la fecha es la de publicación). "
        "Ejemplo: `jersey_ralphlauren_azul_m_2024-11-15`. Si la marca tiene varias "
        "palabras, escríbela junta. La fecha puede ir como 2024-11-15 o 15-11-2024. "
        "Si no pones talla, queda como 'sintalla'."
    )
    with st.form("form_add", clear_on_submit=True):
        etiqueta = st.text_input("Etiqueta", placeholder="jersey_nike_azul_m_2024-11-15")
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
        if stock.empty:
            st.warning("Ninguna prenda cumple esos filtros.")
        else:
            vista = stock.copy()
            vista["días en venta"] = (
                pd.Timestamp(date.today()) - pd.to_datetime(vista["fecha_publicacion"])
            ).dt.days
            mostrar_tabla(
                vista,
                ["ID", "etiqueta", "producto", "marca", "color", "talla",
                 "fecha_publicacion", "precio_compra", "días en venta"],
            )
            st.caption(f"{len(vista)} prendas · {euros(vista['precio_compra'].sum())} invertidos")

            st.markdown("#### Stock por categoría")
            c1, c2 = st.columns(2)
            agrupar_stock = c1.radio(
                "Agrupar por",
                ["marca", "color", "producto", "talla"],
                format_func=lambda x: {"producto": "tipo de prenda"}.get(x, x).capitalize(),
                horizontal=True,
                key="stock_agrupar",
            )
            medida_stock = c2.radio(
                "Ver",
                ["Nº de prendas", "Dinero invertido (€)", "Días medios en venta"],
                horizontal=True,
                key="stock_medida",
            )
            columna_stock = {
                "Nº de prendas": "prendas",
                "Dinero invertido (€)": "dinero_invertido",
                "Días medios en venta": "dias_medios_en_venta",
            }[medida_stock]
            res = db.resumen_stock_por(stock, agrupar_stock)
            datos = (
                res[[columna_stock]]
                .rename(columns={columna_stock: "valor"})
                .sort_values("valor", ascending=False)
                .rename_axis("grupo")
                .reset_index()
            )
            grafico_barras(
                datos, "grupo", "valor", medida_stock,
                decimales=0 if columna_stock == "prendas" else 1,
            )
            with st.expander("Ver tabla del stock por categoría"):
                tabla_res = res.reset_index()
                mostrar_tabla(tabla_res)

            st.markdown("#### Marcar como vendida")
            opciones = {f"{r.ID} · {r.etiqueta}": r.id for r in stock.itertuples()}
            with st.form("form_vender"):
                elegida = st.selectbox("Prenda", list(opciones.keys()))
                a, b, c = st.columns(3)
                precio_venta = a.number_input("Precio de venta (€)", min_value=0.0, step=0.5, format="%.2f")
                fecha_venta = b.date_input("Fecha de venta", value=date.today(), format="DD/MM/YYYY")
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

            mostrar_tabla(
                filtradas.round(2),
                ["ID", "etiqueta", "fecha_publicacion", "fecha_venta", "dias_hasta_venta",
                 "precio_compra", "precio_venta", "gastos",
                 "beneficio_neto", "margen_%", "rentabilidad_%"],
            )

# ----------------------------------------------------------------------------
# Análisis visual
# ----------------------------------------------------------------------------
with tab_analisis:
    st.subheader("Análisis de ventas")
    if ventas.empty:
        st.info("El análisis aparecerá cuando registres ventas.")
    else:
        with st.expander("Filtros opcionales (limitan qué prendas se analizan)"):
            base = filtros(ventas, "analisis")

        if base.empty:
            st.warning("Ninguna prenda cumple esos filtros.")
        else:
            c1, c2, c3, c4 = st.columns(4)
            agrupar = c1.selectbox(
                "Analizar por",
                ["marca", "color", "talla", "producto"],
                format_func=lambda x: {"producto": "tipo de prenda"}.get(x, x).capitalize(),
            )
            medida = c2.selectbox("Medida", list(db.MEDIDAS.keys()))
            min_ventas = c3.number_input("Mínimo de ventas por grupo", min_value=1, max_value=50, value=1, step=1)
            top = c4.number_input("Mostrar los mejores", min_value=1, max_value=50, value=10, step=1)

            columna, mayor_es_mejor, unidad = db.MEDIDAS[medida]
            datos = db.datos_grafico(base, agrupar, medida, int(min_ventas), int(top))

            if datos.empty:
                st.warning(
                    "No hay grupos con tantas ventas. Baja el 'Mínimo de ventas por grupo'."
                )
            else:
                mejor = datos.iloc[0]
                st.success(
                    f"🏆 Mejor {agrupar}: **{mejor['grupo']}** · "
                    f"{medida}: {formatear_valor(mejor['valor'], unidad)} "
                    f"({int(mejor['vendidas'])} vendidas)"
                )
                grafico_barras(
                    datos, "grupo", "valor", medida,
                    ascendente=not mayor_es_mejor,
                    resaltar_primero=True,
                    decimales=0 if columna == "vendidas" else 1,
                    extra_tooltip=["vendidas"],
                )
                if not mayor_es_mejor:
                    st.caption("En esta medida **menos es mejor**: arriba están los que se venden más rápido.")
                st.caption(
                    "Con pocas ventas por grupo las medias engañan (una sola venta buena "
                    "no demuestra nada). Sube el 'Mínimo de ventas por grupo' para "
                    "quedarte solo con grupos que tengan datos suficientes."
                )

            with st.expander("Ver tabla completa de medias"):
                tabla = db.estadisticas_por(base, agrupar).reset_index()
                mostrar_tabla(tabla)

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
