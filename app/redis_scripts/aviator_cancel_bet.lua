local prior = redis.call('GET', KEYS[3])
if prior then return prior end
local phase = redis.call('HGET', KEYS[1], 'state')
local current = tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0')
local uid, panel = tonumber(ARGV[1]), tonumber(ARGV[2])
local field = tostring(uid) .. ':' .. tostring(panel)
local bets, bet, raw
for i=0,1 do
  local candidate_key = ARGV[3] .. tostring(current + i)
  raw = redis.call('HGET', candidate_key, field)
  if raw then
    bet = cjson.decode(raw)
    if bet.status == 'queued' or bet.status == 'pending' then bets = candidate_key; break end
  end
end
if not bet then return cjson.encode({ok=false, error='No cancellable bet'}) end
if bet.status == 'pending' and (phase ~= 'BETTING' or tonumber(bet.round_id) ~= current) then
  return cjson.encode({ok=false, error='Too late: round has started'})
end
if bet.status == 'queued' and (tonumber(bet.round_id) <= current or (phase ~= 'RUNNING' and phase ~= 'CRASHED')) then
  return cjson.encode({ok=false, error='Too late: next round has started'})
end
bet.status = 'cancelled'
local before = tonumber(redis.call('GET', KEYS[2]) or '0')
local balance = redis.call('INCRBY', KEYS[2], tonumber(bet.amount_minor))
redis.call('HSET', bets, field, cjson.encode(bet))
local result = cjson.encode({ok=true, t='cancel_ok', bet=bet, balance_minor=tonumber(balance)})
redis.call('SET', KEYS[3], result, 'EX', 86400)
local event = cjson.encode({t='cancel', u=uid, p=panel, rid=bet.round_id, a=bet.amount_minor})
redis.call('PUBLISH', KEYS[4], event)
local event_time = redis.call('TIME')
local created_ms = tonumber(event_time[1]) * 1000 + math.floor(tonumber(event_time[2]) / 1000)
local persisted = cjson.encode({op='cancel', uid=uid, rid=bet.round_id, p=panel,
  bet_id=bet.bet_id, amount_minor=bet.amount_minor, delta_minor=bet.amount_minor,
  balance_before_minor=before, balance_after_minor=tonumber(balance),
  idempotency_key=ARGV[4], created_at_ms=created_ms})
redis.call('XADD', KEYS[5], '*', 'event', persisted)
return result
