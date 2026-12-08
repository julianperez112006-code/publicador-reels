"""Prueba de acento colombiano con la voz de Julian (no toca el flujo). Sube a /cartas/pruebas/."""
import asyncio, os, subprocess, sys, time, traceback
sys.path.insert(0, os.getcwd())
from dropbox_api import Dropbox

TEXTO = ("¿Sabías que el plato más caro del menú casi nunca es el que más se vende? "
         "Muchos restaurantes todavía imprimen la carta con los precios viejos, y cada cambio les cuesta plata. "
         "Con una carta digital cambias el precio desde el celular, en un minuto, y listo.")
OUT = "salida"; os.makedirs(OUT, exist_ok=True)
db = Dropbox()
open(f"{OUT}/julian.m4a", "wb").write(db.descargar("/voz/julian.m4a"))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{OUT}/julian.m4a", "-af",
                "silenceremove=start_periods=1:start_threshold=-45dB,loudnorm", "-ar", "24000", "-ac", "1",
                f"{OUT}/ref.wav"], check=True)
tiempos = {}


def paso(nombre, fn):
    t = time.time()
    try:
        fn(); tiempos[nombre] = f"{time.time() - t:.0f} s"
    except Exception:
        tiempos[nombre] = "FALLÓ: " + traceback.format_exc()[-400:]
    print(nombre, tiempos[nombre], flush=True)


async def edge(voz, rate, ruta):
    import edge_tts
    await edge_tts.Communicate(TEXTO, voz, rate=rate).save(ruta)

# base: voz colombiana de Microsoft (Gonzalo), a la velocidad de los videos
paso("0-base-gonzalo", lambda: asyncio.run(edge("es-CO-GonzaloNeural", "+8%", f"{OUT}/0-base-gonzalo.mp3")))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{OUT}/0-base-gonzalo.mp3", "-ar", "24000", "-ac", "1",
                f"{OUT}/base.wav"], check=True)


def chatterbox_vc():  # Chatterbox VC (MIT): mismo audio de Gonzalo, con el timbre de Julian
    import torch, torchaudio as ta
    cargar = torch.load
    torch.load = lambda *a, **k: cargar(*a, **{**k, "map_location": "cpu"})
    from chatterbox.vc import ChatterboxVC
    m = ChatterboxVC.from_pretrained("cpu")
    wav = m.generate(f"{OUT}/base.wav", target_voice_path=f"{OUT}/ref.wav")
    ta.save(f"{OUT}/1-gonzalo-con-timbre-julian-chatterbox.wav", wav, m.sr)


def openvoice():  # OpenVoice V2 (MIT): convertidor de timbre
    import torch
    from openvoice.api import ToneColorConverter
    c = ToneColorConverter("ov/checkpoints_v2/converter/config.json", device="cpu", enable_watermark=False)
    c.load_ckpt("ov/checkpoints_v2/converter/checkpoint.pth")
    src = c.extract_se([f"{OUT}/base.wav"])
    tgt = c.extract_se([f"{OUT}/ref.wav"])
    c.convert(audio_src_path=f"{OUT}/base.wav", src_se=src, tgt_se=tgt,
              output_path=f"{OUT}/2-gonzalo-con-timbre-julian-openvoice.wav", tau=0.3)


def chatterbox_tts_ajustado():  # el clon de antes, con ajustes para bajar el acento
    import torch, torchaudio as ta
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    m = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    partes = []
    for f in TEXTO.replace("? ", "?|").replace(". ", ".|").split("|"):
        partes += [m.generate(f, language_id="es", audio_prompt_path=f"{OUT}/ref.wav",
                              exaggeration=0.4, cfg_weight=0.0), torch.zeros(1, int(m.sr * 0.2))]
    ta.save(f"{OUT}/3-clon-chatterbox-ajustado.wav", torch.cat(partes, 1), m.sr)


paso("1-chatterbox-vc", chatterbox_vc)
paso("2-openvoice", openvoice)
paso("3-clon-ajustado", chatterbox_tts_ajustado)

for f in os.listdir(OUT):
    if f[0].isdigit() and f.endswith(".wav"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{OUT}/{f}", "-b:a", "128k", f"{OUT}/{f[:-4]}.mp3"])
open(f"{OUT}/tiempos.txt", "w").write("\n".join(f"{k}: {v}" for k, v in tiempos.items()))
print(open(f"{OUT}/tiempos.txt").read())
for f in sorted(os.listdir(OUT)):
    if f[0].isdigit() and f.endswith(".mp3") or f == "tiempos.txt":
        print("subido:", db.subir_a_cola("cartas", f"acento-{f}", open(f"{OUT}/{f}", "rb").read(), carpeta="pruebas"))
