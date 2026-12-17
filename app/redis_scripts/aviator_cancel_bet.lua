local idempotency_enabled = tonumber(ARGV[5]) == 1
local request_key = ARGV[4]
local requested_round = tonumber(ARGV[10])
local main_mode = tonumber(ARGV[12]) == 1
if main_mode then
  local expected_anchor = ARGV[13]
  if not expected_anchor or redis.call('GET', KEYS[8]) ~= expected_anchor then
    return cjson.encode({ok=false, error='Main-wallet event history is unavailable'})
  end
  local separator = string.find(expected_anchor, '|', 1, true)
  if not separator then return cjson.encode({ok=false, error='Main-wallet event history is unavailable'}) end
  local anchor_id, anchor_event = string.sub(expected_anchor, 1, separator - 1), string.sub(expected_anchor, separator + 1)
  local anchor_rows = redis.call('XRANGE', KEYS[5], anchor_id, anchor_id, 'COUNT', 1)
  if #anchor_rows ~= 1 then return cjson.encode({ok=false, error='Main-wallet event history is unavailable'}) end
  local anchor_fields = anchor_rows[1][2]
  local anchor_raw
  for i=1,#anchor_fields,2 do if anchor_fields[i] == 'event' then anchor_raw = anchor_fields[i+1] end end
  local anchor_ok, anchor_record = pcall(cjson.decode, anchor_raw or '')
  if not anchor_ok or (anchor_record.event_id or anchor_rows[1][1]) ~= anchor_event then
    return cjson.encode({ok=false, error='Main-wallet event history is unavailable'})
  end
end
if request_key ~= '' then
  local prior = redis.call('GET', KEYS[3])
  if prior then
    if idempotency_enabled then
      local ok, record = pcall(cjson.decode, prior)
      if not ok or not record.request_hash then
        return cjson.encode({ok=false, error='Idempotency key predates fingerprint protection'})
      end
      if record.request_hash ~= ARGV[6] then
        return cjson.encode({ok=false, reason_code='IDEMPOTENCY_CONFLICT', error='Idempotency key was used with a different request'})
      end
      return record.response
    end
    local record = cjson.decode(prior)
    if record.t ~= 'cancel_ok' or tonumber(record.bet.round_id) ~= requested_round or tonumber(record.bet.panel) ~= tonumber(ARGV[2]) then
      return cjson.encode({ok=false, reason_code='IDEMPOTENCY_CONFLICT', error='Idempotency key was used with a different request'})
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
if current ~= requested_round then
  return cjson.encode({ok=false, reason_code='ROUND_MISMATCH', error='This action does not match the current round.'})
end
local uid, panel = tonumber(ARGV[1]), tonumber(ARGV[2])
local field = tostring(uid) .. ':' .. tostring(panel)
local bets = ARGV[3] .. tostring(current)
local raw = redis.call('HGET', bets, field)
if not raw then return cjson.encode({ok=false, error='No cancellable bet'}) end
local bet = cjson.decode(raw)
if bet.status ~= 'pending' then return cjson.encode({ok=false, error='No cancellable bet'}) end
local wallet_mode = bet.wallet_mode or 'legacy'
if main_mode and wallet_mode ~= 'main' then
  return cjson.encode({ok=false, error='Bet wallet mode does not match Main Balance'})
end
if wallet_mode == 'main' then
  local round_epoch = tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0')
  local leader_epoch = tonumber(redis.call('GET', KEYS[7]) or '0')
  if leader_epoch ~= tonumber(ARGV[11]) or round_epoch ~= leader_epoch then
    return cjson.encode({ok=false, error='stale_epoch'})
  end
end
if phase ~= 'BETTING' or tonumber(bet.round_id) ~= current then
  return cjson.encode({ok=false, error='Too late: round has started'})
end
bet.status = 'cancelled'
local before, balance
if wallet_mode == 'main' then
  before, balance = 0, 0
else
  before = tonumber(redis.call('GET', KEYS[2]) or '0')
  balance = redis.call('INCRBY', KEYS[2], tonumber(bet.amount_minor))
end
redis.call('HSET', bets, field, cjson.encode(bet))
local event_id = 'evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))
local result_record = {ok=true, t='cancel_ok', bet=bet, balance_minor=tonumber(balance)}
if wallet_mode == 'main' then result_record.event_id = event_id end
local result = cjson.encode(result_record)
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
local epoch = tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0')
local persisted = cjson.encode({op='cancel', event_id=event_id, epoch=epoch,
  uid=uid, rid=bet.round_id, p=panel,
  bet_id=bet.bet_id, amount_minor=bet.amount_minor, delta_minor=bet.amount_minor,
  balance_before_minor=before, balance_after_minor=tonumber(balance),
  idempotency_key=(request_key ~= '' and request_key or cjson.null), created_at_ms=created_ms})
if wallet_mode == 'main' then
  local event_record = cjson.decode(persisted)
  event_record.wallet_mode = 'main'
  persisted = cjson.encode(event_record)
end
redis.call('XADD', KEYS[5], '*', 'event', persisted)
if wallet_mode == 'main' then redis.call('SADD', 'aviator:wallet:pending_events', event_id) end
return result
