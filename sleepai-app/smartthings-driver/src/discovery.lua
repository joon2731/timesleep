-- SSDP로 같은 Wi-Fi의 sleep ai 보드를 찾는다. 보드는 mock-board/ssdp.py가 응답한다.
local socket = require "cosock.socket"
local log = require "log"
local board = require "board"

local M = {}

M.SEARCH_TARGET = "urn:sleepai:device:board:1"

-- device_network_id(=보드 device_id) → { ip, port }. 기기를 만든 직후 init에서 읽어 간다.
M.found = {}

local function now()
  if socket.gettime then
    return socket.gettime()
  end
  return os.time()
end

local function header(data, name)
  -- 헤더 이름은 대소문자를 가리지 않는다
  for line in data:gmatch("[^\r\n]+") do
    local k, v = line:match("^([^:]+):%s*(.-)%s*$")
    if k and k:upper() == name:upper() then
      return v
    end
  end
  return nil
end

--- M-SEARCH를 보내고 timeout초 동안 응답을 모은다.
-- @return { [device_id] = { ip=, port= } }
function M.search(timeout)
  timeout = timeout or 3
  local results = {}
  local udp = socket.udp()
  local ok, err = udp:setsockname("0.0.0.0", 0)
  if not ok then
    log.error("[sleepai] SSDP 소켓 실패: " .. tostring(err))
    udp:close()
    return results
  end
  local msg = table.concat({
    "M-SEARCH * HTTP/1.1",
    "HOST: 239.255.255.250:1900",
    'MAN: "ssdp:discover"',
    "MX: 2",
    "ST: " .. M.SEARCH_TARGET,
    "", "",
  }, "\r\n")
  udp:sendto(msg, "239.255.255.250", 1900)

  local deadline = now() + timeout
  while true do
    local remaining = deadline - now()
    if remaining <= 0 then break end
    udp:settimeout(remaining)
    local data, ip = udp:receivefrom()
    if not data then break end
    if (header(data, "ST") or "") == M.SEARCH_TARGET then
      local loc = header(data, "LOCATION") or ""
      local host, port = loc:match("^http://([%d%.]+):(%d+)")
      local id = header(data, "SLEEPAI-ID")
      if host and id then
        results[id] = { ip = host, port = tonumber(port) }
      else
        log.warn("[sleepai] 해석할 수 없는 SSDP 응답 from " .. tostring(ip))
      end
    end
  end
  udp:close()
  return results
end

--- 앱의 '기기 추가 > 주변 검색'에서 불린다.
function M.handler(driver, _opts, should_continue)
  log.info("[sleepai] 보드 검색 시작")
  local known = {}
  for _, dev in ipairs(driver:get_devices()) do
    known[dev.device_network_id] = true
  end

  while should_continue() do
    for id, addr in pairs(M.search(3)) do
      if not known[id] then
        local code, info = board.info(addr.ip, addr.port)
        if code == 200 and type(info) == "table" and info.device_id == id then
          log.info(string.format("[sleepai] 보드 발견 %s (%s:%d)", id, addr.ip, addr.port))
          M.found[id] = addr
          local created, err = driver:try_create_device({
            type = "LAN",
            device_network_id = id,
            label = info.name or "sleep ai",
            profile = "sleepai-board.v1",
            manufacturer = "sleep ai",
            model = info.board or "sleep ai board",
            vendor_provided_label = "sleep ai",
          })
          if created == nil and err then
            log.error("[sleepai] 기기 생성 실패: " .. tostring(err))
          else
            known[id] = true
          end
        else
          log.warn(string.format("[sleepai] /info 확인 실패 %s:%d (code=%s)",
            addr.ip, addr.port, tostring(code)))
        end
      end
    end
    socket.sleep(2)
  end
  log.info("[sleepai] 보드 검색 끝")
end

return M
