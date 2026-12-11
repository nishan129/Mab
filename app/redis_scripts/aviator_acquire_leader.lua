-- Lease acquisition and epoch increment are one atomic Redis operation.
if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
local counter_epoch = tonumber(redis.call('GET', KEYS[2]) or '0')
local round_epoch = tonumber(redis.call('HGET', KEYS[3], 'epoch') or '0')
if round_epoch > counter_epoch then
  redis.call('SET', KEYS[2], round_epoch)
end
local epoch = redis.call('INCR', KEYS[2])
local lease = ARGV[1] .. ':' .. tostring(epoch)
redis.call('SET', KEYS[1], lease, 'EX', ARGV[2])
return epoch
