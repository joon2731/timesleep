-- sleep ai 보드 HTTP/JSON 클라이언트 (설계서 2.2, 부록 A)
local cosock = require "cosock"
local http = cosock.asyncify "socket.http"
local ltn12 = require "ltn12"
local json = require "dkjson"
local log = require "log"

http.TIMEOUT = 4

local M = {}

--- 보드에 요청을 보낸다.
-- @return status_code(number|nil), body(table|nil), err(string|nil)
function M.request(method, ip, port, path, token, body)
  local url = string.format("http://%s:%d%s", ip, port, path)
  local headers = { ["Accept"] = "application/json" }
  local source
  if token then
    headers["Authorization"] = "Bearer " .. token
  end
  if body ~= nil then
    local s = json.encode(body)
    headers["Content-Type"] = "application/json"
    headers["Content-Length"] = tostring(#s)
    source = ltn12.source.string(s)
  end

  local chunks = {}
  local ok, code = http.request {
    url = url,
    method = method,
    headers = headers,
    source = source,
    sink = ltn12.sink.table(chunks),
  }
  if not ok then
    return nil, nil, tostring(code)
  end
  local text = table.concat(chunks)
  local decoded = nil
  if #text > 0 then
    local obj, _, err = json.decode(text)
    if err then
      log.warn(string.format("[sleepai] JSON 해석 실패 %s %s: %s", method, path, err))
    else
      decoded = obj
    end
  end
  return code, decoded, nil
end

function M.info(ip, port)
  return M.request("GET", ip, port, "/info")
end

function M.pair(ip, port, code)
  local body = { client = "smartthings" }
  if code and code ~= "" then
    body.code = code
  end
  return M.request("POST", ip, port, "/pair", nil, body)
end

function M.unpair(ip, port, token)
  return M.request("DELETE", ip, port, "/pair", token)
end

function M.status(ip, port, token)
  return M.request("GET", ip, port, "/status", token)
end

--- after가 nil이면 지난 이벤트 없이 latest_seq만 받는다 (설계서 2.2).
function M.events(ip, port, token, after)
  local path = "/events"
  if after ~= nil then
    path = path .. "?after=" .. tostring(after)
  end
  return M.request("GET", ip, port, path, token)
end

return M
