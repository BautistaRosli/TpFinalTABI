"""Dashboard Streamlit para explorar el modelo dimensional del TP."""
from __future__ import annotations

import os

import pandas as pd
import plotly.express as px
import streamlit as st
import mysql.connector
from dotenv import load_dotenv

load_dotenv()
st.set_page_config(page_title="Evolución del empleo IT", page_icon="💻", layout="wide")


@st.cache_data(ttl=300)
def load_data() -> pd.DataFrame:
    conn = mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", "tabi_etl"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "tp_final_tabi"),
    )
    query = """
        SELECT anio, codigo_ocupacion, nombre_ocupacion, grupo_ocupacional,
               nivel_exposicion, relacion_ia, puntaje_exposicion_ia,
               empleo_total, salario_anual_medio, salario_anual_mediano,
               pais, estado
        FROM vw_evolucion_empleo_it
    """
    try:
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def money(value) -> str:
    return "—" if pd.isna(value) else f"US$ {value:,.0f}"


st.title("Evolución del empleo IT frente al auge de la IA")
st.caption("Exploración del modelo dimensional cargado en MySQL")

try:
    data = load_data()
except Exception as exc:
    st.error("No se pudo conectar a MySQL.")
    st.code(str(exc))
    st.info("Verificá que Docker esté activo con `docker compose up -d`.")
    st.stop()

if data.empty:
    st.warning("La base no tiene datos cargados. Ejecutá `python src/etl.py`.")
    st.stop()

data["anio"] = data["anio"].astype(int)
data["empleo_total"] = pd.to_numeric(data["empleo_total"], errors="coerce")
data["salario_anual_mediano"] = pd.to_numeric(data["salario_anual_mediano"], errors="coerce")

with st.sidebar:
    st.header("Filtros")
    years = st.multiselect("Año", sorted(data["anio"].unique()), default=sorted(data["anio"].unique()))
    groups = st.multiselect("Grupo ocupacional", sorted(data["grupo_ocupacional"].dropna().unique()), default=sorted(data["grupo_ocupacional"].dropna().unique()))
    levels = st.multiselect("Exposición a IA", sorted(data["nivel_exposicion"].dropna().unique()), default=sorted(data["nivel_exposicion"].dropna().unique()))
    occupations = st.multiselect("Ocupación", sorted(data["nombre_ocupacion"].dropna().unique()))

filtered = data[data["anio"].isin(years) & data["grupo_ocupacional"].isin(groups) & data["nivel_exposicion"].isin(levels)]
if occupations:
    filtered = filtered[filtered["nombre_ocupacion"].isin(occupations)]

if filtered.empty:
    st.warning("No hay registros para los filtros seleccionados.")
    st.stop()

latest_year = filtered["anio"].max()
latest = filtered[filtered["anio"] == latest_year]
first_year = filtered["anio"].min()
first = filtered[filtered["anio"] == first_year]
total_latest = latest["empleo_total"].sum()
total_first = first["empleo_total"].sum()
growth = ((total_latest / total_first) - 1) * 100 if total_first else None

metric_1, metric_2, metric_3, metric_4 = st.columns(4)
metric_1.metric(f"Empleo total ({latest_year})", f"{total_latest:,.0f}")
metric_2.metric("Mediana salarial entre ocupaciones", money(latest["salario_anual_mediano"].median()))
metric_3.metric("Ocupaciones", f"{latest['codigo_ocupacion'].nunique():,}")
metric_4.metric("Variación del empleo", "—" if growth is None else f"{growth:+.1f}%", delta_color="normal")

left, right = st.columns(2)
with left:
    employment = filtered.groupby("anio", as_index=False)["empleo_total"].sum()
    st.subheader("Empleo IT por año")
    st.plotly_chart(px.line(employment, x="anio", y="empleo_total", markers=True, labels={"anio": "Año", "empleo_total": "Empleo"}), use_container_width=True)
with right:
    salary = filtered.groupby("anio", as_index=False)["salario_anual_mediano"].median()
    st.subheader("Salario mediano por año")
    st.plotly_chart(px.line(salary, x="anio", y="salario_anual_mediano", markers=True, labels={"anio": "Año", "salario_anual_mediano": "US$"}), use_container_width=True)

st.subheader("Evolución por grupo ocupacional")
st.caption("Cada pestaña muestra el empleo, el salario mediano y las ocupaciones incluidas en el grupo.")
group_names = sorted(filtered["grupo_ocupacional"].dropna().unique())
group_tabs = st.tabs(group_names)
for tab, group_name in zip(group_tabs, group_names):
    with tab:
        group_data = filtered[filtered["grupo_ocupacional"] == group_name]
        group_left, group_right = st.columns(2)
        with group_left:
            group_employment = group_data.groupby("anio", as_index=False)["empleo_total"].sum()
            st.markdown("**Empleo IT por año**")
            st.plotly_chart(
                px.line(group_employment, x="anio", y="empleo_total", markers=True,
                        labels={"anio": "Año", "empleo_total": "Empleo"}),
                use_container_width=True,
                key=f"employment_{group_name}",
            )
        with group_right:
            group_salary = group_data.groupby("anio", as_index=False)["salario_anual_mediano"].median()
            st.markdown("**Salario mediano por año**")
            st.plotly_chart(
                px.line(group_salary, x="anio", y="salario_anual_mediano", markers=True,
                        labels={"anio": "Año", "salario_anual_mediano": "US$"}),
                use_container_width=True,
                key=f"salary_{group_name}",
            )
        with st.expander(f"Ver ocupaciones de {group_name}", expanded=True):
            group_occupations = group_data[["codigo_ocupacion", "nombre_ocupacion", "nivel_exposicion"]].drop_duplicates().sort_values("codigo_ocupacion").copy()
            group_occupations.columns = ["Código SOC", "Ocupación", "Exposición IA"]
            st.dataframe(group_occupations, use_container_width=True, hide_index=True)

st.subheader("Exposición a IA y evolución del empleo")
scatter = filtered.groupby(["codigo_ocupacion", "nombre_ocupacion", "grupo_ocupacional", "nivel_exposicion", "puntaje_exposicion_ia"], as_index=False).agg(empleo_total=("empleo_total", "mean"), salario_anual_mediano=("salario_anual_mediano", "mean"))
st.plotly_chart(px.scatter(scatter, x="puntaje_exposicion_ia", y="empleo_total", color="grupo_ocupacional", symbol="nivel_exposicion", hover_name="nombre_ocupacion", size="salario_anual_mediano", labels={"puntaje_exposicion_ia": "Puntaje de exposición IA", "empleo_total": "Empleo promedio"}), use_container_width=True)

st.subheader(f"Detalle de ocupaciones ({latest_year})")
detail = latest[["codigo_ocupacion", "nombre_ocupacion", "grupo_ocupacional", "nivel_exposicion", "empleo_total", "salario_anual_mediano"]].sort_values("empleo_total", ascending=False).copy()
detail.columns = ["Código SOC", "Ocupación", "Grupo", "Exposición IA", "Empleo", "Salario mediano"]
st.dataframe(detail, use_container_width=True, hide_index=True)
