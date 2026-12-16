"""Valida y ejecuta el subconjunto DuckDB permitido para Text-to-SQL."""
from contextlib import closing
import json
from pathlib import Path
import resource
import subprocess
import sys

import duckdb
import sqlglot
from sqlglot import exp

from src.sql_reference import DATABASE

SCHEMA = {
    "accidentes": ("fecha_accidente hora cod_distrito distrito estado_meteorológico "
                   "velocidad_viento direccion_viento temperatura humedad_relativa "
                   "presion_barometrica radiacion_solar precipitacion").split(),
    "panel_distrito_hora": ("cod_distrito fecha_hora distrito hora_del_dia dia_semana mes anio "
                          "num_accidentes label velocidad_viento direccion_viento temperatura "
                          "humedad_relativa presion_barometrica radiacion_solar precipitacion").split(),
    "estaciones": [
        "código", "código_corto", "estacion", "direccion", "longitud_etrs89", "latitud_etrs89",
        "altitud", "vv (81)", "dv (82)", "t (83)", "hr (86)", "pb (87)", "rs (88)", "p (89)",
        "cod_via", "via_clase", "via_par", "via_nombre", "num_via", "coordenada_x_etrs89",
        "coordenada_y_etrs89", "longitud", "latitud",
    ],
}
MAX_ROWS = 100
MAX_SQL = 4000
SELECT_ARGS = {"expressions", "from_", "where", "group", "having", "order", "limit"}
NODES = {
    exp.Select, exp.From, exp.Table, exp.TableAlias, exp.Identifier, exp.Alias, exp.Column,
    exp.Literal, exp.Null, exp.Boolean, exp.Star, exp.Where, exp.Having, exp.Group,
    exp.Order, exp.Ordered, exp.Limit, exp.Paren, exp.Cast, exp.DataType,
    exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE,
    exp.Is, exp.Between, exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Neg,
    exp.Count, exp.CountIf, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Case, exp.If,
    exp.Year, exp.Hour, exp.Extract, exp.Var, exp.Trim, exp.Nullif, exp.Coalesce, exp.Filter,
}
TYPES = {exp.DataType.Type[name] for name in ("DATE", "INT", "BIGINT", "DOUBLE", "FLOAT", "TEXT")}


class ErrorEsquemaSQL(ValueError):
    """Referencia de columna inválida en una operación permitida."""


# ==============================================================================
# PASO 1: Validar estructura y origen
# QUÉ: Aceptar un SELECT plano contra una tabla documentada.
# POR QUÉ: Las preguntas soportadas se resuelven sin uniones ni ámbitos anidados.
# ==============================================================================
def validar_origen(tree):
    if any(value and key not in SELECT_ARGS for key, value in tree.args.items()):
        raise ValueError("Solo se admite un SELECT sin CTE, uniones ni modificadores especiales.")
    source = tree.args.get("from_")
    table = source.this if source else None
    if type(table) is not exp.Table or type(table.this) is not exp.Identifier:
        raise ValueError("FROM debe referenciar una tabla municipal.")
    if table.catalog or table.db or table.name.lower() not in SCHEMA:
        raise ValueError("Tabla fuera del esquema autorizado.")
    alias = table.args.get("alias")
    if alias and alias.columns:
        raise ValueError("No se admite renombrar las columnas de la tabla.")
    return table


# ==============================================================================
# PASO 2: Validar expresiones y referencias
# QUÉ: Restringir cada nodo a operaciones escalares y agregados conocidos.
# POR QUÉ: Una expresión anidada puede acceder a recursos aunque el SELECT sea válido.
# ==============================================================================
def validar_nodos(tree, table):
    aliases = {node.alias.lower() for node in tree.expressions if type(node) is exp.Alias}
    columns = SCHEMA[table.name.lower()]
    missing = []
    for position, node in enumerate(tree.walk(), 1):
        if position > 200:
            raise ValueError("El árbol SQL supera el tamaño admitido.")
        if type(node) not in NODES:
            raise ValueError(f"Operación SQL no admitida: {type(node).__name__}.")
        if type(node) is exp.Column:
            valid_alias = node.find_ancestor(exp.Group, exp.Order, exp.Having) and node.name.lower() in aliases
            if node.db or node.catalog or (node.table and node.table.lower() != table.alias_or_name.lower()):
                raise ValueError("Calificador de columna fuera del origen autorizado.")
            if node.name.lower() not in columns and (node.table or not valid_alias):
                missing.append(node.name[:80])
        if type(node) is exp.Star and (type(node.parent) is not exp.Count or any(node.args.values())):
            raise ValueError("El comodín solo se admite dentro de COUNT(*).")
        if type(node) is exp.DataType and (node.this not in TYPES or node.expressions):
            raise ValueError("Tipo de conversión no admitido.")
        if type(node) is exp.Var and (type(node.parent) is not exp.Extract or node.name.upper() not in {"YEAR", "HOUR"}):
            raise ValueError("Unidad SQL no admitida.")
    return missing


def validar_sql(text):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_SQL:
        raise ValueError("SQL vacío o demasiado largo.")
    try:
        queries = sqlglot.parse(text, read="duckdb")
    except (sqlglot.errors.SqlglotError, RecursionError) as exc:
        raise ValueError("SQL inválido para DuckDB.") from exc
    if len(queries) != 1 or type(queries[0]) is not exp.Select:
        raise ValueError("Se requiere una sola sentencia SELECT.")
    tree = queries[0]
    table = validar_origen(tree)
    missing = validar_nodos(tree, table)
    if not tree.expressions or any(p.find(exp.Column, exp.Star) is None for p in tree.expressions):
        raise ValueError("Las columnas de salida deben depender de la tabla consultada.")
    limit = tree.args.get("limit")
    if limit:
        value = limit.expression
        if type(value) is not exp.Literal or not value.is_int or not 1 <= int(value.this) <= MAX_ROWS:
            raise ValueError(f"LIMIT debe estar entre 1 y {MAX_ROWS}.")
    else:
        tree.limit(MAX_ROWS, copy=False)
    # Las prohibiciones estructurales tienen prioridad sobre un error corregible.
    if missing:
        raise ErrorEsquemaSQL(f"Columnas no autorizadas en {table.name}: {', '.join(dict.fromkeys(missing))}.")
    try:
        return tree.sql(dialect="duckdb", comments=False)
    except (sqlglot.errors.SqlglotError, RecursionError) as exc:
        raise ValueError("No se pudo generar SQL seguro a partir del árbol validado.") from exc


# ==============================================================================
# PASO 3: Consultar con recursos y acceso externo restringidos
# QUÉ: Abrir DuckDB en modo lectura con un hilo, memoria acotada y sin volcado.
# POR QUÉ: El límite de filas controla la salida y el proceso acota el trabajo.
# ==============================================================================
def conectar():
    try:
        db = duckdb.connect(str(DATABASE), read_only=True, config={
            "enable_external_access": "false", "autoload_known_extensions": "false",
            "autoinstall_known_extensions": "false", "threads": "1",
            "memory_limit": "128MB", "max_temp_directory_size": "0B",
        })
    except duckdb.Error as exc:
        raise ValueError(f"No se pudo abrir DuckDB en modo lectura: {exc}") from exc
    try:
        db.execute("SET TimeZone='Europe/Madrid'")
    except duckdb.Error as exc:
        db.close()
        raise ValueError(f"No se pudo configurar la zona horaria de DuckDB: {exc}") from exc
    return db


def obtener(db, sql):
    cursor = db.execute(sql)
    return {
        "columnas": [col[0] for col in cursor.description],
        "tipos": [str(col[1]) for col in cursor.description],
        "filas": cursor.fetchall(),
    }


def ejecutar_aislado(sql):
    try:
        process = subprocess.run(
            [sys.executable, "-m", "src.sql_safety"], input=sql, text=True,
            capture_output=True, timeout=8, cwd=Path(__file__).resolve().parents[1],
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("DuckDB superó el límite de 8 segundos.") from exc
    if process.returncode:
        raise ValueError(f"El proceso DuckDB terminó con código {process.returncode}.")
    result = json.loads(process.stdout)
    if "error" in result:
        exception = ErrorEsquemaSQL if result.get("error_esquema") else ValueError
        raise exception(result["error"])
    return result


def ejecutar_proceso():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    # El asignador nativo reserva direcciones virtuales al cerrar la conexión.
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    try:
        sql = validar_sql(sys.stdin.read(MAX_SQL + 1))
        with closing(conectar()) as db:
            result = obtener(db, sql)
    except (ErrorEsquemaSQL, duckdb.BinderException) as exc:
        result = {"error": str(exc)[:500], "error_esquema": True}
    except (ValueError, duckdb.Error) as exc:
        result = {"error": str(exc)[:500]}
    print(json.dumps(result, default=str, ensure_ascii=False))


if __name__ == "__main__":
    ejecutar_proceso()
