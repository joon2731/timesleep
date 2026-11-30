-- sleep ai SmartThings Edge Driver
--
-- 설계서 2.3: 허브가 수 초마다 보드의 /events?after={seq}를 가져와 SmartThings 상태로 바꾼다.
-- 기기는 상태와 이벤트만 전달하고, 조명 등 제어는 SmartThings 루틴이 맡는다.
--
--   보드 상태      presenceSensor   sleepSensor
--   AWAY           not present      not sleeping
--   IN_BED_AWAKE   present          not sleeping
--   ASLEEP         present          sleeping
--   SENSOR_ERROR   (그대로 둠)       (그대로 둠)
--
--   alarm 이벤트 → alarm 컴포넌트 button 'pushed'
local Driver = require "st.driver"
local capabilities = require "st.capabilities"
local log = require "log"

local board = require "board"
local discovery = require "discovery"

local DEFAULT_PORT = 8000
local OFFLINE_AFTER_FAILURES = 3
-- 허브·드라이버가 재시작된 뒤 밀린 알람 이벤트를 받았을 때, 이보다 오래된 알람은 버튼을 누르지 않는다.
local STALE_ALARM_S = 120

local F = { -- device field 이름
  IP = "ip", PORT = "port", TOKEN = "token", SEQ = "last_seq",
  FAILS = "fails", TIMER = "poll_timer", PAIR_CODE = "pair_code_used",
}

------------------------------------------------------------------ 주소·토큰

local function parse_address(s)
  if not s or s == "" then return nil end
  local host, port = s:match("^%s*([%w%.%-]+):(%d+)%s*$")
  if host then return host, tonumber(port) end
  host = s:match("^%s*([%w%.%-]+)%s*$")
  if host then return host, DEFAULT_PORT end
  return nil
end

local function address(device)
  local ip, port = parse_address(device.preferences.boardAddress)
  if ip then return ip, port end
  return device:get_field(F.IP), device:get_field(F.PORT) or DEFAULT_PORT
end

local function set_address(device, ip, port)
  device:set_field(F.IP, ip, { persist = true })
  device:set_field(F.PORT, port, { persist = true })
end

------------------------------------------------------------------ 상태 반영

local function emit_state(device, state)
  local presence, sleeping
  if state == "AWAY" then
    presence, sleeping = "not present", "not sleeping"
  elseif state == "IN_BED_AWAKE" then
    presence, sleeping = "present", "not sleeping"
  elseif state == "ASLEEP" then
    presence, sleeping = "present", "sleeping"
  elseif state == "SENSOR_ERROR" then
    log.warn("[sleepai] 보드가 센서 이상을 알림 (상태 유지)")
    return
  else
    log.warn("[sleepai] 알 수 없는 상태: " .. tostring(state))
    return
  end
  device:emit_event(capabilities.presenceSensor.presence({ value = presence }))
  device:emit_event(capabilities.sleepSensor.sleeping({ value = sleeping }))
end

local function utc_epoch(iso)
  -- "2026-11-30T03:00:00Z" → epoch 초 (허브 시간대와 무관하게)
  local y, mo, d, h, mi, s = tostring(iso):match("^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)")
  if not y then return nil end
  local t = os.time({ year = y, month = mo, day = d, hour = h, min = mi, sec = s })
  local offset = os.time() - os.time(os.date("!*t"))
  return t + offset
end

local function press_alarm(device, ev)
  local at = utc_epoch(ev.at)
  if at and os.time() - at > STALE_ALARM_S then
    log.info(string.format("[sleepai] 오래된 알람 이벤트 무시 seq=%s at=%s", tostring(ev.seq), tostring(ev.at)))
    return
  end
  local reason = type(ev.payload) == "table" and ev.payload.reason or "?"
  log.info(string.format("[sleepai] 알람 seq=%s reason=%s", tostring(ev.seq), tostring(reason)))
  device:emit_component_event(device.profile.components.alarm,
    capabilities.button.button.pushed({ state_change = true }))
end

local function handle_event(device, ev)
  if ev.type == "state_changed" then
    local to = type(ev.payload) == "table" and ev.payload.to or nil
    emit_state(device, to)
  elseif ev.type == "alarm" then
    press_alarm(device, ev)
  else
    -- sleep_onset / wake / session_end: 상태는 state_changed로 이미 반영된다
    log.debug(string.format("[sleepai] 이벤트 %s seq=%s", tostring(ev.type), tostring(ev.seq)))
  end
end

------------------------------------------------------------------ 폴링

local function mark_failure(device, why)
  local fails = (device:get_field(F.FAILS) or 0) + 1
  device:set_field(F.FAILS, fails)
  log.warn(string.format("[sleepai] 보드 조회 실패 (%d회): %s", fails, tostring(why)))
  if fails == OFFLINE_AFTER_FAILURES then
    device:offline()
  end
  -- 자동 검색 주소를 쓰는 중이면 IP가 바뀌었을 수 있으니 다시 찾아본다
  if fails >= OFFLINE_AFTER_FAILURES and fails % 5 == 0
      and not parse_address(device.preferences.boardAddress) then
    local addr = discovery.search(3)[device.device_network_id]
    if addr then
      log.info(string.format("[sleepai] 새 보드 주소 %s:%d", addr.ip, addr.port))
      set_address(device, addr.ip, addr.port)
    end
  end
end

local function mark_ok(device)
  if (device:get_field(F.FAILS) or 0) >= OFFLINE_AFTER_FAILURES then
    log.info("[sleepai] 보드 다시 연결됨")
  end
  device:set_field(F.FAILS, 0)
  device:online()
end

local function ensure_token(device, ip, port)
  local token = device:get_field(F.TOKEN)
  if token then return token end
  local pref_code = device.preferences.pairingCode or ""
  local code, body, err = board.pair(ip, port, pref_code)
  if code == 200 and type(body) == "table" and body.token then
    if body.device_id and body.device_id ~= device.device_network_id then
      log.error("[sleepai] 다른 보드에 페어링됨: " .. tostring(body.device_id))
      return nil
    end
    device:set_field(F.TOKEN, body.token, { persist = true })
    device:set_field(F.PAIR_CODE, pref_code, { persist = true })
    device:set_field(F.SEQ, nil, { persist = true })
    log.info("[sleepai] 보드 페어링 완료")
    return body.token
  end
  if err then
    mark_failure(device, err)
  else
    log.error(string.format("[sleepai] 페어링 실패 (HTTP %s). 기기 설정에서 페어링 코드를 확인하세요.", tostring(code)))
  end
  return nil
end

local function refresh_status(device, ip, port, token)
  local code, st, err = board.status(ip, port, token)
  if err then return nil, err end
  if code == 401 then return 401 end
  if code == 200 and type(st) == "table" then
    emit_state(device, st.state)
  end
  return code
end

local function poll(device)
  local ip, port = address(device)
  if not ip then
    log.warn("[sleepai] 보드 주소를 모름. 기기 설정에서 보드 주소를 넣거나 다시 검색하세요.")
    return
  end
  local token = ensure_token(device, ip, port)
  if not token then return end

  local last_seq = device:get_field(F.SEQ)
  local code, body, err = board.events(ip, port, token, last_seq)
  if err then return mark_failure(device, err) end
  if code == 401 then
    log.warn("[sleepai] 토큰이 폐기됨 → 다시 페어링")
    device:set_field(F.TOKEN, nil, { persist = true })
    return
  end
  if code ~= 200 or type(body) ~= "table" then
    return mark_failure(device, "HTTP " .. tostring(code))
  end
  mark_ok(device)

  local latest = tonumber(body.latest_seq) or 0
  if last_seq == nil or latest < last_seq then
    -- 처음이거나 보드가 재시작돼 순번이 처음부터 시작됨 → 현재 상태로 맞추고 최신 순번부터 이어 받는다
    if last_seq ~= nil then
      log.info(string.format("[sleepai] 보드 순번 초기화 감지 (%d → %d)", last_seq, latest))
    end
    refresh_status(device, ip, port, token)
    device:set_field(F.SEQ, latest, { persist = true })
    return
  end

  local events = body.events or {}
  table.sort(events, function(a, b) return (a.seq or 0) < (b.seq or 0) end)
  local max_seq = last_seq
  for _, ev in ipairs(events) do
    if type(ev) == "table" and (ev.seq or 0) > last_seq then
      handle_event(device, ev)
      if ev.seq > max_seq then max_seq = ev.seq end
    end
  end
  if max_seq ~= last_seq then
    device:set_field(F.SEQ, max_seq, { persist = true })
  end
end

local function stop_polling(device)
  local timer = device:get_field(F.TIMER)
  if timer then
    device.thread:cancel_timer(timer)
    device:set_field(F.TIMER, nil)
  end
end

local function start_polling(device)
  stop_polling(device)
  local interval = tonumber(device.preferences.pollInterval) or 3
  local timer = device.thread:call_on_schedule(interval, function()
    local ok, e = pcall(poll, device)
    if not ok then log.error("[sleepai] poll 오류: " .. tostring(e)) end
  end, "sleepai-poll")
  device:set_field(F.TIMER, timer)
  device.thread:call_with_delay(0, function() pcall(poll, device) end)
end

------------------------------------------------------------------ 생명주기

local function device_init(_driver, device)
  local addr = discovery.found[device.device_network_id]
  if addr then
    set_address(device, addr.ip, addr.port)
    discovery.found[device.device_network_id] = nil
  end
  start_polling(device)
end

local function device_added(_driver, device)
  local alarm = device.profile.components.alarm
  device:emit_component_event(alarm,
    capabilities.button.supportedButtonValues({ "pushed" }, { visibility = { displayed = false } }))
  device:emit_component_event(alarm,
    capabilities.button.numberOfButtons({ value = 1 }, { visibility = { displayed = false } }))
  device:emit_event(capabilities.presenceSensor.presence({ value = "not present" }))
  device:emit_event(capabilities.sleepSensor.sleeping({ value = "not sleeping" }))
end

local function info_changed(_driver, device, _event, args)
  local old = args.old_st_store and args.old_st_store.preferences or {}
  local prefs = device.preferences
  if (prefs.pairingCode or "") ~= (device:get_field(F.PAIR_CODE) or "") then
    log.info("[sleepai] 페어링 코드 변경 → 다시 페어링")
    device:set_field(F.TOKEN, nil, { persist = true })
  end
  if old.boardAddress ~= prefs.boardAddress then
    device:set_field(F.FAILS, 0)
    device:set_field(F.SEQ, nil, { persist = true })
  end
  if old.pollInterval ~= prefs.pollInterval or old.boardAddress ~= prefs.boardAddress then
    start_polling(device)
  end
end

local function device_removed(_driver, device)
  stop_polling(device)
  local ip, port = address(device)
  local token = device:get_field(F.TOKEN)
  if ip and token then
    board.unpair(ip, port, token) -- 실패해도 무시 (보드가 꺼져 있을 수 있음)
  end
end

local function handle_refresh(_driver, device, _cmd)
  local ip, port = address(device)
  local token = device:get_field(F.TOKEN)
  if not (ip and token) then
    return poll(device)
  end
  local code, err = refresh_status(device, ip, port, token)
  if err then
    mark_failure(device, err)
  elseif code == 401 then
    device:set_field(F.TOKEN, nil, { persist = true })
  else
    mark_ok(device)
  end
end

local driver = Driver("sleepai", {
  discovery = discovery.handler,
  lifecycle_handlers = {
    init = device_init,
    added = device_added,
    infoChanged = info_changed,
    removed = device_removed,
  },
  capability_handlers = {
    [capabilities.refresh.ID] = {
      [capabilities.refresh.commands.refresh.NAME] = handle_refresh,
    },
  },
})

log.info("[sleepai] driver start")
driver:run()
