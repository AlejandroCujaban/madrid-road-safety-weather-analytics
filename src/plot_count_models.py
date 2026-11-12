"""Gráfico del periodo de flujo: observado frente a predicho y error por modelo."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

d = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "reports" / "modelos" / "conteos"
INK, INK2, GRID, SURF = "#1f1f1e", "#5f5e5a", "#e4e3de", "#ffffff"
BLUE, ORANGE = "#2a78d6", "#eb6834"
CITY_FLOOR = 6.0  # Poisson MAE for ~58 accidents/day, see metricas.json notes

r = json.load(open(d / "metricas.json", encoding="utf-8"))
best, base = r["mejor_por_validacion"], "Media 4 mismos días de semana"
s = pd.read_csv(d / "flujo_ciudad_diario.csv", parse_dates=["fecha"])


def style(ax, axis="y"):
    ax.set_facecolor(SURF)
    for k in ("top", "right"): ax.spines[k].set_visible(False)
    for k in ("left", "bottom"): ax.spines[k].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(axis=axis, color=GRID, lw=0.8); ax.set_axisbelow(True)


plt.rcParams.update({"font.family": "sans-serif", "font.size": 10})
fig = plt.figure(figsize=(11, 8.5)); fig.patch.set_facecolor(SURF)
gs = fig.add_gridspec(2, 1, height_ratios=[1.5, 1], hspace=0.42)
a1 = fig.add_subplot(gs[0]); style(a1)
a1.plot(s.fecha, s.observado, color=INK, lw=1.2, alpha=0.55, label="Observado")
a1.plot(s.fecha, s[base], color=ORANGE, lw=1.6, label=f"Referencia: {base.lower()}")
a1.plot(s.fecha, s[best], color=BLUE, lw=2, label=f"{best} (mejor en validación)")
a1.set_ylim(0, None); a1.set_ylabel("accidentes por día (ciudad)", color=INK2)
a1.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
a1.legend(loc="lower left", frameon=False, fontsize=9, labelcolor=INK, ncol=3)
a1.set_title("Periodo de flujo (mar–ago 2026): accidentes diarios en Madrid", loc="left",
             fontsize=13, color=INK, fontweight="bold", pad=22)
a1.text(0, 1.03, "Suma de las predicciones de los 21 distritos; modelos entrenados con datos hasta feb 2026",
        transform=a1.transAxes, fontsize=9, color=INK2)

a2 = fig.add_subplot(gs[1]); style(a2, "x")
res = r["resultados"]
names = sorted(res, key=lambda n: res[n]["flujo"]["mae_ciudad_dia"], reverse=True)
vals = [res[n]["flujo"]["mae_ciudad_dia"] for n in names]
cols = [BLUE if res[n]["tipo"] == "ML" else ORANGE for n in names]
a2.barh(names, vals, color=cols, height=0.62, edgecolor=SURF, linewidth=2)
for i, (n, v) in enumerate(zip(names, vals)):
    a2.annotate(f"{v:.1f}  (distrito-día {res[n]['flujo']['mae_distrito_dia']:.2f})", (v, i),
                xytext=(4, 0), textcoords="offset points", va="center", fontsize=8.5, color=INK)
a2.axvline(CITY_FLOOR, color=INK2, lw=1, ls="--")
a2.text(CITY_FLOOR, -0.75, " límite por azar ≈ 6", color=INK2, fontsize=8.5, va="center")
a2.set_ylim(-1.1, len(names) - 0.5)
a2.set_xlim(0, max(vals) * 1.45)
a2.set_title("Error medio absoluto diario en la ciudad (accidentes/día) · azul = Spark ML, naranja = referencia",
             loc="left", fontsize=10.5, color=INK, fontweight="bold")
fig.subplots_adjust(left=0.27, right=0.97, top=0.9, bottom=0.06)
p = a1.get_position()  # the line chart does not need the bar labels' left margin
a1.set_position([0.08, p.y0, 0.97 - 0.08, p.height])
fig.savefig(d / "modelos_conteo.png", dpi=160, facecolor=SURF)
