"""Prueba de voces (no toca el flujo de videos). Genera muestras y las sube a /cafe/pruebas/."""
import asyncio, os, subprocess, sys, time
sys.path.insert(0, os.getcwd())

TEXTO = ("Le preguntas a un caficultor cuánto ganó en la cosecha. Y te dice: pues, harto. "
         "Pero cuando sacas las cuentas de jornales, abono y transporte... la cosa cambia. "
         "Por eso hicimos Mi Cuaderno Cafetero: para que sepas, de verdad, cuánto te queda.")
OUT = "salida_voces"
os.makedirs(OUT, exist_ok=True)
tiempos = {}


async def edge(voz, rate, nombre):
    import edge_tts
    await edge_tts.Communicate(TEXTO, voz, rate=rate).save(f"{OUT}/{nombre}.mp3")


def paso(nombre, fn):
    t = time.time()
    try:
        fn()
        tiempos[nombre] = f"{time.time() - t:.0f} s"
    except Exception as e:
        tiempos[nombre] = f"FALLÓ: {type(e).__name__}: {str(e)[:200]}"
    print(nombre, tiempos[nombre], flush=True)


paso("1-actual-salome", lambda: asyncio.run(edge("es-CO-SalomeNeural", "+8%", "1-actual-salome")))
paso("2-actual-gonzalo", lambda: asyncio.run(edge("es-CO-GonzaloNeural", "+8%", "2-actual-gonzalo")))
# referencia de 10 s para clonar (en el caso real sería la grabación de Julian)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{OUT}/2-actual-gonzalo.mp3", "-t", "10",
                "-ar", "24000", "-ac", "1", f"{OUT}/referencia.wav"], check=False)


def chatterbox():
    import torch, torchaudio as ta
    _load = torch.load
    torch.load = lambda *a, **k: _load(*a, **{**k, "map_location": "cpu"})
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    t = time.time()
    m = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    tiempos["carga-modelo"] = f"{time.time() - t:.0f} s"
    for nombre, kw in (("3-chatterbox-clon-ref", {"audio_prompt_path": f"{OUT}/referencia.wav"}),
                       ("4-chatterbox-clon-ref-expresivo", {"audio_prompt_path": f"{OUT}/referencia.wav",
                                                           "exaggeration": 0.7, "cfg_weight": 0.3})):
        t = time.time()
        partes = []
        for frase in [f.strip() + "." for f in TEXTO.replace("...", ",").split(". ") if f.strip()]:
            partes.append(m.generate(frase.rstrip(".") + ".", language_id="es", **kw))
            partes.append(torch.zeros(1, int(m.sr * 0.25)))
        ta.save(f"{OUT}/{nombre}.wav", torch.cat(partes, dim=1), m.sr)
        tiempos[nombre] = f"{time.time() - t:.0f} s"
        print(nombre, tiempos[nombre], flush=True)


paso("chatterbox", chatterbox)

for f in os.listdir(OUT):
    if f.endswith(".wav"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{OUT}/{f}", "-b:a", "128k",
                        f"{OUT}/{f[:-4]}.mp3"], check=False)
with open(f"{OUT}/tiempos.txt", "w") as fh:
    fh.write("\n".join(f"{k}: {v}" for k, v in tiempos.items()))
print(open(f"{OUT}/tiempos.txt").read())

from dropbox_api import Dropbox
db = Dropbox()
for f in sorted(os.listdir(OUT)):
    if f.endswith(".mp3") or f.endswith(".txt"):
        print("subido:", db.subir_a_cola("cafe", f"voz-prueba-{f}", open(f"{OUT}/{f}", "rb").read(), carpeta="pruebas"))
