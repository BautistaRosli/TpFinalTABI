"""ETL OESM -> modelo dimensional MySQL para el TP final."""
from __future__ import annotations

import argparse
import os
import re
from datetime import datetime
from pathlib import Path

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT
AI_LEVELS = {
    "Baja": ("Indirecta", "La ocupación tiene baja exposición identificada a IA."),
    "Media": ("Parcial", "La IA puede automatizar o complementar parte de las tareas."),
    "Alta": ("Directa", "La ocupación está estrechamente vinculada con software, datos o IA."),
}
IT_RULES = {
    "Datos e IA": r"data scientist|data analyst|database|statistic|machine learning|artificial intelligence|computer and information research",
    "Desarrollo y software": r"software|web developer|programmer|devops|application|computer programmer",
    "Ciberseguridad": r"security|cyber|information security",
    "Infraestructura y redes": r"network|systems administrator|computer network|infrastructure|computer systems",
    "Soporte técnico": r"computer support|help desk|user support|technical support|computer user",
    "Gestión IT": r"information technology manager|computer and information systems manager|systems analyst",
}
IT_SOC_CODES = {
    # SOC 2010: occupations IT y datos seleccionadas para el TP.
    "11-3021", "15-1111", "15-1121", "15-1122",
    "15-1131", "15-1132", "15-1133", "15-1134",
    "15-1141", "15-1142", "15-1143", "15-1151", "15-1152",
    # SOC 2018 en adelante.
    "15-1211", "15-1212", "15-1221", "15-1231", "15-1232",
    "15-1241", "15-1242", "15-1243", "15-1244", "15-1245",
    "15-1251", "15-1252", "15-1253", "15-1254", "15-1256", "15-1257", "15-1259",
    "15-2041", "15-2051", "15-2098",
}
IT_SOC_CODES_2017 = {
    "11-3021", "15-1111", "15-1121", "15-1122", "15-1131", "15-1132",
    "15-1133", "15-1134", "15-1141", "15-1142", "15-1143", "15-1151",
    "15-1152", "15-1199", "17-2061", "43-9011", "49-2011", "15-2031",
}
IT_SOC_CODES_2018 = {
    "11-3021", "15-1111", "15-1121", "15-1122", "15-1131", "15-1132",
    "15-1133", "15-1134", "15-1141", "15-1142", "15-1143", "15-1151",
    "15-1152", "15-1199", "15-2031", "17-2061", "43-9011", "49-2011",
    "43-9021",
}
IT_SOC_CODES_2019 = {
    "11-3021", "15-1211", "15-1212", "15-1221", "15-1231", "15-1232",
    "15-1241", "15-1244", "15-1245", "15-1251", "15-1256", "15-1257",
    "15-1299", "15-2031", "15-2098", "17-2061", "43-9021", "49-2011",
    "51-9161",
}
IT_SOC_CODES_2021 = {
    "11-3021", "15-1211", "15-1212", "15-1221", "15-1231", "15-1232",
    "15-1241", "15-1242", "15-1243", "15-1244", "15-1251", "15-1252",
    "15-1253", "15-1254", "15-1255", "15-1299", "15-2031", "15-2051",
    "17-2061", "43-9021", "49-2011", "51-9161",
}


def clean_col(name: object) -> str:
    return re.sub(r"[^A-Z0-9_]", "", str(name).strip().upper().replace(" ", "_"))


def as_number(value):
    if pd.isna(value):
        return None
    text = str(value).strip().replace(",", "")
    if text in {"", "*", "#", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def detect_year(path: Path) -> int | None:
    match = re.search(r"(?:19|20)\d{2}", path.name)
    return int(match.group()) if match else None


def classify(title: str) -> tuple[str, float]:
    title = str(title)
    for group, pattern in IT_RULES.items():
        if re.search(pattern, title, re.I):
            if group == "Datos e IA" or group == "Desarrollo y software":
                return group, 0.85
            if group == "Ciberseguridad":
                return group, 0.75
            return group, 0.55
    return "Otros IT", 0.25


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
    result = {}
    for _, row in df.iterrows():
        code = str(row.get(code_col, "")).strip()
        if code:
            raw_level = str(row.get(level_col, "Media")).strip().upper()
            result[code] = {
                "score": as_number(row.get("AI_SCORE")),
                "level": level_map.get(raw_level, str(row.get("AI_LEVEL", "Media"))),
                "source": f"{path.name}: Relative AI exposure",
            }
    return result


def find_oesm_files(input_dir: Path, years: set[int] | None) -> list[tuple[int, Path]]:
    found = []
    for path in input_dir.rglob("*.xlsx"):
        year = detect_year(path)
        if year and (not years or year in years) and ("all_data" in path.name.lower() or "state_m" in path.name.lower()):
            found.append((year, path))
    return sorted(found)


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
            # OESM 2017 disponible es estatal. Se construye un total nacional
            # por ocupación; los salarios son promedios ponderados por TOT_EMP.
            national_from_states = True
        else:
            df = national
        if not national_from_states and "NAICS" in df.columns:
            naics = df["NAICS"].astype(str).str.replace(".0", "", regex=False).str.strip()
            df = df[naics == "000000"].copy()
    # Los XLSX nacionales incluyen filas de nivel major/minor/broad y detailed.
    # Solo se conservan ocupaciones detalladas para no sumar un total y sus
    # componentes al mismo tiempo.
    if "O_GROUP" in df.columns:
        detailed = df["O_GROUP"].astype(str).str.strip().str.lower().eq("detailed")
        if detailed.any():
            df = df[detailed].copy()
    df["OCC_CODE"] = df["OCC_CODE"].astype(str).str.strip()
    if year == 2017:
        allowed_codes = IT_SOC_CODES_2017
    elif year == 2018:
        allowed_codes = IT_SOC_CODES_2018
    elif year in {2019, 2020}:
        allowed_codes = IT_SOC_CODES_2019
    elif year in {2021, 2022, 2023, 2024, 2025}:
        allowed_codes = IT_SOC_CODES_2021
    else:
        allowed_codes = IT_SOC_CODES
    df = df[df["OCC_CODE"].isin(allowed_codes)].copy()
    if national_from_states:
        df["TOT_EMP_NUM"] = pd.to_numeric(df["TOT_EMP"].map(as_number), errors="coerce").fillna(0)
        group_cols = ["OCC_CODE", "OCC_TITLE", "O_GROUP"]
        rows = []
        for keys, part in df.groupby(group_cols, dropna=False):
            total_emp = part["TOT_EMP_NUM"].sum()
            out = dict(zip(group_cols, keys))
            out["TOT_EMP"] = total_emp
            for col in ["H_MEAN", "H_MEDIAN", "A_MEAN", "A_MEDIAN"]:
                values = pd.to_numeric(part[col].map(as_number), errors="coerce")
                weights = part["TOT_EMP_NUM"]
                out[col] = ((values * weights).sum() / weights[values.notna()].sum()) if weights[values.notna()].sum() else None
            rows.append(out)
        df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError(f"{path.name}: no quedaron ocupaciones IT después del filtrado nacional")
    df["ANIO"] = year
    return df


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
    cursor = conn.cursor()
    for statement in re.split(r";\s*(?:\r?\n|$)", sql):
        statement = statement.strip()
        # La conexión ya selecciona MYSQL_DATABASE. CREATE DATABASE y USE
        # requieren privilegios globales y no son necesarios para el ETL.
        if statement.upper().startswith("CREATE DATABASE") or statement.upper().startswith("USE "):
            continue
        if statement and not statement.startswith("--"):
            cursor.execute(statement)
    conn.commit()
    cursor.close()


def scalar(cursor, query, params):
    cursor.execute(query, params)
    row = cursor.fetchone()
    return row[0] if row else None


def reset_dw(conn):
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS=0")
    for table in ["fact_empleo_salarial", "dim_ocupacion", "dim_fuente", "dim_tiempo", "dim_geografia", "dim_clasificacion_ia"]:
        cur.execute(f"TRUNCATE TABLE {table}")
    cur.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.commit()
    cur.close()


def load_data(conn, frames: list[tuple[int, Path, pd.DataFrame]], ai_map: dict):
    cur = conn.cursor()
    geo_key = scalar(cur, "SELECT geografia_key FROM dim_geografia WHERE pais=%s AND estado=%s AND nivel_geografico=%s", ("Estados Unidos", "Nacional", "Nacional"))
    if not geo_key:
        cur.execute("INSERT INTO dim_geografia(pais,estado,nivel_geografico) VALUES (%s,%s,%s)", ("Estados Unidos", "Nacional", "Nacional"))
        geo_key = cur.lastrowid
    ia_keys = {}
    for level, (relation, description) in AI_LEVELS.items():
        cur.execute("INSERT INTO dim_clasificacion_ia(nivel_exposicion,relacion_ia,descripcion) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE clasificacion_ia_key=LAST_INSERT_ID(clasificacion_ia_key), relacion_ia=VALUES(relacion_ia), descripcion=VALUES(descripcion)", (level, relation, description))
        ia_keys[level] = cur.lastrowid
    for year, path, df in frames:
        cur.execute("INSERT INTO dim_tiempo(tiempo_key,anio,decada) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE decada=VALUES(decada)", (year, year, (year // 10) * 10))
        cur.execute("INSERT INTO dim_fuente(nombre_fuente,organismo,archivo,fecha_carga) VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE fuente_key=LAST_INSERT_ID(fuente_key), fecha_carga=VALUES(fecha_carga)", ("OESM", "BLS", path.name, datetime.now()))
        source_key = cur.lastrowid
        for _, row in df.iterrows():
            code = str(row["OCC_CODE"]).strip()
            title = str(row["OCC_TITLE"]).strip()
            group, heuristic_score = classify(title)
            override = ai_map.get(code, {})
            score = override.get("score")
            if score is None:
                score = heuristic_score
            level = override.get("level") or ("Alta" if score >= .70 else "Media" if score >= .40 else "Baja")
            level = level if level in ia_keys else "Media"
            cur.execute("INSERT INTO dim_ocupacion(codigo_ocupacion,nombre_ocupacion,grupo_ocupacional,clasificacion_ia_key,puntaje_exposicion_ia,fuente_clasificacion_ia) VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE ocupacion_key=LAST_INSERT_ID(ocupacion_key), nombre_ocupacion=VALUES(nombre_ocupacion), grupo_ocupacional=VALUES(grupo_ocupacional), clasificacion_ia_key=VALUES(clasificacion_ia_key), puntaje_exposicion_ia=VALUES(puntaje_exposicion_ia), fuente_clasificacion_ia=VALUES(fuente_clasificacion_ia)", (code, title, group, ia_keys[level], score, override.get("source", "reglas iniciales del ETL")))
            occupation_key = cur.lastrowid
            vals = [as_number(row.get(c)) for c in ("TOT_EMP", "H_MEAN", "H_MEDIAN", "A_MEAN", "A_MEDIAN")]
            cur.execute("INSERT INTO fact_empleo_salarial(tiempo_key,ocupacion_key,geografia_key,fuente_key,empleo_total,salario_hora_medio,salario_hora_mediano,salario_anual_medio,salario_anual_mediano) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE empleo_total=VALUES(empleo_total), salario_hora_medio=VALUES(salario_hora_medio), salario_hora_mediano=VALUES(salario_hora_mediano), salario_anual_medio=VALUES(salario_anual_medio), salario_anual_mediano=VALUES(salario_anual_mediano)", (year, occupation_key, geo_key, source_key, *vals))
    conn.commit()
    cur.close()


def parse_years(value: str | None) -> set[int] | None:
    if not value:
        return None
    if "-" in value:
        a, b = map(int, value.split("-", 1))
        return set(range(a, b + 1))
    return {int(x) for x in value.split(",")}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--years", help="Ejemplo: 2017-2025 o 2020,2021")
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument("--full-refresh", action="store_true", help="Vacía dimensiones y hechos antes de recargar")
    args = parser.parse_args()
    conn = connect()
    if args.init_db:
        init_db(conn)
        print("Esquema creado correctamente.")
    if args.full_refresh:
        reset_dw(conn)
        print("Modelo dimensional reiniciado.")
    files = find_oesm_files(args.input_dir, parse_years(args.years))
    if not files:
        if args.init_db:
            conn.close()
            return
        raise FileNotFoundError(f"No se encontraron XLSX OESM en {args.input_dir}")
    ai_path = args.input_dir / "ai-exposure-categories.xlsx"
    if not ai_path.exists():
        ai_path = args.input_dir / "data" / "input" / "ai-exposure-categories.xlsx"
    if not ai_path.exists():
        ai_path = args.input_dir / "data" / "input" / "ia_exposure.csv"
    ai_map = read_ai_file(ai_path) if ai_path.exists() else {}
    total_rows = 0
    for year, path in files:
        frame = read_oesm(path, year)
        load_data(conn, [(year, path, frame)], ai_map)
        total_rows += len(frame)
        print(f"Cargado {year}: {len(frame)} registros.", flush=True)
    conn.close()
    print(f"Carga finalizada: {len(files)} archivos, {total_rows} registros filtrados.")


if __name__ == "__main__":
    main()
