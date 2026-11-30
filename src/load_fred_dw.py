"""Carga el snapshot normalizado de FRED MCP en el esquema dimensional MySQL."""
from __future__ import annotations

import argparse
import calendar
import json
import os
from datetime import date, datetime
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]


def connect():
    load_dotenv(ROOT / ".env")
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", "tabi_etl"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "tp_final_tabi"),
    )


def time_key(iso_date: str) -> tuple[int, date]:
    parsed = date.fromisoformat(iso_date[:10])
    return int(parsed.strftime("%Y%m%d")), parsed


def load(path: Path) -> int:
    payload = json.loads(path.read_text(encoding="utf-8"))
    conn = connect()
    cur = conn.cursor()
    count = 0
    for series in payload.get("series", []):
        series_id = series["series_id"]
        title = series.get("title") or series_id
        cur.execute(
            """INSERT INTO dim_fuente
               (sistema_fuente,nombre_fuente,tipo_fuente,identificador_serie,url_referencia,fecha_carga)
               VALUES (%s,%s,'MCP_FRED',%s,%s,%s)
               ON DUPLICATE KEY UPDATE fuente_key=LAST_INSERT_ID(fuente_key),
               nombre_fuente=VALUES(nombre_fuente), fecha_carga=VALUES(fecha_carga)""",
            ("FRED MCP", title, series_id, "https://mcp.stlouisfed.org", datetime.now()),
        )
        source_key = cur.lastrowid
        for observation in series.get("observations", []):
            key, parsed = time_key(observation["date"])
            quarter = (parsed.month - 1) // 3 + 1
            cur.execute(
                """INSERT INTO dim_tiempo
                   (tiempo_key,fecha,anio,trimestre,mes,nombre_mes,semana_anio,es_fin_de_mes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE tiempo_key=VALUES(tiempo_key)""",
                (key, parsed, parsed.year, quarter, parsed.month,
                 parsed.strftime("%B"), int(parsed.strftime("%W")),
                 parsed.day == calendar.monthrange(parsed.year, parsed.month)[1]),
            )
            # FRED es una serie de contexto; sector/geografía quedan NULL hasta
            # que el catálogo del proyecto asigne una serie a esas dimensiones.
            cur.execute(
                """INSERT INTO fact_indicador_fred
                   (tiempo_key,sector_key,geografia_key,fuente_key,nombre_indicador,
                    tipo_indicador,valor,unidad,frecuencia,periodo_ajuste)
                   VALUES (%s,NULL,NULL,%s,%s,%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE valor=VALUES(valor), unidad=VALUES(unidad),
                   frecuencia=VALUES(frecuencia), periodo_ajuste=VALUES(periodo_ajuste)""",
                (key, source_key, title, infer_type(title), observation["value"],
                 series.get("units"), series.get("frequency"), series.get("seasonal_adjustment")),
            )
            count += 1
    conn.commit()
    cur.close()
    conn.close()
    return count


def infer_type(title: str) -> str:
    lower = title.lower()
    if any(word in lower for word in ("wage", "salary", "earnings", "salario")):
        return "SALARIO"
    if any(word in lower for word in ("job openings", "vacanc", "vacante")):
        return "VACANTES"
    if any(word in lower for word in ("employment", "employed", "empleo")):
        return "EMPLEO"
    if any(word in lower for word in ("unemployment", "desempleo")):
        return "DESEMPLEO"
    return "OTRO"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    print(f"Cargadas {load(args.snapshot)} observaciones FRED MCP.")
