local idempotency_enabled = tonumber(ARGV[5]) == 1
local request_key = ARGV[4]
if request_key ~= '' then
  local prior = redis.call('GET', KEYS[3])
  if prior then
    if idempotency_enabled then
      local ok, record = pcall(cjson.decode, prior)
      if not ok or not record.request_hash then
        return cjson.encode({ok=false, error='Idempotency key predates fingerprint protection'})
      end
      if record.request_hash ~= ARGV[6] then
        return cjson.encode({ok=false, error='Idempotency key was used with a different request'})
      end
      return record.response
    end
    return prior
  end
end
local projection_lag = tonumber(redis.call('GET', KEYS[6]) or '')
if not projection_lag or projection_lag > tonumber(ARGV[9]) then
  return cjson.encode({ok=false, error='Aviator projection is delayed; actions are paused'})
end
local stream_type = redis.call('TYPE', KEYS[5])
if type(stream_type) == 'table' then stream_type = stream_type.ok end
if stream_type ~= 'stream' then
  return cjson.encode({ok=false, error='Aviator event history is unavailable; actions are paused'})
end
if redis.call('XLEN', KEYS[5]) >= tonumber(ARGV[8]) then
  return cjson.encode({ok=false, error='Aviator event history is full; actions are paused'})
end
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
if request_key ~= '' then
  if idempotency_enabled then
    redis.call('SET', KEYS[3], cjson.encode({request_hash=ARGV[6], response=result}), 'EX', tonumber(ARGV[7]))
  else
    redis.call('SET', KEYS[3], result, 'EX', 86400)
  end
end
local event = cjson.encode({t='cancel', u=uid, p=panel, rid=bet.round_id, a=bet.amount_minor})
redis.call('PUBLISH', KEYS[4], event)
local event_time = redis.call('TIME')
local created_ms = tonumber(event_time[1]) * 1000 + math.floor(tonumber(event_time[2]) / 1000)
local event_id = 'evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))
local epoch = tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0')
local persisted = cjson.encode({op='cancel', event_id=event_id, epoch=epoch,
  uid=uid, rid=bet.round_id, p=panel,
  bet_id=bet.bet_id, amount_minor=bet.amount_minor, delta_minor=bet.amount_minor,
  balance_before_minor=before, balance_after_minor=tonumber(balance),
  idempotency_key=(request_key ~= '' and request_key or cjson.null), created_at_ms=created_ms})
redis.call('XADD', KEYS[5], '*', 'event', persisted)
return result
