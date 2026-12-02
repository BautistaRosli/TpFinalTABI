"""Dashboard de la serie FRED IHLIDXUSTPSOFTDEVE."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
SERIES_ID = "IHLIDXUSTPSOFTDEVE"

st.set_page_config(page_title="Software Job Postings", page_icon="◈", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
    .stApp, [data-testid="stAppViewContainer"] { background: #f5f7fb !important; color: #172033 !important; }
    .stApp p, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4 { color: #172033; }
    [data-testid="stSidebar"] { background: #111827; }
    [data-testid="stSidebar"] * { color: #e5e7eb; }
    [data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3, [data-testid="stSidebar"] h4,
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color: #e5e7eb !important; }
    [data-testid="stSidebar"] input { color: #172033 !important; background: #ffffff !important; }
    .hero { background: linear-gradient(120deg, #13233f 0%, #1d4f68 52%, #4b7f68 100%); color: white; padding: 2rem 2.2rem; border-radius: 20px; margin-bottom: 1.2rem; }
    .hero h1 { color: #ffffff !important; font-size: 2.25rem; letter-spacing: -0.04em; margin: 0 0 .45rem; }
    .hero p { color: #dbeafe !important; margin: 0; font-size: 1.02rem; }
    div[data-testid="stMetric"] { background: #ffffff !important; border: 1px solid #e5eaf2; padding: 1rem 1.1rem; border-radius: 14px; box-shadow: 0 4px 18px rgba(24,39,75,.05); }
    div[data-testid="stMetric"] * { color: #172033 !important; }
    div[data-testid="stMetricLabel"] p { color: #667085 !important; }
    .source-note { color: #667085; font-size: .86rem; margin-top: .35rem; }
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=300)
def load_fred_series() -> pd.DataFrame:
    path = ROOT / "data" / "input" / f"{SERIES_ID}.csv"
    frame = pd.read_csv(path, parse_dates=["observation_date"])
    frame = frame.rename(columns={"observation_date": "fecha", SERIES_ID: "indice_publicaciones"})
    frame = frame[frame["fecha"].dt.year.between(2020, 2025)].copy()
    frame["periodo"] = frame["fecha"].dt.to_period("M").astype(str)
    frame["anio"] = frame["fecha"].dt.year
    frame["sector"] = "Software Development"
    frame["geografia"] = "United States"
    frame["fuente"] = f"FRED · {SERIES_ID}"
    return frame.sort_values("fecha")


def style_chart(fig):
    fig.update_layout(template="plotly_white", paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      font=dict(color="#172033", family="Arial, sans-serif"), margin=dict(t=55, l=10, r=10, b=10))
    fig.update_xaxes(showgrid=True, gridcolor="#e5eaf2", zeroline=False, tickfont=dict(color="#475467"), title_font=dict(color="#172033"))
    fig.update_yaxes(showgrid=True, gridcolor="#e5eaf2", zeroline=False, tickfont=dict(color="#475467"), title_font=dict(color="#172033"))
    return fig


data = load_fred_series()
if data.empty:
    st.error(f"No hay observaciones de {SERIES_ID} entre 2020 y 2025.")
    st.stop()

st.markdown("""
<div class="hero">
  <h1>Software Development Job Postings</h1>
  <p>Índice de publicaciones de empleo en Indeed para desarrollo de software en Estados Unidos.</p>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.header("Explorar la serie")
    st.caption(f"Fuente: FRED · {SERIES_ID}")
    st.caption("Cobertura: febrero de 2020 a diciembre de 2025")
    min_date = data["fecha"].min().date()
    max_date = data["fecha"].max().date()
    date_range = st.date_input("Período", (min_date, max_date), min_value=min_date, max_value=max_date)
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date, end_date = min_date, max_date
    st.markdown("**Dimensiones disponibles**")
    st.caption("Sector: Software Development")
    st.caption("Geografía: United States")
    st.caption("Fuente: Indeed vía FRED")

filtered = data[data["fecha"].dt.date.between(start_date, end_date)].copy()
if filtered.empty:
    st.warning("No hay observaciones para el período seleccionado.")
    st.stop()

first_value = filtered.iloc[0]["indice_publicaciones"]
last_value = filtered.iloc[-1]["indice_publicaciones"]
change = ((last_value / first_value) - 1) * 100 if first_value else float("nan")
annual = filtered.groupby("anio", as_index=False)["indice_publicaciones"].mean()
monthly = filtered.groupby("periodo", as_index=False)["indice_publicaciones"].mean()
monthly["periodo_fecha"] = pd.to_datetime(monthly["periodo"] + "-01")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Índice actual", f"{last_value:,.1f}")
m2.metric("Promedio del período", f"{filtered['indice_publicaciones'].mean():,.1f}")
m3.metric("Variación del período", f"{change:+.1f}%")
m4.metric("Observaciones", f"{len(filtered):,}")

st.markdown("<div class=\"source-note\">La serie es un índice de publicaciones, no un conteo absoluto de avisos. La base histórica de FRED es 100 en la primera observación.</div>", unsafe_allow_html=True)

left, right = st.columns(2)
with left:
    fig = px.area(monthly, x="periodo_fecha", y="indice_publicaciones", markers=True,
                  labels={"periodo_fecha": "Mes", "indice_publicaciones": "Índice"})
    fig.update_traces(line_color="#1d6f8a", fillcolor="rgba(29,111,138,.18)")
    fig.update_layout(title="Evolución mensual del índice", hovermode="x unified")
    fig.add_vrect(
        x0=pd.Timestamp("2020-03-11"),
        x1=pd.Timestamp("2022-01-31"),
        fillcolor="#d2764e",
        opacity=0.16,
        line_width=1.5,
        line_dash="dash",
        line_color="#a65332",
        annotation_text="COVID",
        annotation_position="top left",
        annotation_font_color="#8b3d25",
    )
    st.plotly_chart(style_chart(fig), use_container_width=True)
with right:
    fig = px.bar(annual, x="anio", y="indice_publicaciones", text_auto=".1f",
                 labels={"anio": "Año", "indice_publicaciones": "Índice promedio"})
    fig.update_traces(marker_color="#d2764e")
    fig.update_layout(title="Índice promedio por año", hovermode="x unified")
    st.plotly_chart(style_chart(fig), use_container_width=True)

st.subheader("Serie diaria")
fig = px.line(filtered, x="fecha", y="indice_publicaciones",
              labels={"fecha": "Fecha", "indice_publicaciones": "Índice de publicaciones"})
fig.update_traces(line_color="#6b5b95", line_width=1.8)
fig.update_layout(title="Observaciones diarias de FRED", hovermode="x unified")
st.plotly_chart(style_chart(fig), use_container_width=True)

st.subheader("Detalle de la serie")
detail = filtered[["fecha", "indice_publicaciones", "sector", "geografia", "fuente"]].sort_values("fecha", ascending=False)
st.dataframe(detail, use_container_width=True, hide_index=True)
