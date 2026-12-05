"""Build multi-speaker non-English test videos from a scripted dialogue with Piper voices."""
import subprocess, sys, wave, os, json
from piper import PiperVoice

V = '/tmp/claude-0/s/819865731470/scratchpad/voices'
OUT = '/tmp/claude-0/s/819865731470/scratchpad/test'
os.makedirs(OUT, exist_ok=True)

ES = {
    'LUCIA':   f'{V}/es/es_AR/daniela/high/es_AR-daniela-high.onnx',
    'MARTIN':  f'{V}/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx',
    'ERNESTO': f'{V}/es/es_MX/claude/high/es_MX-claude-high.onnx',
}
ES_SCRIPT = [
    ('LUCIA', 'Martín, ¿otra vez llegas tarde? La reunión con Don Ernesto empezó hace veinte minutos.'),
    ('MARTIN', 'Lo sé, Lucía, lo sé. El metro se detuvo en medio del túnel y no había señal.'),
    ('LUCIA', 'Siempre es el metro. La semana pasada fue tu gato, y antes fue tu abuela.'),
    ('MARTIN', 'Mi abuela de verdad estaba enferma. Bueno, un poco. Tenía gripe.'),
    ('ERNESTO', 'Buenos días, señor Martín. Qué amable de su parte acompañarnos hoy.'),
    ('MARTIN', 'Don Ernesto, perdone. Le prometo que no volverá a pasar.'),
    ('ERNESTO', 'Eso mismo me dijo en marzo. Y en abril. Y en mayo. Empiezo a pensar que usted vive en otro huso horario.'),
    ('LUCIA', 'Si quiere, le regalo un reloj para su cumpleaños.'),
    ('MARTIN', 'Ya tengo reloj. El problema es que nunca lo miro.'),
    ('ERNESTO', 'Bien, vamos al grano. El cliente de Valencia quiere el proyecto terminado antes del viernes.'),
    ('LUCIA', '¿Antes del viernes? Eso es imposible. Todavía nos faltan los planos del segundo piso.'),
    ('ERNESTO', 'Por eso necesito que trabajen juntos. Lucía se encarga del diseño, y Martín de los cálculos.'),
    ('MARTIN', 'Perfecto. Los números son lo mío. Bueno, menos los números del reloj.'),
    ('LUCIA', 'Muy gracioso. Pero si el viernes no está listo, la culpa será tuya, no mía.'),
    ('ERNESTO', 'Nadie va a tener la culpa, porque el viernes a las nueve de la mañana todo estará sobre mi escritorio. ¿Entendido?'),
    ('LUCIA', 'Entendido, Don Ernesto.'),
    ('MARTIN', 'Entendido. A las nueve en punto. O nueve y cuarto, como mucho.'),
    ('ERNESTO', 'Martín.'),
    ('MARTIN', 'A las nueve en punto, señor.'),
]

FR = {
    'CAMILLE': f'{V}/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx',
    'HUGO':    f'{V}/fr/fr_FR/tom/medium/fr_FR-tom-medium.onnx',
}
FR_SCRIPT = [
    ('CAMILLE', 'Hugo, tu as vu mes clés? Je les avais posées sur la table de la cuisine.'),
    ('HUGO', 'Non, mais j\'ai vu le chat jouer avec quelque chose de brillant ce matin.'),
    ('CAMILLE', 'Le chat? Encore lui! La dernière fois, il a caché mes lunettes dans la machine à laver.'),
    ('HUGO', 'Il faut avouer qu\'il a du talent. Il pourrait travailler pour la police.'),
    ('CAMILLE', 'Très drôle. Aide-moi à chercher, sinon je vais rater mon train pour Lyon.'),
    ('HUGO', 'D\'accord, d\'accord. Je regarde sous le canapé, c\'est son endroit préféré.'),
]


def synth(voices, script, name, pause=0.55):
    loaded = {k: PiperVoice.load(p) for k, p in voices.items()}
    sr = None; frames = []; cues = []; t = 0.6
    for spk, text in script:
        v = loaded[spk]
        chunks = list(v.synthesize(text))
        audio = b''.join(c.audio_int16_bytes for c in chunks)
        sr0 = chunks[0].sample_rate
        if sr is None: sr = sr0
        tmp = f'{OUT}/_seg.wav'
        with wave.open(tmp, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr0); w.writeframes(audio)
        dur = len(audio) / 2 / sr0
        frames.append((tmp + f'.{len(frames)}', dur))
        os.rename(tmp, frames[-1][0])
        cues.append({'speaker': spk, 'start': round(t, 2), 'end': round(t + dur, 2), 'text': text})
        t += dur + pause
    # concat with silences using ffmpeg adelay+amix
    inputs = []; filt = []; t = 0.6
    for i, (f, d) in enumerate(frames):
        inputs += ['-i', f]
        ms = int(cues[i]['start'] * 1000)
        filt.append(f'[{i}:a]aresample=22050,adelay={ms}|{ms}[a{i}]')
    mix = ''.join(f'[a{i}]' for i in range(len(frames)))
    total = cues[-1]['end'] + 1.5
    fc = ';'.join(filt) + f';{mix}amix=inputs={len(frames)}:normalize=0,apad,atrim=0:{total}[aout]'
    wav = f'{OUT}/{name}.wav'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', fc, '-map', '[aout]', '-ar', '44100', wav], check=True)
    for f, _ in frames: os.remove(f)
    mp4 = f'{OUT}/{name}.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', f'gradients=s=1280x720:c0=0x1b2a41:c1=0x324a5f:c2=0x0c1821:speed=0.01:d={total}:r=25',
                    '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '160k', '-shortest', mp4], check=True)
    os.remove(wav)
    json.dump(cues, open(f'{OUT}/{name}_groundtruth.json', 'w'), ensure_ascii=False, indent=1)
    print(name, f'{total:.1f}s', len(cues), 'lines')


synth(ES, ES_SCRIPT, 'oficina_es')
synth(FR, FR_SCRIPT, 'cles_fr')
