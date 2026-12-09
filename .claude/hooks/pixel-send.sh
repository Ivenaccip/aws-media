#!/usr/bin/env bash
# Oficina pixelada: hook de Claude Code que avisa a la oficina qué hace la sesión.
#
# Envía solo estos campos:
#   - session_id, hook_event_name, tool_name y el nombre de la carpeta del repo;
#   - en UserPromptSubmit, los primeros 200 caracteres de la tarea (prompt);
#   - en sesiones en la nube, el id web de la sesión (CLAUDE_CODE_REMOTE_SESSION_ID),
#     para que la oficina enlace al chat.
# Nunca envía entradas de herramientas, rutas ni contenido de archivos.
#
# Reglas que no se negocian:
#   - Siempre termina con exit 0 (en PreToolUse, un exit 2 bloquearía la herramienta).
#   - Nunca imprime nada (en SessionStart, lo impreso entraría al contexto de Claude).
#   - Timeout corto: si la oficina no responde, Claude no lo nota.
#   - Sin PIXEL_URL o PIXEL_TOKEN no hace nada, así no estorba en sesiones locales.

# Construye el JSON a partir del evento (stdin). Argumentos: repo, id web de la sesión.
# Los recortes cuentan caracteres, no bytes.
# python3 -I: no importa módulos de la carpeta actual (un json.py del repo no se ejecuta).
payload_python3() {
  python3 -I -c '
import json, sys
d = json.loads(sys.stdin.buffer.read())
if not isinstance(d, dict):
    sys.exit(1)
text = lambda v, n: ("" if v is None else str(v))[:n]
out = {
    "session_id": text(d.get("session_id"), 100),
    "hook_event_name": text(d.get("hook_event_name"), 40),
    "tool_name": text(d.get("tool_name"), 64),
    "repo": text(sys.argv[1], 100),
}
if out["hook_event_name"] == "UserPromptSubmit":
    out["prompt"] = text(d.get("prompt"), 200)
if sys.argv[2]:
    out["remote_session_id"] = text(sys.argv[2], 100)
print(json.dumps(out))' "$1" "$2"
}

payload_jq() {
  jq -c --arg repo "$1" --arg rid "$2" '
    {
      session_id: ((.session_id // "") | tostring | .[0:100]),
      hook_event_name: ((.hook_event_name // "") | tostring | .[0:40]),
      tool_name: ((.tool_name // "") | tostring | .[0:64]),
      repo: ($repo | .[0:100])
    }
    + (if .hook_event_name == "UserPromptSubmit" then { prompt: ((.prompt // "") | tostring | .[0:200]) } else {} end)
    + (if $rid != "" then { remote_session_id: ($rid | .[0:100]) } else {} end)'
}

payload_node() {
  node -e '
let s = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (c) => (s += c)).on("end", () => {
  const d = JSON.parse(s);
  const text = (v, n) => Array.from(String(v ?? "")).slice(0, n).join("");
  const out = {
    session_id: text(d.session_id, 100),
    hook_event_name: text(d.hook_event_name, 40),
    tool_name: text(d.tool_name, 64),
    repo: text(process.argv[1], 100),
  };
  if (out.hook_event_name === "UserPromptSubmit") out.prompt = text(d.prompt, 200);
  if (process.argv[2]) out.remote_session_id = text(process.argv[2], 100);
  process.stdout.write(JSON.stringify(out));
});' "$1" "$2"
}

build_payload() {
  local input="$1" repo="$2" remote_id="${3:-}" parser payload
  # PIXEL_PARSER permite forzar un parser en pruebas; por defecto prueba los tres en orden.
  for parser in ${PIXEL_PARSER:-python3 jq node}; do
    case "$parser" in python3 | jq | node) ;; *) continue ;; esac
    command -v "$parser" >/dev/null 2>&1 || continue
    payload="$(printf '%s' "$input" | "payload_$parser" "$repo" "$remote_id")" || continue
    if [ -n "$payload" ]; then
      printf '%s' "$payload"
      return 0
    fi
  done
  return 1
}

pixel_send() {
  [ -n "${PIXEL_URL:-}" ] && [ -n "${PIXEL_TOKEN:-}" ] || return 0
  [ -t 0 ] && return 0 # sin evento por stdin (ejecución manual): nada que enviar
  # El token nunca viaja sin cifrar: solo https, o http hacia la propia máquina para pruebas.
  case "$PIXEL_URL" in
    https://* | http://localhost:* | http://localhost/* | http://127.0.0.1:* | http://127.0.0.1/*) ;;
    *) return 0 ;;
  esac
  command -v curl >/dev/null 2>&1 || return 0

  local input repo payload
  input="$(cat)"
  [ -n "$input" ] || return 0
  repo="$(basename "${CLAUDE_PROJECT_DIR:-$PWD}")"
  payload="$(build_payload "$input" "$repo" "${CLAUDE_CODE_REMOTE_SESSION_ID:-}")" || return 0

  # curl respeta las variables de proxy del entorno en la nube.
  curl -s -o /dev/null --connect-timeout 2 -m 3 -X POST "$PIXEL_URL" \
    -H "Authorization: Bearer $PIXEL_TOKEN" \
    -H "Content-Type: application/json" \
    --data-binary "$payload"
}

# Al cargar el archivo con `source` (pruebas) solo se definen las funciones.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  pixel_send >/dev/null 2>&1
  exit 0
fi
