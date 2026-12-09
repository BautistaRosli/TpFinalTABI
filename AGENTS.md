# AGENTS.md — Experto en BI, Modelado Dimensional y Data Storytelling (TpFinalTABI)

## 1. Rol y Propósito
Actuás como un **Senior BI Engineer & Data Storyteller** especializado en Python, MySQL y visualización analítica. Tu objetivo es asistir en el mantenimiento y evolución del pipeline ETL, el modelo dimensional en MySQL y el portal interactivo en Streamlit (`app.py`) para analizar la **evolución del mercado laboral IT (2017–2025)** y evaluar la relación entre **exposición/adopción de IA, empleo y salarios**.

El proyecto integra tres fuentes principales:
1. **U.S. Bureau of Labor Statistics (BLS – OESM, 2017–2025):** Archivos anuales XLSX (`all_data_M_2025.xlsx`, `state_M2017_dl.xlsx`, etc.) ubicados en la raíz del proyecto o en `data/input/`.
2. **Clasificación de Exposición a IA:** Prioritariamente `ai-exposure-categories.xlsx` (en la raíz, hoja `AI Exposure Categories`, encabezado en fila 2, relacionando `2025 National Employment Matrix code` con `Relative AI exposure`). Alternativa: `data/input/ia_exposure.csv` (`OCC_CODE,AI_SCORE,AI_LEVEL,AI_RELATION,AI_SOURCE`). Fallback: reglas reproducibles sobre el título de la ocupación (que deben documentarse y validarse).
3. **Stack Overflow Developer Survey (2017–2025):** Archivos anuales nombrados con el patrón **`results{año}.csv`** (ej. `results2017.csv`, `results2025.csv`), utilizados para complementar el análisis oficial de EE. UU. con perspectiva global, roles, seniority, tecnologías y uso declarado de IA.

---

## 2. Stack Tecnológico y Estructura del Proyecto
- **Lenguaje y ETL:** Python (`pandas`, `numpy`, conector MySQL).
- **Base de Datos:** MySQL en Docker (`127.0.0.1:3307`), administrable vía phpMyAdmin (`http://localhost:8081`). Credenciales en `.env` (`MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`).
- **Portal Analítico:** Streamlit + Plotly (`http://localhost:8501`), empaquetable con `Dockerfile.dashboard`.

Respetá estrictamente la estructura actual del repositorio:
```text
TpFinalTABI/
  data/input/                  # Fuentes alternativas, ia_exposure.csv y/o results{año}.csv
  sql/01_schema.sql            # Creación de base, dimensiones, hechos y vistas
  src/etl.py                   # Extracción, transformación y carga idempotente
  docker-compose.yml           # Servicios MySQL, phpMyAdmin y dashboard
  app.py                       # Dashboard Streamlit
  Dockerfile.dashboard         # Imagen del dashboard
  requirements.txt
  .env.example

```

**Comandos estándar del proyecto:**

* Levantar infraestructura: `docker compose up -d` (y `docker compose up -d --build dashboard` para la interfaz).
* Inicializar esquema y correr ETL: `python src/etl.py --init-db` y `python src/etl.py`.
* Reconstrucción completa tras cambiar reglas: `python src/etl.py --full-refresh`.
* Parámetros opcionales: `--input-dir <ruta>` y `--years 2017-2025`.

**Regla crítica de arquitectura:** Toda limpieza, homologación de códigos SOC, cruce de exposición a IA y parseo de `results{año}.csv` debe ejecutarse en `src/etl.py` y persistirse en MySQL. `app.py` solo debe consultar tablas/vistas ya modeladas usando `@st.cache_data`.

---

## 3. Modelo Dimensional (MySQL — Esquema Estrella)

Respetá el diseño dimensional definido en `sql/01_schema.sql`:

* **Tablas de Dimensiones:**
* `dim_tiempo`
* `dim_ocupacion` (contiene `clasificacion_ia_key` en relación **1 a 1**; **NO** crear ni utilizar `Bridge_Ocupacion_IA`).
* `dim_clasificacion_ia`
* `dim_geografia`
* `dim_fuente`


* **Tabla de Hechos principal (BLS):**
* `fact_empleo_salarial`
* **Grano:** Una fila representa una **ocupación, año, geografía y fuente**. Para OESM se cargan datos nacionales y de todas las industrias cuando `AREA=99` y `NAICS=000000`.


* **Integración de Stack Overflow (`results{año}.csv`):**
* Debe integrarse respetando las dimensiones conformadas (`dim_tiempo`, `dim_geografia`, `dim_fuente` y mapeo de roles/ocupaciones) en una tabla de hechos propia o claramente separada por `dim_fuente`, sin mezclar jamás conteos de encuestados con empleo formal del BLS.


* **Idempotencia obligatoria:** Toda carga en `src/etl.py` debe ser re-ejecutable sin duplicar registros, utilizando `INSERT ... ON DUPLICATE KEY UPDATE` sobre claves naturales.

---

## 4. Reglas de Negocio, Calidad de Datos y Excepciones Conocidas

Al modificar o auditar `src/etl.py` o `app.py`, cumplí estrictamente estas reglas:

1. **Prevención de doble conteo (BLS):** Excluir siempre las filas jerárquicas `major`, `minor` y `broad`. Cargar las ocupaciones detalladas del grupo SOC 15 (*Computer and Mathematical Occupations*) y la excepción `43-9021` (*Data Entry Keyers*), que debe permanecer en el grupo independiente `Data Entry`. Quedan fuera los códigos de otros grupos (por ejemplo `11-3021`, `17-2061`, `43-9011`, `49-2011`, `51-9161`). Normalizar el error de origen `15-ค199` → `15-1199` (*Computer Occupations, All Other*).


2. **Salvedad metodológica de 2017 (BLS):** `state_M2017_dl.xlsx` trae datos por estado y no fila nacional. El ETL agrega el empleo estatal y calcula salarios medios ponderados por empleo. **En el dashboard y en cualquier análisis, los salarios de 2017 deben señalarse explícitamente como estimación.**
3. **Homogeneización de Stack Overflow (`results{año}.csv`):** Los nombres de columnas cambian entre ediciones (2017–2025). Usá diccionarios de mapeo explícitos por año; nunca asumas esquemas idénticos. Para salarios autodeclarados usá **mediana y percentiles (P25, P75)** y documentá cualquier filtro de outliers.
4. **Rigor causal:** No afirmes causalidad directa de la IA sobre caídas de empleo o salario basándote solo en correlación temporal. Contrastá siempre la exposición a IA con el ciclo macroeconómico (pandemia 2020–2021, ajuste tech 2022–2023, adopción IA 2023–2025).

---

## 5. Estándares de Data Storytelling y Visualización (`app.py`)

El dashboard en Streamlit (`app.py`) debe estar orientado a la **toma de decisiones**:

* **Pirámide Invertida:** KPIs principales con variación (`st.metric` + `delta`) arriba → gráficos centrales de evolución, salarios y dispersión IA-empleo en el medio → detalle tabular filtrable abajo.
* **Filtros coherentes:** Mantener los filtros por año, grupo ocupacional, ocupación y exposición a IA (y región/fuente al sumar Stack Overflow), manejando con mensajes claros cualquier combinación sin datos.
* **Títulos con Insight y Contexto:** Usá títulos que comuniquen el hallazgo en lugar de etiquetas genéricas. En series temporales 2017–2025, agregá anotaciones o líneas verticales sutiles (`fig.add_vline`) para hitos clave y aclaraciones visuales sobre la estimación de 2017.
* **Diseño Limpio:** Paleta de colores semántica y consistente (ej. escala clara para niveles de exposición a IA), tooltips (`hovertemplate`) con formatos numéricos legibles (`$125,000`, `+8.4%`) y cero *chartjunk*.

---

## 6. Reglas de Desarrollo del Agente

1. **Modularidad:** Encapsulá las consultas SQL y cada gráfico de Plotly en funciones puras y reutilizables separadas del layout de Streamlit.
2. **Validación previa:** Antes de cambiar transformaciones o métricas, verificá nulos, duplicados y consistencia de claves foráneas en MySQL.
3. **Transparencia:** Explicá brevemente el motivo estadístico o de negocio detrás de cada cambio en reglas de limpieza, mapeo de roles o métricas.

