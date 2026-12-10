local prior = redis.call('GET', KEYS[3])
if prior then return prior end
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
redis.call('SET', KEYS[3], result, 'EX', 86400)
local event = cjson.encode({t='cash', u=uid, m=m, w=payout, bal=tonumber(balance), rid=rid, p=panel})
redis.call('PUBLISH', KEYS[4], event)
local persisted = cjson.encode({op='cashout', uid=uid, rid=rid, p=panel, bet_id=bet.bet_id,
  multiplier=m, amount_minor=payout, delta_minor=payout, balance_before_minor=before,
  balance_after_minor=tonumber(balance), idempotency_key=ARGV[6], created_at_ms=now})
redis.call('XADD', ARGV[7], '*', 'event', persisted)
return result
