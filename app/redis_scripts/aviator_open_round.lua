local expected_id, epoch = tonumber(ARGV[4]), tonumber(ARGV[7])
local current_id = tonumber(redis.call('HGET', KEYS[1], 'round_id') or '0')
local current_state = redis.call('HGET', KEYS[1], 'state') or ''
if redis.call('GET', KEYS[4]) ~= ARGV[6] or
   tonumber(redis.call('GET', KEYS[5]) or '0') ~= epoch then
  return cjson.encode({ok=false, error='stale_epoch'})
end
if current_id ~= expected_id or current_state ~= ARGV[5] then
  return cjson.encode({ok=false, error='round_changed'})
end
if tonumber(redis.call('HGET', KEYS[1], 'epoch') or '0') > epoch then
  return cjson.encode({ok=false, error='stale_epoch'})
end
local fields = cjson.decode(ARGV[1])
for field, value in pairs(fields) do
  redis.call('HSET', KEYS[1], field, value)
end
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[8]))
local event_id = 'evt-' .. tostring(redis.call('INCR', 'aviator:event:counter'))
local stream_event = cjson.decode(ARGV[2])
stream_event.event_id, stream_event.epoch = event_id, epoch
redis.call('XADD', KEYS[2], '*', 'event', cjson.encode(stream_event))
redis.call('PUBLISH', KEYS[3], ARGV[3])
return cjson.encode({ok=true, rid=tonumber(fields.round_id), epoch=epoch})
