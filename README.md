# Fisch AFK Macro

Macro leve de pesca automática para **Roblox Fisch** feito em Python (`mss` + `numpy` + `pynput` + `tkinter`), com detecção por visão computacional da barra do minigame, controle PD, perfis de velocidade, auto-equipar vara no slot 1 e reconexão automática.

## Recursos

- **Interface gráfica (`Tkinter`) + modo terminal (`--cli`)**
- **2 perfis prontos:**
  - `Rápido / Clams (Roslit)` (`fast`): foco em farm rápido / *Instant Catcher*.
  - `Geral / Hard (Boss / -90%)` (`general`): cast mais longo e timeouts maiores para peixes difíceis.
- **Campo `Control da Vara`:** ajusta automaticamente a deadzone do controle PD e a tolerância de barra imóvel para varas com barra larga.
- **Multi-resolução e multi-monitor:** regiões proporcionais e limites escalonados pela resolução do monitor selecionado (`800x600`, `1280x720`, `1920x1080`, etc.).
- **Auto-recuperação:** verifica vara no slot 1, detecta tela de desconexão do Roblox (`Reconectar`) e salva diagnóstico em caso de falhas repetidas.

## Compatibilidade de Sistemas

| Sistema | Status | Observação |
|---|---|---|
| **Linux (X11)** | ✅ Testado | Testado na prática em XFCE/X11 (`800x600`). |
| **Windows 10/11** | ⚠️ Não testado | Suporte teórico no código (inclui ajuste de DPI scaling), mas ainda não validado na prática. |
| **macOS** | ⚠️ Não testado | Suporte teórico; requer permissões de *Screen Recording* e *Accessibility*. |
| **Linux (Wayland)** | ❌ Limitado | Compositors Wayland bloqueiam captura/input global do `mss`/`pynput`; use uma sessão **X11/Xorg**. |


## Instalação

```bash
git clone https://github.com/guifontdev-cmd/fisch-macro
cd fisch-macro
pip install -r requirements.txt
```

> **Nota no Linux:** se o `tkinter` não vier instalado com o Python, instale o pacote `tk` / `python3-tk` da sua distribuição.

## Como Usar

Deixe o jogo em tela cheia ou janela maximizada no monitor escolhido, com a vara de pesca no **slot 1** da hotbar.

- **Com interface gráfica:**
  ```bash
  python3 fisch_macro.py
  ```
- **Somente terminal (CLI):**
  ```bash
  python3 fisch_macro.py --cli --profile fast --monitor 1
  ```

### Atalhos Globais
- **`F6`**: Iniciar / Pausar
- **`F7`**: Encerrar o macro

## Notas e Limitações

- **Desenvolvimento:** Projeto estruturado com auxílio de Inteligência Artificial e testado na prática no Linux (XFCE/X11).
- **Foco atual:** Otimizado para farm rápido (Clams/Roslit) e pesca geral com barra branca padrão. Peixes muito agressivos ou mecânicas especiais podem exigir ajustes nos parâmetros de controle.
- **Aviso:** O uso de macros pode violar os Termos de Serviço do Roblox. Use por sua conta e risco.

