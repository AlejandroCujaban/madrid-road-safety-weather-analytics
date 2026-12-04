"""Paso 05: streaming simulado mediante reproducción de datos históricos de 2026."""
import argparse
from datetime import date, datetime, time, timedelta
import fcntl
import hashlib
import json
import math
import signal
from threading import Event
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

from baseline_metrics import evaluate
from baseline_report import metric_definitions
from script_modules import load_script

panel_builder = load_script("02.1-build_district_hour_panel")
ZONE = panel_builder.ZONE
PANEL = panel_builder.OUTPUT
from replay_stream import ARTIFACT, publish, save_json, save_csv, start_queries
import replay_stream
from replay_poisson import HISTORY_DAYS, calendar_messages, prepare_history
baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
from project_paths import STREAMING as PROCESSED
ROOT = baseline.ROOT
MODEL_NAME = "GBT-A"


# ==============================================================================
# PASO 0: Elegir el artefacto sin mezclar checkpoints de modelos distintos
# QUÉ: Usar Poisson A por defecto en CLI y conservar GBT con --modelo gbt.
# POR QUÉ: Poisson necesita historial anterior; los resultados GBT siguen siendo reproducibles.
# ==============================================================================
def configure_model(name):
    global ARTIFACT, MODEL_NAME
    MODEL_NAME = "GLM_CONTEO_A" if name == "poisson" else "GBT-A"
    ARTIFACT = replay_stream.POISSON_ARTIFACT if name == "poisson" else replay_stream.GBT_ARTIFACT
    replay_stream.ARTIFACT = ARTIFACT
    replay_stream.MODEL_NAME = MODEL_NAME


def model_directory():
    return ARTIFACT / ("modelo" if MODEL_NAME == "GLM_CONTEO_A" else "GBT_A")


# ==============================================================================
# PASO 1: Preparar solo las horas físicas del día y los distritos del catálogo
# QUÉ: Recorrer instantes absolutos entre dos medianoches locales consecutivas.
# POR QUÉ: Europe/Madrid tiene un día de 23 horas en marzo de 2026.
# ==============================================================================
def day_hours(day):
    if not date(2026, 1, 1) <= day < date(2026, 9, 1):
        raise ValueError("Selecciona una fecha entre enero y agosto de 2026.")
    start = datetime.combine(day, time.min, ZONE)
    end = datetime.combine(day + timedelta(days=1), time.min, ZONE)
    return list(range(int(start.timestamp()), int(end.timestamp()), 3600))


def catalog():
    config = json.loads((ROOT / "config/districts.json").read_text())
    districts = sorted(map(int, config["distritos"]))
    if len(districts) != 21:
        raise ValueError("Se esperaban 21 distritos.")
    return districts


# ==============================================================================
# PASO 2: Consultar solo la franja autorizada y publicar mensajes inmutables
# QUÉ: Un grupo por distrito positivo más un marcador de cierre por distrito.
# POR QUÉ: El panel aporta el recuento reconciliado, sin inventar minutos de accidente.
# ==============================================================================
def reveal(panel, hour, districts):
    hourly = panel.filter(F.col("fecha_hora") == F.timestamp_seconds(F.lit(hour)))
    rows = hourly.select("cod_distrito", "num_accidentes").orderBy("cod_distrito").collect()
    if [r.cod_distrito for r in rows] != districts:
        raise ValueError("El panel de la hora no cubre el catálogo.")
    events = []
    for row in rows:
        event = {"hora": hour, "cod_distrito": row.cod_distrito, "llegada": hour + 3600}
        if row.num_accidentes is None or row.num_accidentes < 0:
            raise ValueError("Recuento batch inválido.")
        if row.num_accidentes:
            events.append({**event, "tipo": "accidentes", "cantidad": row.num_accidentes})
        events.append({**event, "tipo": "cierre", "cantidad": 0})
    return events


def deliver(root, source, hour, events, query):
    publish(root / source / f"{hour}.json", "".join(json.dumps(row) + "\n" for row in events))
    save_csv(root / 'csv' / source / f'{hour}.csv', events)
    query.processAllAvailable()


# ==============================================================================
# PASO 3: Exponer el avance comprometido en las salidas por hora
# QUÉ: Resumir ventanas abiertas y cerradas y el último lote de cada consulta.
# POR QUÉ: Una hora todavía abierta tiene predicción pero carece de etiqueta.
# ==============================================================================
def status(root, state):
    predictions = sorted((root / "predicciones").glob("*.json"))
    closed = sorted((root / "cerradas").glob("*.json"))
    rows = [r for path in closed for r in json.loads(path.read_text())]
    issued = json.loads(predictions[-1].read_text()) if predictions else []
    instant = max([r["emision"] for r in issued] + [r["revelacion"] for r in rows], default=None)
    groups = sum(r["eventos_accidentes"] for r in rows)
    result = {"demostracion": __doc__, "estado": state, "horas_cerradas": len(closed),
              "modelo": issued[0]["modelo"] if issued else MODEL_NAME,
              "ventanas_distrito_cerradas": len(rows), "horas_emitidas": len(predictions),
              "hora_simulada": datetime.fromtimestamp(instant, ZONE).isoformat() if instant else None,
              "ultimo_lote_calendario": issued[0]["lote_predicciones"] if issued else None,
              "ultimo_lote_accidentes": rows[-1]["lote_cerradas"] if rows else None,
              "accidentes": sum(r["num_accidentes"] for r in rows), "eventos_agrupados": groups,
              "eventos_procesados": len(issued) * len(predictions) + groups + len(rows)}
    save_json(root / "estado.json", result, replace=True)
    return result


# ==============================================================================
# PASO 4: Ejecutar las barreras de emisión y observación con las consultas activas
# QUÉ: Publicar una fase, esperar el commit del micro-lote y pasar a la siguiente.
# POR QUÉ: Ni las entradas visibles ni las salidas revelan resultados antes de emitir.
# ==============================================================================
def replay(spark, root, hours, districts, stop_after):
    stop = Event()
    previous_int = signal.signal(signal.SIGINT, lambda *_: stop.set())
    previous_term = signal.signal(signal.SIGTERM, lambda *_: stop.set())
    queries = []
    try:
        if MODEL_NAME == "GLM_CONTEO_A":
            prepare_history(spark, root, PANEL, hours[0], districts)
        panel = spark.read.parquet(str(PANEL)).filter(F.col("anio") == 2026)
        queries = start_queries(spark, root, districts, hours[0])
        for query in queries:
            query.processAllAvailable()
        status(root, "en curso")
        for index, hour in enumerate(hours[:stop_after], 1):
            if stop.is_set():
                break
            if (root / "cerradas" / f"{hour}.json").exists():
                continue
            if not process_hour(root, hour, districts, queries, panel, stop):
                break
            progress = status(root, "en curso")
            print(f"{progress['hora_simulada']} · {index} horas cerradas · "
                  f"{progress['accidentes']} accidentes observados acumulados", flush=True)
    finally:
        for query in queries:
            query.stop()
        signal.signal(signal.SIGINT, previous_int)
        signal.signal(signal.SIGTERM, previous_term)
        completed = len(list((root / "cerradas").glob("*.json"))) == len(hours)
        status(root, "completa" if completed else "detenida")


# ==============================================================================
# PASO 4.1: Emitir la predicción y revelar después el resultado de una hora
# QUÉ: Esperar la salida de cada consulta antes de publicar la siguiente fuente.
# POR QUÉ: La etiqueta real no debe estar disponible al emitir la predicción.
# ==============================================================================
def process_hour(root, hour, districts, queries, panel, stop):
    calendar = [{"hora": hour, "cod_distrito": d} for d in districts]
    if MODEL_NAME == "GLM_CONTEO_A":
        calendar = calendar_messages(root, hour, districts)
    deliver(root, "calendario", hour, calendar, queries[0])
    if not (root / "predicciones" / f"{hour}.json").is_file():
        raise ValueError("Falta la emisión de esta hora.")
    status(root, "en curso")
    if stop.is_set():
        return False
    deliver(root, "accidentes", hour, reveal(panel, hour, districts), queries[1])
    if not (root / "cerradas" / f"{hour}.json").is_file():
        raise ValueError("Falta el cierre de esta hora.")
    return True


# ==============================================================================
# PASO 5: Releer una jornada cerrada y conciliar claves, tiempos y acumulados
# QUÉ: Comparar por clave contra el panel y recalcular las sumas desde cero.
# POR QUÉ: La coincidencia del total diario por sí sola podría ocultar desplazamientos.
# ==============================================================================
def reconcile(spark, root, hours, districts):
    panel = spark.read.parquet(str(PANEL)).where(F.col("anio") == 2026)
    batch = panel.select(F.unix_seconds("fecha_hora").alias("hora"), "cod_distrito", "num_accidentes", "label")
    truth = batch.where(F.col("hora").between(hours[0], hours[-1])).collect()
    expected = {(r.hora, r.cod_distrito): (r.num_accidentes, r.label) for r in truth}
    if len(expected) != len(truth) or len(truth) != len(hours) * len(districts):
        raise ValueError("Claves batch incompatibles.")
    filenames = {f"{h}.json" for h in hours}
    for folder in ("predicciones", "cerradas"):
        if {p.name for p in (root / folder).glob("*.json")} != filenames:
            raise ValueError("Faltan o sobran horas publicadas en " + folder)
    threshold = json.loads((ARTIFACT / "metricas.json").read_text())["umbral"]
    totals = dict.fromkeys(districts, 0)
    all_rows = []
    for hour in hours:
        pred = json.loads((root / "predicciones" / f"{hour}.json").read_text())
        rows = json.loads((root / "cerradas" / f"{hour}.json").read_text())
        if [r["cod_distrito"] for r in rows] != districts or len(pred) != len(rows):
            raise ValueError("Cardinalidad de salida incorrecta.")
        for row, issued in zip(rows, pred):
            reconcile_row(row, issued, expected, totals, threshold, hour)
        all_rows.extend(rows)
    return all_rows


# ==============================================================================
# PASO 5.1: Comprobar la predicción publicada y la procedencia de su historial
# QUÉ: Validar etiqueta, acumulado y, en Poisson, conversión y corte temporal.
# POR QUÉ: Conciliar recuentos no basta para detectar una emisión con datos futuros.
# ==============================================================================
def reconcile_row(row, issued, expected, totals, threshold, hour):
    district = row["cod_distrito"]
    count, label = expected[hour, district]
    totals[district] += count
    if (row["hora"] != hour or any(row[k] != v for k, v in issued.items())
            or not 0 <= row["probabilidad"] <= 1 or row["modelo"] != MODEL_NAME
            or row["prediccion"] != int(row["probabilidad"] > threshold)
            or row["acierto"] != int(row["prediccion"] == label)
            or (row["num_accidentes"], row["observado"], row["acumulado"]) != (count, label, totals[district])
            or not row["emision"] == hour < row["revelacion"] == hour + 3600):
        raise ValueError(f"Diferencia de conciliación: {hour}, distrito {district}")
    if MODEL_NAME == "GLM_CONTEO_A":
        rate = row["recuento_esperado"]
        if (rate < 0 or row["historial_hasta"] != hour - 3600
                or not math.isclose(row["probabilidad"], 1 - math.exp(-rate), abs_tol=1e-12)):
            raise ValueError("La conversión Poisson o el corte histórico no coinciden.")


# ==============================================================================
# PASO 6: Evaluar solo tras el cierre de todas las ventanas de la fecha elegida
# QUÉ: Reutilizar las métricas batch con etiquetas reveladas y umbral fijo.
# POR QUÉ: Un solo día muestra el recorrido y delimita el alcance de la evaluación.
# ==============================================================================
def validate(spark, root, hours, districts):
    rows = reconcile(spark, root, hours, districts)
    scores = [(r["observado"], r["probabilidad"], r["prediccion"]) for r in rows]
    frame = spark.createDataFrame(scores, "label int, probabilidad_flujo double, prediccion_flujo int")
    result = evaluate(frame, "flujo")
    if not any(r["observado"] for r in rows):
        result["pr_auc"] = None
    result.update(modelo=MODEL_NAME, umbral=json.loads((ARTIFACT / "metricas.json").read_text())["umbral"],
                  franjas=len(rows), accidentes=sum(r["num_accidentes"] for r in rows),
                  fecha=datetime.fromtimestamp(hours[0], ZONE).date().isoformat(),
                  franjas_cero=sum(r["observado"] == 0 for r in rows), diferencias_batch=0)
    definitions = metric_definitions()
    result["explicaciones"] = {key: definitions[key] for key in result if key in definitions}
    result["horas_evaluadas"] = len(hours)
    result["alcance"] = "Evaluación del tramo histórico reproducido, no del conjunto completo de 2026. No se entrena ni se ajusta el umbral."
    result["lectura"] = (f"De cada 100 alertas, {100*result['precision']:.2f} aciertan; "
                         f"de cada 100 franjas con accidentes, detecta {100*result['recall']:.2f}.")
    save_json(root / "evaluacion.json", result, replace=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))


# ==============================================================================
# PASO 7: Comprobar panel y modelo antes de crear una ejecución
# QUÉ: Exigir el panel y GBT_A del paso 03.4 con sus metadatos temporales.
# POR QUÉ: Un requisito ausente no debe dejar una carpeta de streaming vacía.
# ==============================================================================
def check_inputs():
    step = "03.6 --solo-poisson" if MODEL_NAME == "GLM_CONTEO_A" else "03.4"
    for path in (PANEL, model_directory() / "metadata", ARTIFACT / "metricas.json"):
        if not path.exists():
            raise ValueError(f"Falta {path}. Ejecuta los pasos 02 y {step} antes del streaming.")
    metrics = json.loads((ARTIFACT / "metricas.json").read_text(encoding="utf-8"))
    if MODEL_NAME == "GLM_CONTEO_A":
        check_poisson_metadata(metrics)
        print(f"Panel: {PANEL}\nModelo: {model_directory()}\nUmbral fijo: {metrics['umbral']:.6f}")
        return
    if (metrics.get("modelo") != "GBT_A" or metrics.get("con_meteorologia") is not False
            or metrics.get("anios_entrenamiento") != list(range(2019, 2025))
            or metrics.get("validacion") != 2025 or not 0 < metrics.get("umbral", 0) < 1):
        raise ValueError("Se requiere GBT_A sin meteorología, ajustado con 2019–2024 y validado en 2025.")
    print(f"Panel: {PANEL}\nModelo: {model_directory()}\nUmbral fijo: {metrics['umbral']:.6f}")


# ==============================================================================
# PASO 7.1: Rechazar otro nivel, clima contemporáneo o un modelo no seleccionado
# QUÉ: Exigir el GLM horario de todos los distritos sin meteorología.
# POR QUÉ: No se puede aplicar el ganador retrospectivo B como predicción anticipada.
# ==============================================================================
def check_poisson_metadata(metrics):
    from count_experiments import feature_spec
    if (metrics.get("nivel") != "horario" or metrics.get("distrito") != "todos"
            or metrics.get("meteorologia") != "sin meteorología"
            or metrics.get("mejor_por_validacion") != "GLM Poisson"
            or metrics.get("anios_entrenamiento") != list(range(2019, 2025))
            or metrics.get("validacion") != 2025 or not 0 < metrics.get("umbral", 0) < 1
            or metrics.get("variables") != feature_spec("horario", None, None)):
        raise ValueError("Se requiere el Poisson A horario seleccionado en 2025, sin meteorología.")


# ==============================================================================
# PASO 8: Fijar la identidad del modelo utilizado por los checkpoints
# QUÉ: Calcular una huella de los archivos guardados y sus métricas.
# POR QUÉ: Reanudar con otro modelo mezclaría predicciones de ejecuciones distintas.
# ==============================================================================
def model_fingerprint():
    digest = hashlib.sha256()
    paths = [ARTIFACT / "metricas.json", *sorted(model_directory().rglob("*"))]
    for path in paths:
        if path.is_file():
            digest.update(str(path.relative_to(ARTIFACT)).encode("utf-8"))
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
    return digest.hexdigest()


# ==============================================================================
# PASO 9: Leer acción, fecha y destino desde la terminal
# QUÉ: Separar comprobación, estado, inicio, reanudación y validación.
# POR QUÉ: Consultar el estado o los requisitos no necesita iniciar Spark.
# ==============================================================================
def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accion", choices=["comprobar", "estado", "nueva", "reanudar", "validar"])
    parser.add_argument("fecha", type=date.fromisoformat)
    parser.add_argument("--salida", type=Path)
    parser.add_argument("--modelo", choices=["poisson", "gbt"], default="poisson")
    parser.add_argument("--hasta-hora", type=int, help="Parar tras N horas físicas cerradas del día")
    args = parser.parse_args()
    hours, districts = day_hours(args.fecha), catalog()
    folder = "05-streaming-poisson" if args.modelo == "poisson" else "05-streaming"
    root = (args.salida or PROCESSED / folder / str(args.fecha)).resolve()
    if args.hasta_hora is not None and not 1 <= args.hasta_hora <= len(hours):
        parser.error("El límite de horas queda fuera del día.")
    return parser, args, root, hours, districts


# ==============================================================================
# PASO 10: Preparar la ejecución y rechazar cambios de modelo o fecha
# QUÉ: Crear una carpeta nueva o contrastar su manifiesto antes de reanudar.
# POR QUÉ: Los checkpoints y las salidas pertenecen a una fecha y un modelo fijos.
# ==============================================================================
def prepare_execution(root, day, action):
    manifest = {"fecha": str(day), "modelo": MODEL_NAME,
                "version": 3 if MODEL_NAME == "GLM_CONTEO_A" else 2,
                "modelo_sha256": model_fingerprint(), "panel": str(PANEL.resolve())}
    if MODEL_NAME == "GLM_CONTEO_A":
        manifest["historial_dias"] = HISTORY_DAYS
    if action == "nueva":
        root.mkdir(parents=True, exist_ok=False)
        save_json(root / "ejecucion.json", manifest)
    if json.loads((root / "ejecucion.json").read_text()) != manifest:
        raise ValueError("La fecha, el panel, el modelo o la versión difieren de la ejecución guardada. Usa otra --salida para iniciar una nueva.")


# ==============================================================================
# PASO 11: Ejecutar Spark con un único escritor local
# QUÉ: Bloquear la salida y abrir las consultas o validar sus resultados.
# POR QUÉ: Dos procesos no deben escribir en los mismos checkpoints a la vez.
# ==============================================================================
def execute(args, root, hours, districts):
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("calendario", "accidentes"):
            (root / name).mkdir(exist_ok=True)
        spark = (SparkSession.builder.master("local[2]").appName("ReproduccionDistritoHora")
                 .config("spark.sql.session.timeZone", ZONE.key)
                 .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        spark.sparkContext.setLogLevel("ERROR")
        try:
            if args.accion == "validar":
                validate(spark, root, hours, districts)
            else:
                replay(spark, root, hours, districts, args.hasta_hora)
        finally:
            spark.stop()


# ==============================================================================
# PASO 12: Coordinar las acciones desde la raíz del proyecto
# QUÉ: Mostrar el estado sin Spark o verificar requisitos antes de procesar.
# POR QUÉ: Los errores de preparación deben ser claros y anteriores a las consultas.
# ==============================================================================
def main():
    parser, args, root, hours, districts = parse_args()
    try:
        configure_model(args.modelo)
        if args.accion == "estado":
            print((root / "estado.json").read_text(encoding="utf-8"))
            return
        check_inputs()
        if args.accion == "comprobar":
            print(f"Entradas disponibles. Fecha: {args.fecha}; horas físicas: {len(hours)}; distritos: {len(districts)}.")
            return
        prepare_execution(root, args.fecha, args.accion)
        execute(args, root, hours, districts)
    except (ValueError, FileNotFoundError, FileExistsError, BlockingIOError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
