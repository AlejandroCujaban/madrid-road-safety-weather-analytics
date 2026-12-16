"""Recupera documentación municipal y evalúa los ejemplos SQL."""
import argparse
import hashlib
import json
import re

from src.build_rag_index import (
    DIMENSION, MODEL, OUTPUT, REVISION, SQL_IDS, cabe, cargar_modelo, codificar, leer_fuentes,
)

OUTSIDE = (
    "¿Qué barrio tuvo más accidentes?",
    "¿Cuántas multas de tráfico se pusieron en 2025?",
    "¿Cuántos accidentes hubo en cada calle?",
)


# ==============================================================================
# PASO 1: Cargar el índice local
# QUÉ: Verificar que la documentación, el índice y sus metadatos coinciden.
# POR QUÉ: El identificador devuelto por FAISS es una posición en los metadatos.
# ==============================================================================
def cargar_indice():
    import faiss
    import numpy as np

    try:
        metadata = json.loads((OUTPUT / "metadata.json").read_text(encoding="utf-8"))
        payload = (OUTPUT / "index.faiss").read_bytes()
    except FileNotFoundError as exc:
        raise ValueError("Construye primero el índice con src/build_rag_index.py.") from exc
    _, fingerprint = leer_fuentes()
    if metadata["fuentes_sha256"] != fingerprint:
        raise ValueError("La documentación cambió. Reconstruye el índice local.")
    if metadata["indice_sha256"] != hashlib.sha256(payload).hexdigest():
        raise ValueError("El índice y los metadatos no coinciden. Reconstruye el índice.")
    index = faiss.deserialize_index(np.frombuffer(payload, dtype=np.uint8))
    if (metadata["modelo"] != MODEL or metadata["revision"] != REVISION
            or metadata["dimension"] != DIMENSION
            or not isinstance(index, faiss.IndexFlatIP) or index.d != DIMENSION
            or index.ntotal != metadata["cantidad"]
            or index.ntotal != len(metadata["fragmentos"])):
        raise ValueError("El índice es incompatible con los metadatos.")
    return index, metadata["fragmentos"]


# ==============================================================================
# PASO 2: Buscar y devolver los fragmentos con su texto
# QUÉ: Codificar preguntas y recuperar coincidencias por producto escalar.
# POR QUÉ: El consumidor necesita tanto la puntuación como la evidencia textual.
# ==============================================================================
def buscar_varias(preguntas, model, index, fragmentos, k=5):
    textos = ["query: " + pregunta.strip() for pregunta in preguntas]
    if any(not pregunta.strip() for pregunta in preguntas):
        raise ValueError("Escribe una pregunta con texto.")
    if any(not cabe(model, texto) for texto in textos):
        raise ValueError(f"Una pregunta supera el límite de {model.max_seq_length} tokens.")
    scores, positions = index.search(codificar(model, textos), min(k, index.ntotal))
    return [
        [dict(fragmentos[int(position)], posicion=rank, similitud=float(score))
         for rank, (score, position) in enumerate(zip(row_scores, row_positions), 1)]
        for row_scores, row_positions in zip(scores, positions)
    ]


def buscar(pregunta, model, index, fragmentos):
    return buscar_varias([pregunta], model, index, fragmentos)[0]


def mostrar(resultados):
    for hit in resultados:
        print(f"{hit['posicion']}. {hit['id']} | {hit['similitud']:.6f} | "
              f"{hit['tipo']} | {hit['documento']} | {hit['encabezado']}")


# ==============================================================================
# PASO 3: Evaluar preguntas verificadas y fuera de alcance
# QUÉ: Extraer la pregunta principal y sus dos variaciones de cada ejemplo.
# POR QUÉ: Así se mide Recall@5 sobre las preguntas que documenta el proyecto.
# ==============================================================================
def casos_evaluacion(fragmentos):
    cases = []
    for chunk in fragmentos:
        if chunk["id"] not in SQL_IDS:
            continue
        text = chunk["texto"]
        question = re.search(r"(?m)^\*\*Pregunta\.\*\* (.+)$", text)
        _, marker, tail = text.partition("**Variaciones**")
        variants = re.findall(r"(?m)^- (.+)$", tail)
        if question is None or not marker or len(variants) != 2:
            raise ValueError(f"{chunk['id']} debe tener una pregunta y dos variaciones.")
        cases.extend((chunk["id"], item) for item in [question[1], *variants])
    return cases


def evaluar(model, index, fragmentos):
    cases = casos_evaluacion(fragmentos) + [(None, question) for question in OUTSIDE]
    ranked = buscar_varias([question for _, question in cases], model, index, fragmentos,
                           k=index.ntotal)
    found = total = 0
    for (expected, question), hits in zip(cases, ranked):
        print(f"\n{question}")
        if expected is None:
            print("Fuera de alcance. La similitud por sí sola no acredita una respuesta.")
        else:
            total += 1
            match = next(hit for hit in hits if hit["id"] == expected)
            found += match["posicion"] <= 5
            print(f"Esperado {expected} | posición {match['posicion']} | "
                  f"similitud {match['similitud']:.6f}")
        mostrar(hits[:5])
    print(f"\nRecall@5: {found}/{total} ({found / total:.2%})")


# ==============================================================================
# PASO 4: Ejecutar en terminal
# QUÉ: Seleccionar una pregunta o la evaluación completa.
# POR QUÉ: Ambas rutas usan los artefactos locales y el mismo modelo de recuperación.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pregunta")
    mode.add_argument("--evaluar", action="store_true")
    args = parser.parse_args()
    try:
        index, chunks = cargar_indice()
        model = cargar_modelo(local=True)
        if args.evaluar:
            evaluar(model, index, chunks)
        else:
            mostrar(buscar(args.pregunta, model, index, chunks))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
