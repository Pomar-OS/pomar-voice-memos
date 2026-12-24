🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Gravador

O Memos de Voz do macOS: grave com um clique, ouça, corte e organize as gravações em pastas.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Gravador](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/gravador.webp)

## O que faz

- Botão vermelho grava na hora, com a onda ao vivo e o tempo; Pausar, Retomar e Concluído
- Lista com título, data e duração; duplo clique renomeia; busca pelo título
- Forma de onda com régua e agulha; arrastar para ouvir de qualquer ponto; ±15 s
- Velocidade de 0,5× a 2×, Pular Silêncio e Melhorar Gravação (reduz ruído e equilibra o volume)
- Editar: Cortar ou Apagar um trecho com as alças amarelas, e Substituir gravando por cima
- Pastas, Favoritas e Apagadas Recentemente (30 dias, com Recuperar)
- Arraste uma gravação para a Mesa ou para os Arquivos, ou salve uma cópia em .m4a
- Grava pelo PipeWire (pw-record); avisa com clareza quando não há microfone

## Atalhos

| Atalho | O que faz |
|---|---|
| ⌘N | nova gravação |
| Espaço | tocar / pausar (gravando: pausar) |
| ⌘← / ⌘→ | voltar / avançar 15 s |
| ⌘⌫ | apagar (vai para Apagadas Recentemente) |
| ⌘E | editar gravação |
| ⌘↩ | renomear |
| ⌘D | duplicar |
| ⇧⌘N | nova pasta |
| ⇧⌘. / ⇧⌘, | mais rápido / mais lento |
| ⌃⌘S | mostrar / ocultar a barra lateral |

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

