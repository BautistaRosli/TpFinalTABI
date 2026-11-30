"""Carga un snapshot normalizado obtenido con el MCP de FRED.

El MCP requiere autenticación en un cliente compatible. Este módulo no inventa
un acceso REST ni una API key: recibe el JSON exportado por la herramienta MCP,
lo valida y lo deja listo para el ETL dimensional.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path


REQUIRED = {"series_id", "observations"}


def load_snapshot(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    series = payload.get("series", payload if isinstance(payload, list) else [])
    if not isinstance(series, list):
        raise ValueError("El snapshot debe contener una lista en 'series'.")
    normalized: list[dict] = []
    for item in series:
        missing = REQUIRED - set(item)
        if missing:
            raise ValueError(f"Serie inválida: faltan {sorted(missing)}")
        observations = []
        for row in item["observations"]:
            date = row.get("date") or row.get("period")
            value = row.get("value")
            if not date or value in (None, ".", ""):
                continue
            observations.append({"date": str(date)[:10], "value": float(value)})
        normalized.append({
            "series_id": str(item["series_id"]),
            "title": item.get("title", item["series_id"]),
            "units": item.get("units"),
            "frequency": item.get("frequency"),
            "seasonal_adjustment": item.get("seasonal_adjustment"),
            "observations": observations,
        })
    return normalized


def write_normalized(input_path: Path, output_path: Path) -> int:
    series = load_snapshot(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps({
        "source": "FRED MCP",
        "retrieved_at": datetime.now().isoformat(timespec="seconds"),
        "series": series,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return sum(len(s["observations"]) for s in series)


def main() -> None:
    parser = argparse.ArgumentParser(description="Normaliza salida JSON del MCP de FRED")
    parser.add_argument("input", type=Path, help="JSON exportado por el MCP")
    parser.add_argument("output", type=Path, help="JSON normalizado para el ETL")
    args = parser.parse_args()
    rows = write_normalized(args.input, args.output)
    print(f"Normalizadas {rows} observaciones de FRED MCP.")


if __name__ == "__main__":
    main()
