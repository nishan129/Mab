-- Upgrade the provisional lease to the durable epoch without an authority gap.
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
local epoch = tonumber(ARGV[3])
local current = tonumber(redis.call('GET', KEYS[2]) or '0')
if epoch < current then return 0 end
redis.call('SET', KEYS[2], epoch)
redis.call('SET', KEYS[1], ARGV[2] .. ':' .. tostring(epoch), 'EX', ARGV[4])
if redis.call('EXISTS', KEYS[3]) == 1 then
  redis.call('HSET', KEYS[3], 'epoch', epoch)
end
return 1
