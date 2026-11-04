"""Outils audio pour les appels en direct (le module audioop n'existe plus depuis Python 3.13)."""
import io
import math
import sys
import wave
from array import array


def _table_mulaw() -> list[int]:
    table = []
    for octet in range(256):
        u = ~octet & 0xFF
        signe, exposant, mantisse = u & 0x80, (u >> 4) & 0x07, u & 0x0F
        valeur = (((mantisse << 3) + 0x84) << exposant) - 0x84
        table.append(-valeur if signe else valeur)
    return table


_MULAW = _table_mulaw()


def mulaw_vers_pcm16(donnees: bytes) -> bytes:
    """G.711 µ-law (téléphonie, Twilio) -> PCM 16 bits little-endian."""
    echantillons = array("h", (_MULAW[o] for o in donnees))
    if sys.byteorder == "big":
        echantillons.byteswap()
    return echantillons.tobytes()


def rms(pcm16: bytes) -> float:
    """Niveau sonore moyen d'un morceau : sert à repérer les silences."""
    echantillons = array("h")
    echantillons.frombytes(pcm16[: len(pcm16) - len(pcm16) % 2])
    if sys.byteorder == "big":
        echantillons.byteswap()
    if not echantillons:
        return 0.0
    return math.sqrt(sum(e * e for e in echantillons) / len(echantillons))


def pcm16_vers_wav(pcm16: bytes, frequence: int) -> bytes:
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frequence)
        w.writeframes(pcm16)
    return tampon.getvalue()
