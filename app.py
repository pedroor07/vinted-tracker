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
    "periodo_txt": "Periodo",
    "grupo": "Grupo",
    "ventas": "Ventas",
    "facturacion": "Facturación (€)",
    "beneficio_medio": "Beneficio medio (€)",
    "rentabilidad_media": "Rentabilidad media (%)",
    "margen_medio": "Margen medio (%)",
    "dias_medios": "Días medios hasta vender",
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


def avisar(texto):
    """Guarda un mensaje y recarga la página para que se vea tras actualizar los datos."""
    st.session_state["mensaje"] = texto
    st.rerun()


def delta_texto(diferencia, unidad):
    if unidad == "€":
        return f"{diferencia:+,.2f} €"
    if unidad == "%":
        return f"{diferencia:+.1f} pp"
    if unidad == "días":
        return f"{diferencia:+.1f} días"
    return f"{diferencia:+.0f}"


def filtros(df, clave, con_fecha=True):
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
    if con_fecha and st.checkbox("Filtrar por fecha de publicación", key=f"{clave}_usar_fecha"):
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
                   resaltar_primero=False, decimales=1, extra_tooltip=None,
                   entero=False):
    """Barras horizontales ordenadas. La primera fila de 'datos' es la mejor."""
    try:
        import altair as alt

        orden = "x" if ascendente else "-x"
        # Contar prendas: el eje solo muestra números enteros (no hay media prenda)
        eje_x = alt.Axis(tickMinStep=1, format="d") if entero else alt.Axis()
        tooltip = [categoria, valor] + (extra_tooltip or [])
        base = alt.Chart(datos).encode(
            y=alt.Y(f"{categoria}:N", sort=orden, title=None),
            x=alt.X(f"{valor}:Q", title=titulo_x, axis=eje_x),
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


def grafico_periodos(tabla, valor, titulo, mayor_es_mejor=True, entero=False, desglose=None):
    """Evolución por periodos. Sin desglose: barras (el mejor periodo en verde).
    Con desglose: una línea por grupo."""
    orden = list(dict.fromkeys(tabla["periodo_txt"]))  # ya viene en orden cronológico
    try:
        import altair as alt

        eje_y = alt.Axis(tickMinStep=1, format="d") if entero else alt.Axis()
        x = alt.X("periodo_txt:N", sort=orden, title=None, axis=alt.Axis(labelAngle=-45))
        y = alt.Y(f"{valor}:Q", title=titulo, axis=eje_y)
        if desglose:
            graf = alt.Chart(tabla).mark_line(point=True).encode(
                x=x, y=y,
                color=alt.Color(f"{desglose}:N", title=desglose.capitalize()),
                tooltip=["periodo_txt", desglose, valor, "ventas"],
            )
        else:
            serie = tabla.loc[tabla["ventas"] > 0, valor].dropna()
            mejor = None
            if not serie.empty:
                idx = serie.idxmax() if mayor_es_mejor else serie.idxmin()
                mejor = tabla.loc[idx, "periodo_txt"]
            color = alt.condition(
                alt.datum.periodo_txt == mejor, alt.value("#2e7d32"), alt.value("#4c78a8")
            )
            graf = alt.Chart(tabla).mark_bar().encode(
                x=x, y=y, color=color, tooltip=["periodo_txt", valor, "ventas"]
            )
        ancho_total(st.altair_chart, graf)
    except Exception:  # noqa: BLE001  (plan B si falla la librería de gráficos)
        if desglose:
            ancho = tabla.pivot_table(index="periodo_txt", columns=desglose, values=valor)
            st.line_chart(ancho.reindex(orden))
        else:
            st.bar_chart(tabla.set_index("periodo_txt")[valor])


def grafico_comparacion(largo, ancho, titulo, entero=False):
    """Barras agrupadas: cada categoría con una barra por periodo (A y B)."""
    try:
        import altair as alt

        eje_x = alt.Axis(tickMinStep=1, format="d") if entero else alt.Axis()
        graf = alt.Chart(largo).mark_bar().encode(
            y=alt.Y("grupo:N", sort=list(ancho["grupo"]), title=None),
            yOffset="periodo:N",
            x=alt.X("valor:Q", title=titulo, axis=eje_x),
            color=alt.Color("periodo:N", title="Periodo"),
            tooltip=["grupo", "periodo", "valor"],
        )
        ancho_total(st.altair_chart, graf)
    except Exception:  # noqa: BLE001
        st.bar_chart(ancho.set_index("grupo"))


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

if st.session_state.get("mensaje"):
    st.success(st.session_state.pop("mensaje"))

resumen = db.resumen_global(todas, ventas)
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("En venta", resumen["prendas_en_venta"])
m2.metric("Dinero en stock", euros(resumen["dinero_en_stock"]))
m3.metric("Vendidas", resumen["prendas_vendidas"])
m4.metric("Beneficio neto total", euros(resumen["beneficio_total"]))
m5.metric("Días medios hasta vender", f"{resumen['dias_medios']:.1f}")

tab_add, tab_stock, tab_sold, tab_analisis, tab_comp = st.tabs(
    ["➕ Añadir prendas", "🛍️ En venta", "✅ Vendidas", "📊 Análisis", "📅 Comparativas"]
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
            avisar(f"Añadida(s) con ID: {lista}")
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
                entero=(columna_stock == "prendas"),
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
                    avisar("Venta registrada.")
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
                    entero=(columna == "vendidas"),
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
# Comparativas entre periodos
# ----------------------------------------------------------------------------
NOMBRE_CAT = {"producto": "Tipo de prenda"}

with tab_comp:
    st.subheader("Comparativas entre periodos")
    st.caption(
        "Los periodos se calculan con la **fecha de venta**. "
        "Facturación = suma de los precios de venta."
    )
    if ventas.empty:
        st.info("Las comparativas aparecerán cuando registres ventas.")
    else:
        with st.expander("Filtros opcionales (limitan qué ventas se comparan)"):
            base_c = filtros(ventas, "comp", con_fecha=False)

        if base_c.empty:
            st.warning("Ninguna prenda cumple esos filtros.")
        else:
            c1, c2, c3, c4 = st.columns(4)
            tipo = c1.selectbox("Periodo", db.TIPOS_PERIODO, index=2, key="comp_tipo")
            medida_p = c2.selectbox("Medida", list(db.MEDIDAS_PERIODO.keys()), key="comp_medida")
            desglose = c3.selectbox(
                "Desglosar por",
                ["(sin desglose)", "marca", "color", "talla", "producto"],
                format_func=lambda x: "Sin desglose" if x.startswith("(") else NOMBRE_CAT.get(x, x.capitalize()),
                key="comp_desglose",
            )
            n_periodos = c4.number_input(
                "Últimos periodos a mostrar", min_value=1, max_value=366, value=12, step=1,
                key="comp_n",
            )

            col_p, mayor_p, unidad_p = db.MEDIDAS_PERIODO[medida_p]
            total = db.metricas_por_periodo(base_c, tipo)
            visible = total.tail(int(n_periodos))

            # --- Mejores periodos ---
            mejores = db.mejores_periodos(visible)
            destacados = ["Facturación (€)", "Beneficio neto (€)", "Rentabilidad media (%)", "Prendas vendidas"]
            cols_m = st.columns(len(destacados))
            for cm, nombre in zip(cols_m, destacados):
                if nombre in mejores:
                    periodo, valor, unidad = mejores[nombre]
                    cm.metric(f"🏆 {nombre}", periodo)
                    cm.caption(formatear_valor(valor, unidad))

            # --- Gráfico de evolución ---
            if desglose.startswith("("):
                grafico_periodos(
                    visible, col_p, medida_p, mayor_p, entero=(col_p == "ventas")
                )
                st.caption("En verde, el mejor periodo para esta medida."
                           if mayor_p else "En verde, el periodo con menos días hasta vender.")
            else:
                td = db.metricas_por_periodo(base_c, tipo, desglose=desglose)
                td = td[td["periodo"].isin(visible["periodo"])]
                # Para que el gráfico se lea bien, solo los 8 grupos con más ventas
                top_grupos = td.groupby(desglose)["ventas"].sum().nlargest(8).index
                td = td[td[desglose].isin(top_grupos)]
                grafico_periodos(
                    td, col_p, medida_p, mayor_p, entero=(col_p == "ventas"), desglose=desglose
                )
                st.caption("Se muestran los 8 grupos con más ventas. Un periodo sin línea es que ese grupo no vendió.")

            with st.expander("Ver tabla de todos los periodos"):
                mostrar_tabla(
                    visible.round(2),
                    ["periodo_txt", "ventas", "facturacion", "beneficio_neto",
                     "beneficio_medio", "rentabilidad_media", "margen_medio", "dias_medios"],
                )

            # --- Comparar dos periodos ---
            st.markdown("#### Comparar dos periodos")
            disp = db.periodos_disponibles(base_c, tipo)
            opciones_p = list(disp["periodo_txt"])
            claves_p = dict(zip(disp["periodo_txt"], disp["periodo"]))
            ca, cb = st.columns(2)
            a_txt = ca.selectbox("Periodo A", opciones_p, index=max(len(opciones_p) - 2, 0), key=f"comp_a_{tipo}")
            b_txt = cb.selectbox("Periodo B", opciones_p, index=len(opciones_p) - 1, key=f"comp_b_{tipo}")
            etiqueta_a, etiqueta_b = f"A · {a_txt}", f"B · {b_txt}"
            sub_a = db.ventas_en_periodo(base_c, tipo, claves_p[a_txt])
            sub_b = db.ventas_en_periodo(base_c, tipo, claves_p[b_txt])
            ra, rb = db.resumen_periodo(sub_a), db.resumen_periodo(sub_b)

            comparadas = [
                ("Facturación (€)", "facturacion"),
                ("Beneficio neto (€)", "beneficio_neto"),
                ("Rentabilidad media (%)", "rentabilidad_media"),
                ("Prendas vendidas", "ventas"),
                ("Beneficio medio por prenda (€)", "beneficio_medio"),
                ("Días medios hasta vender", "dias_medios"),
            ]
            cols_c = st.columns(3)
            for i, (nombre, clave) in enumerate(comparadas):
                _, mayor, unidad = db.MEDIDAS_PERIODO[nombre]
                va, vb = ra[clave], rb[clave]
                delta = None if (pd.isna(va) or pd.isna(vb)) else delta_texto(vb - va, unidad)
                cols_c[i % 3].metric(
                    f"{nombre} · B",
                    "—" if pd.isna(vb) else formatear_valor(vb, unidad),
                    delta=delta,
                    delta_color="normal" if mayor else "inverse",
                )
                cols_c[i % 3].caption(f"A: {'—' if pd.isna(va) else formatear_valor(va, unidad)}")
            st.caption("La variación es B respecto a A (en % se indica en puntos porcentuales, pp).")

            # --- Lo más vendido en cada periodo ---
            st.markdown("#### Lo más vendido en cada periodo")
            pestanas = st.tabs(["Marcas", "Tipos de prenda", "Tallas", "Colores"])
            for pestana, categoria in zip(pestanas, ["marca", "producto", "talla", "color"]):
                with pestana:
                    col_a, col_b = st.columns(2)
                    for columna_ui, etiqueta, sub in ((col_a, etiqueta_a, sub_a), (col_b, etiqueta_b, sub_b)):
                        with columna_ui:
                            st.markdown(f"**{etiqueta}**")
                            top_tabla = db.top_en_periodo(sub, categoria)
                            if top_tabla.empty:
                                st.info("Sin ventas en este periodo.")
                            else:
                                mostrar_tabla(top_tabla.reset_index())

            # --- Gráfico comparativo A vs B ---
            st.markdown("#### Gráfico comparativo A vs B")
            g1, g2 = st.columns(2)
            cat = g1.selectbox(
                "Comparar por",
                ["marca", "color", "talla", "producto"],
                format_func=lambda x: NOMBRE_CAT.get(x, x.capitalize()),
                key="comp_cat",
            )
            med_c = g2.selectbox("Medida", list(db.MEDIDAS_PERIODO.keys()), key="comp_med_cat")
            ancho_c, largo_c = db.comparar_categoria(sub_a, sub_b, cat, med_c, etiqueta_a, etiqueta_b, top=10)
            if largo_c.empty:
                st.info("No hay datos para comparar con esos periodos.")
            else:
                grafico_comparacion(
                    largo_c, ancho_c, med_c,
                    entero=(db.MEDIDAS_PERIODO[med_c][0] == "ventas"),
                )
                with st.expander("Ver tabla de la comparación"):
                    mostrar_tabla(ancho_c)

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
        vendida = fila.estado == "vendida"

        st.markdown("**Editar datos**")
        with st.form(f"form_editar_{fila.id}"):
            nuevo_compra = st.number_input(
                "Precio de compra (€)", min_value=0.0, step=0.5, format="%.2f",
                value=float(fila.precio_compra), key=f"ed_compra_{fila.id}",
            )
            nuevo_venta = nuevos_gastos = nueva_fecha = None
            if vendida:
                e1, e2, e3 = st.columns(3)
                nuevo_venta = e1.number_input(
                    "Precio de venta (€)", min_value=0.0, step=0.5, format="%.2f",
                    value=float(fila.precio_venta), key=f"ed_venta_{fila.id}",
                )
                nuevos_gastos = e2.number_input(
                    "Gastos (€)", min_value=0.0, step=0.5, format="%.2f",
                    value=float(fila.gastos or 0), key=f"ed_gastos_{fila.id}",
                )
                nueva_fecha = e3.date_input(
                    "Fecha de venta", value=date.fromisoformat(str(fila.fecha_venta)),
                    format="DD/MM/YYYY", key=f"ed_fecha_{fila.id}",
                )
            guardar = st.form_submit_button("Guardar cambios")
        if guardar:
            try:
                db.editar_prenda(
                    con, fila.id, precio_compra=nuevo_compra, precio_venta=nuevo_venta,
                    gastos=nuevos_gastos, fecha_venta=nueva_fecha,
                )
                avisar(f"Cambios guardados en la prenda {fila.ID}.")
            except ValueError as e:
                mostrar_error(e)

        st.markdown("**Otras correcciones**")
        c1, c2 = st.columns(2)
        if vendida and c1.button("Deshacer venta (volver a 'en venta')"):
            db.devolver_a_venta(con, fila.id)
            avisar(f"La prenda {fila.ID} vuelve a estar en venta.")
        if c2.button("Eliminar prenda"):
            db.eliminar_prenda(con, fila.id)
            avisar(f"Prenda {fila.ID} eliminada.")
