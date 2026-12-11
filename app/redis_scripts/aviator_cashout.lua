local idempotency_enabled = tonumber(ARGV[8]) == 1
local request_key = ARGV[6]
if request_key ~= '' then
  local prior = redis.call('GET', KEYS[3])
  if prior then
    if idempotency_enabled then
      local ok, record = pcall(cjson.decode, prior)
      if not ok or not record.request_hash then
        return cjson.encode({ok=false, error='Idempotency key predates fingerprint protection'})
      end
      if record.request_hash ~= ARGV[9] then
        return cjson.encode({ok=false, error='Idempotency key was used with a different request'})
      end
      return record.response
    end
    return prior
  end
end
local projection_lag = tonumber(redis.call('GET', KEYS[6]) or '')
if not projection_lag or projection_lag > tonumber(ARGV[12]) then
  return cjson.encode({ok=false, error='Aviator projection is delayed; actions are paused'})
end
local stream_type = redis.call('TYPE', KEYS[5])
if type(stream_type) == 'table' then stream_type = stream_type.ok end
if stream_type ~= 'stream' then
  return cjson.encode({ok=false, error='Aviator event history is unavailable; actions are paused'})
end
if redis.call('XLEN', KEYS[5]) >= tonumber(ARGV[11]) then
  return cjson.encode({ok=false, error='Aviator event history is full; actions are paused'})
end
local rid, uid, panel = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
local current = tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0')
local state = redis.call('HGET', KEYS[1], 'state')
if current ~= rid or state ~= 'RUNNING' then
  return cjson.encode({ok=false, error='Too late: round is not running'})
end
local field = tostring(uid) .. ':' .. tostring(panel)
local bets = ARGV[5] .. tostring(rid)
local raw = redis.call('HGET', bets, field)
if not raw then return cjson.encode({ok=false, error='No active bet'}) end
local bet = cjson.decode(raw)
if bet.status ~= 'active' or bet.cashed_out then return cjson.encode({ok=false, error='Bet already settled'}) end
local redis_time = redis.call('TIME')
local now = tonumber(redis_time[1]) * 1000 + math.floor(tonumber(redis_time[2]) / 1000)
local growth = tonumber(ARGV[4])
local start = tonumber(redis.call('HGET', KEYS[1], 'start_ts') or '0')
local crash = tonumber(redis.call('HGET', KEYS[1], 'crash_point') or '1')
local m = math.exp(growth * math.max(0, (now - start) / 1000))
if m >= crash then return cjson.encode({ok=false, error='Too late: round has crashed'}) end
m = math.min(m, crash)
local payout = math.floor(tonumber(bet.amount_minor) * m + 0.5)
local before = tonumber(redis.call('GET', KEYS[2]) or '0')
local balance = redis.call('INCRBY', KEYS[2], payout)
bet.cashed_out, bet.status = true, 'won'
bet.cashout_multiplier, bet.payout_minor = m, payout
redis.call('HSET', bets, field, cjson.encode(bet))
local result = cjson.encode({ok=true, t='cashout_ok', m=m, w=payout, bal=tonumber(balance),
  round_id=rid, panel=panel, bet_id=bet.bet_id, amount_minor=tonumber(bet.amount_minor)})
if request_key ~= '' then
  if idempotency_enabled then
    redis.call('SET', KEYS[3], cjson.encode({request_hash=ARGV[9], response=result}), 'EX', tonumber(ARGV[10]))
  else
    redis.call('SET', KEYS[3], result, 'EX', 86400)
  end
end
local event = cjson.encode({t='cash', u=uid, m=m, w=payout, bal=tonumber(balance), rid=rid, p=panel})
redis.call('PUBLISH', KEYS[4], event)
local event_id = 'evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))
local epoch = tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0')
local persisted = cjson.encode({op='cashout', event_id=event_id, epoch=epoch,
  uid=uid, rid=rid, p=panel, bet_id=bet.bet_id,
  multiplier=m, amount_minor=payout, delta_minor=payout, balance_before_minor=before,
  balance_after_minor=tonumber(balance),
  idempotency_key=(request_key ~= '' and request_key or cjson.null), created_at_ms=now})
redis.call('XADD', KEYS[5], '*', 'event', persisted)
return result
