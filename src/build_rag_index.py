"""Construye el índice local de la documentación municipal."""
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"
OUTPUT = ROOT / "data/processed/rag"
MODEL = "intfloat/multilingual-e5-base"
REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
DIMENSION = 768
SQL_IDS = tuple(f"SQL-{number:02d}" for number in range(1, 7))


# ==============================================================================
# PASO 1: Leer los documentos permitidos
# QUÉ: Cargar las fichas, las métricas, las reglas y el catálogo SQL en orden.
# POR QUÉ: Una lista acotada de fuentes mantiene fuera los datos y los artefactos.
# ==============================================================================
def leer_fuentes():
    paths = sorted([
        *KNOWLEDGE.glob("tables/*.md"), *KNOWLEDGE.glob("metrics/*.md"),
        KNOWLEDGE / "business_rules.md", KNOWLEDGE / "sql_examples.md",
    ])
    sources = {}
    fingerprint = hashlib.sha256()
    for path in paths:
        name = path.relative_to(ROOT).as_posix()
        raw = path.read_bytes()
        fingerprint.update(name.encode("utf-8") + b"\0" + raw + b"\0")
        sources[name] = raw.decode("utf-8")
    return sources, fingerprint.hexdigest()


# ==============================================================================
# PASO 2: Crear un fragmento por ejemplo SQL y dividir fichas largas
# QUÉ: Usar encabezados Markdown y conservar el título de la ficha en sus secciones.
# POR QUÉ: El encabezado identifica la tabla o el indicador aun fuera de contexto.
# ==============================================================================
def separar_secciones(text):
    return re.split(r"(?m)(?=^## )", text.strip())


def preparar_fragmentos(sources, model):
    fragments = []
    for source, text in sources.items():
        intro, *sections = separar_secciones(text)
        title = intro.splitlines()[0].removeprefix("# ")
        stem = Path(source).stem
        if stem == "sql_examples":
            for section in sections:
                heading = section.splitlines()[0].removeprefix("## ")
                identifier = heading.split(" ", 1)[0]
                if identifier in SQL_IDS:
                    fragments.append(dict(id=identifier, tipo="sql", documento=source,
                                          encabezado=heading, texto=section.strip()))
            continue

        kind = {"tables": "tabla", "metrics": "metrica"}.get(Path(source).parent.name, "reglas")
        if cabe(model, "passage: " + text.strip()):
            parts = [(title, text.strip())]
        else:
            parts = [(section.splitlines()[0].removeprefix("## "),
                      f"{intro.strip()}\n\n{section.strip()}") for section in sections]
        for number, (heading, content) in enumerate(parts, 1):
            fragments.append(dict(id=f"{kind}/{stem}/{number}", tipo=kind, documento=source,
                                  encabezado=heading, texto=content))
    ids = [chunk["id"] for chunk in fragments]
    if len(set(ids)) != len(ids) or tuple(x for x in ids if x in SQL_IDS) != SQL_IDS:
        raise ValueError("Se requieren identificadores únicos y los seis ejemplos SQL en orden.")
    return fragments


# ==============================================================================
# PASO 3: Codificar en CPU y comprobar el límite del modelo
# QUÉ: Aplicar los prefijos E5 y validar forma, finitud y norma de los vectores.
# POR QUÉ: IndexFlatIP equivale a similitud coseno con vectores unitarios.
# ==============================================================================
def cargar_modelo(*, local):
    from sentence_transformers import SentenceTransformer

    options = dict(device="cpu", revision=REVISION, cache_folder=str(OUTPUT / "model_cache"),
                   model_kwargs={"use_safetensors": True})
    try:
        return SentenceTransformer(MODEL, local_files_only=True, **options)
    except OSError:
        if local:
            raise
        return SentenceTransformer(MODEL, **options)


def cabe(model, text):
    token_ids = model.tokenizer.encode(text, add_special_tokens=True, truncation=False,
                                      verbose=False)
    return len(token_ids) <= model.max_seq_length


def codificar(model, texts):
    import numpy as np

    vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True,
                           show_progress_bar=False)
    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    if vectors.shape != (len(texts), DIMENSION) or not np.isfinite(vectors).all():
        raise ValueError("Los embeddings deben tener 768 dimensiones y valores finitos.")
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5):
        raise ValueError("Los embeddings deben tener norma unitaria.")
    return vectors


def preparar_pasajes(model, fragments):
    passages = []
    for chunk in fragments:
        passage = "passage: " + chunk["texto"]
        if not cabe(model, passage) and chunk["tipo"] == "sql":
            # La tabla de resultados se conserva íntegra en los metadatos.
            prose_and_sql = re.sub(r"(?m)^\|.*\|[ \t]*$\n?", "", chunk["texto"])
            passage = "passage: " + prose_and_sql
        if not cabe(model, passage):
            raise ValueError(f"{chunk['id']} supera {model.max_seq_length} tokens.")
        passages.append(passage)
    return passages


# ==============================================================================
# PASO 4: Publicar el índice y sus metadatos
# QUÉ: Guardar los vectores y su correspondencia posicional con el texto fuente.
# POR QUÉ: La huella del índice permite detectar archivos de construcciones distintas.
# ==============================================================================
def main():
    import faiss

    sources, fingerprint = leer_fuentes()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    model = cargar_modelo(local=False)
    fragments = preparar_fragmentos(sources, model)
    passages = preparar_pasajes(model, fragments)
    vectors = codificar(model, passages)
    index = faiss.IndexFlatIP(DIMENSION)
    index.add(vectors)
    payload = faiss.serialize_index(index).tobytes()
    metadata = dict(modelo=MODEL, revision=REVISION, fragmentos=fragments, cantidad=index.ntotal,
                    dimension=index.d, fuentes_sha256=fingerprint,
                    indice_sha256=hashlib.sha256(payload).hexdigest())
    with TemporaryDirectory(dir=OUTPUT) as folder:
        path = Path(folder)
        (path / "index.faiss").write_bytes(payload)
        (path / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
        for name in ("index.faiss", "metadata.json"):
            (path / name).replace(OUTPUT / name)
    print(f"{index.ntotal} fragmentos de {index.d} dimensiones, índice de {len(payload)} bytes.")


if __name__ == "__main__":
    main()
