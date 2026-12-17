local rid = tonumber(ARGV[1])
local epoch = tonumber(ARGV[5])
local transition = cjson.decode(ARGV[6])
if redis.call('GET', KEYS[4]) ~= ARGV[4] or
   tonumber(redis.call('GET', KEYS[5]) or '0') ~= epoch or
   tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0') > epoch then
  return cjson.encode({ok=false, error='stale_epoch'})
end
if tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0') ~= rid then
  return cjson.encode({ok=false, error='round_changed'})
end
if redis.call('HGET', KEYS[1], 'state') ~= 'RUNNING' then
  return cjson.encode({ok=false, error='round_not_running'})
end
local crash = tonumber(redis.call('HGET', KEYS[1], 'crash_point') or '1')
local seed = redis.call('HGET', KEYS[1], 'server_seed') or ''
local hash = redis.call('HGET', KEYS[1], 'server_seed_hash') or ''
local bets = redis.call('HGETALL', KEYS[2])
for i=1,#bets,2 do
  local bet = cjson.decode(bets[i+1])
  if bet.status == 'active' or bet.status == 'pending' then
    bet.status = 'lost'
    redis.call('HSET', KEYS[2], bets[i], cjson.encode(bet))
    redis.call('PUBLISH', ARGV[3], cjson.encode({t='settle', u=tonumber(bet.user_id),
      p=tonumber(bet.panel), rid=rid, phase=transition.phase, phase_seq=transition.phase_seq, status='lost'}))
  end
end
redis.call('HSET', KEYS[1], 'state', 'CRASHED', 'crashed_ts', tonumber(ARGV[2]), 'epoch', epoch)
redis.call('EXPIRE', KEYS[1], 3600)
redis.call('EXPIRE', KEYS[2], 86400)
redis.call('LPUSH', 'aviator:rounds:recent', crash)
redis.call('LTRIM', 'aviator:rounds:recent', 0, 19)
transition.t, transition.m, transition.seed, transition.hash = 'crash', crash, seed, hash
transition.client_seed = redis.call('HGET', KEYS[1], 'client_seed')
transition.nonce = redis.call('HGET', KEYS[1], 'nonce')
local event = cjson.encode(transition)
redis.call('PUBLISH', ARGV[3], event)
local persisted = cjson.encode({op='crash', rid=rid, crash_point=crash, server_seed=seed,
  server_seed_hash=hash, client_seed=redis.call('HGET', KEYS[1], 'client_seed'),
  nonce=redis.call('HGET', KEYS[1], 'nonce'), crashed_at_ms=tonumber(ARGV[2]), epoch=epoch,
  event_id='evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))})
redis.call('XADD', KEYS[3], '*', 'event', persisted)
return cjson.encode({ok=true, t='crash', rid=rid, m=crash, seed=seed, hash=hash,
  client_seed=redis.call('HGET', KEYS[1], 'client_seed'), nonce=redis.call('HGET', KEYS[1], 'nonce')})
