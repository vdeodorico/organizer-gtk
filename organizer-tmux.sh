#!/usr/bin/env bash
# Cruscotto Claude in tmux: barra laterale comprimibile + muro di sessioni scrivibili.
#
#   organizer-tmux.sh avvia                       cruscotto con tutte le sessioni
#   organizer-tmux.sh scheda <nome> <sess...>     cruscotto con solo le sessioni indicate
#   organizer-tmux.sh nuova <nome> <dir> [args]   nuova sessione Claude in tmux
#   organizer-tmux.sh apri <nome>                 entra in una sessione
#
# Tasti (prefisso Ctrl-b): B barra laterale · z ingrandisci riquadro · d esci (tutto resta acceso)
set -euo pipefail

SELF="$(readlink -f "$0")"
SOCK="${ORGANIZER_SOCK:-organizer}"          # socket tmux dedicato
T=(tmux -L "$SOCK")
LARGHEZZA_BARRA=34
CLAUDE_CMD="${CLAUDE_CMD:-claude}"

# Sessioni Claude: tutte le sessioni del socket tranne il cruscotto e le schede
# I contenitori delle schede hanno il contrassegno @organizer_interno=1 (o, se creati prima, la finestra «muro»).
# Una sessione reale con un nome scheda-* resta una sessione Claude.
sessioni_claude() {
  "${T[@]}" list-sessions -F '#{session_name}|#{window_name}|#{@organizer_interno}' 2>/dev/null \
    | awk -F'|' '$1 != "organizer" && $3 != "1" && !($1 ~ /^scheda-/ && $2 == "muro") {print $1}' || true
}

# ---------- barra laterale (gira dentro il suo riquadro) ----------
lista() {
  while true; do
    # riprende la larghezza giusta anche dopo che la finestra si è ridimensionata
    "${T[@]}" resize-pane -t "${TMUX_PANE:-}" -x "$LARGHEZZA_BARRA" 2>/dev/null || true
    clear
    printf '\033[1m SESSIONI CLAUDE\033[0m\n'
    printf ' ─────────────────────────────\n'
    local n=0
    while read -r nome; do
      [ -z "$nome" ] && continue
      n=$((n + 1))
      local att ult
      att=$("${T[@]}" display -p -t "$nome" '#{session_attached}' 2>/dev/null || echo 0)
      ult=$("${T[@]}" display -p -t "$nome" '#{t:session_activity}' 2>/dev/null || echo '?')
      printf ' ● %s\n   collegate: %s · attività: %s\n' "$nome" "$att" "$ult"
    done < <(sessioni_claude)
    [ "$n" -eq 0 ] && printf ' Nessuna sessione.\n'
    printf '\n ─────────────────────────────\n'
    printf ' Ctrl-b B  nascondi / mostra\n'
    printf ' Ctrl-b z  ingrandisci riquadro\n'
    printf ' Ctrl-b d  esci (tutto resta acceso)\n'
    sleep 3
  done
}

# ---------- nuova sessione Claude ----------
nuova() {
  local nome="${1:?uso: nuova <nome> <cartella> [argomenti]}"
  local cartella="${2:?manca la cartella}"
  shift 2
  "${T[@]}" new-session -d -s "$nome" -c "$cartella" "$CLAUDE_CMD $*"
  echo "Sessione '$nome' avviata in $cartella"
}

# ---------- entrata in una sessione ----------
apri() {
  env -u TMUX "${T[@]}" attach -t "${1:?uso: apri <nome>}"
}

# ---------- mostra / nasconde la barra laterale di un cruscotto ----------
# uso: toggle <nome-cruscotto>
toggle() {
  local cruscotto="${1:?manca il cruscotto}"
  local barra
  barra=$("${T[@]}" show-options -gv "@org_barra_$cruscotto" 2>/dev/null || true)
  [ -z "$barra" ] && return 0
  local finestra_barra
  finestra_barra=$("${T[@]}" display -p -t "$barra" '#{window_name}' 2>/dev/null || echo "")
  if [ "$finestra_barra" = "nascosta" ]; then
    local primo
    primo=$("${T[@]}" list-panes -t "$cruscotto:muro" -F '#{pane_id}' | head -1)
    "${T[@]}" join-pane -hb -l "$LARGHEZZA_BARRA" -s "$barra" -t "$primo"
  else
    "${T[@]}" break-pane -d -s "$barra" -t "$cruscotto:" -n nascosta
  fi
}

# ---------- costruzione di un cruscotto con le sessioni indicate ----------
# uso: costruisci <nome-cruscotto> [sessioni...]
costruisci() {
  local cruscotto="$1"; shift
  local elenco=("$@")

  "${T[@]}" new-session -d -s "$cruscotto" -n muro -x 240 -y 60
  "${T[@]}" set-option -g mouse on
  "${T[@]}" set-option -g window-size largest
  "${T[@]}" set-option -g status-style "bg=colour235,fg=colour250"
  "${T[@]}" set-option -g status-left " CLAUDE · $cruscotto "
  "${T[@]}" set-option -g status-right " %H:%M "
  "${T[@]}" bind-key -T prefix B run-shell "$SELF toggle $cruscotto"

  local barra
  barra=$("${T[@]}" display -p -t "$cruscotto:muro" '#{pane_id}')
  "${T[@]}" set-option -g "@org_barra_$cruscotto" "$barra"
  "${T[@]}" send-keys -t "$barra" "bash '$SELF' lista" C-m

  if [ "${#elenco[@]}" -eq 0 ]; then
    local vuoto
    vuoto=$("${T[@]}" split-window -h -t "$barra" -l 85% -P -F '#{pane_id}')
    "${T[@]}" send-keys -t "$vuoto" "echo 'Nessuna sessione in questa scheda.'" C-m
    return 0
  fi

  local ultimo
  ultimo=$("${T[@]}" split-window -h -t "$barra" -l 85% -P -F '#{pane_id}')
  local i=0 pane dir
  for nome in "${elenco[@]}"; do
    if [ "$i" -eq 0 ]; then
      pane="$ultimo"
    else
      if [ $((i % 2)) -eq 1 ]; then dir="-v"; else dir="-h"; fi
      pane=$("${T[@]}" split-window "$dir" -t "$ultimo" -P -F '#{pane_id}')
      ultimo="$pane"
    fi
    "${T[@]}" send-keys -t "$pane" "env -u TMUX tmux -L $SOCK attach -t $nome" C-m
    i=$((i + 1))
  done
}

# ---------- muro a schermo intero: griglia automatica con titoli personalizzati ----------
# uso: muro_scheda <nome> [sessioni...]
titolo_di() {  # titolo scelto dall'utente, altrimenti il nome della sessione
  local nome="$1" file="$(dirname "$SELF")/titoli.json"
  python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2], sys.argv[2]))
except Exception: print(sys.argv[2])' "$file" "$nome"
}

muro_scheda() {
  local nome="$1"; shift
  local sessioni=("$@")
  local cruscotto="scheda-$nome"

  "${T[@]}" new-session -d -s "$cruscotto" -n muro -x 240 -y 60
  "${T[@]}" set-option -t "$cruscotto" @organizer_interno 1
  "${T[@]}" set-option -g mouse on
  "${T[@]}" set-option -g allow-rename off
  "${T[@]}" set-option -g set-titles off
  "${T[@]}" set-option -w -t "$cruscotto:muro" automatic-rename off
  "${T[@]}" set-option -w -t "$cruscotto:muro" pane-border-status top
  "${T[@]}" set-option -w -t "$cruscotto:muro" pane-border-format " #{pane_title} "
  "${T[@]}" set-option -g status-style "bg=colour235,fg=colour250"
  "${T[@]}" set-option -g status-left " $nome · ${#sessioni[@]} finestre "
  "${T[@]}" set-option -g status-right " %H:%M "

  if [ "${#sessioni[@]}" -eq 0 ]; then
    local vuoto
    vuoto=$("${T[@]}" display -p -t "$cruscotto:muro" '#{pane_id}')
    "${T[@]}" send-keys -t "$vuoto" "echo 'Nessuna sessione in questa scheda.'" C-m
    return 0
  fi

  local i=0 pane
  for s in "${sessioni[@]}"; do
    if [ "$i" -eq 0 ]; then
      pane=$("${T[@]}" display -p -t "$cruscotto:muro" '#{pane_id}')
    else
      pane=$("${T[@]}" split-window -t "$cruscotto:muro" -P -F '#{pane_id}')
    fi
    # dopo ogni finestra la griglia si ridistribuisce, così lo spazio non finisce
    "${T[@]}" select-layout -t "$cruscotto:muro" tiled
    "${T[@]}" select-pane -t "$pane" -T "$(titolo_di "$s")"
    "${T[@]}" send-keys -t "$pane" "env -u TMUX tmux -L $SOCK attach -t $s" C-m
    i=$((i + 1))
  done
  # la griglia si ridistribuisce da sola, qualunque sia il numero di finestre
  "${T[@]}" select-layout -t "$cruscotto:muro" tiled
}

# collega il terminale al cruscotto, a meno che NO_ATTACH=1
entra() {
  [ "${NO_ATTACH:-0}" = "1" ] && return 0
  env -u TMUX "${T[@]}" attach -t "$1"
}

avvia() {
  if ! "${T[@]}" has-session -t organizer 2>/dev/null; then
    local tutte=()
    mapfile -t tutte < <(sessioni_claude)
    costruisci organizer "${tutte[@]}"
  fi
  entra organizer
}

scheda() {
  local nome="${1:?uso: scheda <nome> <sessioni...>}"; shift
  local cruscotto="scheda-$nome"
  if ! "${T[@]}" has-session -t "$cruscotto" 2>/dev/null; then
    local valide=() s
    for s in "$@"; do
      "${T[@]}" has-session -t "$s" 2>/dev/null && valide+=("$s")
    done
    muro_scheda "$nome" ${valide[@]+"${valide[@]}"}
  fi
  entra "$cruscotto"
}

case "${1:-avvia}" in
  avvia)  avvia ;;
  scheda) shift; scheda "$@" ;;
  nuova)  shift; nuova "$@" ;;
  apri)   shift; apri "$@" ;;
  lista)  lista ;;
  toggle) shift; toggle "$@" ;;
  *) sed -n '2,10p' "$SELF"; exit 2 ;;
esac
