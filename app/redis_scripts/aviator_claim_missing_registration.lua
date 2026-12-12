local bet_id, uid, panel, rid = tostring(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])
local expected_anchor = ARGV[5]
if not expected_anchor or redis.call('GET', KEYS[5]) ~= expected_anchor then
  return cjson.encode({ok=false, error='Main-wallet event history is unavailable'})
end
local separator = string.find(expected_anchor, '|', 1, true)
if not separator then return cjson.encode({ok=false, error='Main-wallet event history is unavailable'}) end
local anchor_id, anchor_event = string.sub(expected_anchor, 1, separator - 1), string.sub(expected_anchor, separator + 1)
local anchor_rows = redis.call('XRANGE', KEYS[4], anchor_id, anchor_id, 'COUNT', 1)
if #anchor_rows ~= 1 then return cjson.encode({ok=false, error='Main-wallet event history is unavailable'}) end
local fields = anchor_rows[1][2]
local anchor_raw
for i=1,#fields,2 do if fields[i] == 'event' then anchor_raw = fields[i+1] end end
local anchor_ok, anchor_record = pcall(cjson.decode, anchor_raw or '')
if not anchor_ok or (anchor_record.event_id or anchor_rows[1][1]) ~= anchor_event then
  return cjson.encode({ok=false, error='Main-wallet event history is unavailable'})
end

local map_value = redis.call('HGET', KEYS[2], bet_id)
if map_value then return cjson.encode({ok=true, registered=true, registration=map_value}) end
local field = tostring(uid) .. ':' .. tostring(panel)
local raw = redis.call('HGET', KEYS[1], field)
if raw then
  local bet = cjson.decode(raw)
  if tostring(bet.bet_id) == bet_id then
    return cjson.encode({ok=true, registered=true, bet=bet})
  end
  return cjson.encode({ok=false, error='Bet slot contains a different registration'})
end
if redis.call('SISMEMBER', KEYS[3], bet_id) == 1 then
  return cjson.encode({ok=true, refunded=true, duplicate=true})
end
redis.call('SADD', KEYS[3], bet_id)
return cjson.encode({ok=true, refunded=true})
