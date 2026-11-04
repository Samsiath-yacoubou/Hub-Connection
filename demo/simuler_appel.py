"""Simule un appel de ligne verte transmis en direct au hub (comme le ferait le standard téléphonique).

    python demo/simuler_appel.py <clé API de la ligne verte>

Le son est synthétique (bips pour la parole, silences entre les phrases) : il sert à montrer le
découpage, la traduction en direct et l'enregistrement final, pas à tester la reconnaissance vocale.
Ouvrez l'onglet « Appels en direct » de l'interface pendant la simulation.
"""
import base64
import json
import math
import os
import struct
import sys
import threading
import time

from websockets.sync.client import connect

HUB = os.environ.get("HUB_WS", "ws://127.0.0.1:8000")
FREQ, TRAME = 8000, 160  # 20 ms


def son(secondes: float, frequence_ton: float | None) -> bytes:
    n = int(FREQ * secondes)
    if frequence_ton is None:
        return b"\x00\x00" * n
    return b"".join(struct.pack("<h", int(7000 * math.sin(2 * math.pi * frequence_ton * i / FREQ))) for i in range(n))


# (piste, durée de parole) : la conseillère et l'appelante alternent
DEROULE = [("conseillere", 2.0), ("appelante", 3.0), ("appelante", 3.5), ("conseillere", 3.0), ("appelante", 3.0),
           ("conseillere", 3.0), ("appelante", 2.5)]


def main(cle: str):
    with connect(f"{HUB}/v1/appels/flux") as ws:
        ws.send(json.dumps({"type": "debut", "cle": cle, "id_appel": f"simulation-{int(time.time())}", "consentement": True,
                            "langue": "fon", "zone": "Borgou", "appelant": "+229 00 00 00 00",
                            "format": {"encodage": "pcm16", "frequence": FREQ}}))
        print("Hub :", json.loads(ws.recv()))

        def ecouter():
            try:
                for brut in ws:
                    e = json.loads(brut)
                    if e["type"] == "segment" and e["etat"] != "en_cours":
                        print(f"  [{e['piste']}] {e.get('traduction') or e.get('erreur')}")
                    elif e["type"] == "fin":
                        print("Appel enregistré :", e)
            except Exception:
                pass

        threading.Thread(target=ecouter, daemon=True).start()
        for piste, duree in DEROULE:
            # Comme un vrai standard : les deux voix arrivent en continu, l'une parle pendant que l'autre se tait
            parole = son(duree, 440 if piste == "appelante" else 660) + son(1.0, None)
            silence = son(duree + 1.0, None)
            pistes = {piste: parole, ("appelante" if piste == "conseillere" else "conseillere"): silence}
            for i in range(0, len(parole), TRAME * 2):
                for nom, donnees in pistes.items():
                    ws.send(json.dumps({"type": "audio", "piste": nom, "donnees": base64.b64encode(donnees[i:i + TRAME * 2]).decode()}))
                time.sleep(0.02)  # temps réel
        ws.send(json.dumps({"type": "fin"}))
        time.sleep(5)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
