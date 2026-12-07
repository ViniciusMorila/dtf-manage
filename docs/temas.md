# Temas de cores

Só as CORES mudam entre temas. Layout, tamanhos, fontes e comportamento são iguais. A logo (ícone do app
em `assets/icon/`) não usa cor de tema e é a mesma em todos.

## Como funciona
O app é Qt (PySide6), então o equivalente a "variáveis CSS + `data-tema`" é:

| Peça | Onde |
|---|---|
| As 15 variáveis de cada tema (bg, panel, card, field, line, accent, ontext, hi, text, muted, bar, bartext, head, headtext, headbtn) | `dtf_manager/ui/themes.py`, dicionário `THEMES` |
| Variáveis viram tokens do estilo (`@BG@`, `@WINE@` = accent, `@WINE_LIGHT@` = hi ...) e cores derivadas (hover, selecionado, linha alternada) | `dtf_manager/ui/styles.py`, `build_theme()` |
| Estilo único, só com tokens, sem nenhum hex solto | `styles.py`, `_APP_STYLE_TEMPLATE` |
| Troca imediata: reescreve `THEME` no lugar, remonta o estilo e avisa `themes.notifier.changed` | `themes.apply_theme()` |
| Escolha salva (mesmo `QSettings` do app, chave `theme`) e lida antes de criar qualquer janela | `themes.saved_theme_id()` / `apply_saved_theme()`, chamado em `core/bootstrap.py` |
| Barra de título nativa (bar / bartext), Windows 11 | `themes.paint_title_bar()` |
| Menu Conta > Temas | `dtf_manager/ui/theme_menu.py`, ligado em `ui/main_window.py` |

Valor salvo inexistente ou inválido volta para `vinho`. Quem nunca escolheu fica no `vinho`; quem já
escolheu mantém a escolha ao atualizar o app.

Cores que NÃO são de tema: erro, aviso e ok (vermelho, âmbar, verde: `SEMANTIC` em `styles.py`), as cores
reais das camisetas no estoque, o preto/branco de recolorir a arte e a linha-guia do rolo (vai no PNG
exportado).

## Como adicionar um tema novo
1. Em `dtf_manager/ui/themes.py`, adicione uma entrada em `THEMES` com `_theme("id", "Nome no menu", ...)`
   e as 15 variáveis (a ordem da tupla é a ordem do menu). Falta ou sobra de variável dá erro ao abrir.
2. Confira o contraste: `python -m unittest tests.test_themes` (exige 4,5:1 nos pares de texto).
3. Se quiser, inclua o tema em `EXPECTED` de `tests/test_themes.py`.

Não é preciso mexer no menu, no estilo ou em outras telas.

Regra para o código novo: nunca escreva uma cor direto. Em QSS use um token (`@TEXT@`, `@PANEL@` ...);
em código Python leia `THEME["..."]` de `dtf_manager.ui.styles` na hora de pintar.
