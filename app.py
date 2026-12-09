"""Dashboard Streamlit: empleo IT y adopción de IA (BLS vs. Stack Overflow).

El BLS aporta empleo y salarios oficiales de EE. UU. Stack Overflow aporta
respuestas de encuestados. Cada métrica se muestra en dos gráficos separados,
uno por fuente: nunca se suman encuestados con empleo formal.
"""
from __future__ import annotations

import os
from pathlib import Path

import mysql.connector
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# Serie anual de FRED usada como referencia externa: ingresos brutos del
# sector de software (miles de USD). Se lee del CSV local porque no forma
# parte del modelo dimensional BLS / Stack Overflow.
FRED_INGRESOS_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "input"
    / "FRED"
    / "AIES5112RCT00US.csv"
)
FRED_START_YEAR = 2017

st.set_page_config(
    page_title="Empleo IT y Stack Overflow",
    page_icon="💻",
    layout="wide",
)

# ---------------------------------------------------------------------
# Configuración visual y homologación de grupos
# ---------------------------------------------------------------------
BLS_COLOR = "#1f77b4"
SO_COLOR = "#e07a1f"

# Estética e interacción comunes a todos los gráficos Plotly.
CHART_FONT = "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif"
INK = "#101828"
GRAY = "#667085"
GRID = "#eef2f6"
AXIS_LINE = "#e4e7ec"

PLOTLY_CONFIG = {
    "scrollZoom": True,          # zoom con la rueda del mouse
    "displaylogo": False,
    "responsive": True,
    "doubleClick": "reset",      # doble clic restablece la vista
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
    "toImageButtonOptions": {
        "format": "png",
        "filename": "tabi_dashboard",
        "scale": 2,
    },
}

# Aparición suave del gráfico (sin fill-mode: si no corre, igual queda visible).
st.markdown(
    """
    <style>
    @keyframes tabi-chart-in {
        from { opacity: 0; transform: translateY(8px); }
        to   { opacity: 1; transform: translateY(0); }
    }
    div[data-testid="stPlotlyChart"] {
        animation: tabi-chart-in .4s ease-out;
    }
    </style>
    """,
    unsafe_allow_html=True,
)



GROUP_ORDER = [
    "Desarrollo y software",
    "Datos e IA",
    "Infraestructura y redes",
    "Ciberseguridad",
    "Soporte técnico",
# Acceso a datos
# ---------------------------------------------------------------------
    "Desarrollo y software",
    "Datos e IA",
    "Infraestructura y redes",
    "Ciberseguridad",
    "Soporte técnico",
    "Data Entry",
    "Análisis y arquitectura",
    "Otros IT",
]

# Niveles de seniority SO (dim_experiencia, orden creciente) y un color
# estable por nivel para que el filtro multiselección sea legible con
# todos los niveles elegidos. Paleta categórica oscura, de alto contraste
# sobre el fondo blanco del resto de los gráficos (también para las
# etiquetas numéricas).
SENIORITY_ORDER = [
    "Junior",
    "Semi-senior",
    "Senior",
    "Staff / Lead",
    "Principal",
    "Experto",
]

SENIORITY_COLORS = {
    "Junior": "#B2182B",
    "Semi-senior": "#D95F02",
    "Senior": "#1B7A43",
    "Staff / Lead": "#2166AC",
    "Principal": "#762A83",
    "Experto": "#333333",
}

# Homologación de especialidades SO a los grupos ocupacionales del BLS.
# Se usa primero la especialidad (más específica) y, si falta, el área.
SO_SPECIALTY_TO_GROUP = {
    "Frontend": "Desarrollo y software",
    "Backend": "Desarrollo y software",
    "Full-stack": "Desarrollo y software",
    "Mobile": "Desarrollo y software",
    "Desktop / Enterprise": "Desarrollo y software",
    "Videojuegos / Gráficos": "Desarrollo y software",
    "Blockchain": "Desarrollo y software",
    "QA / Testing": "Desarrollo y software",
    "Embedded / Hardware": "Hardware",
    "Datos e IA": "Datos e IA",
    "Data Engineering": "Datos e IA",
    "AI / ML Engineering": "Datos e IA",
    "DevOps / SRE": "Infraestructura y redes",
    "Cloud / Infraestructura": "Infraestructura y redes",
    "Sistemas / Bases de datos": "Infraestructura y redes",
    "Ciberseguridad": "Ciberseguridad",
    "Arquitectura de software": "Análisis y arquitectura",
    "Gestión de ingeniería": "Gestión IT",
    "Producto / Proyecto": "Gestión IT",
    "Dirección / Fundador": "Gestión IT",
    "Investigación / Academia": "Otros IT",
    "Soporte técnico": "Soporte técnico",
    "Otros": "Otros IT",
}

SO_AREA_TO_GROUP = {
    "Desarrollo de software": "Desarrollo y software",
    "Calidad de software": "Desarrollo y software",
    "Datos e IA": "Datos e IA",
    "Infraestructura y cloud": "Infraestructura y redes",
    "Ciberseguridad": "Ciberseguridad",
    "Soporte": "Soporte técnico",
    "Hardware": "Hardware",
    "Gestión y producto": "Gestión IT",
    "Investigación": "Otros IT",
    "Otros": "Otros IT",
}


# ---------------------------------------------------------------------
# Acceso a datos
# ---------------------------------------------------------------------
def _connect():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", "tabi_etl"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "tp_final_tabi"),
    )


@st.cache_data(ttl=300)
def load_bls() -> pd.DataFrame:
    query = """
        SELECT v.anio, v.codigo_ocupacion, v.nombre_ocupacion, v.grupo_ocupacional,
               nivel_exposicion, puntaje_exposicion_ia, empleo_total,
               salario_anual_mediano, es_estimacion_salarial,
               t.cpi_u_avg, t.inflacion_anual_pct
        FROM vw_evolucion_empleo_it v
        JOIN dim_tiempo t ON t.anio = v.anio
    """
    conn = _connect()
    try:
        df = pd.read_sql(query, conn)
    finally:
        conn.close()

    df["anio"] = pd.to_numeric(df["anio"], errors="coerce")
    df = df.dropna(subset=["anio"]).copy()
    df["anio"] = df["anio"].astype(int)
    for col in [
        "puntaje_exposicion_ia",
        "empleo_total",
        "salario_anual_mediano",
        "cpi_u_avg",
        "inflacion_anual_pct",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


@st.cache_data(ttl=300)
def load_so() -> pd.DataFrame:
    query = """
        SELECT anio, pais, nombre_rol, nombre_especialidad, area_conocimiento,
               nivel_seniority, etiqueta_rango, es_empleado,
               es_desempleado_buscando, es_empleado_tiempo_completo,
               salario_usd_anual_limpio, usa_ia
        FROM vw_so_respuestas
    """
    conn = _connect()
    try:
        df = pd.read_sql(query, conn)
    finally:
        conn.close()

    df["anio"] = pd.to_numeric(df["anio"], errors="coerce")
    df = df.dropna(subset=["anio"]).copy()
    df["anio"] = df["anio"].astype(int)
    for col in ["salario_usd_anual_limpio", "usa_ia", "es_empleado", "es_desempleado_buscando"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["es_empleado_tiempo_completo"] = (
        pd.to_numeric(df["es_empleado_tiempo_completo"], errors="coerce")
        .fillna(0)
        .astype(int)
    )

    # Grupo homologado al BLS: especialidad -> área -> "No clasificado".
    df["grupo_comparativo"] = (
        df["nombre_especialidad"]
        .map(SO_SPECIALTY_TO_GROUP)
        .fillna(df["area_conocimiento"].map(SO_AREA_TO_GROUP))
        .fillna("No clasificado")
    )
    return df


@st.cache_data(ttl=3600)
def load_fred_ingresos() -> pd.DataFrame:
    """Serie anual de ingresos brutos de software publicada por FRED.

    El CSV trae dos columnas: ``observation_date`` y el identificador de la
    serie (``AIES5112RCT00US``). La variación interanual se calcula sobre la
    serie completa antes de filtrar, para que el primer año mostrado en el
    gráfico tenga su año base disponible.
    """
    empty = pd.DataFrame(
        columns=["anio", "ingresos_miles_usd", "variacion_yoy_pct"]
    )
    if not FRED_INGRESOS_PATH.exists():
        return empty

    raw = pd.read_csv(FRED_INGRESOS_PATH)
    if raw.empty or len(raw.columns) < 2:
        return empty

    date_col = raw.columns[0]
    value_col = raw.columns[1]
    out = pd.DataFrame(
        {
            "anio": pd.to_datetime(raw[date_col], errors="coerce").dt.year,
            "ingresos_miles_usd": pd.to_numeric(raw[value_col], errors="coerce"),
        }
    )
    out = out.dropna().sort_values("anio").reset_index(drop=True)
    if out.empty:
        return empty
    out["anio"] = out["anio"].astype(int)
    out["variacion_yoy_pct"] = (
        out["ingresos_miles_usd"].pct_change(fill_method=None) * 100
    )
    return out


# ---------------------------------------------------------------------
# Utilidades de formato y filtros
# ---------------------------------------------------------------------
# ---------------------------------------------------------------------
# Grupos ocupacionales ordenados para visualización
# ---------------------------------------------------------------------
GROUP_ORDER = [
    "Desarrollo y software",
    "Datos e IA",
    "Infraestructura y redes",
    "Ciberseguridad",
    "Soporte técnico",
    "Data Entry",
    "Análisis y arquitectura",
    "Otros IT",
]

def money(value) -> str:
    return "—" if pd.isna(value) else f"US$ {value:,.0f}"


def fmt_int(value) -> str:
    return "—" if pd.isna(value) else f"{value:,.0f}"


def fmt_pct(value, signed: bool = False) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:+.1f}%" if signed else f"{value:.1f}%"


def growth_label(value) -> str:
    if value is None or pd.isna(value):
        return "sin variación calculable"
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:.1f}%"


def adjust_salary_for_inflation(
    salario_nominal: float,
    anio: int,
    cpi_by_year: dict[int, float],
    base_cpi: float,
) -> float:
    """
    Ajusta un salario nominal a dólares constantes del último año disponible.
    Fórmula: salario_real = salario_nominal * (CPI_base / CPI_año).
    """
    if (
        pd.isna(salario_nominal)
        or anio not in cpi_by_year
        or pd.isna(base_cpi)
        or cpi_by_year[anio] <= 0
    ):
        return float("nan")
    return salario_nominal * (base_cpi / cpi_by_year[anio])


def so_salary_sample(df: pd.DataFrame) -> pd.DataFrame:
    """Empleados tiempo completo con salario USD válido (outliers ya excluidos)."""
    if df.empty:
        return df
    return df[
        (df["es_empleado_tiempo_completo"] == 1)
        & df["salario_usd_anual_limpio"].notna()
    ]


def ordered_groups(series: pd.Series) -> list[str]:
    present = set(series.dropna().unique())
    ordered = [g for g in GROUP_ORDER if g in present]
    ordered += sorted(present - set(ordered))
    return ordered


def filter_bls(
    df: pd.DataFrame,
    years: list[int],
    groups: list[str],
    levels: list[str],
    occupations: list[str],
) -> pd.DataFrame:
    out = df[
        df["anio"].isin(years)
        & df["grupo_ocupacional"].isin(groups)
        & df["nivel_exposicion"].isin(levels)
    ]
    if occupations:
        out = out[out["nombre_ocupacion"].isin(occupations)]
    return out


def filter_so(df: pd.DataFrame, years: list[int], groups: list[str], countries: list[str]) -> pd.DataFrame:
    if "Todos" not in countries and countries:
        df = df[df["pais"].isin(countries)]
    return df[df["anio"].isin(years) & df["grupo_comparativo"].isin(groups)]


# ---------------------------------------------------------------------
# Gráficos reutilizables
# ---------------------------------------------------------------------
def compact_int(value) -> str:
    """Etiqueta compacta de conteos: 950K, 1.2M."""
    if value is None or pd.isna(value):
        return ""
    value = float(value)
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.0f}K"
    return f"{value:,.0f}"


def compact_money(value) -> str:
    """Etiqueta compacta de salarios: US$ 85K, US$ 1.1M."""
    if value is None or pd.isna(value):
        return ""
    value = float(value)
    if abs(value) >= 1_000_000:
        return f"US$ {value / 1_000_000:.1f}M"
    if abs(value) >= 1_000:
        return f"US$ {value / 1_000:.0f}K"
    return f"US$ {value:,.0f}"


def _axis_range(values, leave_room: bool = False) -> list[float]:
    """Rango con aire para que las etiquetas de los puntos no se recorten."""
    clean = [float(v) for v in pd.Series(list(values)).dropna().tolist()]
    if not clean:
        return [0, 1]
    lo, hi = min(clean), max(clean)
    span = hi - lo if hi > lo else max(abs(hi) * 0.1, 1.0)
    bottom = lo - span * 0.24
    top = hi + span * (0.34 if leave_room else 0.18)
    return [bottom, top]


def _secondary_range(values) -> list[float]:
    """Rango del eje de variación: siempre incluye el 0% con aire."""
    clean = [float(v) for v in pd.Series(list(values)).dropna().tolist()] + [0.0]
    lo, hi = min(clean), max(clean)
    span = hi - lo if hi > lo else 1.0
    return [lo - span * 0.32, hi + span * 0.32]


def add_milestones(fig: go.Figure, years) -> None:
    years = {int(y) for y in years}
    if 2020 in years:
        fig.add_vline(
            x=2020,
            line_dash="dot",
            line_color="#98a2b3",
            line_width=1,
            annotation_text="COVID-19",
            annotation_position="top left",
            annotation_font=dict(size=10, color=GRAY, family=CHART_FONT),
            annotation_bgcolor="rgba(255,255,255,0.78)",
        )
    if 2023 in years:
        fig.add_vline(
            x=2023,
            line_dash="dot",
            line_color="#98a2b3",
            line_width=1,
            annotation_text="IA generativa",
            annotation_position="top right",
            annotation_font=dict(size=10, color=GRAY, family=CHART_FONT),
            annotation_bgcolor="rgba(255,255,255,0.78)",
        )


def _reveal_frames(traces: list[dict], frame_years: list) -> list[go.Frame]:
    """Frames que dibujan las series punto a punto (efecto de trazo animado)."""
    frames = []
    for current in frame_years:
        data = []
        for tr in traces:
            mask = [value <= current for value in tr["x"]]
            data.append(
                go.Scatter(
                    x=[v for v, keep in zip(tr["x"], mask) if keep],
                    y=[v for v, keep in zip(tr["y"], mask) if keep],
                    text=(
                        [v for v, keep in zip(tr["text"], mask) if keep]
                        if tr["text"] is not None
                        else None
                    ),
                )
            )
        frames.append(go.Frame(data=data, name=str(current)))
    return frames


def line_chart(
    df: pd.DataFrame,
    x: str,
    y: str,
    title: str,
    color: str,
    y_title: str,
    hover_label: str,
    value_prefix: str = "",
    years: list[int] | None = None,
    value_formatter=None,
    secondary: pd.DataFrame | None = None,
    secondary_y: str | None = None,
    secondary_label: str = "Variación interanual",
    secondary_color: str = SO_COLOR,
) -> go.Figure:
    """Serie temporal simple, con etiquetas, zoom con rueda y animación.

    Si ``secondary`` se pasa, agrega la variación interanual en el eje derecho,
    marca explícitamente el 0% y etiqueta cada variación.
    """
    df = df.sort_values(x)
    xs = df[x].tolist()
    ys = df[y].tolist()
    labels = [value_formatter(v) for v in ys] if value_formatter else None

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=xs,
            y=ys,
            mode="lines+markers+text" if labels else "lines+markers",
            name=y_title,
            line=dict(color=color, width=3),
            marker=dict(
                size=6,
                color=color,
                line=dict(color="white", width=1),
            ),
            text=labels,
            textposition="top center",
            textfont=dict(family=CHART_FONT, size=9, color="#344054"),
            cliponaxis=False,
            hovertemplate=(
                f"<b>%{{x}}</b><br>{hover_label}: "
                f"{value_prefix}%{{y:,.0f}}<extra></extra>"
            ),
        )
    )

    frame_traces = [dict(x=xs, y=ys, text=labels)]

    if secondary is not None and secondary_y and not secondary.empty:
        sec = secondary.sort_values(x)
        sxs = sec[x].tolist()
        sys_ = sec[secondary_y].tolist()

        fig.add_trace(
            go.Scatter(
                x=sxs,
                y=sys_,
                mode="lines+markers",
                name=secondary_label,
                yaxis="y2",
                line=dict(
                    color=secondary_color,
                    width=1.8,
                    dash="dot",
                    shape="spline",
                    smoothing=0.5,
                ),
                marker=dict(
                    size=5.5,
                    color=secondary_color,
                    symbol="diamond",
                    line=dict(color="white", width=1),
                ),
                hovertemplate=(
                    f"<b>%{{x}}</b><br>{secondary_label}: "
                    "%{y:+.1f}%<extra></extra>"
                ),
            )
        )
        frame_traces.append(dict(x=sxs, y=sys_, text=None))

        # Referencia explícita del 0% de variación interanual.
        fig.add_hline(
            y=0,
            yref="y2",
            line_color="#98a2b3",
            line_width=1.2,
            line_dash="dash",
            annotation_text="0%",
            annotation_position="top left",
            annotation_font=dict(size=10, color="#344054", family=CHART_FONT),
            annotation_bgcolor="rgba(255,255,255,0.85)",
        )
        fig.update_layout(
            yaxis2=dict(
                title=dict(
                    text=secondary_label,
                    font=dict(size=11.5, color="#B45309"),
                ),
                overlaying="y",
                side="right",
                showgrid=False,
                automargin=True,
                zeroline=True,
                zerolinecolor="#98a2b3",
                zerolinewidth=1.2,
                tickfont=dict(size=12, color="#B45309"),
                tickformat="+.0f",
                ticksuffix="%",
                range=_secondary_range(sys_),
            )
        )

    fig.update_layout(
        template="plotly_white",
        title=dict(
            text=title,
            font=dict(family=CHART_FONT, size=15, color=INK),
            x=0.01,
            xanchor="left",
        ),
        height=380,
        margin=dict(l=10, r=16, t=84, b=10),
        font=dict(family=CHART_FONT, size=12.5),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="white",
            bordercolor=AXIS_LINE,
            font=dict(family=CHART_FONT, size=12.5, color=INK),
        ),
        showlegend=False,
        uirevision=f"{title}-{x}-{y}",
    )
    # Se usa update_layout para no pisar la configuración del eje secundario.
    fig.update_layout(
        xaxis=dict(
            dtick=1,
            showgrid=False,
            zeroline=False,
            automargin=True,
            range=[min(xs) - 0.3, max(xs) + 0.3],
            tickfont=dict(size=12.5, color="#344054"),
            title=None,
        ),
        yaxis=dict(
            gridcolor=GRID,
            zeroline=False,
            automargin=True,
            range=_axis_range(ys, leave_room=bool(labels)),
            tickformat="~s",
            tickprefix=value_prefix,
            tickfont=dict(size=12.5, color="#344054"),
            title=dict(text=y_title, font=dict(size=12, color="#344054")),
        ),
    )

    # Botones de reproducción de la animación (arriba a la derecha).
    if len(set(xs)) > 2:
        fig.frames = _reveal_frames(frame_traces, sorted(set(xs)))
        fig.update_layout(
            updatemenus=[
                dict(
                    type="buttons",
                    direction="left",
                    x=1,
                    xanchor="right",
                    y=1.02,
                    yanchor="bottom",
                    showactive=False,
                    pad=dict(t=0, r=0),
                    bgcolor="rgba(255,255,255,0)",
                    bordercolor="rgba(0,0,0,0)",
                    font=dict(family=CHART_FONT, size=12, color=GRAY),
                    buttons=[
                        dict(
                            label="▶",
                            method="animate",
                            args=[
                                None,
                                dict(
                                    frame=dict(duration=130, redraw=True),
                                    transition=dict(
                                        duration=100, easing="cubic-in-out"
                                    ),
                                    fromcurrent=False,
                                    mode="immediate",
                                ),
                            ],
                        ),
                    ],
                )
            ]
        )

    if years:
        add_milestones(fig, years)
    return fig


def render_chart(fig: go.Figure, key: str) -> None:
    """Renderiza Plotly con zoom de rueda, tema propio y animación de entrada."""
    st.plotly_chart(
        fig,
        width="stretch",
        theme=None,
        config=PLOTLY_CONFIG,
        key=key,
    )


def _dot_thousands(value) -> str:
    """Formato de miles con punto, como en la serie original de FRED."""
    return f"{float(value):,.0f}".replace(",", ".")


def fred_ingresos_chart(df: pd.DataFrame) -> go.Figure:
    """Barras de ingresos brutos con variación interanual superpuesta.

    Reproduce el estilo del gráfico de referencia: barras azules con su
    valor dentro, línea roja de variación interanual en el eje derecho,
    intervalo 2020–2021 sombreado, inicio de 2023 marcado y etiquetas
    numéricas en cajas para cada variación.
    """
    years = df["anio"].astype(int).tolist()
    values = df["ingresos_miles_usd"].astype(float).tolist()
    yoy = (
        df[df["anio"] >= FRED_START_YEAR]
        .dropna(subset=["variacion_yoy_pct"])
        .copy()
    )

    fig = go.Figure()

    # Intervalo 2020–2021 (pandemia) resaltado detrás de las barras.
    fig.add_vrect(
        x0=2019.5,
        x1=2021.5,
        fillcolor="#FFF2CC",
        opacity=0.75,
        layer="below",
        line_width=0,
    )

    fig.add_trace(
        go.Bar(
            x=years,
            y=values,
            name="Ingresos brutos (miles de USD)",
            marker=dict(
                color="#4472C4",
                line=dict(color="#2F5597", width=1),
            ),
            text=[_dot_thousands(value) for value in values],
            textposition="inside",
            insidetextanchor="start",
            textangle=-90,
            textfont=dict(family=CHART_FONT, size=8.5, color="#DDE6F7"),
            cliponaxis=False,
            hovertemplate=(
                "<b>%{x}</b><br>Ingresos brutos: "
                "%{y:,.0f} miles de USD<extra></extra>"
            ),
            legendrank=4,
        )
    )

    if not yoy.empty:
        fig.add_trace(
            go.Scatter(
                x=yoy["anio"],
                y=yoy["variacion_yoy_pct"],
                mode="lines+markers",
                name="Variación interanual (% YoY)",
                yaxis="y2",
                line=dict(color="#E03131", width=2),
                marker=dict(
                    symbol="diamond",
                    size=10,
                    color="#E03131",
                    line=dict(color="#B91C1C", width=1),
                ),
                hovertemplate=(
                    "<b>%{x}</b><br>Variación interanual: "
                    "%{y:+.2f}%<extra></extra>"
                ),
                legendrank=3,
            )
        )

        for row in yoy.itertuples(index=False):
            fig.add_annotation(
                x=int(row.anio),
                y=float(row.variacion_yoy_pct),
                yref="y2",
                text=f"{row.variacion_yoy_pct:+.2f}%".replace(".", ","),
                showarrow=False,
                yshift=16,
                font=dict(family=CHART_FONT, size=9.5, color="#B91C1C"),
                bgcolor="white",
                bordercolor="#E03131",
                borderwidth=1,
                borderpad=2,
            )

    # Referencia explícita del 0% de variación interanual.
    fig.add_hline(
        y=0,
        yref="y2",
        line_color="#111111",
        line_width=1,
    )
    fig.add_annotation(
        x=1,
        xref="paper",
        y=0,
        yref="y2",
        text="0,0% variación interanual",
        showarrow=False,
        xanchor="right",
        yanchor="bottom",
        font=dict(family=CHART_FONT, size=9, color="#008B8B"),
        bgcolor="rgba(255,255,255,0.75)",
    )

    # Inicio del ciclo de adopción masiva de IA generativa.
    fig.add_vline(
        x=2023,
        line_dash="dash",
        line_color="#2E7D32",
        line_width=1.5,
        annotation_text="Inicio 2023",
        annotation_position="top right",
        annotation_font=dict(family=CHART_FONT, size=9.5, color="#2E7D32"),
        annotation_bgcolor="#E8F5E9",
        annotation_bordercolor="#2E7D32",
        annotation_borderwidth=1,
    )

    # Etiqueta del intervalo 2020–2021 con flechas en ambos extremos.
    fig.add_annotation(
        x=2020.5,
        y=0.975,
        yref="paper",
        text="Intervalo 2020 - 2021",
        showarrow=False,
        yanchor="bottom",
        font=dict(family=CHART_FONT, size=9.5, color="#7A5C00"),
        bgcolor="rgba(255,242,204,0.95)",
        borderpad=2,
    )
    for offset in (-58, 58):
        fig.add_annotation(
            x=2020.5,
            y=0.975,
            yref="paper",
            text="",
            showarrow=True,
            arrowhead=2,
            arrowsize=1,
            arrowcolor="#B8860B",
            ax=offset,
            ay=0,
        )

    # Entradas de leyenda sin datos (sombreado y línea de referencia).
    fig.add_trace(
        go.Bar(
            x=[None],
            y=[None],
            name="Intervalo 2020 - 2021",
            marker=dict(color="#FFF2CC", line=dict(color="#E5C100", width=1)),
            hoverinfo="skip",
            legendrank=1,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="lines",
            name="0% variación interanual",
            line=dict(color="#111111", width=1.2),
            hoverinfo="skip",
            legendrank=2,
        )
    )

    left_ticks = list(range(0, 800_000_001, 100_000_000))
    right_ticks = [0, 5, 10, 15, 20]

    fig.update_layout(
        template="plotly_white",
        height=440,
        margin=dict(l=10, r=16, t=82, b=10),
        font=dict(family=CHART_FONT, size=12.5),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="white",
            bordercolor=AXIS_LINE,
            font=dict(family=CHART_FONT, size=12.5, color=INK),
        ),
        bargap=0.35,
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            bgcolor="white",
            bordercolor="#D0D7E5",
            borderwidth=1,
            font=dict(family=CHART_FONT, size=10),
            traceorder="normal",
        ),
        xaxis=dict(
            dtick=1,
            showgrid=False,
            zeroline=False,
            automargin=True,
            range=[min(years) - 0.6, max(years) + 0.6],
            tickfont=dict(size=12.5, color="#344054"),
            title=None,
        ),
        yaxis=dict(
            title=dict(
                text="Ingresos brutos (miles de USD)",
                font=dict(size=12, color="#344054"),
            ),
            range=[0, 800_000_000],
            tickmode="array",
            tickvals=left_ticks,
            ticktext=[_dot_thousands(value) for value in left_ticks],
            gridcolor=GRID,
            zeroline=False,
            automargin=True,
            tickfont=dict(size=11.5, color="#344054"),
        ),
        yaxis2=dict(
            title=dict(
                text="Variación interanual (% YoY)",
                font=dict(size=12, color="#B45309"),
            ),
            overlaying="y",
            side="right",
            range=[0, 20],
            tickmode="array",
            tickvals=right_ticks,
            ticktext=[
                f"{value:.1f}%".replace(".", ",") for value in right_ticks
            ],
            showgrid=False,
            zeroline=False,
            automargin=True,
            tickfont=dict(size=11.5, color="#B45309"),
        ),
        uirevision="fred-ingresos",
    )
    return fig


def it_vs_software_chart(
    it_yoy: pd.DataFrame, fred_yoy: pd.DataFrame
) -> go.Figure:
    """Compara la variación interanual del empleo IT y de los ingresos.

    Ambas series se expresan como porcentaje de cambio contra el año previo
    y comparten el mismo eje para mostrar las «dos velocidades» del sector.
    """
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=it_yoy["anio"],
            y=it_yoy["var_yoy_pct"],
            mode="lines+markers+text",
            name="Empleo IT (BLS)",
            line=dict(color="#2E75B6", width=2),
            marker=dict(size=7, color="#2E75B6"),
            text=[
                f"{value:+.1f}%".replace(".", ",")
                for value in it_yoy["var_yoy_pct"]
            ],
            textposition="top center",
            textfont=dict(family=CHART_FONT, size=9, color="#2E75B6"),
            hovertemplate=(
                "<b>%{x}</b><br>Empleo IT: %{y:+.1f}%<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=fred_yoy["anio"],
            y=fred_yoy["variacion_yoy_pct"],
            mode="lines+markers+text",
            name="Ingresos editores de software (AIES)",
            line=dict(color="#C0392B", width=2),
            marker=dict(size=7, color="#C0392B"),
            text=[
                f"{value:+.1f}%".replace(".", ",")
                for value in fred_yoy["variacion_yoy_pct"]
            ],
            textposition="top center",
            textfont=dict(family=CHART_FONT, size=9, color="#C0392B"),
            hovertemplate=(
                "<b>%{x}</b><br>Ingresos de software: "
                "%{y:+.1f}%<extra></extra>"
            ),
        )
    )

    # Referencia del 0%: separa crecimiento de caída.
    fig.add_hline(
        y=0,
        line_dash="dash",
        line_color="#98A2B3",
        line_width=1,
    )

    all_years = set(it_yoy["anio"]) | set(fred_yoy["anio"])
    for year, label in [(2020, "COVID-19"), (2023, "IA generativa")]:
        if year in all_years:
            fig.add_vline(
                x=year,
                line_dash="dash",
                line_color="#C4C4C4",
                line_width=1,
                annotation_text=label,
                annotation_position="top",
                annotation_font=dict(
                    family=CHART_FONT, size=9, color="#8A8A8A"
                ),
            )

    min_year = min(all_years) if all_years else 2017
    max_year = max(all_years | {2025})
    all_values = pd.concat(
        [it_yoy["var_yoy_pct"], fred_yoy["variacion_yoy_pct"]],
        ignore_index=True,
    ).dropna()
    y_min, y_max = -5, 20
    if not all_values.empty:
        y_min = min(y_min, int(all_values.min()) - 1)
        y_max = max(y_max, int(all_values.max()) + 2)
    fig.update_layout(
        template="plotly_white",
        height=430,
        margin=dict(l=10, r=16, t=30, b=64),
        font=dict(family=CHART_FONT, size=12.5),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="white",
            bordercolor=AXIS_LINE,
            font=dict(family=CHART_FONT, size=12.5, color=INK),
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.16,
            xanchor="left",
            x=0,
            bgcolor="rgba(0,0,0,0)",
            font=dict(family=CHART_FONT, size=10),
        ),
        xaxis=dict(
            dtick=1,
            showgrid=True,
            gridcolor="#F2F4F7",
            zeroline=False,
            automargin=True,
            range=[max(2017, min_year) - 0.4, max_year + 0.4],
            tickfont=dict(size=12, color="#344054"),
            title=None,
        ),
        yaxis=dict(
            title=dict(
                text="Variación interanual (%)",
                font=dict(size=12, color="#344054"),
            ),
            range=[y_min, y_max],
            tickmode="array",
            tickvals=[0, 5, 10, 15],
            ticktext=["+0%", "+5%", "+10%", "+15%"],
            gridcolor=GRID,
            zeroline=False,
            automargin=True,
            tickfont=dict(size=12, color="#344054"),
        ),
        uirevision="it-vs-ingresos-software",
    )
    return fig


# ---------------------------------------------------------------------
# Tablas de detalle
# ---------------------------------------------------------------------
def bls_occupation_table(df: pd.DataFrame) -> pd.DataFrame:
    table = (
        df[
            [
                "codigo_ocupacion",
                "nombre_ocupacion",
                "nivel_exposicion",
                "empleo_total",
                "salario_anual_mediano",
            ]
        ]
        .drop_duplicates(subset=["codigo_ocupacion"])
        .sort_values("empleo_total", ascending=False)
        .copy()
    )
    table.columns = [
        "Código SOC",
        "Ocupación",
        "Exposición IA",
        "Empleo",
        "Salario mediano (US$)",
    ]
    return table


def so_role_table(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()

    salary = (
        so_salary_sample(df)
        .groupby("nombre_rol")["salario_usd_anual_limpio"]
        .median()
        .rename("salario_mediano")
    )
    table = (
        df.groupby(["nombre_rol", "nombre_especialidad"], as_index=False)
        .agg(
            encuestados=("nombre_rol", "size"),
            pct_usa_ia=("usa_ia", "mean"),
        )
        .merge(salary, on="nombre_rol", how="left")
    )
    table["pct_usa_ia"] = (table["pct_usa_ia"] * 100).round(1)
    table = table.sort_values("encuestados", ascending=False)
    table.columns = [
        "Rol",
        "Especialidad",
        "Encuestados",
        "% usa IA",
        "Salario mediano (US$)",
    ]
    return table


def so_labor_force_by_seniority(df: pd.DataFrame, seniorities: list[str]) -> pd.DataFrame:
    """Empleados/desempleados por año y seniority sobre la fuerza laboral SO.

    Empleado y desempleado-buscando son banderas del ETL (ver
    ``map_labor_situation`` en src/etl.py); el resto de encuestados
    (estudiantes sin empleo, jubilados, no busca, sin dato laboral) queda
    fuera del denominador y se informa como ``excluidos``. Por construcción
    % empleados + % desempleados = 100 dentro de cada año/seniority.
    """
    cols = [
        "anio", "nivel_seniority", "total", "empleados", "desempleados",
        "fuerza_laboral", "excluidos", "pct_empleado", "pct_desempleado",
    ]
    if df.empty or not seniorities:
        return pd.DataFrame(columns=cols)
    subset = df[df["nivel_seniority"].isin(seniorities)]
    if subset.empty:
        return pd.DataFrame(columns=cols)
    agg = (
        subset.groupby(["anio", "nivel_seniority"], as_index=False)
        .agg(
            total=("nivel_seniority", "size"),
            empleados=("es_empleado", "sum"),
            desempleados=("es_desempleado_buscando", "sum"),
        )
    )
    agg["empleados"] = agg["empleados"].fillna(0).astype(int)
    agg["desempleados"] = agg["desempleados"].fillna(0).astype(int)
    agg["fuerza_laboral"] = agg["empleados"] + agg["desempleados"]
    agg["excluidos"] = agg["total"] - agg["fuerza_laboral"]
    agg = agg[agg["fuerza_laboral"] > 0].copy()
    agg["pct_empleado"] = agg["empleados"] / agg["fuerza_laboral"] * 100
    agg["pct_desempleado"] = agg["desempleados"] / agg["fuerza_laboral"] * 100
    agg["nivel_seniority"] = pd.Categorical(
        agg["nivel_seniority"], categories=SENIORITY_ORDER, ordered=True
    )
    return agg.sort_values(["anio", "nivel_seniority"]).reset_index(drop=True)


def seniority_labor_chart(agg: pd.DataFrame, title: str) -> go.Figure:
    """Serie 2017–2025 de % empleados por seniority (un color c/u).

    Mismo estilo visual que el resto del dashboard (ver ``line_chart``):
    fondo blanco, grilla `#e9ecef`, título de 15pt y altura 340. Un solo
    panel: % empleados sobre la fuerza laboral encuestada. El
    % desempleados es su complemento exacto (100 − % empleados) y se
    muestra en el tooltip y en la tabla de detalle. Cada línea lleva una
    etiqueta directa con su % del último año, separada verticalmente para
    que no se pisen, y el eje Y está truncado (arranca por debajo del
    mínimo observado, no en 0) para que las diferencias sean legibles.
    """
    fig = go.Figure()
    last_points: list[tuple[str, int, float, str]] = []
    for seniority in SENIORITY_ORDER:
        sub = agg[agg["nivel_seniority"].astype(str) == seniority].sort_values("anio")
        if sub.empty:
            continue
        color = SENIORITY_COLORS[seniority]
        last = sub.iloc[-1]
        last_points.append((seniority, int(last["anio"]), float(last["pct_empleado"]), color))
        fig.add_trace(
            go.Scatter(
                x=sub["anio"],
                y=sub["pct_empleado"],
                mode="lines+markers",
                name=seniority,
                line=dict(color=color, width=3),
                marker=dict(size=8, color=color),
                customdata=sub[["pct_desempleado", "fuerza_laboral", "empleados", "desempleados"]].to_numpy(),
                hovertemplate=(
                    f"<b>{seniority} — %{{x}}</b><br>Empleados: %{{y:.1f}}%<br>"
                    "Desempleados (complemento): %{customdata[0]:.1f}%<br>"
                    "Fuerza laboral: %{customdata[1]:,}<br>"
                    "Empleados n: %{customdata[2]:,} · Desempleados n: %{customdata[3]:,}"
                    "<extra></extra>"
                ),
            )
        )

    years = {int(y) for y in agg["anio"].unique()}
    if 2020 in years:
        fig.add_vline(
            x=2020,
            line_dash="dot",
            line_color="#9aa0a6",
            line_width=1,
            annotation_text="COVID-19",
            annotation_position="top left",
            annotation_font_size=10,
        )
    if years & {2022, 2023}:
        fig.add_vrect(
            x0=2022,
            x1=2023,
            fillcolor="#762A83",
            opacity=0.08,
            line_width=1,
            line_color="#762A83",
            annotation_text="Surgimiento IA",
            annotation_position="top left",
            annotation_font_size=10,
            annotation_font_color="#762A83",
        )

    min_pct = float(agg["pct_empleado"].min())
    ymin = max(0, int(min_pct // 5 * 5) - 5)

    # Etiquetas directas del último año. Staff/Experto pueden quedar a
    # décimas, así que se separan forzando un hueco mínimo entre textos.
    gap = max(1.2, (100 - ymin) * 0.055)
    adjusted: dict[str, float] = {}
    prev_y: float | None = None
    for seniority, _year, value, _color in sorted(last_points, key=lambda p: -p[2]):
        y_disp = value if prev_y is None else min(value, prev_y - gap)
        adjusted[seniority] = y_disp
        prev_y = y_disp
    for seniority, year, value, color in last_points:
        disp_pp = value - adjusted[seniority]
        # La flecha une la etiqueta desplazada con el punto real de la línea.
        ay_px = disp_pp * 275 / max(100 - ymin, 1)
        fig.add_annotation(
            x=year,
            y=value,
            xref="x",
            yref="y",
            text=f"{value:.1f}%",
            showarrow=disp_pp > 0.3,
            arrowhead=0,
            arrowcolor=color,
            arrowwidth=1.5,
            ax=14,
            ay=ay_px,
            xanchor="left",
            yanchor="middle",
            font=dict(size=12, color=color),
        )

    fig.update_layout(
        title=dict(text=title, font=dict(size=15)),
        height=340,
        margin=dict(l=10, r=10, t=55, b=10),
        plot_bgcolor="white",
        legend_title_text="Nivel de seniority",
    )
    fig.update_xaxes(
        dtick=1,
        showgrid=False,
        range=[min(years) - 0.3, max(years) + 1.1],
        title_text="Año",
    )
    fig.update_yaxes(
        range=[ymin, 100],
        ticksuffix="%",
        gridcolor="#e9ecef",
        zeroline=False,
        title_text=f"% Empleados (eje desde {ymin:g}%)",
    )
    return fig


def so_seniority_labor_table(agg: pd.DataFrame) -> pd.DataFrame:
    if agg.empty:
        return pd.DataFrame()
    table = agg.copy()
    table["nivel_seniority"] = table["nivel_seniority"].astype(str)
    table = table.sort_values(["anio", "nivel_seniority"])
    return table[
        [
            "anio", "nivel_seniority", "empleados", "desempleados",
            "fuerza_laboral", "pct_empleado", "pct_desempleado", "excluidos",
        ]
    ].rename(
        columns={
            "anio": "Año",
            "nivel_seniority": "Seniority",
            "empleados": "Empleados",
            "desempleados": "Desempleados (buscando)",
            "fuerza_laboral": "Fuerza laboral",
            "pct_empleado": "% Empleados",
            "pct_desempleado": "% Desempleados",
            "excluidos": "Fuera de la fuerza laboral",
        }
    )


# Senior, Staff/Lead, Principal y Experto se colapsan en un solo grupo
# "Senior" para el gráfico de composición.
SENIOR_PLUS_LEVELS = {"Senior", "Staff / Lead", "Principal", "Experto"}


def so_labor_composition(df: pd.DataFrame) -> pd.DataFrame:
    """Composición anual Junior / Semi-senior / Senior+ vs. desempleados.

    Sobre la fuerza laboral encuestada con seniority conocido de cada año:
    el % empleado de cada grupo colapsado más el % de desempleados-buscando
    (todos los grupos) suman 100. Senior+ agrupa Senior, Staff/Lead,
    Principal y Experto. «Sin dato» queda fuera, igual que en el gráfico
    de líneas.
    """
    cols = [
        "anio", "empleados_junior", "empleados_semisenior", "empleados_senior",
        "desempleados", "fuerza_laboral",
        "pct_junior", "pct_semisenior", "pct_senior", "pct_desempleados",
    ]
    if df.empty:
        return pd.DataFrame(columns=cols)
    subset = df[df["nivel_seniority"].isin(SENIORITY_ORDER)].copy()
    if subset.empty:
        return pd.DataFrame(columns=cols)
    subset["grupo_seniority"] = subset["nivel_seniority"].map(
        lambda s: "Senior" if s in SENIOR_PLUS_LEVELS else s
    )
    grouped = subset.groupby(["anio", "grupo_seniority"], as_index=False).agg(
        empleados=("es_empleado", "sum"),
        desempleados=("es_desempleado_buscando", "sum"),
    )
    emp = grouped.pivot(
        index="anio", columns="grupo_seniority", values="empleados"
    ).reindex(columns=["Junior", "Semi-senior", "Senior"]).fillna(0)
    des = grouped.groupby("anio")["desempleados"].sum().reindex(emp.index).fillna(0)
    out = pd.DataFrame(
        {
            "anio": emp.index.astype(int),
            "empleados_junior": emp["Junior"].astype(int),
            "empleados_semisenior": emp["Semi-senior"].astype(int),
            "empleados_senior": emp["Senior"].astype(int),
            "desempleados": des.astype(int),
        }
    )
    out["fuerza_laboral"] = (
        out["empleados_junior"] + out["empleados_semisenior"]
        + out["empleados_senior"] + out["desempleados"]
    )
    out = out[out["fuerza_laboral"] > 0].copy()
    out.index.name = None
    out["pct_junior"] = out["empleados_junior"] / out["fuerza_laboral"] * 100
    out["pct_semisenior"] = out["empleados_semisenior"] / out["fuerza_laboral"] * 100
    out["pct_senior"] = out["empleados_senior"] / out["fuerza_laboral"] * 100
    out["pct_desempleados"] = out["desempleados"] / out["fuerza_laboral"] * 100
    return out.sort_values("anio").reset_index(drop=True)


def seniority_composition_chart(agg: pd.DataFrame, title: str) -> go.Figure:
    """Barras 100% apiladas por año: Junior + Semi-senior + Senior+ empleados
    y desempleados-buscando, como % de la fuerza laboral encuestada.

    Mismo estilo visual que el resto del dashboard (ver ``line_chart``).
    """
    segments = [
        ("Empleado Junior", "pct_junior", "empleados_junior", SENIORITY_COLORS["Junior"]),
        ("Empleado Semi-senior", "pct_semisenior", "empleados_semisenior", SENIORITY_COLORS["Semi-senior"]),
        ("Empleado Senior+", "pct_senior", "empleados_senior", SENIORITY_COLORS["Senior"]),
        ("Desempleado buscando", "pct_desempleados", "desempleados", "#808B96"),
    ]
    fig = go.Figure()
    for name, pct_col, count_col, color in segments:
        fig.add_bar(
            x=agg["anio"],
            y=agg[pct_col],
            name=name,
            marker_color=color,
            text=[
                f"{value:.1f}%" if value >= 8 else ""
                for value in agg[pct_col]
            ],
            textposition="inside",
            textfont=dict(color="white", size=11),
            customdata=agg[count_col].to_numpy(),
            hovertemplate=(
                f"<b>{name} — %{{x}}</b><br>%{{y:.1f}}% de la fuerza laboral<br>"
                "Encuestados: %{customdata:,}<extra></extra>"
            ),
        )
    years = {int(y) for y in agg["anio"].unique()}
    if 2020 in years:
        fig.add_vline(
            x=2020,
            line_dash="dot",
            line_color="#9aa0a6",
            line_width=1,
            annotation_text="COVID-19",
            annotation_position="top left",
            annotation_font_size=10,
        )
    if years & {2022, 2023}:
        fig.add_vrect(
            x0=2022,
            x1=2023,
            fillcolor="#762A83",
            opacity=0.08,
            line_width=1,
            line_color="#762A83",
            annotation_text="Surgimiento IA",
            annotation_position="top left",
            annotation_font_size=10,
            annotation_font_color="#762A83",
        )
    fig.update_layout(
        title=dict(text=title, font=dict(size=15)),
        barmode="stack",
        height=340,
        margin=dict(l=10, r=10, t=55, b=10),
        plot_bgcolor="white",
        legend_title_text="Situación / seniority",
    )
    fig.update_xaxes(dtick=1, showgrid=False, title_text="Año")
    fig.update_yaxes(
        range=[0, 100],
        ticksuffix="%",
        gridcolor="#e9ecef",
        zeroline=False,
        title_text="% de la fuerza laboral encuestada",
    )
    return fig


def so_labor_composition_table(agg: pd.DataFrame) -> pd.DataFrame:
    if agg.empty:
        return pd.DataFrame()
    return agg[
        [
            "anio", "pct_junior", "pct_semisenior", "pct_senior", "pct_desempleados",
            "empleados_junior", "empleados_semisenior", "empleados_senior",
            "desempleados", "fuerza_laboral",
        ]
    ].sort_values("anio").rename(
        columns={
            "anio": "Año",
            "pct_junior": "% Empleado Junior",
            "pct_semisenior": "% Empleado Semi-senior",
            "pct_senior": "% Empleado Senior+",
            "pct_desempleados": "% Desempleado",
            "empleados_junior": "Empleados Junior",
            "empleados_semisenior": "Empleados Semi-senior",
            "empleados_senior": "Empleados Senior+",
            "desempleados": "Desempleados",
            "fuerza_laboral": "Fuerza laboral",
        }
    )


# ---------------------------------------------------------------------
# Carga y filtros
# ---------------------------------------------------------------------
try:
    bls_raw = load_bls()
    so_raw = load_so()
except Exception as exc:
    st.error("No se pudo conectar a MySQL.")
    st.code(str(exc))
    st.info("Verificá que Docker esté activo con `docker compose up -d`.")
    st.stop()

if bls_raw.empty:
    st.warning("La base no tiene datos BLS. Ejecutá `python src/etl.py`.")
    st.stop()

if so_raw.empty:
    st.warning(
        "La base no tiene datos de Stack Overflow. "
        "Los gráficos comparativos de esa fuente quedarán vacíos."
    )

cpi_by_year = (
    bls_raw[["anio", "cpi_u_avg"]]
    .dropna()
    .drop_duplicates("anio")
    .set_index("anio")["cpi_u_avg"]
    .to_dict()
)
if not cpi_by_year:
    st.error("No hay CPI-U cargado en dim_tiempo; no se puede calcular salario real.")
    st.stop()
cpi_base_year = max(cpi_by_year)
cpi_base = cpi_by_year[cpi_base_year]

available_groups = ordered_groups(bls_raw["grupo_ocupacional"])
available_levels = sorted(bls_raw["nivel_exposicion"].dropna().unique())
available_years = sorted(bls_raw["anio"].unique())
so_countries = sorted(so_raw["pais"].dropna().unique())

with st.sidebar:
    st.header("Filtros")
    years = st.multiselect("Año", available_years, default=available_years)
    groups = st.multiselect(
        "Grupo ocupacional", available_groups, default=available_groups
    )
    levels = st.multiselect(
        "Exposición a IA (BLS)", available_levels, default=available_levels
    )
    occupations = st.multiselect(
        "Ocupación (BLS)", sorted(bls_raw["nombre_ocupacion"].dropna().unique())
    )
    countries = st.multiselect(
        "País (Stack Overflow)", ["Todos"] + so_countries, default=["Todos"]
    )
    st.caption(
        "Año y grupo se aplican a ambas fuentes. Exposición y ocupación son "
        "específicos del BLS; Stack Overflow se compara por grupo homologado. "
        "El filtro de país aplica solo a Stack Overflow."
    )
    salary_adj_toggle = st.radio(
        "Ajuste salarial",
        ["Nominal (USD corrientes)", f"Real (USD constantes {cpi_base_year})"],
        index=1,
        help=f"Nominal: salarios en dólares corrientes. Real: ajustado por CPI-U a dólares de {cpi_base_year}.",
    )

if not years or not groups or not levels:
    st.warning("Seleccioná al menos un año, un grupo y un nivel de exposición.")
    st.stop()

bls_filtered = filter_bls(bls_raw, years, groups, levels, occupations)
if bls_filtered.empty:
    st.warning("No hay registros BLS para los filtros seleccionados.")
    st.stop()

# Ajustar salarios al último año disponible usando el CPI-U de dim_tiempo.
bls_filtered["salario_real"] = bls_filtered.apply(
    lambda row: adjust_salary_for_inflation(
        row["salario_anual_mediano"], row["anio"], cpi_by_year, cpi_base
    ),
    axis=1,
)
bls_filtered["salario_nominal"] = bls_filtered["salario_anual_mediano"]

so_filtered = filter_so(so_raw, years, groups, countries) if not so_raw.empty else so_raw

# ---------------------------------------------------------------------
# KPIs
# ---------------------------------------------------------------------
bls_years = sorted(bls_filtered["anio"].unique())
bls_first_year = int(bls_years[0])
bls_latest_year = int(bls_years[-1])
bls_first = bls_filtered[bls_filtered["anio"] == bls_first_year]
bls_latest = bls_filtered[bls_filtered["anio"] == bls_latest_year]

bls_employment_latest = bls_latest["empleo_total"].sum()
bls_employment_first = bls_first["empleo_total"].sum()
bls_growth = (
    ((bls_employment_latest / bls_employment_first) - 1) * 100
    if bls_employment_first
    else None
)

# Variación nominal (salario_anual_mediano) y real (salario_real)
bls_salary_nominal_latest = bls_latest["salario_anual_mediano"].median()
bls_salary_nominal_first = bls_first["salario_anual_mediano"].median()
bls_salary_nominal_change = (
    ((bls_salary_nominal_latest / bls_salary_nominal_first) - 1) * 100
    if bls_salary_nominal_first
    else None
)

bls_salary_real_latest = bls_latest["salario_real"].median()
bls_salary_real_first = bls_first["salario_real"].median()
bls_salary_real_change = (
    ((bls_salary_real_latest / bls_salary_real_first) - 1) * 100
    if bls_salary_real_first
    else None
)

bls_occupations = bls_latest["codigo_ocupacion"].nunique()

if not so_filtered.empty:
    so_years = sorted(so_filtered["anio"].unique())
    so_first_year = int(so_years[0])
    so_latest_year = int(so_years[-1])
    so_first = so_filtered[so_filtered["anio"] == so_first_year]
    so_latest = so_filtered[so_filtered["anio"] == so_latest_year]

    so_respondents_latest = len(so_latest)
    so_respondents_first = len(so_first)
    so_growth = (
        ((so_respondents_latest / so_respondents_first) - 1) * 100
        if so_respondents_first
        else None
    )
    salary_sample = so_salary_sample(so_filtered)
    salary_years = sorted(salary_sample["anio"].unique())
    if salary_years:
        so_salary_first_year = int(salary_years[0])
        so_salary_latest_year = int(salary_years[-1])
        so_salary_first = salary_sample[
            salary_sample["anio"] == so_salary_first_year
        ]["salario_usd_anual_limpio"].median()
        so_salary_latest = salary_sample[
            salary_sample["anio"] == so_salary_latest_year
        ]["salario_usd_anual_limpio"].median()
        so_salary_change = (
            ((so_salary_latest / so_salary_first) - 1) * 100
            if so_salary_first and so_salary_first_year != so_salary_latest_year
            else None
        )
    else:
        so_salary_first_year = so_salary_latest_year = None
        so_salary_first = so_salary_latest = None
        so_salary_change = None
    if so_first_year == so_latest_year:
        so_growth = None
    so_roles = so_latest["nombre_rol"].nunique()
    so_ai_share = so_latest["usa_ia"].mean()
else:
    so_years = []
    so_first_year = so_latest_year = None
    so_respondents_latest = so_respondents_first = None
    so_growth = so_salary_latest = so_salary_first = None
    so_salary_first_year = so_salary_latest_year = None
    so_salary_change = so_roles = so_ai_share = None

st.title("Empleo IT y adopción de IA: BLS frente a Stack Overflow")
st.caption(
    "BLS: empleo y salarios oficiales de EE. UU. Stack Overflow: respuestas "
    "de una encuesta global. Los encuestados no son empleo formal y nunca se "
    "suman a las cifras del BLS."
)
st.caption(
    "🖱️ Rueda del mouse: zoom · doble clic: restablecer · ▶: reproducir la "
    "animación del gráfico. Etiquetas: K = miles, M = millones."
)

st.subheader("Indicadores BLS — empleo oficial")
b1, b2, b3, b4 = st.columns(4)
b1.metric(f"Empleo total ({bls_latest_year})", fmt_int(bls_employment_latest))

# Salario: mostrar tanto nominal como real ajustado por CPI-U
if bls_salary_real_first is not None and not pd.isna(bls_salary_real_first):
    b2.metric(
        "Salario mediano",
        money(bls_salary_nominal_latest),
        delta=fmt_pct(bls_salary_nominal_change, signed=True)
        + " nominal / "
        + fmt_pct(bls_salary_real_change, signed=True)
        + f" real ({cpi_base_year} CPI-U)",
    )
else:
    b2.metric(
        "Salario mediano",
        money(bls_salary_nominal_latest),
        delta=fmt_pct(bls_salary_nominal_change, signed=True) + " nominal",
    )

b3.metric("Ocupaciones", fmt_int(bls_occupations))

if bls_growth is not None:
    b4.metric("Variación del empleo", fmt_pct(bls_growth, signed=True))
else:
    b4.metric("Variación del empleo", "—")

st.subheader("Indicadores Stack Overflow — encuesta")
s1, s2, s3, s4 = st.columns(4)
if so_filtered.empty:
    s1.metric("Encuestados", "—")
    s2.metric("Salario mediano", "—")
    s3.metric("Roles", "—")
    s4.metric("Variación de encuestados", "—")
else:
    s1.metric(f"Encuestados IT ({so_latest_year})", fmt_int(so_respondents_latest))

    # Salario SO: ajustar a dólares de 2025 usando CPI-U
    so_salary_real_latest = (
        adjust_salary_for_inflation(
            so_salary_latest, so_latest_year, cpi_by_year, cpi_base
        )
        if not pd.isna(so_salary_latest)
        else float("nan")
    )
    so_salary_real_first = (
        adjust_salary_for_inflation(
            so_salary_first, so_first_year, cpi_by_year, cpi_base
        )
        if not pd.isna(so_salary_first) and so_first_year
        else float("nan")
    )

    so_salary_nominal_change_fmt = fmt_pct(so_salary_change, signed=True) if so_salary_change else "—"
    so_salary_real_change_fmt = (
        fmt_pct(so_salary_real_latest / max(so_salary_real_first, 1e-10) - 1, signed=True)
        if so_salary_real_first is not None and not pd.isna(so_salary_real_first)
        else "—"
    )

    s2.metric(
        f"Salario mediano IT ({so_latest_year})",
        money(so_salary_latest),
        delta=(
            f"{so_salary_nominal_change_fmt} nominal / "
            f"{so_salary_real_change_fmt} real ({cpi_base_year} CPI-U)"
            if so_salary_real_first is not None and not pd.isna(so_salary_real_first)
            else so_salary_nominal_change_fmt + " nominal"
        ),
    )
    s3.metric("Roles IT", fmt_int(so_roles))
    s4.metric("Variación de encuestados IT", fmt_pct(so_growth, signed=True))

if not so_filtered.empty:
    total_latest = len(so_raw[so_raw["anio"] == so_latest_year])
    ai_caption = (
        f" Uso declarado de IA en {so_latest_year}: {fmt_pct(so_ai_share * 100)}."
        if so_ai_share is not None and not pd.isna(so_ai_share)
        else ""
    )
    salary_caption = (
        f" Serie salarial {so_salary_first_year}–{so_salary_latest_year}."
        if so_salary_first_year and so_salary_latest_year
        else ""
    )
    st.caption(
        f"Se comparan {fmt_int(so_respondents_latest)} perfiles IT homologados "
        f"de {fmt_int(total_latest)} encuestados totales en {so_latest_year}. "
        "Los encuestados son respuestas únicas, no puestos de trabajo; el "
        "salario SO usa empleados tiempo completo con salario válido."
        + salary_caption
        + ai_caption
    )
else:
    st.caption(
        "Los encuestados son respuestas únicas, no puestos de trabajo; el "
        "salario SO usa empleados tiempo completo con salario válido."
    )

# ---------------------------------------------------------------------
# 1. Empleo oficial vs. encuestados
# ---------------------------------------------------------------------
st.subheader("Empleo oficial y encuestados por año")
left, right = st.columns(2)

with left:
    employment = (
        bls_filtered.groupby("anio", as_index=False)["empleo_total"]
        .sum()
        .sort_values("anio")
    )
    # Variación interanual (el primer año no tiene año previo).
    employment_var = employment.copy()
    employment_var["pct_variacion"] = (
        employment_var["empleo_total"].pct_change(fill_method=None) * 100
    )
    employment_var = employment_var.dropna(subset=["pct_variacion"]).copy()

    fig = line_chart(
        employment,
        "anio",
        "empleo_total",
        f"BLS: empleo IT {bls_first_year}–{bls_latest_year} "
        f"({growth_label(bls_growth)} en el período)",
        BLS_COLOR,
        "Empleo",
        "Empleo",
        years=bls_years,
        value_formatter=compact_int,
        secondary=employment_var,
        secondary_y="pct_variacion",
        secondary_label="Variación interanual",
    )
    render_chart(fig, "bls_employment")
    caption = "Empleo formal de las ocupaciones IT seleccionadas."
    if 2017 in bls_years:
        caption += " 2017 es una estimación por agregación estatal."
    st.caption(caption)

with right:
    if so_filtered.empty:
        st.info("Sin encuestados para los filtros seleccionados.")
    else:
        respondents = (
            so_filtered.groupby("anio", as_index=False)
            .size()
            .rename(columns={"size": "encuestados"})
        )
        fig = line_chart(
            respondents,
            "anio",
            "encuestados",
            f"Stack Overflow: encuestados IT {so_first_year}–{so_latest_year} "
            f"({growth_label(so_growth)} en el período)",
            SO_COLOR,
            "Encuestados",
            "Encuestados",
            years=so_years,
            value_formatter=compact_int,
        )
        render_chart(fig, "so_respondents")
        st.caption(
            "Perfiles homologados a los grupos IT seleccionados. El total de "
            "la encuesta incluye además perfiles no IT; no es empleo formal."
        )

# ---------------------------------------------------------------------
# 2. Salario mediano
# ---------------------------------------------------------------------
st.subheader("Salario mediano por año")
left, right = st.columns(2)

with left:
    use_real_salary = salary_adj_toggle.startswith("Real")
    salary_column = "salario_real" if use_real_salary else "salario_anual_mediano"
    salary = bls_filtered.groupby("anio", as_index=False)[salary_column].median()
    salary_title = "Salario mediano real" if use_real_salary else "Salario mediano nominal"
    salary_change = bls_salary_real_change if use_real_salary else bls_salary_nominal_change
    fig = line_chart(
        salary,
        "anio",
        salary_column,
        f"BLS: {salary_title.lower()} {bls_first_year}–{bls_latest_year} "
        f"({growth_label(salary_change)} en el período)",
        BLS_COLOR,
        "US$",
        salary_title,
        value_prefix="US$ ",
        years=bls_years,
        value_formatter=compact_money,
    )
    render_chart(fig, "bls_salary")
    st.caption(
        f"Mediana de los salarios medianos de las ocupaciones seleccionadas. "
        f"La serie real está expresada en USD constantes de {cpi_base_year} "
        "según el CPI-U anual de dim_tiempo. Si 2017 está en la selección, "
        "su salario es estimado."
    )

with right:
    so_salary = so_salary_sample(so_filtered)
    if so_salary.empty:
        st.info(
            "Sin salarios USD comparables para los años seleccionados. "
            "2017–2018 no tienen conversión a USD."
        )
    else:
        salary_so = so_salary.groupby("anio", as_index=False)[
            "salario_usd_anual_limpio"
        ].median()
        fig = line_chart(
            salary_so,
            "anio",
            "salario_usd_anual_limpio",
            f"Stack Overflow: salario mediano IT "
            f"{so_salary_first_year}–{so_salary_latest_year} "
            f"({growth_label(so_salary_change)} en el período)",
            SO_COLOR,
            "US$",
            "Salario mediano",
            value_prefix="US$ ",
            years=so_years,
            value_formatter=compact_money,
        )
        render_chart(fig, "so_salary")
        st.caption(
            "Empleados tiempo completo con salario válido. La serie comienza "
            "en 2019; se excluyen outliers fuera de [1.000; 1.000.000] USD."
        )

# ---------------------------------------------------------------------
# 3. Evolución por grupo ocupacional
# ---------------------------------------------------------------------
st.subheader("Evolución por grupo ocupacional")
st.caption(
    "Cada pestaña compara BLS con Stack Overflow. El grupo SO se homologa "
    "desde la especialidad declarada; los perfiles sin equivalente IT se excluyen."
)

group_names = ordered_groups(bls_filtered["grupo_ocupacional"])
if not group_names:
    st.info("No hay grupos para los filtros seleccionados.")
else:
    tabs = st.tabs(group_names)
    for tab, group in zip(tabs, group_names):
        with tab:
            bls_group = bls_filtered[bls_filtered["grupo_ocupacional"] == group]
            so_group = (
                so_filtered[so_filtered["grupo_comparativo"] == group]
                if not so_filtered.empty
                else so_filtered
            )

            row1_left, row1_right = st.columns(2)
            with row1_left:
                if bls_group.empty:
                    st.info("Sin datos BLS para este grupo.")
                else:
                    group_employment = bls_group.groupby("anio", as_index=False)[
                        "empleo_total"
                    ].sum()
                    fig = line_chart(
                        group_employment,
                        "anio",
                        "empleo_total",
                        f"BLS: empleo en {group}",
                        BLS_COLOR,
                        "Empleo",
                        "Empleo",
                        years=sorted(bls_group["anio"].unique()),
                        value_formatter=compact_int,
                    )
                    render_chart(fig, f"bls_emp_{group}")
            with row1_right:
                if so_group.empty:
                    st.info(
                        "Stack Overflow no tiene un equivalente directo "
                        "para este grupo."
                    )
                else:
                    group_respondents = (
                        so_group.groupby("anio", as_index=False)
                        .size()
                        .rename(columns={"size": "encuestados"})
                    )
                    fig = line_chart(
                        group_respondents,
                        "anio",
                        "encuestados",
                        f"Stack Overflow: encuestados en {group}",
                        SO_COLOR,
                        "Encuestados",
                        "Encuestados",
                        years=sorted(so_group["anio"].unique()),
                        value_formatter=compact_int,
                    )
                    render_chart(fig, f"so_resp_{group}")

            row2_left, row2_right = st.columns(2)
            with row2_left:
                if bls_group.empty:
                    st.info("Sin datos BLS para este grupo.")
                else:
                    group_salary = bls_group.groupby("anio", as_index=False)[
                        "salario_anual_mediano"
                    ].median()
                    fig = line_chart(
                        group_salary,
                        "anio",
                        "salario_anual_mediano",
                        f"BLS: salario mediano en {group}",
                        BLS_COLOR,
                        "US$",
                        "Salario mediano",
                        value_prefix="US$ ",
                        years=sorted(bls_group["anio"].unique()),
                        value_formatter=compact_money,
                    )
                    render_chart(fig, f"bls_sal_{group}")
            with row2_right:
                group_salary_so = so_salary_sample(so_group)
                if group_salary_so.empty:
                    st.info("Sin salarios USD para este grupo.")
                else:
                    group_salary_so = group_salary_so.groupby(
                        "anio", as_index=False
                    )["salario_usd_anual_limpio"].median()
                    fig = line_chart(
                        group_salary_so,
                        "anio",
                        "salario_usd_anual_limpio",
                        f"Stack Overflow: salario mediano en {group}",
                        SO_COLOR,
                        "US$",
                        "Salario mediano",
                        value_prefix="US$ ",
                        years=sorted(group_salary_so["anio"].unique()),
                        value_formatter=compact_money,
                    )
                    render_chart(fig, f"so_sal_{group}")

            exp1, exp2 = st.columns(2)
            with exp1:
                with st.expander(
                    f"Ocupaciones BLS de {group}", expanded=False
                ):
                    if bls_group.empty:
                        st.write("Sin datos.")
                    else:
                        group_latest = bls_group[
                            bls_group["anio"] == bls_group["anio"].max()
                        ]
                        st.dataframe(
                            bls_occupation_table(group_latest),
                            width="stretch",
                            hide_index=True,
                            column_config={
                                "Empleo": st.column_config.NumberColumn(
                                    format="localized"
                                ),
                                "Salario mediano (US$)": st.column_config.NumberColumn(
                                    format="localized"
                                ),
                            },
                        )
            with exp2:
                with st.expander(
                    f"Roles SO homologados a {group}", expanded=False
                ):
                    if so_group.empty:
                        st.write("Sin datos.")
                    else:
                        so_group_latest = so_group[
                            so_group["anio"] == so_group["anio"].max()
                        ]
                        st.dataframe(
                            so_role_table(so_group_latest),
                            width="stretch",
                            hide_index=True,
                            column_config={
                                "Encuestados": st.column_config.NumberColumn(
                                    format="localized"
                                ),
                                "% usa IA": st.column_config.NumberColumn(
                                    format="%.1f%%"
                                ),
                                "Salario mediano (US$)": st.column_config.NumberColumn(
                                    format="localized"
                                ),
                            },
                        )

# ---------------------------------------------------------------------
# 4. FRED: ingresos brutos del software y variación interanual
# ---------------------------------------------------------------------
fred_ingresos = load_fred_ingresos()
if fred_ingresos.empty:
    st.subheader("Ingresos brutos del sector de software y variación interanual")
    st.info(
        "No se encontró el CSV de FRED en "
        f"`{FRED_INGRESOS_PATH}`. Verificá que exista "
        "`data/input/FRED/AIES5112RCT00US.csv`."
    )
else:
    fred_first = fred_ingresos.iloc[0]
    fred_last = fred_ingresos.iloc[-1]
    fred_total_growth = (
        (float(fred_last["ingresos_miles_usd"]) / float(fred_first["ingresos_miles_usd"]) - 1)
        * 100
    )
    fred_last_yoy = float(fred_last["variacion_yoy_pct"])
    st.subheader(
        f"Ingresos brutos de software: {_dot_thousands(fred_last['ingresos_miles_usd'])} "
        f"miles de USD en {int(fred_last['anio'])} "
        f"({fred_last_yoy:+.1f}% interanual; {fred_total_growth:+.1f}% desde "
        f"{int(fred_first['anio'])})"
    )
    render_chart(fred_ingresos_chart(fred_ingresos), "fred_ingresos")
    st.caption(
        "Fuente: FRED, serie AIES5112RCT00US — «Software Publishers, All "
        "Establishments: Revenue» (U.S. Census Bureau), valores anuales en "
        "miles de USD. Las barras cubren todo el CSV disponible (2013–2024); "
        "la variación interanual se superpone desde 2017. El CSV no incluye "
        "2025, por lo que no se proyecta ese año. El sombreado marca el "
        "intervalo 2020–2021 y la línea verde, el inicio de 2023."
    )

# ---------------------------------------------------------------------
# 5. Empleo IT vs. ingresos de software: dos velocidades
# ---------------------------------------------------------------------
st.markdown(
    """
    <div style="background:#111111;color:#ffffff;padding:10px 14px;
                font-size:20px;font-weight:700;line-height:1.2;
                margin:8px 0 0 0;">
        Empleo IT vs. ingresos de editores de software: dos velocidades
    </div>
    """,
    unsafe_allow_html=True,
)

if fred_ingresos.empty:
    st.info(
        "No se puede comparar el empleo IT con los ingresos de software "
        "porque falta el CSV de FRED."
    )
else:
    it_employment = (
        bls_raw.groupby("anio", as_index=False)["empleo_total"]
        .sum()
        .sort_values("anio")
    )
    it_employment["var_yoy_pct"] = (
        it_employment["empleo_total"].pct_change(fill_method=None) * 100
    )
    it_yoy = it_employment[
        it_employment["anio"] >= FRED_START_YEAR
    ].dropna(subset=["var_yoy_pct"]).copy()
    fred_yoy = fred_ingresos[
        fred_ingresos["anio"] >= FRED_START_YEAR
    ].dropna(subset=["variacion_yoy_pct"]).copy()

    if it_yoy.empty or fred_yoy.empty:
        st.info(
            "No hay suficientes años para calcular la variación interanual "
            "de ambas series."
        )
    else:
        common_years = set(it_yoy["anio"]) & set(fred_yoy["anio"])
        if common_years:
            compare_year = max(common_years)
            it_value = float(
                it_yoy.loc[
                    it_yoy["anio"] == compare_year, "var_yoy_pct"
                ].iloc[0]
            )
            fred_value = float(
                fred_yoy.loc[
                    fred_yoy["anio"] == compare_year, "variacion_yoy_pct"
                ].iloc[0]
            )
            st.markdown(
                "<div style='color:#475467;font-size:13px;margin:8px 0 2px;'>"
                f"Dos velocidades: ingresos de software "
                f"{fred_value:+.1f}% vs. empleo IT {it_value:+.1f}% en "
                f"{compare_year}."
                "</div>",
                unsafe_allow_html=True,
            )

        render_chart(
            it_vs_software_chart(it_yoy, fred_yoy), "it_vs_software"
        )
        st.caption(
            "Empleo IT: suma del empleo de todas las ocupaciones IT del BLS "
            "(grupo SOC 15 + Data Entry), sin los filtros del sidebar. "
            "Ingresos: FRED AIES5112RCT00US. La variación del empleo BLS "
            f"comienza en {int(it_yoy['anio'].min())}; la de ingresos, en "
            f"{int(fred_yoy['anio'].min())}. Es una comparación de ritmos "
            "anuales, no una relación causal."
        )

# ---------------------------------------------------------------------
# 6. Stack Overflow: empleados y desempleados por seniority (solo SO)
# ---------------------------------------------------------------------
st.subheader("Stack Overflow: empleo y desempleo por nivel de seniority")
st.caption(
    "Sección independiente de los filtros globales de arriba y de la serie "
    "completa 2017–2025 de Stack Overflow. No aplican año, grupo, ocupación, "
    "exposición ni país del sidebar. El primer gráfico usa el selector de "
    "seniority de esta sección; el segundo agrupa siempre Junior / "
    "Semi-senior / Senior+ (Senior, Staff/Lead, Principal y Experto cuentan "
    "como Senior) y no depende del selector."
)
seniority_levels = st.multiselect(
    "Nivel de seniority (Stack Overflow)",
    SENIORITY_ORDER,
    default=SENIORITY_ORDER,
    key="so_seniority_levels",
    help="Junior 0–1 años, Semi-senior 2–4, Senior 5–9, Staff/Lead 10–14, Principal 15–19, Experto 20+ (años de experiencia profesional, o de programación si falta). «Sin dato» se excluye siempre.",
)
labor_agg = None
if not seniority_levels:
    st.warning("Seleccioná al menos un nivel de seniority para ver este gráfico.")
else:
    labor_agg = so_labor_force_by_seniority(so_raw, seniority_levels)
    if labor_agg.empty:
        st.info("Sin encuestados con seniority y situación laboral clasificables para los niveles elegidos.")
    else:
        latest_year = int(labor_agg["anio"].max())
        latest = labor_agg[labor_agg["anio"] == latest_year]
        if len(latest) > 1:
            highest = latest.loc[latest["pct_empleado"].idxmax()]
            lowest = latest.loc[latest["pct_empleado"].idxmin()]
            labor_title = (
                f"SO {latest_year}: empleo {highest['pct_empleado']:.1f}% en "
                f"{highest['nivel_seniority']} frente a {lowest['pct_empleado']:.1f}% en "
                f"{lowest['nivel_seniority']} (sobre la fuerza laboral encuestada)"
            )
        else:
            only = latest.iloc[0]
            labor_title = (
                f"SO: evolución de {only['nivel_seniority']} — "
                f"empleo {only['pct_empleado']:.1f}% en {latest_year}"
            )
        st.plotly_chart(
            seniority_labor_chart(labor_agg, labor_title),
            width="stretch",
            key="so_seniority_labor",
        )
        sd_share = (
            float((so_raw["nivel_seniority"] == "Sin dato").mean() * 100)
            if not so_raw.empty
            else float("nan")
        )
        st.caption(
            "El gráfico muestra % empleados; el % desempleados es su complemento "
            "exacto (100 − % empleados) y se ve en el tooltip y en la tabla. El eje "
            "vertical está truncado (no empieza en 0) para que las diferencias sean "
            "legibles; los valores exactos están en la tabla. "
            "Empleado = tiempo completo/parcial, «Employed» sin detalle (2025), "
            "mixto con trabajo o independiente/freelance. Desempleado = sin empleo "
            "pero buscando trabajo (en 2025 la encuesta solo distingue «Not employed», "
            "sin detalle de búsqueda). Denominador = empleados + desempleados-buscando: "
            "estudiantes sin empleo, jubilados, quienes no buscan y sin dato laboral "
            "quedan fuera (ver «Fuera de la fuerza laboral» en la tabla). "
            f"Se excluye además seniority «Sin dato» ({sd_share:.1f}% de los encuestados). "
            "Es una encuesta global autodeclarada, no una tasa oficial de desempleo: "
            "no es comparable con el empleo formal del BLS ni prueba causalidad de la IA."
        )
composition_agg = so_labor_composition(so_raw) if not so_raw.empty else pd.DataFrame()
if composition_agg.empty:
    st.info("Sin datos de composición por seniority para el gráfico Junior / Semi-senior / Senior+.")
else:
    comp_latest = composition_agg.loc[composition_agg["anio"].idxmax()]
    comp_title = (
        f"SO {int(comp_latest['anio'])}: empleados Senior+ {comp_latest['pct_senior']:.1f}%, "
        f"Semi-senior {comp_latest['pct_semisenior']:.1f}% y Junior {comp_latest['pct_junior']:.1f}% "
        f"de la fuerza laboral; desempleados {comp_latest['pct_desempleados']:.1f}%"
    )
    st.plotly_chart(
        seniority_composition_chart(composition_agg, comp_title),
        width="stretch",
        key="so_seniority_composition",
    )
    st.caption(
        "Cada barra anual suma 100% de la fuerza laboral encuestada con seniority "
        "conocido: los tres segmentos de color son solo empleados —Junior, "
        "Semi-senior y Senior+ (Senior, Staff/Lead, Principal y Experto agrupados)— "
        "y el segmento gris superior son los desempleados que buscan trabajo de "
        "todos los niveles. Este gráfico no depende del selector de arriba. Las "
        "participaciones reflejan la composición de la encuesta de cada año, no la "
        "estructura del mercado laboral."
    )
    with st.expander(
        "Detalle: composición Junior / Semi-senior / Senior+ vs. desempleados por año",
        expanded=False,
    ):
        st.dataframe(
            so_labor_composition_table(composition_agg),
            width="stretch",
            hide_index=True,
            column_config={
                "% Empleado Junior": st.column_config.NumberColumn(format="%.1f%%"),
                "% Empleado Semi-senior": st.column_config.NumberColumn(format="%.1f%%"),
                "% Empleado Senior+": st.column_config.NumberColumn(format="%.1f%%"),
                "% Desempleado": st.column_config.NumberColumn(format="%.1f%%"),
                "Empleados Junior": st.column_config.NumberColumn(format="localized"),
                "Empleados Semi-senior": st.column_config.NumberColumn(format="localized"),
                "Empleados Senior+": st.column_config.NumberColumn(format="localized"),
                "Desempleados": st.column_config.NumberColumn(format="localized"),
                "Fuerza laboral": st.column_config.NumberColumn(format="localized"),
            },
        )

if labor_agg is not None and not labor_agg.empty:
    st.dataframe(
        so_seniority_labor_table(labor_agg),
        width="stretch",
        hide_index=True,
        column_config={
            "Empleados": st.column_config.NumberColumn(format="localized"),
            "Desempleados (buscando)": st.column_config.NumberColumn(format="localized"),
            "Fuerza laboral": st.column_config.NumberColumn(format="localized"),
            "% Empleados": st.column_config.NumberColumn(format="%.1f%%"),
            "% Desempleados": st.column_config.NumberColumn(format="%.1f%%"),
            "Fuera de la fuerza laboral": st.column_config.NumberColumn(format="localized"),
        },
    )

# ---------------------------------------------------------------------
# 7. Detalle del último año
# ---------------------------------------------------------------------
st.subheader(
    f"Detalle del último año — BLS {bls_latest_year}"
    + (f" y SO {so_latest_year}" if so_latest_year else "")
)
left, right = st.columns(2)

with left:
    st.markdown(f"**Ocupaciones BLS ({bls_latest_year})**")
    st.dataframe(
        bls_occupation_table(bls_latest),
        width="stretch",
        hide_index=True,
        column_config={
            "Empleo": st.column_config.NumberColumn(format="localized"),
            "Salario mediano (US$)": st.column_config.NumberColumn(
                format="localized"
            ),
        },
    )

with right:
    if so_filtered.empty:
        st.info("Sin datos de Stack Overflow.")
    else:
        st.markdown(f"**Roles Stack Overflow IT ({so_latest_year})**")
        st.dataframe(
            so_role_table(so_latest),
            width="stretch",
            hide_index=True,
            column_config={
                "Encuestados": st.column_config.NumberColumn(format="localized"),
                "% usa IA": st.column_config.NumberColumn(format="%.1f%%"),
                "Salario mediano (US$)": st.column_config.NumberColumn(
                    format="localized"
                ),
            },
        )
