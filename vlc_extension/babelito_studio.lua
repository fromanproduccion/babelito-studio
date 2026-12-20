-- Babelito Studio - Extensión de VLC para subtítulos en tiempo real en español (estilo YouTube)
-- Repositorio: https://github.com/fromanproduccion/babelito-studio

local HOST = "127.0.0.1"
local PORT = 8765

local dlg = nil
local lang_dropdown = nil
local model_dropdown = nil
local save_srt_check = nil
local status_label = nil

local is_active = false
local last_uri = ""

local LANGUAGES = {
    { id = 1, code = "auto", label = "Automático (detectar idioma)" },
    { id = 2, code = "en",   label = "Inglés → Español" },
    { id = 3, code = "pt",   label = "Portugués → Español" },
    { id = 4, code = "fr",   label = "Francés → Español" },
    { id = 5, code = "de",   label = "Alemán → Español" },
    { id = 6, code = "it",   label = "Italiano → Español" },
    { id = 7, code = "ja",   label = "Japonés → Español" },
    { id = 8, code = "zh",   label = "Chino → Español" },
    { id = 9, code = "es",   label = "Español (solo transcribir)" },
}

local MODELS = {
    { id = 1, code = "small",          label = "Small (Recomendado)" },
    { id = 2, code = "base",           label = "Base (Ligero)" },
    { id = 3, code = "tiny",           label = "Tiny (Ultra rápido)" },
    { id = 4, code = "medium",         label = "Medium (Alta calidad)" },
    { id = 5, code = "large-v3-turbo", label = "Large v3 Turbo (Máxima precisión)" },
}

function descriptor()
    return {
        title = "Babelito Studio (Subtítulos en vivo → Español)",
        version = "1.1.0",
        author = "fromanproduccion",
        url = "https://github.com/fromanproduccion/babelito-studio",
        shortdesc = "Babelito Studio",
        description = "Subtitula en vivo en español cualquier video en VLC al estilo YouTube.",
        capabilities = { "input-listener", "playing-listener" }
    }
end

local function url_encode(str)
    if str == nil then return "" end
    str = tostring(str)
    str = string.gsub(str, "\n", "\r\n")
    str = string.gsub(str, "([^%w %-%_%.%~])", function(c)
        return string.format("%%%02X", string.byte(c))
    end)
    str = string.gsub(str, " ", "+")
    return str
end

local function http_request(method, path, params)
    local fd = vlc.net.connect_tcp(HOST, PORT)
    if not fd or fd < 0 then
        return false, "Abrí Babelito Studio primero."
    end

    local body = ""
    if params then
        local parts = {}
        for k, v in pairs(params) do
            table.insert(parts, url_encode(k) .. "=" .. url_encode(v))
        end
        body = table.concat(parts, "&")
    end

    local req = method .. " " .. path .. " HTTP/1.1\r\n"
        .. "Host: " .. HOST .. ":" .. tostring(PORT) .. "\r\n"
        .. "Connection: close\r\n"

    if method == "POST" then
        req = req .. "Content-Type: application/x-www-form-urlencoded\r\n"
            .. "Content-Length: " .. tostring(#body) .. "\r\n"
            .. "\r\n" .. body
    else
        req = req .. "\r\n"
    end

    vlc.net.send(fd, req)

    local chunks = {}
    local guard = 0
    local empty_retries = 0
    while guard < 128 do
        guard = guard + 1
        if vlc.net.poll then
            vlc.net.poll({ [fd] = vlc.net.POLLIN })
        end
        local data = vlc.net.recv(fd, 4096)
        if data and #data > 0 then
            table.insert(chunks, data)
            empty_retries = 0
        elseif #chunks == 0 and empty_retries < 40 then
            empty_retries = empty_retries + 1
            if vlc.misc and vlc.misc.mwait and vlc.misc.mdate then
                vlc.misc.mwait(vlc.misc.mdate() + 25000)
            end
        else
            break
        end
    end
    vlc.net.close(fd)

    local response = table.concat(chunks)
    if #response == 0 then
        return false, "Sin respuesta de Babelito Studio."
    end
    return string.find(response, "HTTP/1%.[01] 200") ~= nil, response
end

local function get_vlc_state()
    local item = vlc.input.item()
    if not item then return nil, 0, true end
    local uri = item:uri() or ""
    local input = vlc.object.input()
    local time_sec = 0
    if input then
        local raw_time = vlc.var.get(input, "time")
        if raw_time and raw_time > 0 then
            time_sec = raw_time / 1000000.0
        end
    end
    local status = vlc.playlist.status()
    return uri, time_sec, (status == "paused" or status == "stopped")
end

local function selected_code(dropdown, list, fallback)
    if not dropdown then return fallback end
    local val = dropdown:get_value()
    for _, entry in ipairs(list) do
        if entry.id == val then return entry.code end
    end
    return fallback
end

local function set_status(msg)
    if status_label then status_label:set_text(msg) end
end

local function is_windows()
    return package.config:sub(1, 1) == "\\"
end

local function file_or_dir_exists(path)
    local ok = os.execute('test -e "' .. path .. '" >/dev/null 2>&1')
    return ok == true or ok == 0
end

local function try_launch_app()
    if is_windows() then
        local local_appdata = os.getenv("LOCALAPPDATA") or ""
        local exe = local_appdata .. "\\BabelitoStudio\\Babelito Studio.exe"
        local f = io.open(exe, "rb")
        if f then
            f:close()
            os.execute('start "" "' .. exe .. '"')
            return true
        end
        return false
    end

    local home = os.getenv("HOME") or ""
    local apps = { "/Applications/Babelito Studio.app" }
    if home ~= "" then table.insert(apps, home .. "/Applications/Babelito Studio.app") end
    for _, app in ipairs(apps) do
        if file_or_dir_exists(app) then
            os.execute('open -a "' .. app .. '" >/dev/null 2>&1 &')
            return true
        end
    end
    return false
end

local function ensure_engine_running()
    local ok = http_request("GET", "/api/health", nil)
    if ok then return true end
    if try_launch_app() then
        set_status("Abriendo Babelito Studio...")
        for _ = 1, 12 do
            if vlc.misc and vlc.misc.mwait and vlc.misc.mdate then
                vlc.misc.mwait(vlc.misc.mdate() + 500000)
            end
            local ready = http_request("GET", "/api/health", nil)
            if ready then return true end
        end
    end
    return false
end

function on_start_click()
    local uri, time_sec, paused = get_vlc_state()
    if not uri or uri == "" then
        set_status("Abrí y reproducí un video en VLC antes de iniciar.")
        return
    end
    if not ensure_engine_running() then
        set_status("No se detectó Babelito Studio. Abrilo manualmente y reintentá.")
        return
    end

    local lang = selected_code(lang_dropdown, LANGUAGES, "auto")
    local model = selected_code(model_dropdown, MODELS, "small")
    local save_srt = (save_srt_check and save_srt_check:get_checked()) and "1" or "0"

    local ok, resp = http_request("POST", "/api/start", {
        uri = uri,
        time_sec = string.format("%.2f", time_sec),
        language = lang,
        model = model,
        paused = paused and "1" or "0",
        save_srt = save_srt,
    })

    if ok then
        is_active = true
        last_uri = uri
        set_status("Activo (" .. lang .. " → ES). Subtítulos visibles en el overlay flotante.")
        if vlc.osd and vlc.osd.message then
            vlc.osd.message("Babelito Studio en vivo → Español", vlc.osd.channel_register(), "top-right", 2500000)
        end
    else
        is_active = false
        set_status("Error: " .. tostring(resp))
    end
end

function on_sync_click()
    if not is_active then on_start_click() return end
    local _, time_sec, paused = get_vlc_state()
    local ok = http_request("POST", "/api/sync", {
        time_sec = string.format("%.2f", time_sec),
        paused = paused and "1" or "0",
    })
    set_status(ok and string.format("Sincronizado en %.1fs.", time_sec) or "Error al sincronizar.")
end

function on_stop_click()
    is_active = false
    http_request("POST", "/api/stop", {})
    set_status("Detenido. El archivo .es.srt quedó guardado junto al video.")
end

function activate()
    dlg = vlc.dialog("Babelito Studio — Subtítulos en vivo → Español")
    dlg:add_label("<b>Idioma del video:</b>", 1, 1, 1, 1)
    lang_dropdown = dlg:add_dropdown(2, 1, 2, 1)
    for _, item in ipairs(LANGUAGES) do lang_dropdown:add_value(item.label, item.id) end

    dlg:add_label("<b>Modelo Whisper:</b>", 1, 2, 1, 1)
    model_dropdown = dlg:add_dropdown(2, 2, 2, 1)
    for _, item in ipairs(MODELS) do model_dropdown:add_value(item.label, item.id) end

    save_srt_check = dlg:add_check_box("Guardar .es.srt junto al video", true, 1, 3, 3, 1)
    dlg:add_button("▶ Iniciar en vivo", on_start_click, 1, 4, 1, 1)
    dlg:add_button("⟳ Sincronizar", on_sync_click, 2, 4, 1, 1)
    dlg:add_button("■ Detener", on_stop_click, 3, 4, 1, 1)
    status_label = dlg:add_label("Verificando conexión con Babelito Studio...", 1, 5, 3, 1)

    if ensure_engine_running() then
        set_status("Conectado. Pulsá '▶ Iniciar en vivo'.")
    else
        set_status("Abrí Babelito Studio y pulsá '▶ Iniciar en vivo'.")
    end
end

function playing_changed()
    if not is_active then return end
    local _, time_sec, paused = get_vlc_state()
    http_request("POST", "/api/sync", {
        time_sec = string.format("%.2f", time_sec),
        paused = paused and "1" or "0",
    })
end

function input_changed()
    if not is_active then return end
    local uri = get_vlc_state()
    if uri and uri ~= "" and uri ~= last_uri then on_start_click() end
end

function deactivate()
    if is_active then on_stop_click() end
    if dlg then dlg:delete() dlg = nil end
end

function close() vlc.deactivate() end
