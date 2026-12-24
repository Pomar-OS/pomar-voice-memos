#!/usr/bin/env python3
"""Dados do Gravador (o Memos de Voz do macOS), sem Qt: índice, forma de onda, edição e exportação.

- Índice JSON pequeno em ~/.local/share/pomar/gravador/indice.json (gravado de forma atômica).
- Áudio em gravacoes/<id>.m4a (AAC, pelo ffmpeg) ou .ogg (opusenc/oggenc) ou .wav, nessa ordem.
- Forma de onda em ondas/<id>.onda: um byte (0–255) a cada 20 ms, já em escala de decibéis.
- Edição (cortar, apagar trecho, substituir) em WAV, por blocos, sem carregar o arquivo inteiro.
- Apagar leva para "Apagadas Recentemente" (30 dias); apagar de vez vai para a Lixeira (kioclient5).
Ambiente (testes): POMAR_GRAVADOR_DADOS (pasta dos dados).
"""
import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from datetime import datetime, timedelta

__version__ = '1.0.0'
TAXA = 48000                    # Hz, mono, 16 bits
BINS_POR_SEG = 50               # um pico a cada 20 ms
AMOSTRAS_POR_BIN = TAXA // BINS_POR_SEG
DIAS_APAGADAS = 30
PISO_DB = -48.0                 # o que fica abaixo disso desenha como silêncio
MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro',
         'novembro', 'dezembro']
MESES_CURTOS = ['jan.', 'fev.', 'mar.', 'abr.', 'mai.', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.']
SEMANA = ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo']
TITULO_NOVO = 'Nova Gravação'


def agora():
    """Hora atual (os testes trocam esta função)."""
    return datetime.now()


def dir_dados():
    d = os.environ.get('POMAR_GRAVADOR_DADOS')
    if not d:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
        d = os.path.join(base, 'pomar', 'gravador')
    return d


def _sub(nome):
    p = os.path.join(dir_dados(), nome)
    os.makedirs(p, exist_ok=True)
    return p


def dir_gravacoes():
    return _sub('gravacoes')


def dir_ondas():
    return _sub('ondas')


def dir_temp():
    return _sub('temp')


def tem(programa):
    return shutil.which(programa) is not None


# ---------------------------------------------------------------- formatos
def extensao_preferida():
    """.m4a (AAC) com ffmpeg; senão .ogg (Opus/Vorbis) se houver codificador; senão .wav."""
    if tem('ffmpeg'):
        return '.m4a'
    if tem('opusenc') or tem('oggenc'):
        return '.ogg'
    return '.wav'


def cmd_codificar(wav, destino):
    """Comando que converte o WAV da gravação no formato final (ou None: basta mover o WAV)."""
    ext = os.path.splitext(destino)[1].lower()
    if ext == '.m4a' and tem('ffmpeg'):
        return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', wav, '-c:a', 'aac',
                '-b:a', '96k', '-movflags', '+faststart', destino]
    if ext == '.ogg':
        if tem('ffmpeg'):
            return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', wav, '-c:a', 'libopus',
                    '-b:a', '48k', destino]
        if tem('opusenc'):
            return ['opusenc', '--quiet', '--bitrate', '48', wav, destino]
        if tem('oggenc'):
            return ['oggenc', '-Q', '-q', '4', '-o', destino, wav]
    return None


def codificar(wav, destino):
    """Converte (síncrono) e apaga o WAV. Devolve o caminho final."""
    os.makedirs(os.path.dirname(destino) or '.', exist_ok=True)
    cmd = cmd_codificar(wav, destino)
    if cmd:
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode == 0 and os.path.getsize(destino) > 0:
            os.remove(wav)
            return destino
        destino = os.path.splitext(destino)[0] + '.wav'   # não deu: fica o WAV, que toca igual
    if os.path.abspath(wav) != os.path.abspath(destino):
        shutil.move(wav, destino)
    return destino


def para_wav(origem, destino):
    """Decodifica qualquer gravação para WAV mono 48 kHz 16 bits (o formato da edição)."""
    if origem.lower().endswith('.wav') and _wav_padrao(origem):
        shutil.copyfile(origem, destino)
        return destino
    if tem('ffmpeg'):
        r = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', origem,
                            '-ac', '1', '-ar', str(TAXA), '-sample_fmt', 's16', '-f', 'wav', destino],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode == 0:
            return destino
        raise RuntimeError(r.stderr.decode(errors='replace').strip() or 'ffmpeg falhou')
    if origem.lower().endswith('.ogg') and tem('opusdec'):
        subprocess.run(['opusdec', '--quiet', '--rate', str(TAXA), origem, destino], check=True)
        return destino
    if origem.lower().endswith('.ogg') and tem('oggdec'):
        subprocess.run(['oggdec', '-Q', '-o', destino, origem], check=True)
        return destino
    raise RuntimeError('sem decodificador para ' + os.path.basename(origem))


def _wav_padrao(caminho):
    try:
        with wave.open(caminho, 'rb') as w:
            return w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == TAXA
    except (wave.Error, OSError, EOFError):
        return False


def duracao(caminho):
    """Duração em segundos (WAV direto; o resto pelo ffprobe)."""
    try:
        with wave.open(caminho, 'rb') as w:
            return w.getnframes() / float(w.getframerate())
    except (wave.Error, OSError, EOFError):
        pass
    if tem('ffprobe'):
        r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', caminho],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            return float(r.stdout.decode().strip())
        except ValueError:
            pass
    return 0.0


# ---------------------------------------------------------------- forma de onda
def nivel(pico):
    """Pico linear (0–32768) → 0–255 em decibéis (fala fica bonita, como no Memos de Voz)."""
    if pico <= 0:
        return 0
    db = 20 * math.log10(min(1.0, pico / 32768.0))
    v = (db - PISO_DB) / -PISO_DB
    return max(0, min(255, int(round(v * 255))))


class Picos:
    """Acumula PCM s16 mono e devolve um pico por bin (20 ms)."""

    def __init__(self, taxa=TAXA):
        self.por_bin = max(1, taxa // BINS_POR_SEG)
        self.resto = array.array('h')
        self._byte = b''

    def alimentar(self, dados):
        dados = self._byte + dados
        if len(dados) % 2:
            self._byte, dados = dados[-1:], dados[:-1]
        else:
            self._byte = b''
        a = array.array('h')
        a.frombytes(dados)
        if sys.byteorder == 'big':
            a.byteswap()
        if self.resto:
            a = self.resto + a
        n = len(a) // self.por_bin
        saida = []
        for k in range(n):
            bloco = a[k * self.por_bin:(k + 1) * self.por_bin]
            saida.append(nivel(max(max(bloco), -min(bloco))))
        self.resto = a[n * self.por_bin:]
        return saida


def picos_de_pcm(dados, taxa=TAXA):
    return Picos(taxa).alimentar(dados)


def picos_de_wav(caminho):
    with wave.open(caminho, 'rb') as w:
        if w.getsampwidth() != 2:
            raise RuntimeError('WAV sem 16 bits')
        canais = w.getnchannels()
        p = Picos(w.getframerate())
        saida = []
        while True:
            q = w.readframes(w.getframerate())
            if not q:
                break
            if canais > 1:
                a = array.array('h')
                a.frombytes(q)
                q = a[::canais].tobytes()
            saida += p.alimentar(q)
        return saida


def picos_de_arquivo(caminho):
    """Forma de onda de qualquer gravação (WAV direto; o resto decodificado pelo ffmpeg a 8 kHz)."""
    try:
        return picos_de_wav(caminho)
    except (wave.Error, EOFError, RuntimeError):
        pass
    if not tem('ffmpeg'):
        return []
    taxa = 8000
    proc = subprocess.Popen(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', caminho, '-ac', '1',
                             '-ar', str(taxa), '-f', 's16le', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    p = Picos(taxa)
    saida = []
    while True:
        q = proc.stdout.read(taxa * 2)
        if not q:
            break
        saida += p.alimentar(q)
    proc.wait()
    return saida


def arq_onda(ident):
    return os.path.join(dir_ondas(), ident + '.onda')


def gravar_onda(ident, picos):
    _atomico(arq_onda(ident), bytes(bytearray(max(0, min(255, int(v))) for v in picos)))


def ler_onda(ident):
    try:
        with open(arq_onda(ident), 'rb') as f:
            return list(f.read())
    except OSError:
        return None


def silencios(picos, limiar=40, minimo=0.7, margem=0.15):
    """Trechos de silêncio (início, fim) em segundos, já com uma folga nas pontas, para 'Pular Silêncio'."""
    r, ini = [], None
    passo = 1.0 / BINS_POR_SEG
    for k, v in enumerate(list(picos) + [255]):
        if v < limiar:
            if ini is None:
                ini = k
        elif ini is not None:
            a, b = ini * passo + margem, k * passo - margem
            if b - a >= minimo - 2 * margem:
                r.append((round(a, 3), round(b, 3)))
            ini = None
    return r


# ---------------------------------------------------------------- gravação (WAV em fluxo)
class EscritorWav:
    """Grava PCM s16 mono num WAV aos poucos e calcula a forma de onda junto."""

    def __init__(self, caminho, taxa=TAXA):
        self.caminho = caminho
        self.taxa = taxa
        self.w = wave.open(caminho, 'wb')
        self.w.setnchannels(1)
        self.w.setsampwidth(2)
        self.w.setframerate(taxa)
        self.quadros = 0
        self.picos = []
        self._p = Picos(taxa)
        self._byte = b''

    def escrever(self, dados):
        dados = self._byte + dados
        if len(dados) % 2:
            self._byte, dados = dados[-1:], dados[:-1]
        else:
            self._byte = b''
        if not dados:
            return []
        self.w.writeframesraw(dados)
        self.quadros += len(dados) // 2
        novos = self._p.alimentar(dados)
        self.picos += novos
        return novos

    def segundos(self):
        return self.quadros / float(self.taxa)

    def fechar(self):
        self.w.close()


def _copiar_quadros(r, w, ini, fim, bloco=TAXA):
    r.setpos(max(0, min(ini, r.getnframes())))
    falta = max(0, min(fim, r.getnframes()) - max(0, ini))
    while falta > 0:
        q = r.readframes(min(bloco, falta))
        if not q:
            break
        w.writeframes(q)
        falta -= len(q) // (r.getsampwidth() * r.getnchannels())


def _novo_wav(caminho, modelo):
    w = wave.open(caminho, 'wb')
    w.setnchannels(modelo.getnchannels())
    w.setsampwidth(modelo.getsampwidth())
    w.setframerate(modelo.getframerate())
    return w


def cortar_wav(origem, destino, ini, fim, manter=True):
    """manter=True: fica só [ini, fim] (Cortar); manter=False: tira [ini, fim] (Apagar). Segundos."""
    with wave.open(origem, 'rb') as r:
        taxa = r.getframerate()
        a, b = sorted((int(round(ini * taxa)), int(round(fim * taxa))))
        w = _novo_wav(destino, r)
        try:
            if manter:
                _copiar_quadros(r, w, a, b)
            else:
                _copiar_quadros(r, w, 0, a)
                _copiar_quadros(r, w, b, r.getnframes())
        finally:
            w.close()
    return destino


def substituir_wav(origem, novo, destino, em):
    """A partir de `em` segundos, o trecho novo toma o lugar do antigo (o resto continua depois)."""
    with wave.open(origem, 'rb') as r, wave.open(novo, 'rb') as n:
        taxa = r.getframerate()
        a = int(round(em * taxa))
        w = _novo_wav(destino, r)
        try:
            _copiar_quadros(r, w, 0, a)
            _copiar_quadros(n, w, 0, n.getnframes())
            _copiar_quadros(r, w, a + n.getnframes(), r.getnframes())
        finally:
            w.close()
    return destino


def cortar_picos(picos, ini, fim, manter=True):
    a, b = sorted((int(round(ini * BINS_POR_SEG)), int(round(fim * BINS_POR_SEG))))
    return list(picos[a:b]) if manter else list(picos[:a]) + list(picos[b:])


def substituir_picos(picos, novos, em):
    a = int(round(em * BINS_POR_SEG))
    base = list(picos[:a])
    base += [0] * (a - len(base))
    return base + list(novos) + list(picos[a + len(novos):])


# ---------------------------------------------------------------- melhorar
FILTRO_MELHORAR = 'highpass=f=80,afftdn=nf=-25,dynaudnorm=f=150:g=15:p=0.9'


def cmd_melhorar(origem, destino):
    if not tem('ffmpeg'):
        return None
    cod = ['-c:a', 'aac', '-b:a', '96k'] if destino.endswith('.m4a') else []
    return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', origem, '-af', FILTRO_MELHORAR,
            '-ac', '1', '-ar', str(TAXA)] + cod + [destino]


def ganho_wav(origem, destino, alvo_db=-1.0, maximo_db=12.0):
    """Sem ffmpeg: um ganho suave (normaliza o pico em -1 dB, no máximo +12 dB)."""
    pico = 1
    with wave.open(origem, 'rb') as r:
        while True:
            q = r.readframes(TAXA)
            if not q:
                break
            a = array.array('h')
            a.frombytes(q)
            pico = max(pico, max(a), -min(a))
    ganho = min(10 ** (maximo_db / 20), (32767 * 10 ** (alvo_db / 20)) / pico)
    with wave.open(origem, 'rb') as r:
        w = _novo_wav(destino, r)
        try:
            while True:
                q = r.readframes(TAXA)
                if not q:
                    break
                a = array.array('h')
                a.frombytes(q)
                w.writeframes(array.array('h', (max(-32768, min(32767, int(s * ganho))) for s in a)).tobytes())
        finally:
            w.close()
    return ganho


def arq_melhorado(g):
    base = os.path.splitext(os.path.basename(g['arquivo']))[0]
    ext = '.m4a' if g['arquivo'].endswith('.m4a') else '.wav'
    return os.path.join(dir_gravacoes(), base + '-melhorada' + ext)


# ---------------------------------------------------------------- captura do microfone
def cmd_captura():
    """O jeito mais leve de ler o microfone como PCM s16 mono 48 kHz na saída padrão.
    pw-record (pipewire-bin, já instalado no Ubuntu 24.04) → parec → ffmpeg -f pulse → arecord."""
    if tem('pw-record'):
        return ['pw-record', '--rate', str(TAXA), '--channels', '1', '--format', 's16',
                '-P', '{ media.role=Communication node.description="Gravador" }', '-']
    if tem('parec'):
        return ['parec', '--raw', '--format=s16le', f'--rate={TAXA}', '--channels=1', '--client-name=Gravador']
    if tem('ffmpeg'):
        return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'pulse', '-i', 'default',
                '-ac', '1', '-ar', str(TAXA), '-f', 's16le', '-']
    if tem('arecord'):
        return ['arecord', '-q', '-t', 'raw', '-f', 'S16_LE', '-c', '1', '-r', str(TAXA)]
    return None


def tem_microfone():
    """True/False se dá para saber (há alguma fonte de áudio que não seja monitor); None se não dá."""
    if tem('pw-dump'):
        try:
            r = subprocess.run(['pw-dump'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4)
            if r.returncode != 0:
                raise ValueError('pw-dump falhou')
            nos = json.loads(r.stdout.decode(errors='replace') or '[]')
            for n in nos:
                props = ((n.get('info') or {}).get('props') or {})
                if str(props.get('media.class', '')).startswith('Audio/Source'):
                    return True
            return False
        except (subprocess.SubprocessError, ValueError, OSError):
            pass
    if tem('pactl'):
        try:
            r = subprocess.run(['pactl', 'list', 'short', 'sources'], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=4)
            if r.returncode != 0:
                return None
            linhas = [x for x in r.stdout.decode(errors='replace').splitlines() if x.strip()]
            return any('.monitor' not in x for x in linhas)
        except (subprocess.SubprocessError, OSError):
            pass
    return None


# ---------------------------------------------------------------- textos
def fmt_lista(seg):
    """Duração na lista: 0:07, 12:30, 1:02:03."""
    s = int(round(max(0, seg or 0)))
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s // 60}:{s % 60:02d}'


def fmt_preciso(seg):
    """Tempo grande do detalhe: 00:07,42 (com hora quando passa de uma)."""
    seg = max(0.0, seg or 0.0)
    cs = int(seg * 100) % 100
    s = int(seg)
    if s >= 3600:
        return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d},{cs:02d}'
    return f'{s // 60:02d}:{s % 60:02d},{cs:02d}'


def fmt_data_lista(iso, ref=None):
    """Hoje → '14:05'; ontem → 'Ontem'; na semana → dia da semana; senão '24 de dez. de 2026'."""
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ''
    ref = ref or agora()
    dias = (ref.date() - d.date()).days
    if dias == 0:
        return d.strftime('%H:%M')
    if dias == 1:
        return 'Ontem'
    if 1 < dias < 7:
        return SEMANA[d.weekday()]
    return f'{d.day} de {MESES_CURTOS[d.month - 1]} de {d.year}'


def fmt_data_longa(iso):
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ''
    return f'{d.day} de {MESES[d.month - 1]} de {d.year} às {d:%H:%M}'


def nome_seguro(titulo):
    t = re.sub(r'[/\\\x00-\x1f:*?"<>|]+', ' ', titulo or '').strip(' .')
    return re.sub(r'\s+', ' ', t)[:120] or TITULO_NOVO


def _atomico(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(caminho), prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def para_lixeira(caminho):
    """Apagar de vez = mandar para a Lixeira do sistema (regra da casa); sem ela, apaga."""
    if not os.path.exists(caminho):
        return True
    for cmd in (['kioclient5', 'move', caminho, 'trash:/'], ['gio', 'trash', caminho]):
        if tem(cmd[0]):
            try:
                if subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20) == 0 \
                        and not os.path.exists(caminho):
                    return True
            except (subprocess.SubprocessError, OSError):
                pass
    try:
        os.remove(caminho)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- índice
class Indice:
    """indice.json: {versao, contador, pastas: [{id, nome}], gravacoes: [{id, titulo, arquivo, criada, duracao,
    pasta, favorita, melhorada, apagada}]}. `arquivo` é relativo à pasta de dados."""

    def __init__(self):
        self.arq = os.path.join(dir_dados(), 'indice.json')
        self.contador = 0
        self.pastas = []
        self.gravacoes = []
        self.carregar()

    # ---------- disco
    def carregar(self):
        try:
            with open(self.arq, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        self.contador = int(d.get('contador', 0) or 0)
        self.pastas = [p for p in d.get('pastas', []) if isinstance(p, dict) and p.get('id')]
        self.gravacoes = [g for g in d.get('gravacoes', []) if isinstance(g, dict) and g.get('id')]
        for g in self.gravacoes:
            g.setdefault('titulo', TITULO_NOVO)
            g.setdefault('duracao', 0.0)
            g.setdefault('pasta', None)
            g.setdefault('favorita', False)
            g.setdefault('melhorada', False)
            g.setdefault('apagada', None)
        return self

    def salvar(self):
        d = {'versao': 1, 'contador': self.contador, 'pastas': self.pastas, 'gravacoes': self.gravacoes}
        _atomico(self.arq, json.dumps(d, ensure_ascii=False, indent=1).encode('utf-8'))

    def assinatura(self):
        try:
            st = os.stat(self.arq)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    # ---------- consulta
    def obter(self, ident):
        return next((g for g in self.gravacoes if g['id'] == ident), None)

    def caminho(self, g):
        return os.path.join(dir_dados(), g['arquivo'])

    def caminho_tocar(self, g):
        """O arquivo que toca: o melhorado, se ligado e pronto; senão o original."""
        if g.get('melhorada'):
            m = arq_melhorado(dict(g, arquivo=self.caminho(g)))
            if os.path.isfile(m):
                return m
        return self.caminho(g)

    def lista(self, onde='todas', busca=''):
        """onde: 'todas' | 'favoritas' | 'apagadas' | id de pasta. Mais novas primeiro."""
        b = (busca or '').strip().lower()
        if onde == 'apagadas':
            r = [g for g in self.gravacoes if g.get('apagada')]
            r.sort(key=lambda g: g['apagada'], reverse=True)
        else:
            r = [g for g in self.gravacoes if not g.get('apagada')]
            if onde == 'favoritas':
                r = [g for g in r if g.get('favorita')]
            elif onde not in ('todas', None):
                r = [g for g in r if g.get('pasta') == onde]
            r.sort(key=lambda g: g.get('criada', ''), reverse=True)
        if b:
            r = [g for g in r if b in g.get('titulo', '').lower()]
        return r

    def contagem(self, onde):
        return len(self.lista(onde))

    # ---------- criar
    def proximo_titulo(self):
        """'Nova Gravação', depois 'Nova Gravação 2', 3… (como o Memos de Voz sem localização)."""
        n = self.contador + 1
        return TITULO_NOVO if n == 1 else f'{TITULO_NOVO} {n}'

    def nova(self, pasta=None, ext=None, titulo=None):
        g = {'id': uuid.uuid4().hex[:12], 'titulo': titulo or self.proximo_titulo(),
             'criada': agora().isoformat(timespec='seconds'), 'duracao': 0.0, 'pasta': pasta,
             'favorita': False, 'melhorada': False, 'apagada': None}
        g['arquivo'] = os.path.join('gravacoes', g['id'] + (ext or extensao_preferida()))
        self.contador += 1
        return g

    def adicionar(self, g):
        self.gravacoes.append(g)
        self.salvar()
        return g

    def importar(self, caminho, titulo=None, pasta=None):
        """Copia um arquivo de áudio para dentro (soltar na janela)."""
        ext = os.path.splitext(caminho)[1].lower() or '.m4a'
        g = self.nova(pasta=pasta, ext=ext, titulo=titulo or os.path.splitext(os.path.basename(caminho))[0])
        destino = self.caminho(g)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.copyfile(caminho, destino)
        g['duracao'] = round(duracao(destino), 3)
        gravar_onda(g['id'], picos_de_arquivo(destino))
        return self.adicionar(g)

    # ---------- mudar
    def renomear(self, ident, titulo):
        g = self.obter(ident)
        t = re.sub(r'\s+', ' ', (titulo or '').replace('\n', ' ')).strip()
        if g and t and t != g['titulo']:
            g['titulo'] = t[:200]
            self.salvar()
            return True
        return False

    def favoritar(self, ident, sim=None):
        g = self.obter(ident)
        if g:
            g['favorita'] = (not g.get('favorita')) if sim is None else bool(sim)
            self.salvar()
        return bool(g and g['favorita'])

    def mover(self, ident, pasta):
        g = self.obter(ident)
        if g and (pasta is None or any(p['id'] == pasta for p in self.pastas)):
            g['pasta'] = pasta
            self.salvar()
            return True
        return False

    def duplicar(self, ident):
        g = self.obter(ident)
        if not g:
            return None
        n = dict(g, id=uuid.uuid4().hex[:12], titulo=g['titulo'] + ' (cópia)', melhorada=False, apagada=None,
                 criada=agora().isoformat(timespec='seconds'))
        n['arquivo'] = os.path.join('gravacoes', n['id'] + os.path.splitext(g['arquivo'])[1])
        shutil.copyfile(self.caminho(g), self.caminho(n))
        p = ler_onda(g['id'])
        if p is not None:
            gravar_onda(n['id'], p)
        return self.adicionar(n)

    # ---------- apagar
    def apagar(self, ident):
        """Vai para Apagadas Recentemente (nada sai do disco)."""
        g = self.obter(ident)
        if g and not g.get('apagada'):
            g['apagada'] = agora().isoformat(timespec='seconds')
            self.salvar()
            return True
        return False

    def recuperar(self, ident):
        g = self.obter(ident)
        if g and g.get('apagada'):
            g['apagada'] = None
            if g.get('pasta') and not any(p['id'] == g['pasta'] for p in self.pastas):
                g['pasta'] = None
            self.salvar()
            return True
        return False

    def dias_restantes(self, g, ref=None):
        try:
            d = datetime.fromisoformat(g['apagada'])
        except (TypeError, ValueError, KeyError):
            return DIAS_APAGADAS
        resta = d + timedelta(days=DIAS_APAGADAS) - (ref or agora())
        return max(0, math.ceil(resta.total_seconds() / 86400))

    def apagar_de_vez(self, ident):
        """Só para quem já está em Apagadas Recentemente (o app pede confirmação). Arquivos vão para a Lixeira."""
        g = self.obter(ident)
        if not g or not g.get('apagada'):
            return False
        for c in (self.caminho(g), arq_melhorado(dict(g, arquivo=self.caminho(g)))):
            para_lixeira(c)
        try:
            os.remove(arq_onda(g['id']))
        except OSError:
            pass
        self.gravacoes.remove(g)
        self.salvar()
        return True

    def limpar_expiradas(self, ref=None):
        """Depois de 30 dias em Apagadas Recentemente, a gravação some (como no Mac)."""
        ref = ref or agora()
        fora = [g['id'] for g in self.gravacoes if g.get('apagada') and self.dias_restantes(g, ref) <= 0]
        for i in fora:
            self.apagar_de_vez(i)
        return fora

    # ---------- pastas
    def nova_pasta(self, nome='Nova Pasta'):
        base, k = (nome or 'Nova Pasta').strip() or 'Nova Pasta', 2
        nomes = {p['nome'] for p in self.pastas}
        n = base
        while n in nomes:
            n, k = f'{base} {k}', k + 1
        p = {'id': 'p' + uuid.uuid4().hex[:8], 'nome': n}
        self.pastas.append(p)
        self.salvar()
        return p

    def renomear_pasta(self, pid, nome):
        p = next((p for p in self.pastas if p['id'] == pid), None)
        if p and (nome or '').strip():
            p['nome'] = nome.strip()[:120]
            self.salvar()
            return True
        return False

    def apagar_pasta(self, pid):
        """As gravações da pasta vão para Apagadas Recentemente (como no Mac)."""
        p = next((p for p in self.pastas if p['id'] == pid), None)
        if not p:
            return False
        quando = agora().isoformat(timespec='seconds')
        for g in self.gravacoes:
            if g.get('pasta') == pid:
                g['pasta'] = None
                g['apagada'] = g.get('apagada') or quando
        self.pastas.remove(p)
        self.salvar()
        return True

    # ---------- exportar
    def exportar(self, ident, pasta):
        """Salva uma cópia com o nome da gravação ('Reunião.m4a'; se existir, 'Reunião 2.m4a')."""
        g = self.obter(ident)
        if not g:
            return None
        origem = self.caminho_tocar(g)
        ext = os.path.splitext(origem)[1]
        base = nome_seguro(g['titulo'])
        destino, k = os.path.join(pasta, base + ext), 2
        while os.path.exists(destino):
            destino, k = os.path.join(pasta, f'{base} {k}{ext}'), k + 1
        os.makedirs(pasta, exist_ok=True)
        shutil.copyfile(origem, destino)
        try:
            t = datetime.fromisoformat(g['criada']).timestamp()
            os.utime(destino, (time.time(), t))
        except (KeyError, ValueError, OSError):
            pass
        return destino


# ---------------------------------------------------------------- microfone de mentira
class FalaSintetica:
    """Sinal parecido com fala (sílabas com pausas, às vezes uma pausa longa), para testes e capturas.
    Determinístico pela semente; nunca toca no microfone de verdade."""

    def __init__(self, semente=7, taxa=TAXA):
        import random
        self.r = random.Random(semente)
        self.taxa = taxa
        self.fase = 0.0
        self.n = 0
        self._novo_trecho()

    def _novo_trecho(self):
        r = self.r
        if r.random() < 0.36:
            self.som, dur = False, r.choice((0.08, 0.14, 0.2, 0.3, 1.4 if r.random() < 0.25 else 0.22))
        else:
            self.som, dur = True, r.uniform(0.1, 0.32)
        self.tam = max(1, int(dur * self.taxa))
        self.k = 0
        self.f = r.uniform(120, 260)
        self.amp = 10 ** r.uniform(-1.5, -0.08)       # de -30 dB a -1,6 dB, como sílabas fortes e fracas
        self.ataque = r.uniform(0.15, 0.5)

    def ler(self, n):
        a = array.array('h', bytes(2 * n))
        for i in range(n):
            if self.k >= self.tam:
                self._novo_trecho()
            if self.som:
                x = self.k / self.tam
                env = (x / self.ataque) if x < self.ataque else (1 - x) / (1 - self.ataque)
                env = env * env * (0.75 + 0.25 * math.sin(self.k * 0.0021))
                self.fase += 2 * math.pi * self.f / self.taxa
                v = self.amp * env * (0.7 * math.sin(self.fase) + 0.3 * math.sin(2.7 * self.fase))
            else:
                v = 0.004 * math.sin(self.n * 0.37)
            a[i] = int(max(-1.0, min(1.0, v)) * 32000)
            self.k += 1
            self.n += 1
        if sys.byteorder == 'big':
            a.byteswap()
        return a.tobytes()


if __name__ == '__main__':
    # `gravador_dados.py --picos arquivo` → forma de onda (para depurar)
    if len(sys.argv) > 2 and sys.argv[1] == '--picos':
        print(len(picos_de_arquivo(sys.argv[2])), 'picos')
    else:
        print(dir_dados(), extensao_preferida(), cmd_captura())
