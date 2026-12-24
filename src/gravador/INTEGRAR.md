# Integrar: Gravador (o Memos de Voz do macOS)

Tudo está em `scripts/remote/arquivos/gravador/`. Fora desta pasta nada foi alterado. O nome visível vem do pacote
de marca pela chave **`gravador`** (proposta abaixo); sem a chave, o app usa "Gravador".

## 1. Instalação (75-macos.sh)

Depois de instalar os apps do macOS (antes do bloco "7) Aplica agora na sessão aberta"):

```bash
# Gravador (o Memos de Voz): grava pelo pw-record (PipeWire), salva em AAC (.m4a) pelo ffmpeg, toca pelo QtMultimedia
bash "$ARQ/gravador/instalar.sh" "$DESKTOP_USER" || aviso "Gravador não instalado"
```

No bloco `--remover`:

```bash
  bash "$ARQ/gravador/instalar.sh" --remover || true
```

Pacotes (o `instalar.sh` instala só os que faltam; no Ubuntu 24.04 com a Música já instalada, normalmente nenhum):
`pipewire-bin` (pw-record, já vem com o PipeWire), `ffmpeg` (AAC e Melhorar Gravação),
`python3-pyqt5.qtmultimedia`, `gstreamer1.0-plugins-good`, `gstreamer1.0-libav` (tocar .m4a; os mesmos da Música).
Se preferir instalar pelo 75-macos.sh, acrescente esses nomes à lista de pacotes de lá.

## 2. Marca (marca/pomar/nomes, marca/apple/nomes, comum/marca.py) — não editei

```
# marca/pomar/nomes
gravador=Gravador
gravador.genero=m
palavras.gravador=memos de voz;voice memos;
# marca/apple/nomes
gravador=Memos de Voz
gravador.genero=m
```

E em `comum/marca.py`, `PADRAO`: `'gravador': 'Gravador', 'gravador.genero': 'm', 'palavras.gravador':
'memos de voz;voice memos;'` (o `teste_marca.py` confere que PADRAO = marca/pomar/nomes). O `aplicar-marca.sh` deve
reescrever `Name=` de `macbook-gravador.desktop` como faz com os outros apps de marca (na marca apple:
`Name=Memos de Voz`, `Name[en]=Voice Memos`).

## 3. Apps (macos/launchpad.py) — não editei

No Mac o Memos de Voz não fica na Dock. Nos Apps, pasta **Utilitários**: em `MAPA`,
`'macbook-gravador.desktop': UTILITARIOS,` (junto de `'macbook-captura.desktop': UTILITARIOS`).

## 4. Testes (85-testes.sh)

```bash
teste_app "Gravador"             gravador/teste_gravador.py /usr/local/bin/macbook-gravador
```

O teste roda offscreen com HOME falso, microfone falso (fala sintética) e tocador falso; troca `pw-record`, `parec`,
`arecord`, `pactl`, `wpctl`, `pw-dump`, `amixer`, `kioclient5` e `arquivos` por programas que só registram a chamada,
e falha se algo tentar gravar do microfone ou mudar volume. 27 casos (servidor sem ffmpeg: caminho .wav; VM: .m4a).

Checagens:

```bash
chk "Gravador: pw-record disponível"   "command -v pw-record"
chk "Gravador: ffmpeg disponível (AAC)" "command -v ffmpeg"
```

Capturas (dados de exemplo numa pasta à parte; não tocam nas gravações do usuário):

```bash
  app 49-gravador                env POMAR_GRAVADOR_DADOS=/tmp/gravador-demo macbook-gravador --demo
  app 49b-gravador-gravando      env POMAR_GRAVADOR_DADOS=/tmp/gravador-demo POMAR_GRAVADOR_FONTE=falsa macbook-gravador --demo --nova
```

(`--demo` cria 5 gravações de fala sintética se a pasta estiver vazia; `POMAR_GRAVADOR_FONTE=falsa` grava de um
microfone de mentira. Apagar `/tmp/gravador-demo` depois.)

## 5. docs/DECISOES.md

| Data | Decisão | Motivo |
|---|---|---|
| 2026-12-24 | Gravador próprio (`macbook-gravador`, PyQt5) no lugar de gravadores do GNOME/KDE | O Memos de Voz do Mac: lista + detalhe, onda com agulha no meio, ±15 s, velocidade, Pular Silêncio, Melhorar, Cortar/Substituir e Apagadas Recentemente; nenhum gravador do Linux tem isso com esse visual |
| 2026-12-24 | Captura pelo `pw-record` (pipewire-bin) em PCM pela saída padrão; reservas parec → ffmpeg -f pulse → arecord | O mais leve que já vem no Ubuntu 24.04; o app recebe o PCM, grava o WAV e calcula a onda ao vivo sem outro processo |
| 2026-12-24 | Gravações em AAC (`.m4a`, 96 kb/s, mono 48 kHz) pelo ffmpeg, convertidas ao Concluir e em segundo plano | Mesmo formato do Memos de Voz; abre em qualquer lugar. Sem ffmpeg: .ogg (opusenc/oggenc) ou .wav |
| 2026-12-24 | Reprodução pelo QtMultimedia (GStreamer), o motor da Música | Sem processo externo; velocidade (0,5×–2×) e posição precisas |
| 2026-12-24 | Forma de onda guardada à parte (`ondas/<id>.onda`, 1 byte a cada 20 ms, em dB) | Abre na hora sem decodificar o áudio; Pular Silêncio e Cortar usam a mesma onda |
| 2026-12-24 | Melhorar Gravação = `highpass,afftdn,dynaudnorm` numa cópia; o original não muda | Desligar volta ao original; sem ffmpeg vira um ganho suave (pico em -1 dB, até +12 dB) |
| 2026-12-24 | Edição (Cortar, Apagar trecho, Substituir) em WAV por blocos, com cópia de segurança até Concluído | Não carrega a gravação inteira na memória; Cancelar desfaz tudo |
| 2026-12-24 | Apagar → Apagadas Recentemente (30 dias); apagar de vez só de lá, com confirmação, e os arquivos vão para a Lixeira (kioclient5) | Como no Mac, e a regra da casa de nunca apagar direto |
| 2026-12-24 | Microfone ausente detectado pelo `pw-dump` (nenhum nó Audio/Source) e microfone mudo por 4 s sem dados | O PipeWire manda silêncio mesmo sem microfone; sem essa checagem o usuário gravaria minutos de nada |

## 6. scripts/publicar/apps.py

```python
    dict(repo='pomar-voice-memos', nome='Gravador', en='Recorder', pagina='gravador',
         papel='Memos de Voz', papel_en='Voice Memos',
         fontes=['gravador'], bin='macbook-gravador',
         imagens=['gravador', 'gravador-gravando'],
         resumo='O Memos de Voz do macOS: grave com um clique, ouça, corte e organize as gravações em pastas.',
         resumo_en='The macOS Voice Memos: record with one click, listen, trim and organize recordings in folders.',
         itens=['Botão vermelho grava na hora, com a onda ao vivo e o tempo; Pausar, Retomar e Concluído',
                'Lista com título, data e duração; duplo clique renomeia; busca pelo título',
                'Forma de onda com régua e agulha; arrastar para ouvir de qualquer ponto; ±15 s',
                'Velocidade de 0,5× a 2×, Pular Silêncio e Melhorar Gravação (reduz ruído e equilibra o volume)',
                'Editar: Cortar ou Apagar um trecho com as alças amarelas, e Substituir gravando por cima',
                'Pastas, Favoritas e Apagadas Recentemente (30 dias, com Recuperar)',
                'Arraste uma gravação para a Mesa ou os Arquivos, ou salve uma cópia em .m4a',
                'Grava pelo PipeWire (pw-record); avisa com clareza quando não há microfone'],
         itens_en=['The red button records right away, with a live waveform and timer; Pause, Resume and Done',
                   'List with title, date and duration; double-click to rename; search by title',
                   'Waveform with a time ruler and playhead; drag to listen from anywhere; ±15 s',
                   'Speed from 0.5× to 2×, Skip Silence and Enhance Recording (less noise, even volume)',
                   'Edit: Trim or Delete a section with the yellow handles, and Replace by recording over it',
                   'Folders, Favorites and Recently Deleted (30 days, with Recover)',
                   'Drag a recording to the Desktop or Files, or save a copy as .m4a',
                   'Records through PipeWire (pw-record); tells you clearly when there is no microphone'],
         atalhos=[('⌘N', 'nova gravação', 'new recording'), ('Espaço', 'tocar / pausar (gravando: pausar)',
                   'play / pause (while recording: pause)'),
                  ('⌘← / ⌘→', 'voltar / avançar 15 s', 'back / forward 15 s'),
                  ('⌘⌫', 'apagar (vai para Apagadas Recentemente)', 'delete (goes to Recently Deleted)'),
                  ('⌘E', 'editar gravação', 'edit recording'), ('⌘↩', 'renomear', 'rename'),
                  ('⌘D', 'duplicar', 'duplicate'), ('⇧⌘N', 'nova pasta', 'new folder'),
                  ('⇧⌘. / ⇧⌘,', 'mais rápido / mais lento', 'faster / slower'),
                  ('⌃⌘S', 'mostrar / ocultar a barra lateral', 'show / hide the sidebar')]),
```

EQUIVALENCIAS (macOS → Pomar):

| pt | en |
|---|---|
| Memos de Voz → Gravador (`macbook-gravador`) | Voice Memos → Gravador (`macbook-gravador`) |
| Memos de Voz ▸ Editar ▸ Cortar/Substituir → Editar ▸ Cortar/Substituir | Voice Memos ▸ Edit ▸ Trim/Replace → Editar ▸ Cortar/Substituir |
| Memos de Voz ▸ Melhorar Gravação, Pular Silêncio, Velocidade → mesmos ajustes (ícone de controles) | Voice Memos ▸ Enhance Recording, Skip Silence, Playback Speed → same settings (controls icon) |
| Memos de Voz ▸ Apagadas Recentemente → Apagadas Recentemente (30 dias) | Voice Memos ▸ Recently Deleted → Apagadas Recentemente (30 days) |
| Memos de Voz ▸ Compartilhar ▸ Salvar em Arquivos → Compartilhar ▸ Salvar uma Cópia… | Voice Memos ▸ Share ▸ Save to Files → Compartilhar ▸ Salvar uma Cópia… |
| Sincronização pelo iCloud com o iPhone → não há (arquivos em ~/.local/share/pomar/gravador) | iCloud sync with iPhone → none (files in ~/.local/share/pomar/gravador) |
| Transcrição (Tahoe) → não há | Transcripts (Tahoe) → none |

## 7. Caminhos de captura (para o publicar)

Capturas de referência feitas na VM (só a janela, renderizada pelo Qt, com dados de exemplo):
`gc-1-lista.png` (claro), `ge-1-lista.png` (escuro), `*-2-ajustes`, `*-3-cortar`, `*-4-gravando`, `*-5-apagadas`;
e `g-real-gravando.png` (sessão real, gravando de uma fonte virtual do PipeWire). Nomes sugeridos em `capturas/`:
`49-gravador.png`, `49b-gravador-gravando.png` (das linhas `app` da seção 4).
