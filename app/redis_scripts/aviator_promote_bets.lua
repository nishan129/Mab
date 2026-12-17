local rid, start_ts, crash_ts = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
local epoch = tonumber(ARGV[6])
local transition = cjson.decode(ARGV[7])
if redis.call('GET', KEYS[5]) ~= ARGV[5] or
   tonumber(redis.call('GET', KEYS[6]) or '0') ~= epoch or
   tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0') > epoch then
  return cjson.encode({ok=false, error='stale_epoch'})
end
if tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0') ~= rid or
   redis.call('HGET', KEYS[1], 'state') ~= 'BETTING' then
  return cjson.encode({ok=false, error='round_changed'})
end
redis.call('HSET', KEYS[1], 'state', 'RUNNING', 'start_ts', start_ts,
  'crash_ts', crash_ts, 'epoch', epoch)
redis.call('EXPIRE', KEYS[1], 3600)
local entries = redis.call('HGETALL', KEYS[2])
local promoted = 0
for i=1,#entries,2 do
  local bet = cjson.decode(entries[i+1])
  if bet.status == 'pending' or bet.status == 'queued' then
    bet.status = 'active'
    redis.call('HSET', KEYS[2], entries[i], cjson.encode(bet))
    promoted = promoted + 1
    redis.call('PUBLISH', KEYS[4], cjson.encode({t='promote', u=tonumber(bet.user_id),
      p=tonumber(bet.panel), rid=rid, phase=transition.phase, phase_seq=transition.phase_seq, status='active'}))
  end
end
transition.t, transition.ts, transition.k = 'start', start_ts, tonumber(ARGV[4])
local event = cjson.encode(transition)
redis.call('PUBLISH', KEYS[4], event)
local persisted = cjson.encode({op='round_start', rid=rid, started_at_ms=start_ts,
  crash_at_ms=crash_ts, growth=tonumber(ARGV[4]), epoch=epoch,
  event_id='evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))})
redis.call('XADD', KEYS[3], '*', 'event', persisted)
redis.call('XADD', KEYS[3], '*', 'event', cjson.encode({op='promote_round', rid=rid,
  epoch=epoch, event_id='evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))}))
return cjson.encode({ok=true, promoted=promoted, event=event})
