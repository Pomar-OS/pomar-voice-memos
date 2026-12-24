# Gravador

O Memos de Voz do macOS (Sequoia/Tahoe), feito para o Pomar OS (PyQt5). Binário: `macbook-gravador`. Nome
visível pela marca: chave `gravador` (Pomar: "Gravador"; marca apple: "Memos de Voz").

## O que tem
- **Barra lateral**: Todas as Gravações, Favoritas (aparece quando há alguma), Apagadas Recentemente e as pastas
  do usuário ("Minhas Pastas"; **Nova Pasta** embaixo, renomear com duplo clique, arrastar gravações para dentro).
- **Lista**: título ("Nova Gravação", "Nova Gravação 2"…), data ("14:05", "Ontem", "segunda-feira",
  "2 de nov. de 2026") e duração; a mais nova em cima; busca por título. Duplo clique renomeia no lugar.
  Arrastar uma gravação para a Mesa ou os Arquivos leva uma cópia com o nome dela ("Reunião.m4a"); soltar arquivos
  de áudio na lista importa.
- **Detalhe**: título grande (duplo clique renomeia), data, forma de onda com régua de tempo e agulha azul fixa no
  meio (arrastar ou rolar move a agulha), tempo grande "00:07,42", tocar/pausar e ±15 s.
  **Ajustes** (o ícone de controles): velocidade de 0,5× a 2×, **Pular Silêncio** e **Melhorar Gravação**.
  A varinha na barra também liga o Melhorar.
- **Gravar**: o botão vermelho (ou ⌘N) grava na hora; a onda sai vermelha e corre, o tempo fica vermelho;
  **Pausar/Retomar** (Espaço) e **Concluído** (ou o botão vermelho, que vira um quadrado).
- **Editar**: aparece a gravação inteira numa faixa. **Cortar** (ícone de recorte) mostra as alças amarelas:
  **Cortar** fica só com o trecho, **Apagar** tira o trecho. **Substituir** grava por cima a partir da agulha.
  **Cancelar** desfaz tudo desde que entrou em Editar; **Concluído** grava.
- **Compartilhar**: Salvar uma Cópia… e Mostrar Cópia nos Arquivos (copia para ~/Música/Gravações e abre a pasta).
- **Apagar** (⌘⌫) leva para Apagadas Recentemente, que mostra quantos dias faltam (30). Lá: Recuperar,
  Apagar Permanentemente (pede confirmação; os arquivos vão para a Lixeira), Recuperar Tudo, Apagar Tudo.
- Sem microfone (nenhuma fonte de áudio no PipeWire) ou microfone mudo (nenhum som em 4 s): aviso amigável.
- Claro/escuro seguem `~/.config/macbook-aparencia` na hora.

## Como funciona
- **Gravar**: `pw-record` (pipewire-bin, já vem no Ubuntu 24.04) manda PCM s16 mono 48 kHz pela saída padrão; o
  app grava um WAV e calcula a onda ao vivo. No Concluído o `ffmpeg` converte para AAC (`.m4a`, 96 kb/s) em
  segundo plano. Sem ffmpeg: `.ogg` (opusenc/oggenc) ou fica o `.wav`. Reservas da captura: parec, ffmpeg -f
  pulse, arecord.
- **Tocar**: QtMultimedia (GStreamer), o mesmo motor da Música. Pular Silêncio usa a onda guardada (trechos
  abaixo de ~-38 dB por mais de 0,7 s).
- **Melhorar Gravação**: `ffmpeg -af highpass=f=80,afftdn=nf=-25,dynaudnorm` numa cópia (`<id>-melhorada.m4a`);
  o original fica intacto e desligar volta a ele. Sem ffmpeg: ganho suave (pico em -1 dB, no máximo +12 dB).
- **Editar** em WAV por blocos (não carrega a gravação inteira na memória) e reconverte.

## Dados
`~/.local/share/pomar/gravador/`: `indice.json` (títulos, datas, durações, pastas, favoritas, apagadas),
`gravacoes/<id>.m4a`, `ondas/<id>.onda` (1 byte a cada 20 ms), `temp/`. Preferências em
`~/.config/macbook-gravador.json` (velocidade, Pular Silêncio).

## Arquivos
- `gravador.py` → `/usr/local/bin/macbook-gravador`
- `gravador_dados.py` → `/usr/local/share/pomar/gravador/` (índice, onda, edição, exportação, captura)
- `macbook-gravador.desktop`, `macbook-gravador.svg`, `instalar.sh` (`--remover`)
- `teste_gravador.py`: `python3 teste_gravador.py [/usr/local/bin/macbook-gravador]` (offscreen; microfone e
  tocador falsos; nunca grava do microfone de verdade nem mexe no volume)

Opções: `--nova` (já começa a gravar), `--demo` (cria gravações de exemplo com fala sintética, só para capturas),
`--version`, arquivos de áudio (importa). Ambiente: `POMAR_GRAVADOR_DADOS`, `POMAR_GRAVADOR_FONTE=falsa`
(microfone de mentira).
