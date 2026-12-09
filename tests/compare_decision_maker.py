"""Prueba el MediaPipe Decision Maker de Google como modelo de decision (contradicciones y respaldo de conclusiones).
No toca tu memoria ni el motor. Usa los mismos casos que compare_models.py, para comparar contra d1:3b.

Instalar:   pip install mediapipe        (los fitted heads piden 1.3.0 o mas)
Modelo:     laya_s256.task (cross-encoder, el mas probable para contradicciones), gliner_s256.task,
            embeddinggemma-2-text-270m.litertlm o gemma-4-E2B-it.litertlm. Bajalos de la pagina de Hugging Face (litert-community).

Uso:
  python tests/compare_decision_maker.py C:\\ruta\\laya_s256.task
  python tests/compare_decision_maker.py modelo.litertlm --json resultados_dm.json

Se cuenta como contradiccion solo si el modelo lo dice en los dos ordenes (igual que el sueño). Ademas se muestra que pasa si se
exige una confianza minima (la gran ventaja de este modelo: calibra sus respuestas).
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CASOS = os.path.join(HERE, "casos")
UMBRALES = [0.0, 0.5, 0.7, 0.85]

CRIT_PAR = {
    "contradictorio": "La Frase 2 contradice o invalida la Frase 1: dice algo incompatible o que lo anterior ya no es cierto.",
    "complementario": "Ambas frases pueden ser ciertas a la vez o se complementan.",
}
CRIT_RESPALDO = {
    "respalda": "El Recuerdo es evidencia a favor de la Conclusión.",
    "contradice": "El Recuerdo va en contra de la Conclusión.",
    "neutro": "El Recuerdo no dice nada claro sobre la Conclusión.",
}
# Variante --corto: descripciones de 5 a 15 palabras (lo que recomienda la doc para cross-encoders como Laya) y sin normalize_prior
CRIT_PAR_CORTO = {"contradictorio": "La Frase 2 anula a la Frase 1", "complementario": "Ambas frases pueden ser ciertas"}
CRIT_RESPALDO_CORTO = {"respalda": "El Recuerdo apoya la Conclusión", "contradice": "El Recuerdo va contra la Conclusión",
                       "neutro": "El Recuerdo no tiene relación con la Conclusión"}
NORMALIZE = True


def load(name):
    with open(os.path.join(CASOS, name), encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def ask(maker, ChoiceQuestion, context, criteria):
    """(clave elegida, confianza, ms)."""
    t = time.perf_counter()
    res = maker.evaluate_choice(context, ChoiceQuestion(criteria=criteria, normalize_prior=NORMALIZE))
    return res.selected_key, float(getattr(res, "confidence", 0.0)), (time.perf_counter() - t) * 1000


def run_pares(maker, ChoiceQuestion, pares):
    rows = []
    for p in pares:
        k1, c1, t1 = ask(maker, ChoiceQuestion, f"Frase 1: {p['a']}\nFrase 2: {p['b']}", CRIT_PAR)
        k2, c2, t2 = ask(maker, ChoiceQuestion, f"Frase 1: {p['b']}\nFrase 2: {p['a']}", CRIT_PAR)
        both = k1 == "contradictorio" and k2 == "contradictorio"
        rows.append({"id": p["id"], "tipo": p["tipo"], "ambos": both, "un_orden": k1 == "contradictorio",
                     "conf": min(c1, c2), "ms": t1 + t2})
    return rows


def report_pares(rows):
    n = lambda tipo: sum(1 for r in rows if r["tipo"] == tipo)
    print("\n=== Contradicciones (en los dos ordenes) ===")
    print(f"{'confianza min':<15}{'detecta':<12}{'falsos compl.':<16}{'falsos ambig.':<15}")
    for th in UMBRALES:
        mark = lambda r: r["ambos"] and r["conf"] >= th
        det = sum(mark(r) for r in rows if r["tipo"] == "contradice")
        fc = sum(mark(r) for r in rows if r["tipo"] == "complementa")
        fa = sum(mark(r) for r in rows if r["tipo"] == "ambigua")
        print(f">= {th:<12.2f}{det}/{n('contradice'):<10}{fc}/{n('complementa'):<14}{fa}/{n('ambigua')}")
    print(f"(referencia d1:3b sin umbral: detecta 10/10, falsos 0/12 y 3/8)   ms medio por par: {sum(r['ms'] for r in rows) / len(rows):.0f}")
    miss = [r["id"] for r in rows if r["tipo"] == "contradice" and not r["ambos"]]
    fps = [r["id"] for r in rows if r["tipo"] != "contradice" and r["ambos"]]
    if miss:
        print("  no detecto: " + ", ".join(miss))
    if fps:
        print("  marco de mas: " + ", ".join(fps))


def run_respaldo(maker, ChoiceQuestion, casos):
    rows = []
    for c in casos:
        key, conf, ms = ask(maker, ChoiceQuestion, f"Recuerdo: {c['recuerdo']}\nConclusión: {c['conclusion']}", CRIT_RESPALDO)
        rows.append({"id": c["id"], "esperado": c["esperado"], "obtenido": key, "conf": conf, "ms": ms})
    ok = sum(r["esperado"] == r["obtenido"] for r in rows)
    graves = [r["id"] for r in rows if r["obtenido"] == "respalda" and r["esperado"] != "respalda"]
    perdidos = [r["id"] for r in rows if r["esperado"] == "respalda" and r["obtenido"] != "respalda"]
    print("\n=== Respaldo de conclusiones (3 opciones) ===")
    print(f"aciertos: {ok}/{len(rows)}   ms medio: {sum(r['ms'] for r in rows) / len(rows):.0f}   (referencia d1:3b: 12/14)")
    print(f"acepta de mas (deja pasar una conclusion mala): {len(graves)} {graves or ''}")
    print(f"rechaza de mas (tira una buena): {len(perdidos)} {perdidos or ''}")
    return rows


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Prueba el MediaPipe Decision Maker con los casos de StoneWave")
    ap.add_argument("modelo", help="ruta al modelo (.task o .litertlm)")
    ap.add_argument("--json", help="guarda los resultados en este archivo")
    ap.add_argument("--corto", action="store_true", help="descripciones cortas y sin normalize_prior (recomendado para Laya y GLiNER)")
    args = ap.parse_args()
    global CRIT_PAR, CRIT_RESPALDO, NORMALIZE
    if args.corto:
        CRIT_PAR, CRIT_RESPALDO, NORMALIZE = CRIT_PAR_CORTO, CRIT_RESPALDO_CORTO, False
        print("Variante --corto: descripciones cortas, sin normalize_prior")
    try:
        import mediapipe as mp
        decision = mp.tasks.decision
    except (ImportError, AttributeError) as ex:
        print(f"No se pudo cargar mp.tasks.decision ({ex}).\nInstala o actualiza:  pip install -U mediapipe   (se necesita una version con Decision Maker)")
        return 1
    if not os.path.exists(args.modelo):
        print(f"No existe el modelo: {args.modelo}")
        return 1
    options = decision.DecisionMakerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=args.modelo), max_num_tokens=512)
    with decision.DecisionMaker.create_from_options(options) as maker:
        print(f"Modelo cargado: {os.path.basename(args.modelo)}")
        pares = run_pares(maker, decision.ChoiceQuestion, load("pares_decision.jsonl"))
        report_pares(pares)
        resp = run_respaldo(maker, decision.ChoiceQuestion, load("respaldo_conclusiones.jsonl"))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"modelo": args.modelo, "pares": pares, "respaldo": resp}, f, ensure_ascii=False, indent=2)
        print(f"\nResultados guardados en {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
