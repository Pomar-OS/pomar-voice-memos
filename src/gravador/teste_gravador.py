#!/usr/bin/env python3
"""Testes do Gravador, sem tela (offscreen), com HOME falso, microfone falso (fala sintética) e tocador falso.
Nunca grava do microfone de verdade nem mexe no volume: pw-record, parec, arecord, pactl, wpctl e pw-dump são
trocados por programas falsos que só registram a chamada (e o teste falha se algum for chamado sem querer).
Uso: python3 teste_gravador.py [caminho/do/gravador]     SO=trecho filtra os casos."""
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import traceback
import wave
from datetime import datetime, timedelta
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['MACBOOK_APARENCIA'] = 'claro'
os.environ['POMAR_GRAVADOR_FONTE'] = 'falsa'
os.environ['POMAR_GRAVADOR_SEM_DIALOGO'] = '1'
BASE = Path(tempfile.mkdtemp(prefix='teste-gravador-'))
os.environ['HOME'] = str(BASE)
os.environ['XDG_CONFIG_HOME'] = str(BASE / 'config')
os.environ['XDG_DATA_HOME'] = str(BASE / 'dados')
os.environ['XDG_CACHE_HOME'] = str(BASE / 'cache')
os.environ['POMAR_GRAVADOR_DADOS'] = str(BASE / 'gravador')
# programas de áudio falsos: registram e falham (nenhum microfone ou volume de verdade)
FALSOS = BASE / 'bin'
FALSOS.mkdir()
LOG = BASE / 'audio-real.log'
for nome in ('pw-record', 'pw-cat', 'parec', 'arecord', 'pactl', 'wpctl', 'pw-dump', 'amixer', 'kioclient5',
             'gio', 'arquivos', 'xdg-open'):
    f = FALSOS / nome
    f.write_text(f'#!/bin/sh\necho "{nome} $*" >> "{LOG}"\nexit 1\n')
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
os.environ['PATH'] = f'{FALSOS}:{os.environ.get("PATH", "")}'
AQUI = Path(__file__).resolve().parent
APP = Path(sys.argv[1] if len(sys.argv) > 1 else AQUI / 'gravador.py')
for p in (str(AQUI), '/usr/local/share/pomar/gravador'):
    if os.path.isfile(os.path.join(p, 'gravador_dados.py')):
        sys.path.insert(0, p)
        break
import gravador_dados as D     # noqa: E402

TEM_FFMPEG = bool(shutil.which('ffmpeg'))
casos = []


def caso(f):
    casos.append(f)
    return f


def igual(a, b, msg=''):
    assert a == b, f'{msg} esperado {b!r}, veio {a!r}'


def limpar():
    shutil.rmtree(BASE / 'gravador', ignore_errors=True)


def wav_falso(caminho, seg=2.0, semente=3, silencio_no_meio=0.0):
    esc = D.EscritorWav(str(caminho))
    ger = D.FalaSintetica(semente)
    n = int(seg * D.TAXA)
    meio = int(n / 2)
    esc.escrever(ger.ler(meio))
    if silencio_no_meio:
        esc.escrever(bytes(2 * int(silencio_no_meio * D.TAXA)))
    esc.escrever(ger.ler(n - meio))
    esc.fechar()
    return esc


def seno_wav(caminho, seg=1.0, freq=440, amp=0.5):
    import array
    import math
    a = array.array('h', (int(amp * 32767 * math.sin(2 * math.pi * freq * k / D.TAXA))
                          for k in range(int(seg * D.TAXA))))
    with wave.open(str(caminho), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(D.TAXA)
        w.writeframes(a.tobytes())


_app = None
_mod = None


def modulo():
    global _app, _mod
    from PyQt5.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    if _mod is None:
        loader = SourceFileLoader('gravador_app', str(APP))
        _mod = module_from_spec(spec_from_loader('gravador_app', loader))
        loader.exec_module(_mod)
    return _app, _mod


def esperar(cond, t=5.0):
    app, _m = modulo()
    fim = time.time() + t
    while time.time() < fim:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(cond())


def tocador_falso():
    from PyQt5.QtCore import QObject, pyqtSignal

    class TocadorFalso(QObject):
        tocando = pyqtSignal(bool)
        terminou = pyqtSignal()
        erro = pyqtSignal(str)

        def __init__(self):
            super().__init__()
            self.aberto, self.pos, self.vel, self.log, self.ativo = None, 0.0, 1.0, [], False

        def abrir(self, c):
            self.aberto = c
            self.log.append(('abrir', c))

        def tocar(self):
            self.ativo = True
            self.log.append(('tocar', self.pos))

        def pausar(self):
            self.ativo = False

        def parar(self):
            self.ativo = False

        def ir(self, s):
            self.pos = s
            self.log.append(('ir', round(s, 3)))

        def posicao(self):
            return self.pos

        def velocidade(self, v):
            self.vel = v
    return TocadorFalso()


def janela():
    _app, m = modulo()
    t = tocador_falso()
    j = m.Gravador(tocador=t, classe_fonte=m.FonteFalsa)
    return j, t, m


def gravar(j, seg=1.0):
    assert j.nova_gravacao(), 'não começou a gravar'
    assert esperar(lambda: j.sessao and j.sessao.segundos() >= seg, seg + 4), 'a fonte falsa não mandou som'
    g = j.concluir_gravacao()
    assert g, 'a gravação não foi concluída'
    esperar(lambda: not j.trabalhos, 20)
    return g


# ---------------------------------------------------------------- dados
@caso
def forma_de_onda_em_decibeis():
    igual(D.nivel(0), 0)
    igual(D.nivel(32768), 255)
    assert 100 < D.nivel(32768 * 0.05) < 160, D.nivel(32768 * 0.05)
    import array
    a = array.array('h', [0] * 960 + [16000] * 960 + [-32000] * 480 + [0] * 480 + [0] * 100)
    p = D.picos_de_pcm(a.tobytes())
    igual(len(p), 3, 'um pico a cada 20 ms (960 amostras)')
    igual(p[0], 0)
    assert p[2] > p[1] > 200, p
    # em pedaços dá o mesmo que de uma vez (bytes ímpares também)
    pk = D.Picos()
    b = a.tobytes()
    r = []
    for k in range(0, len(b), 777):
        r += pk.alimentar(b[k:k + 777])
    igual(r, p, 'em pedaços')


@caso
def onda_de_um_wav_e_silencios():
    limpar()
    arq = BASE / 'fala.wav'
    wav_falso(arq, seg=4, silencio_no_meio=2.0)
    p = D.picos_de_wav(str(arq))
    igual(len(p), 300, '6 s → 300 picos')
    sil = D.silencios(p)
    assert any(a <= 2.2 and b >= 3.8 for a, b in sil), sil
    D.gravar_onda('x1', p)
    igual(D.ler_onda('x1'), p)
    igual(D.ler_onda('nao-existe'), None)
    if TEM_FFMPEG:
        m4a = BASE / 'fala.m4a'
        D.codificar(str(arq), str(m4a))
        q = D.picos_de_arquivo(str(m4a))
        assert abs(len(q) - 300) < 6, len(q)
        assert abs(D.duracao(str(m4a)) - 6) < 0.15


@caso
def indice_grava_e_le():
    limpar()
    i = D.Indice()
    igual(i.proximo_titulo(), 'Nova Gravação')
    g1 = i.adicionar(i.nova())
    g2 = i.adicionar(i.nova())
    igual(g1['titulo'], 'Nova Gravação')
    igual(g2['titulo'], 'Nova Gravação 2')
    p = i.nova_pasta('Aulas')
    i.mover(g2['id'], p['id'])
    i.favoritar(g1['id'])
    j = D.Indice()
    igual([g['id'] for g in j.gravacoes], [g1['id'], g2['id']])
    igual(j.contador, 2)
    igual(j.obter(g2['id'])['pasta'], p['id'])
    igual([g['id'] for g in j.lista('favoritas')], [g1['id']])
    igual([g['id'] for g in j.lista(p['id'])], [g2['id']])
    igual(j.nova_pasta('Aulas')['nome'], 'Aulas 2')
    # índice corrompido não derruba o app
    Path(j.arq).write_text('{isto não é json')
    igual(D.Indice().gravacoes, [])
    assert not list(Path(j.arq).parent.glob('.tmp-*')), 'sobrou arquivo temporário'


@caso
def renomear_e_buscar():
    limpar()
    i = D.Indice()
    g = i.adicionar(i.nova())
    assert i.renomear(g['id'], '  Reunião   de\nsegunda ')
    igual(D.Indice().obter(g['id'])['titulo'], 'Reunião de segunda')
    assert not i.renomear(g['id'], '   '), 'nome vazio não vale'
    igual(len(i.lista('todas', 'reuni')), 1)
    igual(len(i.lista('todas', 'xyz')), 0)


@caso
def apagadas_recentemente_com_prazo():
    limpar()
    i = D.Indice()
    g = i.adicionar(i.nova())
    arq = Path(i.caminho(g))
    arq.parent.mkdir(parents=True, exist_ok=True)
    seno_wav(arq.with_suffix('.wav'))
    g['arquivo'] = os.path.relpath(str(arq.with_suffix('.wav')), D.dir_dados())
    i.salvar()
    original = D.agora
    try:
        t0 = datetime(2026, 12, 1, 10, 0)
        D.agora = lambda: t0
        assert i.apagar(g['id'])
        assert arq.with_suffix('.wav').exists(), 'apagar não tira o arquivo do disco'
        igual(i.lista('todas'), [])
        igual(len(i.lista('apagadas')), 1)
        igual(i.dias_restantes(g), 30)
        igual(i.dias_restantes(g, t0 + timedelta(days=29, hours=1)), 1)
        assert i.recuperar(g['id'])
        igual(len(i.lista('todas')), 1)
        i.apagar(g['id'])
        igual(i.limpar_expiradas(t0 + timedelta(days=29)), [], 'ainda no prazo')
        igual(i.limpar_expiradas(t0 + timedelta(days=30, minutes=1)), [g['id']])
        igual(D.Indice().gravacoes, [])
        assert (BASE / 'audio-real.log').read_text().count('kioclient5 move') >= 1, 'não tentou a Lixeira'
    finally:
        D.agora = original


@caso
def apagar_de_vez_so_das_apagadas():
    limpar()
    i = D.Indice()
    g = i.adicionar(i.nova())
    assert not i.apagar_de_vez(g['id']), 'apagar de vez sem passar por Apagadas Recentemente'
    igual(len(i.gravacoes), 1)


@caso
def apagar_pasta_leva_gravacoes_para_apagadas():
    limpar()
    i = D.Indice()
    p = i.nova_pasta('Trabalho')
    g = i.adicionar(i.nova(pasta=p['id']))
    i.apagar_pasta(p['id'])
    igual(i.pastas, [])
    assert i.obter(g['id'])['apagada']
    i.recuperar(g['id'])
    igual(i.obter(g['id'])['pasta'], None)


@caso
def cortar_apagar_e_substituir_trechos():
    a = BASE / 'a.wav'
    seno_wav(a, seg=3.0)
    D.cortar_wav(str(a), str(BASE / 'm.wav'), 0.5, 1.5, manter=True)
    assert abs(D.duracao(str(BASE / 'm.wav')) - 1.0) < 0.001
    D.cortar_wav(str(a), str(BASE / 't.wav'), 1.5, 0.5, manter=False)
    assert abs(D.duracao(str(BASE / 't.wav')) - 2.0) < 0.001
    n = BASE / 'n.wav'
    seno_wav(n, seg=1.0, amp=0.0)
    D.substituir_wav(str(a), str(n), str(BASE / 's.wav'), 1.0)
    igual(round(D.duracao(str(BASE / 's.wav')), 3), 3.0, 'substituir no meio mantém a duração')
    p = D.picos_de_wav(str(BASE / 's.wav'))
    assert max(p[55:95]) == 0 and min(p[:45]) > 200 and min(p[105:]) > 200, 'o trecho novo não entrou no lugar'
    D.substituir_wav(str(a), str(n), str(BASE / 's2.wav'), 2.5)
    igual(round(D.duracao(str(BASE / 's2.wav')), 3), 3.5, 'substituir no fim estende')
    pk = list(range(150))
    igual(D.cortar_picos(pk, 0.5, 1.5), list(range(25, 75)))
    igual(len(D.cortar_picos(pk, 0.5, 1.5, False)), 100)
    igual(D.substituir_picos(pk, [0] * 10, 1.0)[45:65], list(range(45, 50)) + [0] * 10 + list(range(60, 65)))


@caso
def exportar_com_o_nome_da_gravacao():
    limpar()
    i = D.Indice()
    g = i.nova(ext='.wav', titulo='Reunião: plano/2027')
    Path(i.caminho(g)).parent.mkdir(parents=True, exist_ok=True)
    seno_wav(i.caminho(g))
    i.adicionar(g)
    dest = BASE / 'Exportadas'
    a = i.exportar(g['id'], str(dest))
    b = i.exportar(g['id'], str(dest))
    igual(os.path.basename(a), 'Reunião plano 2027.wav')
    igual(os.path.basename(b), 'Reunião plano 2027 2.wav')
    igual(Path(a).read_bytes(), Path(i.caminho(g)).read_bytes())


@caso
def melhorar_sem_e_com_ffmpeg():
    a = BASE / 'baixo.wav'
    seno_wav(a, seg=0.5, amp=0.1)
    ganho = D.ganho_wav(str(a), str(BASE / 'alto.wav'))
    assert 3.5 < ganho <= 4.0 + 1e-6, ganho
    p = D.picos_de_wav(str(BASE / 'alto.wav'))
    assert max(p) > max(D.picos_de_wav(str(a))), 'não aumentou'
    cmd = D.cmd_melhorar('x.m4a', 'y.m4a')
    if TEM_FFMPEG:
        assert 'afftdn' in ' '.join(cmd) and 'dynaudnorm' in ' '.join(cmd)
    else:
        igual(cmd, None)


@caso
def textos_de_data_e_tempo():
    igual(D.fmt_lista(7.4), '0:07')
    igual(D.fmt_lista(3723), '1:02:03')
    igual(D.fmt_preciso(7.42), '00:07,42')
    ref = datetime(2026, 12, 24, 15, 0)
    igual(D.fmt_data_lista('2026-12-24T09:05:00', ref), '09:05')
    igual(D.fmt_data_lista('2026-12-23T09:05:00', ref), 'Ontem')
    igual(D.fmt_data_lista('2026-12-21T09:05:00', ref), 'segunda-feira')
    igual(D.fmt_data_lista('2026-11-02T09:05:00', ref), '2 de nov. de 2026')
    igual(D.fmt_data_longa('2026-12-24T09:05:00'), '24 de dezembro de 2026 às 09:05')


@caso
def captura_escolhe_o_programa_mais_leve():
    cmd = D.cmd_captura()
    igual(cmd[0], 'pw-record', 'com pw-record no PATH (o falso)')
    assert '--channels' in cmd and cmd[-1] == '-'
    igual(D.tem_microfone(), None, 'pw-dump e pactl falsos falham → não sabe')


# ---------------------------------------------------------------- janela
@caso
def janela_monta_claro_e_escuro():
    limpar()
    for tema in ('claro', 'escuro'):
        os.environ['MACBOOK_APARENCIA'] = tema
        j, _t, m = janela()
        igual(j.escuro, tema == 'escuro')
        igual([j.lateral.item(k).text() for k in range(j.lateral.count())],
              ['Todas as Gravações', 'Apagadas Recentemente'])
        assert j.vazio_lista.isVisibleTo(j), 'lista vazia deveria mostrar o convite para gravar'
        assert (j.onda.cores.fundo.lightness() < 60) == (tema == 'escuro')
        j.resize(1000, 620)
        j.grab()
        j.close()
    os.environ['MACBOOK_APARENCIA'] = 'claro'


@caso
def atalhos_do_mac():
    j, _t, _m = janela()
    atalhos = {a.shortcut().toString(): a.text() for a in j.actions() if not a.shortcut().isEmpty()}
    for k in ('Ctrl+N', 'Space', 'Ctrl+Backspace', 'Ctrl+Right', 'Ctrl+Left', 'Ctrl+F', 'Ctrl+Shift+N'):
        assert k in atalhos, f'falta {k}'
    j.close()


@caso
def gravar_com_microfone_falso():
    limpar()
    j, t, m = janela()
    g = gravar(j, 1.2)
    igual(g['titulo'], 'Nova Gravação')
    assert g['duracao'] >= 1.2, g['duracao']
    arq = j.indice.caminho(g)
    igual(os.path.splitext(arq)[1], '.m4a' if TEM_FFMPEG else '.wav')
    assert os.path.getsize(arq) > 1000
    assert len(D.ler_onda(g['id'])) >= 60
    igual(j.atual, g['id'], 'a gravação nova fica selecionada')
    igual(j.lista.count(), 1)
    assert not os.listdir(D.dir_temp()), 'sobrou WAV temporário'
    g2 = gravar(j, 0.5)
    igual(g2['titulo'], 'Nova Gravação 2')
    igual(j.lista.item(0).data(m.PAPEL_ID), g2['id'], 'a mais nova primeiro')
    igual(D.Indice().contador, 2)
    j.close()


@caso
def pausar_retomar_e_tempo_ao_vivo():
    limpar()
    j, _t, _m = janela()
    j.nova_gravacao()
    assert j.onda.modo == 'gravar' and j.ctl.currentWidget() is j.p_gravar
    assert j.b_gravar.gravando
    esperar(lambda: j.sessao.segundos() >= 0.4, 3)
    j.espaco()                              # Espaço pausa a gravação
    assert j.sessao.pausada
    s = j.sessao.segundos()
    esperar(lambda: False, 0.4)
    igual(j.sessao.segundos(), s, 'pausada não grava')
    j.espaco()
    esperar(lambda: j.sessao.segundos() > s + 0.2, 3)
    assert j.tempo.txt != '00:00,00' and j.tempo.vermelho
    assert len(j.onda.picos) > 20, 'onda ao vivo vazia'
    j.concluir_gravacao()
    esperar(lambda: not j.trabalhos, 20)
    assert j.onda.modo == 'tocar' and not j.b_gravar.gravando
    j.close()


@caso
def sem_microfone_mensagem_amigavel():
    limpar()
    _app, m = modulo()
    t = tocador_falso()
    original = m.D.tem_microfone
    try:
        m.D.tem_microfone = lambda: False
        j = m.Gravador(tocador=t, classe_fonte=m.FonteMicrofone)
        assert not j.nova_gravacao()
        assert j.avisos and 'microfone' in j.avisos[-1][0].lower(), j.avisos
        igual(j.indice.gravacoes, [])
        j.close()
    finally:
        m.D.tem_microfone = original
    # microfone mudo: nenhum dado chega → aviso e nada fica pela metade
    from PyQt5.QtCore import QObject, pyqtSignal

    class Muda(QObject):
        dados = pyqtSignal(bytes)
        erro = pyqtSignal(str)

        def __init__(self, pai=None):
            super().__init__(pai)

        def iniciar(self):
            return True

        def parar(self):
            pass
    os.environ['POMAR_GRAVADOR_ESPERA'] = '300'
    try:
        j = m.Gravador(tocador=t, classe_fonte=Muda)
        assert j.nova_gravacao()
        assert esperar(lambda: j.sessao is None, 3), 'não desistiu do microfone mudo'
        assert 'não está respondendo' in j.avisos[-1][0], j.avisos
        igual(j.indice.lista('todas'), [])
        assert not os.listdir(D.dir_temp())
        j.close()
    finally:
        del os.environ['POMAR_GRAVADOR_ESPERA']


@caso
def tocar_pular_velocidade_e_silencio():
    limpar()
    j, t, _m = janela()
    g = gravar(j, 1.0)
    j.tocar_pausar()
    assert j.tocando and t.ativo and j.b_tocar.nome == 'pausa'
    t.pos = 0.5
    j._tique()
    igual(j.onda.pos, 0.5)
    j.tocar_pausar()
    assert not j.tocando
    j.pular_seg(15)
    igual(j.onda.pos, j.dur, '+15 s para no fim')
    j.pular_seg(-15)
    igual(j.onda.pos, 0.0)
    j.definir_velocidade(1.5)
    igual(t.vel, 1.5)
    j.definir_velocidade(9)
    igual(t.vel, 2.0, 'velocidade máxima 2×')
    igual(json.loads((BASE / 'config' / 'macbook-gravador.json').read_text())['velocidade'], 2.0)
    j.definir_velocidade(1.0)
    # Pular Silêncio: dentro de um silêncio a agulha salta para o fim dele
    j.silencios = [(0.2, 0.6)]
    j.definir_pular(True)
    j.tocar_pausar()
    t.pos = 0.3
    j._tique()
    igual(t.pos, 0.6)
    j.tocar_pausar()
    j.definir_pular(False)
    j.close()
    assert g


@caso
def renomear_com_duplo_clique():
    limpar()
    j, _t, m = janela()
    j.show()
    g = gravar(j, 0.3)
    it = j.lista.item(0)
    j.renomear_na_lista(it)
    from PyQt5.QtWidgets import QLineEdit
    eds = [e for e in j.lista.findChildren(QLineEdit) if e.objectName() == 'renomear' and e.isVisible()]
    assert eds, 'o editor no lugar do título não abriu'
    eds[0].setText('Ideia nova')
    from PyQt5.QtTest import QTest
    from PyQt5.QtCore import Qt
    QTest.keyClick(eds[0], Qt.Key_Return)
    esperar(lambda: D.Indice().obter(g['id'])['titulo'] == 'Ideia nova', 2)
    igual(D.Indice().obter(g['id'])['titulo'], 'Ideia nova')
    igual(j.titulo.rot.text(), 'Ideia nova')
    j.titulo.editar()
    j.titulo.ed.setText('Pelo título grande')
    j.titulo._fim()
    igual(D.Indice().obter(g['id'])['titulo'], 'Pelo título grande')
    j.close()


@caso
def apagar_recuperar_e_apagar_de_vez_na_janela():
    limpar()
    j, _t, _m = janela()
    g = gravar(j, 0.3)
    assert j.apagar_atual()
    igual(j.lista.count(), 0)
    j.escolher_lugar('apagadas')
    igual(j.lista.count(), 1)
    assert j.aviso.isVisibleTo(j) and '30 dias' in j.aviso.text(), j.aviso.text()
    assert j.b_recuperar.isVisibleTo(j) and not j.b_editar.isVisibleTo(j)
    assert j.recuperar_atual()
    j.escolher_lugar('todas')
    igual(j.lista.count(), 1)
    j.apagar_atual()
    j.escolher_lugar('apagadas')
    os.environ['POMAR_GRAVADOR_RESPOSTA'] = 'nao'
    assert not j.apagar_atual(), 'apagou de vez sem confirmação'
    igual(len(j.indice.gravacoes), 1)
    os.environ['POMAR_GRAVADOR_RESPOSTA'] = 'sim'
    assert j.apagar_atual()
    os.environ['POMAR_GRAVADOR_RESPOSTA'] = 'nao'
    igual(j.indice.gravacoes, [])
    assert g
    j.close()


@caso
def cortar_e_cancelar_na_janela():
    limpar()
    j, _t, _m = janela()
    g = gravar(j, 2.0)
    dur0 = j.dur
    assert j.entrar_edicao() and j.visao.isVisibleTo(j) and j.ctl.currentWidget() is j.p_editar
    j.entrar_corte()
    igual(j.ctl.currentWidget(), j.p_cortar)
    j.visao.sel = (0.5, 1.5)
    assert j.aplicar_corte(True)
    assert abs(j.dur - 1.0) < 0.05, j.dur
    assert abs(D.Indice().obter(g['id'])['duracao'] - 1.0) < 0.05
    igual(len(D.ler_onda(g['id'])), 50)
    j.cancelar_edicao()
    assert abs(j.dur - dur0) < 0.01, 'Cancelar não desfez o corte'
    assert abs(D.duracao(j.indice.caminho(D.Indice().obter(g['id']))) - dur0) < 0.1
    # Apagar o trecho e Concluído grava de vez
    j.entrar_edicao()
    j.entrar_corte()
    j.visao.sel = (0.0, 0.5)
    assert j.aplicar_corte(False)
    j.concluir_edicao()
    assert not j.editando and not j.visao.isVisibleTo(j)
    assert abs(D.Indice().obter(g['id'])['duracao'] - (dur0 - 0.5)) < 0.06
    assert not [f for f in os.listdir(D.dir_temp())], os.listdir(D.dir_temp())
    arqs = os.listdir(D.dir_gravacoes())
    igual(len(arqs), 1, f'sobrou arquivo antigo: {arqs}')
    j.close()


@caso
def substituir_trecho_na_janela():
    limpar()
    j, _t, _m = janela()
    g = gravar(j, 2.0)
    dur0 = j.dur
    j.entrar_edicao()
    j.buscar(0.5)
    assert j.substituir()
    assert j.onda.modo == 'gravar'
    esperar(lambda: j.sessao.segundos() >= 0.5, 3)
    j.concluir_gravacao()
    assert j.editando and j.onda.modo == 'editar'
    assert abs(j.dur - dur0) < 0.1, (j.dur, dur0)
    j.concluir_edicao()
    assert abs(D.Indice().obter(g['id'])['duracao'] - dur0) < 0.1
    j.close()


@caso
def pastas_favoritas_e_mover():
    limpar()
    j, _t, m = janela()
    g = gravar(j, 0.3)
    p = j.nova_pasta()
    esperar(lambda: False, 0.1)
    if getattr(j, '_ed_pasta', None):
        j._ed_pasta.setText('Aulas')
        j._ed_pasta.editingFinished.emit()
    igual(j.indice.pastas[0]['nome'], 'Aulas')
    j.escolher_lugar('todas')
    j.selecionar(g['id'])
    j._mover_para([g['id']], p['id'])
    j.escolher_lugar(p['id'])
    igual(j.lista.count(), 1)
    j.favoritar()
    assert 'Favoritas' in [j.lateral.item(k).text() for k in range(j.lateral.count())]
    # o arrastar leva o id (para as pastas) e uma cópia com nome (para a Mesa/Arquivos)
    md = j.lista.mimeData([j.lista.item(0)])
    igual(bytes(md.data(m.MIME_INTERNO)).decode(), g['id'])
    u = md.urls()[0].toLocalFile()
    assert os.path.basename(u).startswith('Nova Gravação') and os.path.getsize(u) > 0, u
    j.close()


@caso
def compartilhar_salva_copia():
    limpar()
    j, _t, _m = janela()
    g = gravar(j, 0.3)
    j.renomear(g['id'], 'Para enviar')
    feito = j.salvar_copia(str(BASE / 'Saida' / 'Minha cópia'))
    assert feito and os.path.basename(feito).startswith('Minha cópia.') and os.path.getsize(feito) > 0, feito
    feito = j.mostrar_no_finder()
    assert feito and os.path.basename(feito).startswith('Para enviar') and 'Gravações' in feito
    assert esperar(lambda: LOG.exists() and 'arquivos ' in LOG.read_text(), 3), 'não abriu o app Arquivos'
    j.close()


@caso
def melhorar_na_janela():
    limpar()
    j, t, _m = janela()
    g = gravar(j, 0.6)
    j.alternar_melhorar()
    esperar(lambda: not j.trabalhos, 20)
    g = j.indice.obter(g['id'])
    assert g['melhorada'] and j.b_melhorar.ligado
    m = D.arq_melhorado(dict(g, arquivo=j.indice.caminho(g)))
    assert os.path.isfile(m), m
    igual(t.aberto, m, 'toca a versão melhorada')
    j.alternar_melhorar()
    igual(t.aberto, j.indice.caminho(g))
    j.close()


@caso
def importar_arquivo_solto():
    limpar()
    j, _t, _m = janela()
    a = BASE / 'Ditado.wav'
    seno_wav(a, seg=1.5)
    feitos = j.importar([str(a), str(BASE / 'nao-e-audio.txt')])
    igual(len(feitos), 1)
    igual(feitos[0]['titulo'], 'Ditado')
    assert abs(feitos[0]['duracao'] - 1.5) < 0.01
    j.close()


@caso
def nada_de_audio_de_verdade():
    txt = LOG.read_text() if LOG.exists() else ''
    # só listar fontes (pw-dump, pactl list) é permitido; gravar ou mudar volume, nunca
    for prog in ('pw-record', 'pw-cat', 'parec', 'arecord', 'pactl set', 'wpctl', 'amixer'):
        assert prog + ' ' not in txt, f'chamou {prog}: {txt}'


def main():
    so = os.environ.get('SO', '')
    sel = [c for c in casos if so in c.__name__]
    ok = 0
    for c in sel:
        try:
            c()
            ok += 1
            print(f'OK    gravador: {c.__name__.replace("_", " ")}')
        except Exception as e:
            print(f'FALHA gravador: {c.__name__.replace("_", " ")}\n        → {e}')
            if os.environ.get('DEPURAR'):
                traceback.print_exc()
    print(f'== Gravador: {ok}/{len(sel)} OK')
    shutil.rmtree(BASE, ignore_errors=True)
    return 0 if ok == len(sel) else 1


if __name__ == '__main__':
    sys.exit(main())
