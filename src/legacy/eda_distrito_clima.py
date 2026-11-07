from pathlib import Path
import pandas as pd
import unicodedata
import plotly.express as px


def normalizar_texto(texto: str) -> str:
    """Elimina tildes, caracteres especiales y pasa a minúsculas para comparaciones robustas."""
    if not isinstance(texto, str):
        return ""
    texto = unicodedata.normalize('NFD', texto).encode('ascii', 'ignore').decode("utf-8")
    return texto.strip().lower()


def buscar_columna(df: pd.DataFrame, posibles_nombres: list) -> str:
    """Busca dinámicamente el nombre real de una columna en el DataFrame."""
    columnas_norm = {normalizar_texto(col): col for col in df.columns}
    for candidato in posibles_nombres:
        cand_norm = normalizar_texto(candidato)
        if cand_norm in columnas_norm:
            return columnas_norm[cand_norm]
    raise KeyError(f"No se encontró ninguna columna compatible con {posibles_nombres}. "
                   f"Columnas disponibles en el CSV: {list(df.columns)}")


def cargar_y_preparar_datos(filepath: Path) -> pd.DataFrame:
    """Carga el dataset de accidentes y detecta dinámicamente las columnas clave."""
    if not filepath.exists():
        raise FileNotFoundError(f"No se encontró el archivo en: {filepath.resolve()}")

    df = pd.read_csv(filepath, sep=";", encoding="utf-8")

    # Identificar columnas dinámicamente (por si llevan tilde o variaciones)
    col_clima = buscar_columna(df, ['estado_meteorologico', 'estado_meteorológico', 'clima'])
    col_distrito = buscar_columna(df, ['distrito', 'nombre_distrito', 'cod_distrito'])

    # Estandarizar nombres en el DataFrame operativo
    df['clima_std'] = df[col_clima].astype(str).str.strip().str.upper()
    df['distrito_std'] = df[col_distrito].astype(str).str.strip().str.title()

    return df


def filtrar_datos_clima(df: pd.DataFrame) -> pd.DataFrame:
    """Filtra y agrupa el estado meteorológico en 'Despejado' vs 'Lluvia'."""
    patrones_despejado = ['DESPEJADO', 'BUEN TIEMPO']
    patrones_lluvia = ['LLUVIA DÉBIL', 'LLUVIA INTENSA', 'LLUVIA', 'CHUBASCOS', 'LLUVIA DEBIL', 'GRANIZANDO','NEVANDO','NUBLADO']

    def categorizar_clima(val):
        if any(p in val for p in patrones_despejado):
            return 'Despejado'
        elif any(p in val for p in patrones_lluvia):
            return 'Lluvia'
        return 'Otros'

    df['clima_categoria'] = df['clima_std'].apply(categorizar_clima)
    return df[df['clima_categoria'].isin(['Despejado', 'Lluvia'])].copy()


def generar_grafico_distrito_clima(df: pd.DataFrame):
    """Genera y muestra la visualización interactiva en Plotly."""
    conteo_df = (
        df.groupby(['distrito_std', 'clima_categoria'])
        .size()
        .reset_index(name='num_accidentes')
    )

    orden_distritos = (
        conteo_df.groupby('distrito_std')['num_accidentes']
        .sum()
        .sort_values(ascending=False)
        .index
    )

    fig = px.bar(
        conteo_df,
        x='distrito_std',
        y='num_accidentes',
        color='clima_categoria',
        barmode='group',
        category_orders={'distrito_std': orden_distritos},
        labels={
            'distrito_std': 'Distrito de Madrid',
            'num_accidentes': 'Número Total de Accidentes',
            'clima_categoria': 'Condición Meteorológica'
        },
        title='<b>Comparativa de Accidentes por Distrito: Días Despejados vs. Lluvia</b>',
        color_discrete_map={
            'Despejado': '#F39C12',
            'Lluvia': '#2980B9'
        }
    )

    fig.update_layout(
        template='plotly_white',
        xaxis_tickangle=-45,
        font=dict(family="Arial, sans-serif", size=12),
        hovermode="x unified",
        legend=dict(
            title_text="Clima",
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1
        ),
        margin=dict(l=40, r=40, t=80, b=120)
    )

    fig.update_traces(
        hovertemplate="<b>Distrito:</b> %{x}<br><b>Accidentes:</b> %{y:,}<extra></extra>"
    )

    return fig


if __name__ == "__main__":
    BASE_DIR = Path(__file__).resolve().parent.parent
    PATH_DATA = BASE_DIR / "data" / "processed" / "accidentes_unificados.csv"

    df_raw = cargar_y_preparar_datos(PATH_DATA)
    df_clima = filtrar_datos_clima(df_raw)
    figura = generar_grafico_distrito_clima(df_clima)

    figura.show()