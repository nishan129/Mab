local idempotency_enabled = tonumber(ARGV[7]) == 1
local request_key = ARGV[4]
if request_key ~= '' then
  local prior = redis.call('GET', KEYS[3])
  if prior then
    if idempotency_enabled then
      local ok, record = pcall(cjson.decode, prior)
      if not ok or not record.request_hash then
        return cjson.encode({ok=false, error='Idempotency key predates fingerprint protection'})
      end
      if record.request_hash ~= ARGV[8] then
        return cjson.encode({ok=false, error='Idempotency key was used with a different request'})
      end
      return record.response
    end
    return prior
  end
end
local projection_lag = tonumber(redis.call('GET', KEYS[6]) or '')
if not projection_lag or projection_lag > tonumber(ARGV[11]) then
  return cjson.encode({ok=false, error='Aviator projection is delayed; actions are paused'})
end
local stream_type = redis.call('TYPE', KEYS[5])
if type(stream_type) == 'table' then stream_type = stream_type.ok end
if stream_type ~= 'stream' then
  return cjson.encode({ok=false, error='Aviator event history is unavailable; actions are paused'})
end
if redis.call('XLEN', KEYS[5]) >= tonumber(ARGV[10]) then
  return cjson.encode({ok=false, error='Aviator event history is full; actions are paused'})
end
local phase = redis.call('HGET', KEYS[1], 'state')
local current_round = tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0')
local target, status, bets
if phase == 'BETTING' then
  target, status = current_round, 'pending'
elseif phase == 'RUNNING' or phase == 'CRASHED' then
  target, status = current_round + 1, 'queued'
else
  return cjson.encode({ok=false, error='Betting is not open'})
end
local uid, panel, amount = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
 bets = ARGV[5] .. tostring(target)
if panel ~= 1 and panel ~= 2 then return cjson.encode({ok=false, error='Invalid panel'}) end
local field = tostring(uid) .. ':' .. tostring(panel)
local old = redis.call('HGET', bets, field)
if old then
  local bet = cjson.decode(old)
  return cjson.encode({ok=false, error='Bet slot has already been used for this round'})
end
local balance = tonumber(redis.call('GET', KEYS[2]) or '0')
if amount <= 0 or balance < amount then return cjson.encode({ok=false, error='Insufficient balance'}) end
local before = balance
balance = redis.call('DECRBY', KEYS[2], amount)
local bet_id = redis.call('INCR', 'aviator:bet:counter')
local auto_cashout = tonumber(ARGV[6]) or 0
local bet = {bet_id=tostring(bet_id), user_id=uid, panel=panel, amount_minor=amount,
  auto_cashout_minor=(auto_cashout > 0 and auto_cashout or cjson.null),
  cashed_out=false, cashout_multiplier=0, status=status, round_id=target}
redis.call('HSET', bets, field, cjson.encode(bet))
local result = cjson.encode({ok=true, bet=bet, balance_minor=tonumber(balance)})
if request_key ~= '' then
  if idempotency_enabled then
    redis.call('SET', KEYS[3], cjson.encode({request_hash=ARGV[8], response=result}), 'EX', tonumber(ARGV[9]))
  else
    redis.call('SET', KEYS[3], result, 'EX', 86400)
  end
end
local event = cjson.encode({t='bet', u=uid, a=amount, p=panel, rid=target, status=status})
redis.call('PUBLISH', KEYS[4], event)
local action_time = redis.call('TIME')
local created_ms = tonumber(action_time[1]) * 1000 + math.floor(tonumber(action_time[2]) / 1000)
local event_id = 'evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))
local epoch = tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0')
local persisted = cjson.encode({op='bet', event_id=event_id, epoch=epoch, uid=uid, rid=target,
  p=panel, bet_id=tostring(bet_id),
  status=status, amount_minor=amount, auto_cashout_minor=bet.auto_cashout_minor,
  delta_minor=-amount, balance_before_minor=before, balance_after_minor=tonumber(balance),
  idempotency_key=(request_key ~= '' and request_key or cjson.null), created_at_ms=created_ms})
redis.call('XADD', KEYS[5], '*', 'event', persisted)
return result
