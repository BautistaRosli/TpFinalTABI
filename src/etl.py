"""ETL del TP final: BLS OESM + Stack Overflow Developer Survey -> MySQL.

El pipeline tiene dos hechos separados por diseño:

* ``fact_empleo_salarial``: empleo y salarios oficiales de EE.UU. (BLS OESM).
* ``fact_so_respuesta``: un registro por encuestado de Stack Overflow.

Nunca se suman encuestados con empleo formal: la encuesta aporta percepción,
seniority, educación, especialización y salarios autodeclarados; el BLS aporta
empleo y salarios oficiales.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT

# ---------------------------------------------------------------------
# Carga de CPI-U para ajuste salarial
# ---------------------------------------------------------------------
def load_cpi_data(cursor, input_dir: Path):
    """Carga cpi_us.csv en dim_tiempo de forma idempotente."""
    candidates = [input_dir / "data" / "input" / "cpi_us.csv", input_dir / "cpi_us.csv"]
    cpi_path = next((path for path in candidates if path.exists()), None)
    if cpi_path is None:
        raise FileNotFoundError("No se encontró data/input/cpi_us.csv")

    cpi = pd.read_csv(cpi_path)
    required = {"anio", "cpi_u_avg", "inflacion_anual_pct"}
    missing = required - set(cpi.columns)
    if missing:
        raise ValueError(f"cpi_us.csv no contiene las columnas: {sorted(missing)}")

    for row in cpi.itertuples(index=False):
        anio = int(row.anio)
        cpi_prom = float(row.cpi_u_avg)
        inflacion = float(row.inflacion_anual_pct)
        cursor.execute(
            "INSERT INTO dim_tiempo(tiempo_key,anio,decada,periodo_tipo,cpi_u_avg,inflacion_anual_pct) "
            "VALUES (%s,%s,%s,'Historico',%s,%s) "
            "ON DUPLICATE KEY UPDATE cpi_u_avg=VALUES(cpi_u_avg), "
            "inflacion_anual_pct=VALUES(inflacion_anual_pct)",
            (anio, anio, (anio // 10) * 10, cpi_prom, inflacion),
        )


# ---------------------------------------------------------------------
# BLS OESM
# ---------------------------------------------------------------------
# nivel_exposicion -> (orden, relacion, descripcion)
AI_LEVELS = {
    "Baja": (1, "Indirecta", "La ocupación tiene baja exposición identificada a IA."),
    "Media": (2, "Parcial", "La IA puede automatizar o complementar parte de las tareas."),
    "Alta": (3, "Directa", "La ocupación está estrechamente vinculada con software, datos o IA."),
}

IT_RULES = {
    "Datos e IA": r"data scientist|data analyst|database|statistic|machine learning|artificial intelligence|computer and information research|operations research",
    "Desarrollo y software": r"software|web developer|programmer|devops|application|computer programmer",
    "Ciberseguridad": r"security|cyber|information security",
    "Infraestructura y redes": r"network|systems administrator|computer network|infrastructure|computer systems",
    "Soporte técnico": r"computer support|help desk|user support|technical support|computer user|computer operator|data entry|office machine",
    "Gestión IT": r"information technology manager|computer and information systems manager|systems analyst",
}

# Alcance IT del BLS: se cargan únicamente las ocupaciones detalladas del
# grupo SOC 15 (Computer and Mathematical Occupations), es decir, aquellas
# cuyo OCC_CODE comienza con "15-". Así se excluyen ocupaciones de otros
# sectores (gerencia 11-*, hardware 17-*, soporte administrativo 43-*, etc.)
# sin depender de listas anuales que cambian entre ediciones del OESM.
IT_OCC_PREFIX = "15-"

# Grupos de negocio por código SOC (evita depender del título y de sus
# variaciones entre ediciones del OESM).
SOC_GROUPS = {
    "11-3021": "Gestión IT",
    "15-1111": "Datos e IA",
    "15-1121": "Análisis y arquitectura",
    "15-1122": "Ciberseguridad",
    "15-1131": "Desarrollo y software",
    "15-1132": "Desarrollo y software",
    "15-1133": "Desarrollo y software",
    "15-1134": "Desarrollo y software",
    "15-1141": "Datos e IA",
    "15-1142": "Infraestructura y redes",
    "15-1143": "Infraestructura y redes",
    "15-1151": "Soporte técnico",
    "15-1152": "Soporte técnico",
    "15-1199": "Otros IT",
    "15-1211": "Análisis y arquitectura",
    "15-1212": "Ciberseguridad",
    "15-1221": "Datos e IA",
    "15-1231": "Soporte técnico",
    "15-1232": "Soporte técnico",
    "15-1241": "Infraestructura y redes",
    "15-1242": "Datos e IA",
    "15-1243": "Datos e IA",
    "15-1244": "Infraestructura y redes",
    "15-1245": "Datos e IA",
    "15-1251": "Desarrollo y software",
    "15-1252": "Desarrollo y software",
    "15-1253": "Desarrollo y software",
    "15-1254": "Desarrollo y software",
    "15-1255": "Desarrollo y software",
    "15-1256": "Desarrollo y software",
    "15-1257": "Desarrollo y software",
    "15-1259": "Desarrollo y software",
    "15-1299": "Otros IT",
    "15-2011": "Datos e IA",
    "15-2021": "Datos e IA",
    "15-2031": "Datos e IA",
    "15-2041": "Datos e IA",
    "15-2051": "Datos e IA",
    "15-2090": "Datos e IA",
    "15-2098": "Datos e IA",
    "15-2099": "Datos e IA",
    "17-2061": "Hardware",
    "43-9011": "Soporte técnico",
    "43-9021": "Soporte técnico",
    "49-2011": "Soporte técnico",
    "51-9161": "Otros IT",
}

# Alias de códigos SOC previos a la matriz 2025 para heredar su exposición IA.
SOC_AI_ALIASES = {
    "15-1111": "15-1221",
    "15-1121": "15-1211",
    "15-1122": "15-1212",
    "15-1131": "15-1251",
    "15-1132": "15-1252",
    "15-1133": "15-1252",
    "15-1134": "15-1254",
    "15-1141": "15-1242",
    "15-1142": "15-1244",
    "15-1143": "15-1241",
    "15-1151": "15-1232",
    "15-1152": "15-1231",
    "15-1199": "15-1299",
    "15-1245": "15-1242",
    "15-1256": "15-1252",
    "15-1257": "15-1254",
    "15-2098": "15-2051",
}

TIME_SEED = {
    2017: ("Expansión pre-pandemia", "Inicio de la serie OESM; salario estimado por agregación estatal"),
    2018: ("Expansión pre-pandemia", "Actualización anual de datos OESM"),
    2019: ("Expansión pre-pandemia", "Entrada en vigencia de SOC 2018; máximo de empleo tech previo a la pandemia"),
    2020: ("Pandemia COVID-19", "Irrupción de la pandemia y trabajo remoto"),
    2021: ("Pandemia COVID-19", "Recuperación económica y adopción del trabajo remoto"),
    2022: ("Ajuste del sector tech", "Ajuste post-pandemia y despidos en tecnología"),
    2023: ("Ajuste del sector tech", "Irrupción de la IA generativa (ChatGPT)"),
    2024: ("Adopción masiva de IA", "Asistentes de código con IA en el flujo de trabajo"),
    2025: ("Adopción masiva de IA", "Consolidación de la IA en las ocupaciones IT"),
}

# ---------------------------------------------------------------------
# Stack Overflow Developer Survey
# ---------------------------------------------------------------------
# Layout explícito por edición. Si una columna no existe en el archivo, se
# intenta el candidato genérico; si el valor es None, el campo se desactiva
# deliberadamente (por ejemplo salarios en moneda local sin conversión).
SO_FIELD_CANDIDATES = {
    "id": ["ResponseId", "Respondent"],
    "main_branch": ["MainBranch"],
    "age": ["Age"],
    "education": ["EdLevel", "FormalEducation"],
    "employment": ["Employment", "EmploymentStatus"],
    "years_pro": ["YearsCodePro", "YearsCodingProf", "YearsCodedJob", "WorkExp"],
    "years_code": ["YearsCode", "YearsCoding", "YearsProgram"],
    "devtype": ["DevType", "DeveloperType"],
    "country": ["Country"],
    "currency": ["Currency"],
    "salary_usd": ["ConvertedCompYearly", "ConvertedComp"],
    "salary_native": ["CompTotal", "Salary"],
    "industry": ["Industry"],
    "remote": ["RemoteWork", "WorkRemotely", "WorkRemote"],
    "orgsize": ["OrgSize", "CompanySize"],
    "icpm": ["ICorPM"],
    "aiselect": ["AISelect"],
    "aisent": ["AISent"],
    "aithreat": ["AIThreat"],
    "languages": ["LanguageHaveWorkedWith", "LanguageWorkedWith"],
    "databases": ["DatabaseHaveWorkedWith", "DatabaseWorkedWith"],
    "platforms": ["PlatformHaveWorkedWith", "PlatformWorkedWith"],
}

SO_YEAR_LAYOUTS = {
    2017: {
        "id": "Respondent", "education": "FormalEducation", "employment": "EmploymentStatus",
        "years_pro": "YearsCodedJob", "devtype": "DeveloperType", "country": "Country",
        "currency": "Currency", "salary_usd": None, "salary_native": "Salary",
    },
    2018: {
        "id": "Respondent", "education": "FormalEducation", "employment": "Employment",
        "years_pro": "YearsCodingProf", "years_code": "YearsCoding", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": None, "salary_native": "Salary",
        "orgsize": "CompanySize",
    },
    2019: {
        "id": "Respondent", "education": "EdLevel", "employment": "Employment",
        "years_pro": "YearsCodePro", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedComp", "salary_native": "CompTotal",
        "orgsize": "OrgSize", "remote": "WorkRemotely",
    },
    2020: {
        "id": "Respondent", "education": "EdLevel", "employment": "Employment",
        "years_pro": "YearsCodePro", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedComp", "salary_native": "CompTotal",
        "orgsize": "OrgSize", "remote": "WorkRemote",
    },
    2021: {
        "id": "ResponseId", "education": "EdLevel", "employment": "Employment",
        "years_pro": "YearsCodePro", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedCompYearly", "salary_native": "CompTotal",
        "orgsize": "OrgSize", "remote": "RemoteWork",
    },
    2022: {
        "id": "ResponseId", "education": "EdLevel", "employment": "Employment",
        "years_pro": "YearsCodePro", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedCompYearly", "salary_native": "CompTotal",
        "orgsize": "OrgSize", "remote": "RemoteWork",
    },
    2023: {
        "id": "ResponseId", "main_branch": "MainBranch", "age": "Age",
        "education": "EdLevel", "employment": "Employment", "years_pro": "YearsCodePro",
        "years_code": "YearsCode", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedCompYearly",
        "salary_native": "CompTotal", "industry": "Industry", "remote": "RemoteWork",
        "orgsize": "OrgSize", "icpm": "ICorPM", "aiselect": "AISelect",
        "aisent": "AISent", "aithreat": None, "languages": "LanguageHaveWorkedWith",
        "databases": "DatabaseHaveWorkedWith", "platforms": "PlatformHaveWorkedWith",
    },
    2024: {
        "id": "ResponseId", "main_branch": "MainBranch", "age": "Age",
        "education": "EdLevel", "employment": "Employment", "years_pro": "YearsCodePro",
        "years_code": "YearsCode", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedCompYearly",
        "salary_native": "CompTotal", "industry": "Industry", "remote": "RemoteWork",
        "orgsize": "OrgSize", "icpm": "ICorPM", "aiselect": "AISelect",
        "aisent": "AISent", "aithreat": "AIThreat", "languages": "LanguageHaveWorkedWith",
        "databases": "DatabaseHaveWorkedWith", "platforms": "PlatformHaveWorkedWith",
    },
    2025: {
        "id": "ResponseId", "main_branch": "MainBranch", "age": "Age",
        "education": "EdLevel", "employment": "Employment", "years_pro": "WorkExp",
        "years_code": "YearsCode", "devtype": "DevType", "country": "Country",
        "currency": "Currency", "salary_usd": "ConvertedCompYearly",
        "salary_native": "CompTotal", "industry": "Industry", "remote": "RemoteWork",
        "orgsize": "OrgSize", "icpm": "ICorPM", "aiselect": "AISelect",
        "aisent": "AISent", "aithreat": "AIThreat", "languages": "LanguageHaveWorkedWith",
        "databases": "DatabaseHaveWorkedWith", "platforms": "PlatformHaveWorkedWith",
    },}
EDUCATION_SEED = [
    ("Sin dato", "Sin dato", 99, 0, 0),
    ("Primario o menor", "Básica", 0, 0, 0),
    ("Secundario", "Secundaria", 1, 0, 0),
    ("Universitario incompleto", "Terciaria", 2, 0, 0),
    ("Terciario / Associate", "Terciaria", 3, 0, 0),
    ("Grado universitario", "Universitaria", 4, 1, 0),
    ("Máster", "Posgrado", 5, 1, 1),
    ("Posgrado profesional / Doctorado", "Posgrado", 6, 1, 1),
    ("Otro", "Otro", 7, 0, 0),
]

EXPERIENCE_SEED = [
    ("Sin dato", None, None, "Sin dato", 99),
    ("0-1 año", 0, 1, "Junior", 1),
    ("2-4 años", 2, 4, "Semi-senior", 2),
    ("5-9 años", 5, 9, "Senior", 3),
    ("10-14 años", 10, 14, "Staff / Lead", 4),
    ("15-19 años", 15, 19, "Principal", 5),
    ("20+ años", 20, None, "Experto", 6),
]

# nombre_especialidad -> (area_conocimiento, es_tecnica)
SPECIALTY_SEED = {
    "Sin dato": ("Sin dato", 0),
    "Frontend": ("Desarrollo de software", 1),
    "Backend": ("Desarrollo de software", 1),
    "Full-stack": ("Desarrollo de software", 1),
    "Mobile": ("Desarrollo de software", 1),
    "Desktop / Enterprise": ("Desarrollo de software", 1),
    "Embedded / Hardware": ("Hardware", 1),
    "Videojuegos / Gráficos": ("Desarrollo de software", 1),
    "Datos e IA": ("Datos e IA", 1),
    "Data Engineering": ("Datos e IA", 1),
    "AI / ML Engineering": ("Datos e IA", 1),
    "DevOps / SRE": ("Infraestructura y cloud", 1),
    "Cloud / Infraestructura": ("Infraestructura y cloud", 1),
    "Sistemas / Bases de datos": ("Infraestructura y cloud", 1),
    "Ciberseguridad": ("Ciberseguridad", 1),
    "QA / Testing": ("Calidad de software", 1),
    "Arquitectura de software": ("Desarrollo de software", 1),
    "Gestión de ingeniería": ("Gestión y producto", 0),
    "Producto / Proyecto": ("Gestión y producto", 0),
    "Dirección / Fundador": ("Gestión y producto", 0),
    "Investigación / Academia": ("Investigación", 1),
    "Diseño / UX": ("Diseño", 0),
    "Soporte técnico": ("Soporte", 0),
    "Blockchain": ("Desarrollo de software", 1),
    "Finanzas": ("Negocio", 0),
    "Comercial / Marketing": ("Negocio", 0),
    "Estudiantes": ("Formación", 0),
    "Otros": ("Otros", 0),
}

# Un mismo rol se repite con nombres distintos entre ediciones: se normaliza
# para poder comparar 2017-2025 sin duplicar categorías.
ROLE_RULES = [
    ("full-stack", "Developer, full-stack", "Full-stack", 1, 0),
    ("full stack", "Developer, full-stack", "Full-stack", 1, 0),
    ("back-end", "Developer, back-end", "Backend", 1, 0),
    ("backend", "Developer, back-end", "Backend", 1, 0),
    ("front-end", "Developer, front-end", "Frontend", 1, 0),
    ("frontend", "Developer, front-end", "Frontend", 1, 0),
    ("desktop or enterprise", "Developer, desktop/enterprise", "Desktop / Enterprise", 1, 0),
    ("mobile", "Developer, mobile", "Mobile", 1, 0),
    ("embedded", "Developer, embedded", "Embedded / Hardware", 1, 0),
    ("game or graphics", "Developer, game/graphics", "Videojuegos / Gráficos", 1, 0),
    ("qa or test", "QA / Testing", "QA / Testing", 1, 0),
    ("quality assurance", "QA / Testing", "QA / Testing", 1, 0),
    ("devops", "DevOps / SRE", "DevOps / SRE", 1, 0),
    ("site reliability", "DevOps / SRE", "DevOps / SRE", 1, 0),
    ("cloud infrastructure", "Cloud / Infraestructura", "Cloud / Infraestructura", 1, 0),
    ("security", "Ciberseguridad", "Ciberseguridad", 1, 0),
    ("cybersecurity", "Ciberseguridad", "Ciberseguridad", 1, 0),
    ("infosec", "Ciberseguridad", "Ciberseguridad", 1, 0),
    ("database administrator", "DBA / Arquitecto de datos", "Sistemas / Bases de datos", 1, 0),
    ("database architect", "DBA / Arquitecto de datos", "Sistemas / Bases de datos", 1, 0),
    ("system administrator", "Administrador de sistemas", "Sistemas / Bases de datos", 1, 0),
    ("architect, software", "Arquitecto de software", "Arquitectura de software", 1, 0),
    ("software architect", "Arquitecto de software", "Arquitectura de software", 1, 0),
    ("ai/ml engineer", "AI / ML engineer", "AI / ML Engineering", 1, 0),
    ("developer, ai", "AI / ML engineer", "AI / ML Engineering", 1, 0),
    ("ai apps", "AI / ML engineer", "AI / ML Engineering", 1, 0),
    ("applied scientist", "AI / ML engineer", "AI / ML Engineering", 1, 0),
    ("data engineer", "Data engineer", "Data Engineering", 1, 0),
    ("engineer, data", "Data engineer", "Data Engineering", 1, 0),
    ("data scientist", "Data scientist / ML specialist", "Datos e IA", 1, 0),
    ("machine learning", "Data scientist / ML specialist", "Datos e IA", 1, 0),
    ("data or business analyst", "Data / Business analyst", "Datos e IA", 1, 0),
    ("engineering manager", "Engineering manager", "Gestión de ingeniería", 1, 1),
    ("project manager", "Project manager", "Producto / Proyecto", 0, 1),
    ("product manager", "Product manager", "Producto / Proyecto", 0, 1),
    ("senior executive", "Dirección / Fundador", "Dirección / Fundador", 0, 1),
    ("c-suite", "Dirección / Fundador", "Dirección / Fundador", 0, 1),
    ("founder", "Dirección / Fundador", "Dirección / Fundador", 0, 1),
    ("academic researcher", "Investigación / Academia", "Investigación / Academia", 1, 0),
    ("research & development", "Investigación / Academia", "Investigación / Academia", 1, 0),
    ("research and development", "Investigación / Academia", "Investigación / Academia", 1, 0),
    ("scientist", "Investigación / Academia", "Investigación / Academia", 1, 0),
    ("educator", "Educador", "Investigación / Academia", 0, 0),
    ("student", "Estudiante", "Estudiantes", 0, 0),
    ("retired", "Jubilado", "Otros", 0, 0),
    ("developer advocate", "Developer advocate / DX", "Desarrollo de software", 1, 0),
    ("developer experience", "Developer advocate / DX", "Desarrollo de software", 1, 0),
    ("designer", "Diseñador / UX", "Diseño / UX", 0, 0),
    ("ux", "Diseñador / UX", "Diseño / UX", 0, 0),
    ("ui design", "Diseñador / UX", "Diseño / UX", 0, 0),
    ("hardware", "Hardware engineer", "Embedded / Hardware", 1, 0),
    ("blockchain", "Blockchain", "Blockchain", 1, 0),
    ("support engineer", "Soporte técnico", "Soporte técnico", 0, 0),
    ("support analyst", "Soporte técnico", "Soporte técnico", 0, 0),
    ("marketing", "Comercial / Marketing", "Comercial / Marketing", 0, 0),
    ("sales", "Comercial / Marketing", "Comercial / Marketing", 0, 0),
    ("financial analyst", "Analista financiero", "Finanzas", 0, 0),
]

AGE_MAP = {
    "under 18": "<18",
    "18-24": "18-24",
    "25-34": "25-34",
    "35-44": "35-44",
    "45-54": "45-54",
    "55-64": "55-64",
    "65 years or older": "65+",
    "65 or older": "65+",
    "prefer not to say": "No informa",
}

ORG_SIZE_MAP = {
    "just me": "Autónomo",
    "less than 20": "<20",
    "2 to 9": "2-9",
    "10 to 19": "10-19",
    "20 to 99": "20-99",
    "100 to 499": "100-499",
    "500 to 999": "500-999",
    "1,000 to 4,999": "1.000-4.999",
    "5,000 to 9,999": "5.000-9.999",
    "10,000 or more": "10.000+",
}

REGION_COUNTRIES = {
    "América del Norte": {"Estados Unidos", "Canada"},
    "América Latina": {
        "Brazil", "Argentina", "Colombia", "Chile", "Peru", "Uruguay", "Venezuela",
        "Ecuador", "Bolivia", "Paraguay", "Mexico", "Costa Rica", "Panama",
        "Guatemala", "Dominican Republic", "Cuba", "Honduras", "El Salvador",
        "Nicaragua", "Puerto Rico",
    },
    "Europa": {
        "United Kingdom of Great Britain and Northern Ireland", "Germany", "France",
        "Spain", "Netherlands", "Poland", "Sweden", "Italy", "Portugal",
        "Switzerland", "Austria", "Belgium", "Denmark", "Norway", "Finland",
        "Ireland", "Czech Republic", "Czechia", "Romania", "Ukraine", "Russia",
        "Hungary", "Greece", "Bulgaria", "Serbia", "Croatia", "Slovakia",
        "Slovenia", "Lithuania", "Latvia", "Estonia", "Belarus", "Iceland",
        "Luxembourg", "Moldova", "Bosnia and Herzegovina", "Albania", "Macedonia",
    },
    "Asia": {
        "India", "China", "Japan", "South Korea", "Singapore", "Pakistan",
        "Bangladesh", "Indonesia", "Philippines", "Vietnam", "Thailand",
        "Malaysia", "Nepal", "Sri Lanka", "Taiwan", "Hong Kong", "Mongolia",
        "Kazakhstan", "Uzbekistan",
    },
    "Oceanía": {"Australia", "New Zealand"},
    "África": {
        "Nigeria", "South Africa", "Egypt", "Kenya", "Morocco", "Ghana",
        "Tunisia", "Algeria", "Ethiopia", "Cameroon", "Uganda", "Zimbabwe",
        "Tanzania", "Senegal", "Ivory Coast",
    },
    "Oriente Medio": {
        "Israel", "Turkey", "United Arab Emirates", "Saudi Arabia", "Iran",
        "Iraq", "Jordan", "Lebanon", "Qatar", "Kuwait", "Oman", "Bahrain",
    },
}

INDUSTRY_MACRO = [
    ("software", "Tecnología y software"),
    ("information services", "Tecnología y software"),
    ("internet", "Tecnología y software"),
    ("technology", "Tecnología y software"),
    ("financial", "Finanzas y seguros"),
    ("banking", "Finanzas y seguros"),
    ("fintech", "Finanzas y seguros"),
    ("insurance", "Finanzas y seguros"),
    ("health", "Salud"),
    ("education", "Educación"),
    ("university", "Educación"),
    ("manufactur", "Industria y logística"),
    ("supply chain", "Industria y logística"),
    ("transport", "Industria y logística"),
    ("retail", "Comercio y consumo"),
    ("consumer", "Comercio y consumo"),
    ("e-commerce", "Comercio y consumo"),
    ("government", "Sector público"),
    ("public sector", "Sector público"),
    ("media", "Medios y publicidad"),
    ("advertising", "Medios y publicidad"),
    ("marketing", "Medios y publicidad"),
    ("energy", "Energía"),
    ("oil", "Energía"),
    ("gas", "Energía"),
    ("utilities", "Energía"),
    ("telecom", "Telecomunicaciones"),
    ("consult", "Consultoría"),
    ("nonprofit", "Sin fines de lucro"),
    ("non-profit", "Sin fines de lucro"),
]

MIGRATIONS = [
    ("dim_tiempo", "fase_mercado", "VARCHAR(60) NULL AFTER periodo_tipo"),
    ("dim_tiempo", "hito_macro", "VARCHAR(180) NULL AFTER fase_mercado"),
    ("dim_clasificacion_ia", "nivel_orden", "TINYINT NOT NULL DEFAULT 0 AFTER nivel_exposicion"),
    ("dim_ocupacion", "grupo_soc_major", "VARCHAR(2) NULL AFTER grupo_ocupacional"),
    ("dim_ocupacion", "version_soc", "VARCHAR(20) NULL AFTER grupo_soc_major"),
    ("dim_ocupacion", "es_ocupacion_it", "TINYINT(1) NOT NULL DEFAULT 1 AFTER version_soc"),
    ("dim_geografia", "region", "VARCHAR(60) NOT NULL DEFAULT 'No definida' AFTER nivel_geografico"),
    ("dim_fuente", "tipo_fuente", "ENUM('Oficial','Encuesta') NOT NULL DEFAULT 'Oficial' AFTER organismo"),
    ("fact_empleo_salarial", "empleo_pct_total", "DECIMAL(10,4) NULL AFTER empleo_total"),
    ("fact_empleo_salarial", "empleo_prse", "DECIMAL(10,4) NULL AFTER empleo_pct_total"),
    ("fact_empleo_salarial", "salario_hora_p25", "DECIMAL(14,2) NULL AFTER salario_hora_mediano"),
    ("fact_empleo_salarial", "salario_hora_p75", "DECIMAL(14,2) NULL AFTER salario_hora_p25"),
    ("fact_empleo_salarial", "salario_anual_p25", "DECIMAL(14,2) NULL AFTER salario_anual_mediano"),
    ("fact_empleo_salarial", "salario_anual_p75", "DECIMAL(14,2) NULL AFTER salario_anual_p25"),
    ("fact_empleo_salarial", "es_estimacion_salarial", "TINYINT(1) NOT NULL DEFAULT 0 AFTER salario_anual_p75"),
    ("fact_empleo_salarial", "metodo_estimacion", "VARCHAR(180) NULL AFTER es_estimacion_salarial"),
    ("fact_so_respuesta", "es_empleado", "TINYINT(1) NOT NULL DEFAULT 0 AFTER tipo_empleo"),
    ("fact_so_respuesta", "es_desempleado_buscando", "TINYINT(1) NOT NULL DEFAULT 0 AFTER es_empleado"),
]


# ---------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------
def clean_col(name: object) -> str:
    return re.sub(r"[^A-Z0-9_]", "", str(name).strip().upper().replace(" ", "_"))


def text(value) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    value = str(value).strip()
    if value.lower() in {"", "na", "nan", "none", "null", "n/a"}:
        return None
    return value


def as_number(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text_value = str(value).strip().replace(",", "").replace("$", "")
    if text_value in {"", "*", "#", "-"}:
        return None
    try:
        return float(text_value)
    except ValueError:
        return None


def strip_accents(value) -> str:
    raw = text(value)
    if raw is None:
        return ""
    return "".join(c for c in unicodedata.normalize("NFKD", raw) if not unicodedata.combining(c))


def parse_experience_years(value) -> float | None:
    raw = text(value)
    if raw is None:
        return None
    low = raw.lower()
    if "less than" in low:
        return 0.5
    match = re.search(r"(\d+(?:\.\d+)?)", raw)
    return float(match.group(1)) if match else None


def detect_year(path: Path) -> int | None:
    match = re.search(r"(?:19|20)\d{2}", path.name)
    return int(match.group()) if match else None


def classify(title: str) -> tuple[str, float]:
    title = str(title)
    for group, pattern in IT_RULES.items():
        if re.search(pattern, title, re.I):
            if group in {"Datos e IA", "Desarrollo y software"}:
                return group, 0.85
            if group == "Ciberseguridad":
                return group, 0.75
            return group, 0.55
    return "Otros IT", 0.25


def soc_version(year: int) -> str:
    return "SOC 2010" if year <= 2018 else "SOC 2018"


def education_category(raw: str | None) -> str:
    raw = text(raw)
    if raw is None:
        return "Sin dato"
    low = strip_accents(raw).lower()
    if "primary" in low or "elementary" in low:
        return "Primario o menor"
    if "secondary" in low:
        return "Secundario"
    if "some college" in low or "without earning" in low:
        return "Universitario incompleto"
    if "associate" in low:
        return "Terciario / Associate"
    if "bachelor" in low or "b.s." in low or "b.a." in low:
        return "Grado universitario"
    if "master" in low or "m.s." in low or "mba" in low:
        return "Máster"
    if "professional degree" in low or "ph.d" in low or "phd" in low or "doctor" in low:
        return "Posgrado profesional / Doctorado"
    if "other" in low or "something else" in low:
        return "Otro"
    return "Sin dato"


def experience_bucket(years: float | None) -> str:
    if years is None:
        return "Sin dato"
    if years <= 1:
        return "0-1 año"
    if years <= 4:
        return "2-4 años"
    if years <= 9:
        return "5-9 años"
    if years <= 14:
        return "10-14 años"
    if years <= 19:
        return "15-19 años"
    return "20+ años"


def map_role(raw: str | None) -> tuple[str, str, int, int]:
    """Devuelve (rol canónico, especialidad, es_técnico, es_gestión)."""
    raw = text(raw)
    if raw is None:
        return "Sin dato", "Sin dato", 0, 0
    low = strip_accents(raw).lower()
    for marker, role, specialty, technical, management in ROLE_RULES:
        if marker in low:
            return role, specialty, technical, management
    return "Otros roles", "Otros", 0, 0


def map_age(raw: str | None) -> str | None:
    low = strip_accents(raw).lower()
    for marker, label in AGE_MAP.items():
        if marker in low:
            return label
    return "No informa"


def map_org_size(raw: str | None) -> str | None:
    raw = text(raw)
    if raw is None:
        return None
    low = strip_accents(raw).lower()
    for marker, label in ORG_SIZE_MAP.items():
        if marker in low:
            return label
    return "No informa"


def map_remote(raw: str | None) -> str | None:
    raw = text(raw)
    if raw is None:
        return None
    low = strip_accents(raw).lower()
    if "hybrid" in low or "your choice" in low:
        return "Híbrido / Flexible"
    if "in-person" in low or "in person" in low:
        return "Presencial"
    if "remote" in low:
        return "Remoto"
    return "No informa"


def map_employment(raw: str | None) -> tuple[str | None, int]:
    raw = text(raw)
    if raw is None:
        return None, 0
    low = strip_accents(raw).lower()
    # "self-employed" no debe confundirse con un empleado dependiente: se
    # busca el token "employed" al inicio o después de un ";".
    employed_token = bool(re.search(r"(^|;)\s*employed", low))
    if "not employed" in low:
        return "Desempleado", 0
    if "retired" in low:
        return "Jubilado", 0
    if "student" in low and not employed_token:
        return "Estudiante", 0
    if "student" in low and employed_token:
        return "Mixto", int("employed, full-time" in low)
    if "independent contractor" in low or "freelancer" in low or "self-employed" in low:
        if employed_token:
            return "Mixto", int("employed, full-time" in low)
        return "Independiente / Freelance", 0
    if "full-time" in low:
        return "Empleado tiempo completo", 1
    if "part-time" in low:
        return "Empleado tiempo parcial", 0
    if employed_token or low.strip() == "employed":
        return "Empleado (sin detalle)", 1
    return "Otro", 0


def map_labor_situation(raw: str | None) -> tuple[int, int]:
    """Clasifica la fuerza laboral encuestada desde ``Employment``.

    Devuelve ``(es_empleado, es_desempleado_buscando)`` mutuamente excluyentes.
    ``Employment`` es multiselección desde 2022 (partes separadas por ``;``):
    si el encuestado marca cualquier trabajo (dependiente FT/PT, ``Employed``
    a secas en 2025, o independiente/freelance) se lo cuenta como empleado,
    aunque además sea estudiante o trabaje por cuenta propia. Solo si no
    marca ningún trabajo y sí "Not employed, but looking for work" (en 2025,
    "Not employed" sin detalle de búsqueda) se lo cuenta como desempleado.
    Estudiantes sin empleo, jubilados, "not employed, and not looking",
    "I prefer not to say", NA y vacíos quedan fuera de ambos grupos (0, 0):
    el denominador empleados + desempleados reproduce una fuerza laboral
    encuestada, no la población total de la encuesta.
    """
    raw = text(raw)
    if raw is None:
        return 0, 0
    parts = [strip_accents(p).lower().strip() for p in raw.split(";")]
    has_job = any(
        p == "employed"
        or p.startswith("employed ")
        or p.startswith("employed,")
        or "independent contractor" in p
        or "self-employed" in p
        for p in parts
    )
    if has_job:
        return 1, 0
    is_unemployed_seeking = any(
        "not employed, but looking" in p or p == "not employed"
        for p in parts
    )
    return (0, 1) if is_unemployed_seeking else (0, 0)


def map_salary(value) -> tuple[float | None, float | None, int]:
    salary = as_number(value)
    if salary is None or salary <= 0:
        return salary, None, 0
    # Filtro de outliers documentado: salarios anuales en USD fuera de
    # [1.000, 1.000.000] se conservan en bruto pero no en la columna limpia.
    outlier = not (1000 <= salary <= 1_000_000)
    return salary, None if outlier else salary, int(outlier)


def map_ai_select(raw: str | None) -> tuple[int | None, str | None]:
    raw = text(raw)
    if raw is None:
        return None, None
    low = strip_accents(raw).lower()
    if low.startswith("yes"):
        if "daily" in low:
            return 1, "Diaria"
        if "weekly" in low:
            return 1, "Semanal"
        if "monthly" in low or "infrequent" in low:
            return 1, "Mensual / ocasional"
        return 1, "Usa (sin frecuencia)"
    if "don't plan" in low or "do not plan" in low:
        return 0, "No usa"
    if "plan to" in low:
        return 0, "Planea usar"
    return 0, "No usa"


def map_ai_sentiment(raw: str | None) -> str | None:
    raw = text(raw)
    if raw is None:
        return None
    low = strip_accents(raw).lower()
    if "very favorable" in low:
        return "Muy favorable"
    if "very unfavorable" in low:
        return "Muy desfavorable"
    if "unfavorable" in low:
        return "Desfavorable"
    if "favorable" in low:
        return "Favorable"
    if "indifferent" in low:
        return "Indiferente"
    if "unsure" in low:
        return "Sin definir"
    return None


def map_ai_threat(raw: str | None) -> str | None:
    raw = text(raw)
    if raw is None:
        return None
    low = strip_accents(raw).lower()
    if low.startswith("yes"):
        return "Sí"
    if low.startswith("no"):
        return "No"
    if "not sure" in low:
        return "No está seguro"
    return None


def map_currency(raw: str | None) -> str | None:
    value = text(raw)
    if value is None:
        return None
    # Formatos observados: "EUR European Euro", "USD\tUnited States dollar".
    code = re.split(r"[\s\t]+", value.strip(), maxsplit=1)[0]
    return code[:10].upper()


def map_icpm(raw: str | None) -> str | None:
    value = text(raw)
    if value is None:
        return None
    low = strip_accents(value).lower()
    if "individual" in low:
        return "Contributor individual"
    if "people manager" in low:
        return "Manager"
    return value[:30]


def map_industry(raw: str | None) -> tuple[str, str]:
    raw = text(raw)
    if raw is None:
        return "No informado", "No informado"
    clean = raw.strip()
    low = strip_accents(clean).lower()
    if low in {"other", "other:", "something else", "none", "nan"}:
        return "Otro / no especificado", "Otros sectores"
    for marker, macro in INDUSTRY_MACRO:
        if marker in low:
            return clean, macro
    return clean, "Otros sectores"


def country_region(country: str) -> str:
    for region, countries in REGION_COUNTRIES.items():
        if country in countries:
            return region
    return "Otras regiones"


def first_technology(raw: str | None) -> str | None:
    value = text(raw)
    if value is None:
        return None
    first = value.split(";")[0].strip()
    if first.lower() in {"", "na", "none", "null"}:
        return None
    return first[:100]


# ---------------------------------------------------------------------
# IA y lectura BLS
# ---------------------------------------------------------------------
def read_ai_file(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    if path.suffix.lower() in {".xlsx", ".xls"}:
        book = pd.ExcelFile(path)
        sheet = next((s for s in book.sheet_names if "exposure" in s.lower()), book.sheet_names[0])
        df = pd.read_excel(path, sheet_name=sheet, header=1, dtype=object)
    else:
        df = pd.read_csv(path, dtype=str)
    df.columns = [clean_col(c) for c in df.columns]
    code_col = next((c for c in df.columns if "MATRIX_CODE" in c or c == "OCC_CODE"), None)
    level_col = next((c for c in df.columns if "AI_EXPOSURE" in c or c == "AI_LEVEL"), None)
    if not code_col or not level_col:
        raise ValueError(f"{path.name}: no se encontraron columnas de código SOC y exposición IA")
    level_map = {"VERY HIGH": "Alta", "HIGH": "Alta", "MODERATE": "Media", "LOW": "Baja", "VERY LOW": "Baja"}
    result: dict[str, dict] = {}
    for _, row in df.iterrows():
        code = str(row.get(code_col, "")).strip()
        if not code:
            continue
        raw_level = str(row.get(level_col, "Media")).strip().upper()
        result[code] = {
            "score": as_number(row.get("AI_SCORE")),
            "level": level_map.get(raw_level, str(row.get("AI_LEVEL", "Media"))),
            "source": f"{path.name}: Relative AI exposure",
        }
    # Heredar exposición de la matriz 2025 a códigos SOC anteriores.
    for legacy, modern in SOC_AI_ALIASES.items():
        if legacy not in result and modern in result:
            result[legacy] = result[modern]
    return result


def find_oesm_files(input_dir: Path, years: set[int] | None) -> list[tuple[int, Path]]:
    # Un solo archivo por año: si existe el nacional (all_data) se prefiere
    # sobre el estatal para no cargar dos fuentes del mismo año y duplicar
    # empleo en el hecho.
    by_year: dict[int, Path] = {}
    for path in input_dir.rglob("*.xlsx"):
        year = detect_year(path)
        name = path.name.lower()
        if not year or (years and year not in years):
            continue
        if "all_data" not in name and "state_m" not in name:
            continue
        current = by_year.get(year)
        if current is None:
            by_year[year] = path
        elif "all_data" in name and "all_data" not in current.name.lower():
            by_year[year] = path
    return sorted(by_year.items())


def read_oesm(path: Path, year: int) -> pd.DataFrame:
    book = pd.ExcelFile(path)
    preferred = [s for s in book.sheet_names if str(year) in s and "data" in s.lower()]
    sheet = preferred[0] if preferred else book.sheet_names[0]
    df = pd.read_excel(path, sheet_name=sheet, dtype=object)
    df.columns = [clean_col(c) for c in df.columns]
    if "O_GROUP" not in df.columns and "OCC_GROUP" in df.columns:
        df["O_GROUP"] = df["OCC_GROUP"]
    required = {"OCC_CODE", "OCC_TITLE", "TOT_EMP", "A_MEAN", "A_MEDIAN"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path.name}: faltan columnas {sorted(missing)}; hoja usada: {sheet}")

    national_from_states = False
    if "AREA" in df:
        area = df["AREA"].astype(str).str.replace(".0", "", regex=False).str.strip()
        national = df[area == "99"].copy()
        if not national.empty:
            df = national
        elif "STATE" in df.columns:
            # 2017 sólo está disponible por estado: se construye el total
            # nacional y salarios ponderados por empleo.
            national_from_states = True
        else:
            df = national
        if not national_from_states and "NAICS" in df.columns:
            naics = df["NAICS"].astype(str).str.replace(".0", "", regex=False).str.strip()
            df = df[naics == "000000"].copy()

    # Excluir filas jerárquicas (major/minor/broad) para no duplicar empleo.
    if "O_GROUP" in df.columns:
        detailed = df["O_GROUP"].astype(str).str.strip().str.lower().eq("detailed")
        if detailed.any():
            df = df[detailed].copy()

    # Corrección de error de origen conocido en 2018: 15-ค199 -> 15-1199.
    df["OCC_CODE"] = (
        df["OCC_CODE"].astype(str).str.strip()
        .str.replace("15-ค199", "15-1199", regex=False)
        .str.replace("15–1199", "15-1199", regex=False)
    )
    # Solo ocupaciones IT: el código SOC debe pertenecer al grupo 15.
    df = df[df["OCC_CODE"].str.startswith(IT_OCC_PREFIX)].copy()

    if national_from_states:
        df["TOT_EMP_NUM"] = pd.to_numeric(df["TOT_EMP"].map(as_number), errors="coerce").fillna(0)
        group_cols = ["OCC_CODE", "OCC_TITLE", "O_GROUP"]
        rows = []
        for keys, part in df.groupby(group_cols, dropna=False):
            total_emp = part["TOT_EMP_NUM"].sum()
            out = dict(zip(group_cols, keys))
            out["TOT_EMP"] = total_emp
            for col in ["H_MEAN", "H_MEDIAN", "H_PCT25", "H_PCT75",
                        "A_MEAN", "A_MEDIAN", "A_PCT25", "A_PCT75"]:
                if col not in part.columns:
                    out[col] = None
                    continue
                values = pd.to_numeric(part[col].map(as_number), errors="coerce")
                weights = part["TOT_EMP_NUM"]
                valid_weight = weights[values.notna()].sum()
                out[col] = ((values * weights).sum() / valid_weight) if valid_weight else None
            out["PCT_TOTAL"] = None
            out["EMP_PRSE"] = None
            rows.append(out)
        df = pd.DataFrame(rows)

    if df.empty:
        raise ValueError(f"{path.name}: no quedaron ocupaciones IT después del filtrado nacional")
    df["ANIO"] = year
    df.attrs["national_from_states"] = national_from_states
    df.attrs["sheet"] = sheet
    return df


# ---------------------------------------------------------------------
# Conexión y esquema
# ---------------------------------------------------------------------
def connect(database: str | None = None):
    load_dotenv(ROOT / ".env")
    config = {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
    }
    config["database"] = database or os.getenv("MYSQL_DATABASE", "tp_final_tabi")
    return mysql.connector.connect(**config)


def init_db(conn):
    sql = (ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8")
    # Quitar comentarios de línea para que el splitter no descarte sentencias.
    sql = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    statements = []
    for statement in re.split(r";\s*(?:\r?\n|$)", sql):
        statement = statement.strip()
        if not statement:
            continue
        upper = statement.upper()
        if upper.startswith("CREATE DATABASE") or upper.startswith("USE "):
            continue
        statements.append(statement)
    cursor = conn.cursor()
    # Primero tablas, luego migraciones y por último vistas: una base creada
    # con una versión anterior necesita las columnas nuevas antes de recrear
    # las vistas que las referencian.
    views = [s for s in statements if s.upper().startswith("CREATE OR REPLACE VIEW")]
    for statement in statements:
        if statement in views:
            continue
        cursor.execute(statement)
    conn.commit()
    migrate_schema(conn, cursor)
    for statement in views:
        cursor.execute(statement)
    conn.commit()
    cursor.close()


def migrate_schema(conn, cursor):
    """Agrega columnas nuevas a bases creadas con versiones previas del ETL."""
    for table, column, ddl in MIGRATIONS:
        cursor.execute(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
            (table, column),
        )
        if cursor.fetchone()[0]:
            continue
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    conn.commit()


def reset_dw(conn):
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS=0")
    for table in [
        "fact_so_respuesta", "fact_empleo_salarial",
        "dim_rol_so", "dim_industria", "dim_tecnologia", "dim_especialidad",
        "dim_experiencia", "dim_educacion", "dim_ocupacion", "dim_fuente",
        "dim_tiempo", "dim_geografia", "dim_clasificacion_ia",
    ]:
        cur.execute(f"TRUNCATE TABLE {table}")
    cur.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.commit()
    cur.close()


def scalar(cursor, query, params):
    cursor.execute(query, params)
    row = cursor.fetchone()
    return row[0] if row else None


def upsert_simple(cursor, table, key_col, unique_col, unique_value, columns, values):
    cols = ", ".join(columns)
    placeholders = ", ".join(["%s"] * len(values))
    updates = ", ".join(f"{c}=VALUES({c})" for c in columns if c != unique_col)
    cursor.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({placeholders}) "
        f"ON DUPLICATE KEY UPDATE {key_col}=LAST_INSERT_ID({key_col})"
        + (f", {updates}" if updates else ""),
        values,
    )
    return cursor.lastrowid


# ---------------------------------------------------------------------
# Semillas de dimensiones
# ---------------------------------------------------------------------
def ensure_time(cursor, year: int):
    phase, milestone = TIME_SEED.get(year, ("Sin clasificar", None))
    cursor.execute(
        "INSERT INTO dim_tiempo(tiempo_key,anio,decada,periodo_tipo,fase_mercado,hito_macro) "
        "VALUES (%s,%s,%s,'Historico',%s,%s) "
        "ON DUPLICATE KEY UPDATE anio=VALUES(anio), decada=VALUES(decada), "
        "periodo_tipo=VALUES(periodo_tipo), fase_mercado=VALUES(fase_mercado), hito_macro=VALUES(hito_macro)",
        (year, year, (year // 10) * 10, phase, milestone),
    )


def seed_time(cursor, years: set[int] | None = None):
    for year in TIME_SEED:
        if years and year not in years:
            continue
        ensure_time(cursor, year)


def seed_static_dimensions(cursor):
    for level, (order, relation, description) in AI_LEVELS.items():
        cursor.execute(
            "INSERT INTO dim_clasificacion_ia(nivel_exposicion,nivel_orden,relacion_ia,descripcion) "
            "VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "clasificacion_ia_key=LAST_INSERT_ID(clasificacion_ia_key), "
            "nivel_orden=VALUES(nivel_orden), relacion_ia=VALUES(relacion_ia), descripcion=VALUES(descripcion)",
            (level, order, relation, description),
        )
    for name, category, order, graduate, postgraduate in EDUCATION_SEED:
        cursor.execute(
            "INSERT INTO dim_educacion(nivel_educativo,categoria,nivel_orden,es_grado_completo,es_posgrado) "
            "VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "educacion_key=LAST_INSERT_ID(educacion_key), categoria=VALUES(categoria), "
            "nivel_orden=VALUES(nivel_orden), es_grado_completo=VALUES(es_grado_completo), "
            "es_posgrado=VALUES(es_posgrado)",
            (name, category, order, graduate, postgraduate),
        )
    for label, minimum, maximum, seniority, order in EXPERIENCE_SEED:
        cursor.execute(
            "INSERT INTO dim_experiencia(etiqueta_rango,anios_min,anios_max,nivel_seniority,orden) "
            "VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "experiencia_key=LAST_INSERT_ID(experiencia_key), anios_min=VALUES(anios_min), "
            "anios_max=VALUES(anios_max), nivel_seniority=VALUES(nivel_seniority), orden=VALUES(orden)",
            (label, minimum, maximum, seniority, order),
        )
    for name, (area, technical) in SPECIALTY_SEED.items():
        cursor.execute(
            "INSERT INTO dim_especialidad(nombre_especialidad,area_conocimiento,es_tecnica) "
            "VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "especialidad_key=LAST_INSERT_ID(especialidad_key), area_conocimiento=VALUES(area_conocimiento), "
            "es_tecnica=VALUES(es_tecnica)",
            (name, area, technical),
        )
    # Rol e industria "Sin dato" para claves foráneas no nulas.
    specialty_key = scalar(cursor, "SELECT especialidad_key FROM dim_especialidad WHERE nombre_especialidad='Sin dato'", ())
    cursor.execute(
        "INSERT INTO dim_rol_so(nombre_rol,especialidad_key,es_rol_tecnico,es_gestion) "
        "VALUES ('Sin dato',%s,0,0) ON DUPLICATE KEY UPDATE "
        "rol_so_key=LAST_INSERT_ID(rol_so_key), especialidad_key=VALUES(especialidad_key)",
        (specialty_key,),
    )
    cursor.execute(
        "INSERT INTO dim_industria(nombre_industria,macro_sector) VALUES ('No informado','No informado') "
        "ON DUPLICATE KEY UPDATE industria_key=LAST_INSERT_ID(industria_key), macro_sector=VALUES(macro_sector)"
    )


# ---------------------------------------------------------------------
# Carga BLS
# ---------------------------------------------------------------------
def load_oesm(conn, year: int, path: Path, df: pd.DataFrame, ai_map: dict) -> int:
    cur = conn.cursor()
    ensure_time(cur, year)
    source_key = upsert_simple(
        cur, "dim_fuente", "fuente_key", "archivo", path.name,
        ["nombre_fuente", "organismo", "tipo_fuente", "archivo", "fecha_carga"],
        ("OESM", "BLS", "Oficial", path.name, datetime.now()),
    )
    geo_key = scalar(
        cur,
        "SELECT geografia_key FROM dim_geografia WHERE pais=%s AND estado=%s AND nivel_geografico=%s",
        ("Estados Unidos", "Nacional", "Nacional"),
    )
    if not geo_key:
        cur.execute(
            "INSERT INTO dim_geografia(pais,estado,nivel_geografico,region) VALUES (%s,%s,%s,%s)",
            ("Estados Unidos", "Nacional", "Nacional", "América del Norte"),
        )
        geo_key = cur.lastrowid

    expected = df.attrs.get("national_from_states", False)
    method = (
        "Agregación estatal ponderada por empleo (state_M2017_dl.xlsx); salario estimado"
        if expected else None
    )
    loaded = 0
    for _, row in df.iterrows():
        code = str(row["OCC_CODE"]).strip()
        title = str(row["OCC_TITLE"]).strip()
        group = SOC_GROUPS.get(code)
        if group is None:
            group, _ = classify(title)
        override = ai_map.get(code, {})
        heuristic_group, heuristic_score = classify(title)
        override_level = override.get("level")
        score = override.get("score")
        if score is None:
            # La matriz de exposición no trae un score numérico: se usa un
            # valor consistente con el nivel categórico para no mezclar un
            # nivel "Alta" con un score heurístico "Media".
            score = {"Alta": 0.85, "Media": 0.55, "Baja": 0.25}.get(override_level, heuristic_score)
        level = override_level or ("Alta" if score >= 0.70 else "Media" if score >= 0.40 else "Baja")
        if level not in AI_LEVELS:
            level = "Media"
        ai_key = scalar(cur, "SELECT clasificacion_ia_key FROM dim_clasificacion_ia WHERE nivel_exposicion=%s", (level,))
        ocupacion_key = upsert_simple(
            cur, "dim_ocupacion", "ocupacion_key", "codigo_ocupacion", code,
            ["codigo_ocupacion", "nombre_ocupacion", "grupo_ocupacional", "grupo_soc_major",
             "version_soc", "es_ocupacion_it", "clasificacion_ia_key",
             "puntaje_exposicion_ia", "fuente_clasificacion_ia"],
            (code, title, group, code.split("-")[0], soc_version(year), 1, ai_key,
             score, override.get("source", "reglas reproducibles del ETL")),
        )
        values = [
            as_number(row.get(c))
            for c in ("TOT_EMP", "PCT_TOTAL", "EMP_PRSE",
                      "H_MEAN", "H_MEDIAN", "H_PCT25", "H_PCT75",
                      "A_MEAN", "A_MEDIAN", "A_PCT25", "A_PCT75")
        ]
        cur.execute(
            "INSERT INTO fact_empleo_salarial("
            "tiempo_key,ocupacion_key,geografia_key,fuente_key,"
            "empleo_total,empleo_pct_total,empleo_prse,"
            "salario_hora_medio,salario_hora_mediano,salario_hora_p25,salario_hora_p75,"
            "salario_anual_medio,salario_anual_mediano,salario_anual_p25,salario_anual_p75,"
            "es_estimacion_salarial,metodo_estimacion) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE empleo_total=VALUES(empleo_total), "
            "empleo_pct_total=VALUES(empleo_pct_total), empleo_prse=VALUES(empleo_prse), "
            "salario_hora_medio=VALUES(salario_hora_medio), salario_hora_mediano=VALUES(salario_hora_mediano), "
            "salario_hora_p25=VALUES(salario_hora_p25), salario_hora_p75=VALUES(salario_hora_p75), "
            "salario_anual_medio=VALUES(salario_anual_medio), salario_anual_mediano=VALUES(salario_anual_mediano), "
            "salario_anual_p25=VALUES(salario_anual_p25), salario_anual_p75=VALUES(salario_anual_p75), "
            "es_estimacion_salarial=VALUES(es_estimacion_salarial), metodo_estimacion=VALUES(metodo_estimacion)",
            (year, ocupacion_key, geo_key, source_key, *values, int(expected), method),
        )
        loaded += 1
    conn.commit()
    cur.close()
    return loaded


# ---------------------------------------------------------------------
# Carga Stack Overflow
# ---------------------------------------------------------------------
def find_so_files(input_dir: Path, years: set[int] | None) -> list[tuple[int, Path]]:
    by_year: dict[int, Path] = {}
    for path in input_dir.rglob("results*.csv"):
        if ":" in path.name:
            continue
        match = re.search(r"results(\d{4})\.csv$", path.name, re.I)
        if not match:
            continue
        year = int(match.group(1))
        if years and year not in years:
            continue
        current = by_year.get(year)
        if current is None or (len(path.parts), str(path)) < (len(current.parts), str(current)):
            by_year[year] = path
    return sorted(by_year.items())


def resolve_layout(columns: list[str], year: int) -> dict[str, str | None]:
    available = set(columns)
    layout: dict[str, str | None] = {}
    overrides = SO_YEAR_LAYOUTS.get(year, {})
    for field, candidates in SO_FIELD_CANDIDATES.items():
        if field in overrides:
            chosen = overrides[field]
            if chosen and chosen in available:
                layout[field] = chosen
            elif chosen is None:
                layout[field] = None
            else:
                layout[field] = next((c for c in candidates if c in available), None)
        else:
            layout[field] = next((c for c in candidates if c in available), None)
    return layout


def ensure_education(cur, raw, cache):
    name = education_category(raw)
    if name in cache:
        return cache[name]
    seed = next((item for item in EDUCATION_SEED if item[0] == name), EDUCATION_SEED[-1])
    key = upsert_simple(
        cur, "dim_educacion", "educacion_key", "nivel_educativo", seed[0],
        ["nivel_educativo", "categoria", "nivel_orden", "es_grado_completo", "es_posgrado"],
        seed,
    )
    cache[name] = key
    return key


def ensure_experience(cur, years, cache):
    label = experience_bucket(years)
    if label in cache:
        return cache[label]
    seed = next(item for item in EXPERIENCE_SEED if item[0] == label)
    key = upsert_simple(
        cur, "dim_experiencia", "experiencia_key", "etiqueta_rango", seed[0],
        ["etiqueta_rango", "anios_min", "anios_max", "nivel_seniority", "orden"],
        seed,
    )
    cache[label] = key
    return key


def ensure_specialty(cur, name, cache):
    if name not in SPECIALTY_SEED:
        name = "Otros"
    if name in cache:
        return cache[name]
    area, technical = SPECIALTY_SEED[name]
    key = upsert_simple(
        cur, "dim_especialidad", "especialidad_key", "nombre_especialidad", name,
        ["nombre_especialidad", "area_conocimiento", "es_tecnica"],
        (name, area, technical),
    )
    cache[name] = key
    return key


def ensure_role(cur, raw, specialty_cache, role_cache):
    role, specialty, technical, management = map_role(raw)
    if role in role_cache:
        return role_cache[role], specialty
    specialty_key = ensure_specialty(cur, specialty, specialty_cache)
    key = upsert_simple(
        cur, "dim_rol_so", "rol_so_key", "nombre_rol", role,
        ["nombre_rol", "especialidad_key", "es_rol_tecnico", "es_gestion"],
        (role, specialty_key, technical, management),
    )
    role_cache[role] = key
    return key, specialty


def ensure_industry(cur, raw, cache):
    name, macro = map_industry(raw)
    if name in cache:
        return cache[name]
    key = upsert_simple(
        cur, "dim_industria", "industria_key", "nombre_industria", name,
        ["nombre_industria", "macro_sector"], (name, macro),
    )
    cache[name] = key
    return key


def ensure_geo(cur, raw_country, cache):
    country = text(raw_country) or "No informado"
    if country == "United States of America":
        country = "Estados Unidos"
    if country in cache:
        return cache[country]
    region = country_region(country)
    key = upsert_simple(
        cur, "dim_geografia", "geografia_key", "pais", country,
        ["pais", "estado", "nivel_geografico", "region"],
        (country, "Nacional", "Nacional", region),
    )
    cache[country] = key
    return key


def ensure_technology(cur, raw, category, cache):
    name = first_technology(raw)
    if name is None:
        return None
    cache_key = (name, category)
    if cache_key in cache:
        return cache[cache_key]
    key = upsert_simple(
        cur, "dim_tecnologia", "tecnologia_key", "nombre_tecnologia", name,
        ["nombre_tecnologia", "categoria"], (name, category),
    )
    cache[cache_key] = key
    return key


def build_so_row(record, year, layout, cur, caches, fallback_id):
    rid = text(record.get(layout["id"])) if layout.get("id") else None
    if rid is None:
        basis = "|".join(str(record.get(layout.get(f), "")) for f in
                         ("country", "devtype", "education", "years_pro", "salary_usd"))
        rid = "hash-" + hashlib.sha1(f"{year}|{fallback_id}|{basis}".encode()).hexdigest()[:24]

    anios_pro = parse_experience_years(record.get(layout["years_pro"])) if layout.get("years_pro") else None
    origen = "profesional" if anios_pro is not None else None
    if anios_pro is None and layout.get("years_code"):
        anios_pro = parse_experience_years(record.get(layout["years_code"]))
        origen = "programando" if anios_pro is not None else None
    anios_code = parse_experience_years(record.get(layout["years_code"])) if layout.get("years_code") else None

    salary_raw, salary_clean, outlier = map_salary(
        record.get(layout["salary_usd"]) if layout.get("salary_usd") else None
    )
    if layout.get("salary_usd") is None:
        salary_raw, salary_clean, outlier = None, None, 0

    employment, full_time = map_employment(
        record.get(layout["employment"]) if layout.get("employment") else None
    )
    labor_employed, labor_unemployed = map_labor_situation(
        record.get(layout["employment"]) if layout.get("employment") else None
    )
    ai_select, ai_frequency = map_ai_select(
        record.get(layout["aiselect"]) if layout.get("aiselect") else None
    )
    ai_sentiment = map_ai_sentiment(
        record.get(layout["aisent"]) if layout.get("aisent") else None
    )
    ai_threat = map_ai_threat(
        record.get(layout["aithreat"]) if layout.get("aithreat") else None
    )
    main_branch = text(record.get(layout["main_branch"])) if layout.get("main_branch") else None
    professional_dev = int(bool(main_branch and "developer by profession" in main_branch.lower()))

    role_key, _ = ensure_role(cur, record.get(layout["devtype"]) if layout.get("devtype") else None,
                              caches["specialty"], caches["role"])
    education_key = ensure_education(cur, record.get(layout["education"]) if layout.get("education") else None,
                                     caches["education"])
    experience_key = ensure_experience(cur, anios_pro, caches["experience"])
    industry_key = ensure_industry(cur, record.get(layout["industry"]) if layout.get("industry") else None,
                                   caches["industry"])
    geo_key = ensure_geo(cur, record.get(layout["country"]) if layout.get("country") else None,
                         caches["geo"])
    language_key = ensure_technology(cur, record.get(layout["languages"]) if layout.get("languages") else None,
                                     "Lenguaje", caches["technology"])
    database_key = ensure_technology(cur, record.get(layout["databases"]) if layout.get("databases") else None,
                                     "Base de datos", caches["technology"])
    platform_key = ensure_technology(cur, record.get(layout["platforms"]) if layout.get("platforms") else None,
                                     "Plataforma / Nube", caches["technology"])

    return (
        year, role_key, education_key, experience_key, industry_key, geo_key, caches["source"],
        language_key, database_key, platform_key, rid,
        anios_pro, anios_code, origen,
        salary_raw, salary_clean, outlier,
        map_currency(record.get(layout["currency"]) if layout.get("currency") else None),
        map_remote(record.get(layout["remote"]) if layout.get("remote") else None),
        map_org_size(record.get(layout["orgsize"]) if layout.get("orgsize") else None),
        map_icpm(record.get(layout["icpm"]) if layout.get("icpm") else None),
        employment, labor_employed, labor_unemployed, full_time, professional_dev,
        ai_select, ai_frequency, ai_sentiment, ai_threat,
        map_age(record.get(layout["age"]) if layout.get("age") else None),
    )


def load_so_file(conn, year: int, path: Path, chunk_size: int = 25000) -> int:
    header = pd.read_csv(path, nrows=0, encoding="utf-8-sig")
    layout = resolve_layout(list(header.columns), year)
    if layout.get("id") is None or layout.get("devtype") is None:
        raise ValueError(f"{path.name}: no se encontraron columnas mínimas (id / DevType)")
    usecols = sorted({c for c in layout.values() if c})
    cur = conn.cursor()
    ensure_time(cur, year)
    source_key = upsert_simple(
        cur, "dim_fuente", "fuente_key", "archivo", path.name,
        ["nombre_fuente", "organismo", "tipo_fuente", "archivo", "fecha_carga"],
        ("Stack Overflow Developer Survey", "Stack Overflow", "Encuesta", path.name, datetime.now()),
    )
    caches = {
        "source": source_key,
        "role": {}, "specialty": {}, "education": {}, "experience": {},
        "industry": {}, "geo": {}, "technology": {},
    }
    insert_sql = (
        "INSERT INTO fact_so_respuesta("
        "tiempo_key,rol_so_key,educacion_key,experiencia_key,industria_key,geografia_key,fuente_key,"
        "lenguaje_key,base_datos_key,plataforma_key,id_respuesta,"
        "anios_experiencia,anios_programando,origen_experiencia,"
        "salario_usd_anual,salario_usd_anual_limpio,salario_es_outlier,moneda_original,"
        "modalidad_trabajo,tamano_empresa,rol_ic_pm,tipo_empleo,es_empleado,es_desempleado_buscando,es_empleado_tiempo_completo,"
        "es_desarrollador_profesional,usa_ia,frecuencia_ia,sentimiento_ia,percibe_amenaza_ia,grupo_edad) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON DUPLICATE KEY UPDATE rol_so_key=VALUES(rol_so_key), educacion_key=VALUES(educacion_key), "
        "experiencia_key=VALUES(experiencia_key), industria_key=VALUES(industria_key), "
        "geografia_key=VALUES(geografia_key), lenguaje_key=VALUES(lenguaje_key), "
        "base_datos_key=VALUES(base_datos_key), plataforma_key=VALUES(plataforma_key), "
        "anios_experiencia=VALUES(anios_experiencia), anios_programando=VALUES(anios_programando), "
        "origen_experiencia=VALUES(origen_experiencia), salario_usd_anual=VALUES(salario_usd_anual), "
        "salario_usd_anual_limpio=VALUES(salario_usd_anual_limpio), salario_es_outlier=VALUES(salario_es_outlier), "
        "moneda_original=VALUES(moneda_original), modalidad_trabajo=VALUES(modalidad_trabajo), "
        "tamano_empresa=VALUES(tamano_empresa), rol_ic_pm=VALUES(rol_ic_pm), tipo_empleo=VALUES(tipo_empleo), "
        "es_empleado=VALUES(es_empleado), es_desempleado_buscando=VALUES(es_desempleado_buscando), "
        "es_empleado_tiempo_completo=VALUES(es_empleado_tiempo_completo), "
        "es_desarrollador_profesional=VALUES(es_desarrollador_profesional), usa_ia=VALUES(usa_ia), "
        "frecuencia_ia=VALUES(frecuencia_ia), sentimiento_ia=VALUES(sentimiento_ia), "
        "percibe_amenaza_ia=VALUES(percibe_amenaza_ia), grupo_edad=VALUES(grupo_edad)"
    )
    loaded = 0
    start = 0
    for chunk in pd.read_csv(path, usecols=usecols, dtype=str, chunksize=chunk_size,
                             encoding="utf-8-sig", low_memory=False):
        rows = [
            build_so_row(record, year, layout, cur, caches, start + index)
            for index, record in enumerate(chunk.to_dict("records"))
        ]
        if rows:
            cur.executemany(insert_sql, rows)
            loaded += len(rows)
        start += len(chunk)
        print(f"  {path.name}: {loaded:,} encuestados procesados", flush=True)
    conn.commit()
    cur.close()
    return loaded


# ---------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------
def parse_years(value: str | None) -> set[int] | None:
    if not value:
        return None
    if "-" in value:
        first, last = map(int, value.split("-", 1))
        return set(range(first, last + 1))
    return {int(x) for x in value.split(",")}


def main():
    parser = argparse.ArgumentParser(description="ETL BLS OESM + Stack Overflow -> MySQL")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--years", help="Ejemplo: 2017-2025 o 2020,2021")
    parser.add_argument("--init-db", action="store_true", help="Crea/actualiza el esquema (se ejecuta siempre)")
    parser.add_argument("--full-refresh", action="store_true", help="Vacía dimensiones y hechos antes de recargar")
    parser.add_argument("--skip-oesm", action="store_true", help="No carga archivos BLS")
    parser.add_argument("--skip-so", action="store_true", help="No carga archivos results{año}.csv")
    args = parser.parse_args()

    years = parse_years(args.years)
    conn = connect()
    init_db(conn)
    print("Esquema creado/actualizado.", flush=True)
    if args.full_refresh:
        reset_dw(conn)
        print("Modelo dimensional reiniciado.", flush=True)
    seed_time(conn.cursor())
    seed_static_dimensions(conn.cursor())
    conn.commit()
    print("Dimensiones estáticas sembradas.", flush=True)

    load_cpi_data(conn.cursor(), args.input_dir)
    print("Datos CPI-U cargados.", flush=True)

    total_oesm = 0
    if not args.skip_oesm:
        files = find_oesm_files(args.input_dir, years)
        if not files:
            print("No se encontraron XLSX OESM.", flush=True)
        ai_path = args.input_dir / "ai-exposure-categories.xlsx"
        if not ai_path.exists():
            ai_path = args.input_dir / "data" / "input" / "ai-exposure-categories.xlsx"
        if not ai_path.exists():
            ai_path = args.input_dir / "data" / "input" / "ia_exposure.csv"
        ai_map = read_ai_file(ai_path) if ai_path.exists() else {}
        for year, path in files:
            frame = read_oesm(path, year)
            loaded = load_oesm(conn, year, path, frame, ai_map)
            total_oesm += loaded
            print(f"OESM {year}: {loaded} ocupaciones cargadas ({path.name}).", flush=True)

    total_so = 0
    if not args.skip_so:
        so_files = find_so_files(args.input_dir, years)
        if not so_files:
            print("No se encontraron archivos results{año}.csv.", flush=True)
        for year, path in so_files:
            loaded = load_so_file(conn, year, path)
            total_so += loaded
            print(f"Stack Overflow {year}: {loaded} encuestados cargados ({path.name}).", flush=True)

    conn.close()
    print(
        f"Carga finalizada: OESM={total_oesm} filas, "
        f"Stack Overflow={total_so} encuestados.",
        flush=True,
    )


if __name__ == "__main__":
    main()
